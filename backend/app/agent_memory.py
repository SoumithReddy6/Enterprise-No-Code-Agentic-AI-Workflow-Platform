"""Bounded workspace conversation memory selected explicitly by Memory agents."""

import json

from sqlalchemy import JSON, Column, String, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from .storage import Base

# An Agent returns its memory entries under this key, beside its declared outputs. The code that
# emits the Agent's checkpoint or item event moves them from the outputs to that event, and
# Store.worker_event writes them in the event's transaction (DEF-06). The key is never saved.
MEMORY_KEY = "_memory"


class AgentMemory(Base):
    __tablename__ = "agent_memories"
    tenant_id = Column(String(64), primary_key=True)
    key = Column(String(120), primary_key=True)
    messages = Column(JSON, nullable=False)


TENANT_MODELS = (AgentMemory,)


def memory_entry(key, input_text, answer):
    return {"key": key, "input": input_text[:2000], "answer": answer[:2000]}


def split_entries(outputs):
    """(the outputs without the reserved key, their memory entries)."""
    return {k: v for k, v in outputs.items() if k != MEMORY_KEY}, list(outputs.get(MEMORY_KEY, ()))


def appended(messages, entries):
    """The messages of one key with new entries: the last 10, and at most 16,000 characters."""
    messages = [*messages, *({"input": e["input"], "answer": e["answer"]} for e in entries)][-10:]
    while len(json.dumps(messages, ensure_ascii=False)) > 16000:
        messages = messages[1:]
    return messages


def write_in(session, tenant, entries):
    """Append entries in the caller's transaction. The caller holds the run's fence and commits.

    The fence orders the writers of one run. The row lock orders two runs that write one key, so
    neither loses the other's entry. Each run locks its keys in the same order: no deadlock.
    """
    insert = pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    for key in sorted({entry["key"] for entry in entries}):
        session.execute(
            insert(AgentMemory)
            .values(tenant_id=tenant, key=key, messages=[])
            .on_conflict_do_nothing(index_elements=["tenant_id", "key"])
        )
        row = session.scalar(
            select(AgentMemory).where(AgentMemory.tenant_id == tenant, AgentMemory.key == key).with_for_update()
        )
        row.messages = appended(row.messages, [entry for entry in entries if entry["key"] == key])


class MemoryService:
    def __init__(self, store):
        self.store = store

    def read(self, key, tenant):
        with Session(self.store.engine) as s:
            row = s.get(AgentMemory, (tenant, key))
            return json.dumps(row.messages if row else [], ensure_ascii=False)

    def write(self, key, input_text, answer, tenant):
        """One entry in its own transaction, with no fence. A run never uses this: see write_in."""
        with Session(self.store.engine) as s:
            if self.store.engine.dialect.name == "sqlite":
                s.execute(text("BEGIN IMMEDIATE"))
            else:
                s.execute(text("SELECT pg_advisory_xact_lock(19482028)"))
            write_in(s, tenant, [memory_entry(key, input_text, answer)])
            s.commit()
