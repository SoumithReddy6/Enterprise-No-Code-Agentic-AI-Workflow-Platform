"""Tenant-scoped relational storage and a leased, fenced execution queue."""

import base64
import json
import os
import time
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import (
    JSON,
    Boolean,
    ColumnElement,
    Connection,
    CursorResult,
    Float,
    Index,
    Integer,
    LargeBinary,
    Select,
    String,
    Table,
    Text,
    UniqueConstraint,
    and_,
    create_engine,
    extract,
    func,
    inspect,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, defer, mapped_column
from sqlalchemy.sql.expression import cast as sql_cast

from .accounting_state import (
    CONTRACT,
    MISSING,
    STALE,
    AccountingUnavailable,
    checked_snapshot,
    restored_tokens,
    zero_snapshot,
)

if TYPE_CHECKING:
    from .models import StrictModel, Workflow
    from .registry import LLMConfig


class Base(DeclarativeBase):
    pass


class WorkflowRecord(Base):
    __tablename__ = "workflows"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, default="local", index=True)
    document: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class RunRecord(Base):
    __tablename__ = "runs"
    __table_args__ = (Index("ix_runs_tenant_created_id", "tenant_id", "created_at", "id"),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, default="local", index=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False, default=lambda: now(), index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued", index=True)
    name: Mapped[str] = mapped_column(String(240), nullable=False, default="")
    citation_counter: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    grounded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    abstained: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # 'confirmed', 'legacy_checkpoint_unverified' or '' when not truncated.
    truncation_source: Mapped[str] = mapped_column(String(40), nullable=False, default="", server_default="")
    # Run-wide spend, reserved before every action. Kept out of data so a reservation
    # updates this small value instead of rewriting the whole document and every
    # checkpoint in it. None for runs whose accounting still lives in data.
    accounting: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class RunEventRecord(Base):
    __tablename__ = "run_events"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    timestamp: Mapped[str] = mapped_column(String(64), nullable=False)
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class RunLoopItemRecord(Base):
    """One loop item's durable result, keyed by position.

    Items are written as rows rather than into the run's JSON document, which every event
    rewrites in full: a batch then costs one insert per item instead of rewriting all
    earlier progress each time. The row and its loop_item event commit in one fenced
    transaction. Runs checkpointed before this table still have progress in the run
    document; readers merge both, and a row takes precedence for the same index.
    """

    __tablename__ = "run_loop_items"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    node_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    item_index: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)


class SchemaMigrationRecord(Base):
    __tablename__ = "schema_migrations"
    version: Mapped[str] = mapped_column(String(80), primary_key=True)


class CredentialRecord(Base):
    __tablename__ = "credentials"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, default="local", index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    provider: Mapped[str] = mapped_column(String(24), nullable=False, default="openai")
    encrypted: Mapped[str] = mapped_column(Text, nullable=False)


class ModelRecord(Base):
    __tablename__ = "allowed_models"
    __table_args__ = (
        UniqueConstraint("tenant_id", "provider", "model", "credential_id", name="uq_workspace_model_credential"),
    )
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, default="local", index=True)
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    credential_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class LeaseLost(RuntimeError):
    """This worker no longer owns the run. Nothing may be spent or sent on its behalf.

    Deliberately not a ValueError: it must escape retry and recovery the way cancellation
    does, rather than becoming a node failure that on_error could route past.
    """


class ActionResultRecord(Base):
    """A completed external write, keyed by the invocation that performed it.

    Clearing a write marker and recording its outcome must be one transaction. Without
    that, a worker dying between them leaves resume permitted with nothing to show the
    call already happened, and the write is sent twice.
    """

    __tablename__ = "run_action_results"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    invocation: Mapped[str] = mapped_column(String(300), primary_key=True)
    result: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    # The digest of the request that was sent (approvals.digest of payload and connection).
    # NULL for rows from before revision 0007 and for writes with no prepared request.
    payload_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)


class JobRecord(Base):
    __tablename__ = "execution_jobs"
    __table_args__ = (Index("ix_execution_jobs_queue", "status", "created"),)
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued", index=True)
    owner: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    lease_until: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created: Mapped[float] = mapped_column(Float, nullable=False, default=time.time)
    # Claims since the run was queued by a person: at creation, at a resume or at an approval.
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # The tenant of the run, for the fair pick of W15. NULL when the run is gone.
    tenant_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class SchedulerTenantRecord(Base):
    """When each tenant was last served, for the fair pick of W15. Nothing uses it yet."""

    __tablename__ = "scheduler_tenants"
    tenant_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_served_at: Mapped[float] = mapped_column(Float, nullable=False, default=0, server_default="0")
    max_concurrent_runs: Mapped[int | None] = mapped_column(Integer, nullable=True)


def now() -> str:
    return datetime.now(UTC).isoformat()


def new_id() -> str:
    return uuid.uuid4().hex


class WorkflowConflict(Exception):
    def __init__(self, current: dict[str, Any]) -> None:
        super().__init__("This workflow changed elsewhere. Reload the server version before saving.")
        self.current = current


def local_key(data_dir: Path) -> bytes:
    env_key = os.environ.get("CREDENTIAL_ENCRYPTION_KEY")
    if env_key:
        return env_key.encode()
    file = data_dir / "credential.key"
    try:
        fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return file.read_bytes()
    with os.fdopen(fd, "wb") as stream:
        key = Fernet.generate_key()
        stream.write(key)
    return key


# Fields derived from events into their own records (token usage rows, guard decision
# rows) stay exact at their normal size. Only abnormally large ones are bounded, and then
# their structure is kept - those records read them as dicts.
EXACT_EVENT_FIELDS = frozenset({"usage", "answerability", "abstention_source"})
EXACT_FIELD_BYTES = 4096
# Who and where an event is about; small by construction and never shortened.
IDENTITY_EVENT_FIELDS = frozenset(
    {
        "kind",
        "node_id",
        "status",
        "loop_node_id",
        "item_index",
        "invocation_id",
        "parent_node_id",
        "transient",
        "attempt",
        "recovered",
        "budget_exhausted",
        "cached",
        "seq",
        "timestamp",
    }
)
MAX_PREVIEW_PATHS = 20
# The absolute ceiling for a stored loop event, whatever its fields hold.
MAX_EVENT_BYTES = 32_768
EVENT_FIELD_OMITTED = "[omitted: event size ceiling]"


def publishes(event: dict[str, Any]) -> bool:
    """Whether saving this event makes work reusable or counts usage, so needs accounting."""
    checkpoint = (
        bool(event.get("node_id"))
        and event.get("status") == "success"
        and "outputs" in event
        and not event.get("transient")
    )
    return checkpoint or event.get("kind") == "loop_item" or bool(event.get("usage"))


def observed(event: dict[str, Any]) -> dict[str, Any]:
    """The copy of an event kept for observability, with loop work bounded.

    Inside a loop an item's work is repeated for every item: the body, and every agent
    step, tool call, specialist, retry and failure beneath it. Each such event carries the
    loop's identity (loop_node_id, item_index), and is stored bounded:

    * large fields become previews of PREVIEW_CHARS, a field of many medium values is
      collapsed as a whole, and preview_of names up to MAX_PREVIEW_PATHS shortened paths;
    * exact fields stay exact at normal size; abnormally large ones keep their structure
      with their contents shortened, since other records read them as dicts;
    * a final ceiling, MAX_EVENT_BYTES, replaces the largest remaining fields - exact ones
      last, and removed rather than replaced - until the event fits. Identity fields are
      never touched.

    The durable copies resume and settlement read - item rows, checkpoints, approvals and
    write results - are recorded elsewhere and never shortened.
    """
    from .iteration import PREVIEW_CHARS

    if not (event.get("loop_node_id") or event.get("kind") == "loop_item"):
        return event
    cut: list[str] = []

    def text_of(value: Any) -> str:
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)

    def size(value: Any) -> int:
        return len(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8"))

    def bound(value: Any, path: str) -> Any:
        if isinstance(value, dict):
            shortened = {key: bound(item, f"{path}.{key}") for key, item in value.items()}
            if len(text_of(shortened)) <= 4 * PREVIEW_CHARS:
                return shortened
            cut.append(path)
            return text_of(shortened)[:PREVIEW_CHARS]
        text = text_of(value)
        if len(text) <= PREVIEW_CHARS:
            return value
        cut.append(path)
        return text[:PREVIEW_CHARS]

    def bound_contents(value: Any, path: str, depth: int = 0) -> Any:
        # Shorten what is inside without changing what kind of value it is.
        if isinstance(value, dict):
            items = list(value.items())
            if len(items) > 50:
                cut.append(path)
                items = items[:50]
            return {key: bound_contents(item, f"{path}.{key}", depth + 1) for key, item in items}
        if isinstance(value, list):
            if len(value) > 20:
                cut.append(path)
                value = value[:20]
            return [bound_contents(item, f"{path}[{i}]", depth + 1) for i, item in enumerate(value)]
        if isinstance(value, str) and len(value) > PREVIEW_CHARS:
            cut.append(path)
            return value[:PREVIEW_CHARS]
        return value

    stored: dict[str, Any] = {}
    for key, value in event.items():
        if key in IDENTITY_EVENT_FIELDS:
            stored[key] = value
        elif key in EXACT_EVENT_FIELDS:
            stored[key] = value if size(value) <= EXACT_FIELD_BYTES else bound_contents(value, key)
        else:
            stored[key] = bound(value, key)
    # Attach all observability metadata first, so the ceiling judges the event as stored.
    if cut:
        stored["preview_of"] = [path[:200] for path in cut[:MAX_PREVIEW_PATHS]]
        if len(cut) > MAX_PREVIEW_PATHS:
            stored["preview_omitted"] = len(cut) - MAX_PREVIEW_PATHS
    if size(stored) > MAX_EVENT_BYTES:
        omitted: list[str] = []

        def fits() -> bool:
            return size({**stored, "omitted_fields": omitted}) <= MAX_EVENT_BYTES

        ordinary = sorted(
            (
                key
                for key in stored
                if key not in IDENTITY_EVENT_FIELDS | EXACT_EVENT_FIELDS
                and key not in ("preview_of", "preview_omitted")
            ),
            key=lambda key: -size(stored[key]),
        )
        exact = sorted((key for key in stored if key in EXACT_EVENT_FIELDS), key=lambda key: -size(stored[key]))
        # Ordinary fields go first, then the list of preview paths (kept as a count), and
        # exact fields last - removed rather than retyped, as other records read them as dicts.
        for key in [*ordinary, "preview_of", *exact]:
            if fits():
                break
            if key == "preview_of":
                if "preview_of" in stored:
                    stored["preview_omitted"] = len(cut)
                    del stored["preview_of"]
                continue
            if key in EXACT_EVENT_FIELDS:
                del stored[key]
            else:
                stored[key] = EVENT_FIELD_OMITTED
            omitted.append(key)
        stored["omitted_fields"] = [str(key)[:200] for key in omitted]
        if size(stored) > MAX_EVENT_BYTES:
            # Unreachable while identity fields stay small, as node ids and invocations do.
            stored = {key: value for key, value in stored.items() if key in IDENTITY_EVENT_FIELDS}
            stored["omitted_fields"] = ["*"]
    if size(stored) > MAX_EVENT_BYTES:
        raise ValueError("A loop event exceeds the stored event ceiling even with only its identity.")
    return event if stored == event else stored


LOOP_RESULTS_STORE = "run_loop_items"


def results_digest(results: Any) -> str:
    """A canonical hash of loop results, so a compact checkpoint can prove its rows."""
    import hashlib

    return hashlib.sha256(
        json.dumps(results, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


DEFAULT_LEASE_SECONDS = 30
MIN_LEASE_SECONDS, MAX_LEASE_SECONDS = 5, 600


UNSETTLED_WRITE = "This run may have performed an external write before its step completed. Check the external result, then start a new run instead of resuming."
UNREADABLE = "The saved state of this run could not be read."
# A write marker that nobody can read counts as unsettled (I7), so the text gives the same advice.
DAMAGED_RUN = f"{UNREADABLE} {UNSETTLED_WRITE}"


def integer_setting(name: str, default: int, low: int, high: int) -> int:
    """An integer from the environment, or its default. A value outside the range stops the process."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    message = f"{name} must be an integer between {low} and {high}"
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(message) from None
    if not low <= value <= high:
        raise ValueError(message)
    return value


def lease_setting() -> int:
    """Seconds a claimed run stays with its worker without a heartbeat (RELAY_LEASE_SECONDS)."""
    return integer_setting("RELAY_LEASE_SECONDS", DEFAULT_LEASE_SECONDS, MIN_LEASE_SECONDS, MAX_LEASE_SECONDS)


def claim_strategy(dialect_name: str) -> str:
    """How a worker picks a job (RELAY_CLAIM_STRATEGY). SQLite has no row locks, so it always uses cas."""
    value = os.getenv("RELAY_CLAIM_STRATEGY", "").strip() or "skip_locked"
    if value not in ("cas", "skip_locked"):
        raise ValueError("RELAY_CLAIM_STRATEGY must be cas or skip_locked")
    return value if dialect_name == "postgresql" else "cas"


def db_epoch(dialect_name: str) -> ColumnElement[float]:
    """Seconds since the epoch on the database's clock, as a SQL expression.

    Every lease is set and compared with this, never with a host's clock: worker hosts can
    disagree about the time, and a lease must end at one moment for all of them.
    """
    if dialect_name == "postgresql":
        # clock_timestamp, not now(): now() is the start of the transaction.
        return sql_cast(extract("epoch", func.clock_timestamp()), Float)
    # SQLite: its clock is this host's clock. SQLite is a single-host store.
    return (func.julianday("now", type_=Float) - 2440587.5) * 86400.0


def not_utf8(exc: SQLAlchemyError) -> bool:
    """True when SQLite stores text that is not UTF-8. It is the only database error that shows damage."""
    return str(getattr(exc, "orig", "")).startswith("Could not decode to UTF-8")


def saved_object(raw: bytes | str) -> dict[str, Any] | None:
    """The JSON object in the stored bytes or text, or None when Python cannot read one."""
    try:
        value = json.loads(raw if isinstance(raw, str) else raw.decode())
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def listed_fields(document: dict[str, Any]) -> dict[str, Any]:
    """What a history page shows of a saved document."""
    texts = {key: document.get(key) for key in ("output", "error", "finished_at")}
    return {
        **{key: value if isinstance(value, str) else None for key, value in texts.items()},
        "truncated": bool(document.get("truncated")),
    }


class Store:
    def __init__(self, database_url: str, encryption_key: bytes | str, auto_upgrade: bool = True) -> None:
        self.engine = create_engine(
            database_url,
            connect_args={"check_same_thread": False, "timeout": 30} if database_url.startswith("sqlite") else {},
        )
        self.cipher = Fernet(encryption_key)
        self.now_sql = db_epoch(self.engine.dialect.name)
        self.lease_seconds = lease_setting()
        self.max_claim_attempts = integer_setting("RELAY_MAX_CLAIM_ATTEMPTS", 5, 1, 100)
        self.claim_strategy = claim_strategy(self.engine.dialect.name)
        from . import agent_memory, approvals, operator_metrics, readiness, schema, tool_service  # noqa: F401 - imported to register their tables before schema creation
        from .observability import journal

        started = time.perf_counter()
        journal(event="storage.backfill.start", scope="startup")
        try:
            with self.engine.begin() as conn:
                if conn.dialect.name == "sqlite":
                    conn.execute(text("BEGIN IMMEDIATE"))
                if conn.dialect.name == "postgresql":
                    conn.execute(text("SELECT pg_advisory_xact_lock(19482026)"))
                # Pre-adoption only: bring a database written before Alembic up to the
                # baseline shape so it can be verified and stamped. Skipped once
                # alembic_version exists, which is every run after the first.
                if schema.current_revision(conn) is None and not schema.is_empty(conn):
                    self._legacy_columns(conn)
                action = schema.prepare(conn, allow_upgrade=auto_upgrade)
                kept = schema.retired_tables(conn)
                # Data transformations keep their own schema_migrations records; Alembic
                # owns schema state only. The two answer different questions.
                self._migrate_run_events(conn)
                operator_metrics.migrate(conn)
            journal(event="storage.schema", scope="startup", status=action, reason_code=schema.head_revision())
            if kept:
                journal(event="storage.retired_tables_kept", scope="startup", reason_code=",".join(kept))
            # Old in-flight runs did not have jobs; make them recoverable without losing history.
            with Session(self.engine) as session:
                for row in session.scalars(
                    select(RunRecord).where(
                        RunRecord.status.in_(("queued", "running")),
                        ~select(JobRecord.run_id).where(JobRecord.run_id == RunRecord.id).exists(),
                    )
                ):
                    if session.get(JobRecord, row.id) is None:
                        session.add(JobRecord(run_id=row.id, status="queued", tenant_id=row.tenant_id))
                        row.data = {**row.data, "status": "queued", "checkpoints": row.data.get("checkpoints", {})}
                        row.status = "queued"
                session.commit()
        except Exception as exc:
            journal(
                event="storage.backfill.finish",
                scope="startup",
                status="failed",
                seconds=round(time.perf_counter() - started, 3),
                error_type=type(exc).__name__,
            )
            raise
        journal(
            event="storage.backfill.finish",
            scope="startup",
            status="success",
            seconds=round(time.perf_counter() - started, 3),
        )

    @staticmethod
    def _legacy_columns(conn: Connection) -> None:
        """Bring a pre-Alembic database up to the baseline shape so it can be adopted.

        This was the old startup migration. It runs once, only when no alembic_version
        exists, and only so structural verification has something to match. Every schema
        change after the baseline belongs in a revision instead.
        """
        tables = inspect(conn).get_table_names()
        for table in ("workflows", "runs", "credentials"):
            if table in tables and "tenant_id" not in {c["name"] for c in inspect(conn).get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN tenant_id VARCHAR(64) NOT NULL DEFAULT 'local'"))
        if "credentials" in tables and "provider" not in {c["name"] for c in inspect(conn).get_columns("credentials")}:
            conn.execute(text("ALTER TABLE credentials ADD COLUMN provider VARCHAR(24) NOT NULL DEFAULT 'openai'"))
        if "runs" in tables:
            columns = {c["name"] for c in inspect(conn).get_columns("runs")}
            if "citation_counter" not in columns:
                conn.execute(text("ALTER TABLE runs ADD COLUMN citation_counter INTEGER NOT NULL DEFAULT 0"))
            for name, definition in (
                ("duration_seconds", "FLOAT"),
                ("grounded", "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("abstained", "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("truncated", "BOOLEAN NOT NULL DEFAULT FALSE"),
            ):
                if name not in columns:
                    conn.execute(text(f"ALTER TABLE runs ADD COLUMN {name} {definition}"))
            for name, size in (("created_at", 64), ("status", 24), ("name", 240)):
                if name not in columns:
                    conn.execute(text(f"ALTER TABLE runs ADD COLUMN {name} VARCHAR({size}) NOT NULL DEFAULT ''"))
        # Create only what the frozen 0001 baseline declares. Using live metadata here
        # would build tables at a later revision's shape and then stamp them as 0001,
        # so the migration that introduced them would collide on the next upgrade.
        from .schema import baseline_metadata

        baseline = baseline_metadata()
        baseline.create_all(conn)
        # Indexes are additive and lossless, so an older database that predates one gets
        # it here. Unique constraints are deliberately excluded: adding one to data that
        # already violates it is a decision for an operator, not for startup.
        inspector = inspect(conn)
        for table in baseline.tables.values():
            if table.name not in inspector.get_table_names():
                continue
            existing = {index["name"] for index in inspector.get_indexes(table.name)}
            for index in table.indexes:
                if index.name not in existing and not index.unique:
                    index.create(conn)

    @staticmethod
    def _migrate_run_events(conn: Connection) -> None:
        version = "20260919_run_event_rows"
        if conn.scalar(select(SchemaMigrationRecord.version).where(SchemaMigrationRecord.version == version)):
            return
        for row in conn.execute(select(RunRecord.__table__)).mappings().yield_per(100):
            from .evidence_registry import source_high_water

            data = dict(row["data"])
            events = data.pop("events", [])
            citation_counter = max(
                [row["citation_counter"]] + [source_high_water(o) for o in data.get("checkpoints", {}).values()]
            )
            if not isinstance(events, list):
                raise ValueError("Run event migration requires an event array; back up and repair run " + row["id"])
            created = data.get("created_at") or "1970-01-01T00:00:00+00:00"
            for seq, event in enumerate(events):
                if not isinstance(event, dict) or event.get("seq", seq) != seq:
                    raise ValueError("Run event migration found invalid event ordering in " + row["id"])
                citation_counter = max(citation_counter, source_high_water(event.get("outputs", {})))
                stamp = event.get("timestamp", created)
                payload = {k: v for k, v in event.items() if k not in ("seq", "timestamp")}
                values = {
                    "run_id": row["id"],
                    "seq": seq,
                    "tenant_id": row["tenant_id"],
                    "timestamp": stamp,
                    "type": event.get("kind", "node"),
                    "payload": payload,
                }
                existing = (
                    conn.execute(
                        select(RunEventRecord.__table__).where(
                            RunEventRecord.run_id == row["id"], RunEventRecord.seq == seq
                        )
                    )
                    .mappings()
                    .first()
                )
                if existing and dict(existing) != values:
                    raise ValueError("Run event migration conflicts with existing event " + row["id"])
                if not existing:
                    conn.execute(cast(Table, RunEventRecord.__table__).insert().values(**values))
            conn.execute(
                update(RunRecord)
                .where(RunRecord.id == row["id"])
                .values(
                    data=data,
                    created_at=created,
                    status=data.get("status", "queued"),
                    name=data.get("workflow", {}).get("name", ""),
                    citation_counter=citation_counter,
                )
            )
        conn.execute(cast(Table, SchemaMigrationRecord.__table__).insert().values(version=version))

    def worker_seen(self, identifier: str) -> None:
        from .readiness import worker_seen

        worker_seen(self, identifier)

    def save_workflow(
        self,
        document: dict[str, Any],
        id: str | None = None,
        tenant_id: str = "local",
        expected_updated_at: str | None = None,
    ) -> dict[str, Any]:
        with Session(self.engine) as s:
            if id:
                stamp = now()
                if expected_updated_at and stamp <= expected_updated_at:
                    try:
                        stamp = (datetime.fromisoformat(expected_updated_at) + timedelta(microseconds=1)).isoformat()
                    except (ValueError, OverflowError):
                        pass  # An invalid token cannot match a stored timestamp.
                result = cast(
                    CursorResult[Any],
                    s.execute(
                        update(WorkflowRecord)
                        .where(
                            WorkflowRecord.id == id,
                            WorkflowRecord.tenant_id == tenant_id,
                            WorkflowRecord.updated_at == expected_updated_at,
                        )
                        .values(document=document, updated_at=stamp)
                    ),
                )
                if result.rowcount != 1:
                    s.rollback()
                    current = self.workflow(id, tenant_id)
                    raise WorkflowConflict(current)
                s.commit()
                return {"id": id, "workflow": document, "updated_at": stamp}
            row = WorkflowRecord(id=new_id(), tenant_id=tenant_id)
            s.add(row)
            row.document, row.updated_at = document, now()
            s.commit()
            return {"id": row.id, "workflow": row.document, "updated_at": row.updated_at}

    def workflows(self, tenant_id: str = "local") -> list[dict[str, Any]]:
        with Session(self.engine) as s:
            return [
                {"id": r.id, "name": r.document["name"], "updated_at": r.updated_at}
                for r in s.scalars(
                    select(WorkflowRecord)
                    .where(WorkflowRecord.tenant_id == tenant_id)
                    .order_by(WorkflowRecord.updated_at.desc())
                )
            ]

    def workflow(self, id: str, tenant_id: str = "local") -> dict[str, Any]:
        with Session(self.engine) as s:
            row = s.get(WorkflowRecord, id)
            if not row or row.tenant_id != tenant_id:
                raise KeyError(id)
            return {"id": row.id, "workflow": row.document, "updated_at": row.updated_at}

    def credential(self, name: str, secret: str, tenant_id: str = "local", provider: str = "openai") -> dict[str, Any]:
        with Session(self.engine) as s:
            row = CredentialRecord(
                id=new_id(),
                tenant_id=tenant_id,
                name=name,
                provider=provider,
                encrypted=self.cipher.encrypt(secret.encode()).decode(),
            )
            s.add(row)
            s.commit()
            return {"id": row.id, "name": row.name, "provider": row.provider}

    def credentials(self, tenant_id: str = "local") -> list[dict[str, Any]]:
        with Session(self.engine) as s:
            return [
                {"id": r.id, "name": r.name, "provider": r.provider}
                for r in s.scalars(select(CredentialRecord).where(CredentialRecord.tenant_id == tenant_id))
            ]

    @staticmethod
    def model_public(row: ModelRecord) -> dict[str, Any]:
        return {key: getattr(row, key) for key in ("id", "provider", "model", "credential_id", "enabled")}

    def models(self, tenant_id: str = "local") -> list[dict[str, Any]]:
        with Session(self.engine) as s:
            return [
                self.model_public(row)
                for row in s.scalars(select(ModelRecord).where(ModelRecord.tenant_id == tenant_id))
            ]

    @staticmethod
    def check_model_credential(s: Session, provider: str, credential_id: str, tenant_id: str) -> None:
        if provider == "ollama":
            if credential_id:
                raise ValueError("Ollama does not use an API credential.")
            return
        row = s.get(CredentialRecord, credential_id)
        if not row or row.tenant_id != tenant_id or row.provider != provider:
            raise ValueError("Choose a credential belonging to this workspace and provider.")

    def allow_model(
        self, provider: str, model: str, credential_id: str = "", tenant_id: str = "local"
    ) -> dict[str, Any]:
        with Session(self.engine) as s:
            self.check_model_credential(s, provider, credential_id, tenant_id)
            row = s.scalar(
                select(ModelRecord).where(
                    ModelRecord.tenant_id == tenant_id,
                    ModelRecord.provider == provider,
                    ModelRecord.model == model,
                    ModelRecord.credential_id == credential_id,
                )
            )
            if not row:
                row = ModelRecord(
                    id=new_id(), tenant_id=tenant_id, provider=provider, model=model, credential_id=credential_id
                )
                s.add(row)
            row.enabled = True
            try:
                s.commit()
            except IntegrityError:
                # Another API process enabled this exact permission concurrently.
                s.rollback()
                row = s.scalar(
                    select(ModelRecord).where(
                        ModelRecord.tenant_id == tenant_id,
                        ModelRecord.provider == provider,
                        ModelRecord.model == model,
                        ModelRecord.credential_id == credential_id,
                    )
                )
                if row is None:
                    raise
                row.enabled = True
                s.commit()
            return self.model_public(row)

    def set_model_enabled(self, id: str, enabled: bool, tenant_id: str = "local") -> dict[str, Any]:
        with Session(self.engine) as s:
            row = s.get(ModelRecord, id)
            if not row or row.tenant_id != tenant_id:
                raise KeyError(id)
            if enabled:
                self.check_model_credential(s, row.provider, row.credential_id, tenant_id)
            row.enabled = enabled
            s.commit()
            return self.model_public(row)

    def authorize_model(self, config: "LLMConfig", tenant_id: str = "local") -> None:
        if config.provider == "demo":
            return
        with Session(self.engine) as s:
            row = s.scalar(
                select(ModelRecord).where(
                    ModelRecord.tenant_id == tenant_id,
                    ModelRecord.provider == config.provider,
                    ModelRecord.model == config.model,
                    ModelRecord.credential_id == config.credential_id,
                    ModelRecord.enabled.is_(True),
                )
            )
            if not row:
                raise ValueError(
                    "Model is not enabled for this workspace. Configure it in the left Providers panel and select it in the node."
                )
            self.check_model_credential(s, config.provider, config.credential_id, tenant_id)

    def model_errors(self, workflow: "Workflow", tenant_id: str = "local") -> list[str]:
        errors = []
        for node in workflow.nodes:
            if node.type not in ("llm", "grounded_answer", "agent", "query", "request_router", "request_reader"):
                continue
            try:
                from .registry import REGISTRY

                # NodeDefinition's field named `type` hides the builtin in its annotations.
                config_model: type[StrictModel] = REGISTRY[node.type].config_model
                config = cast("LLMConfig", config_model.model_validate(node.config))
            except ValueError:
                continue  # Graph validation reports malformed configuration.
            try:
                self.authorize_model(config, tenant_id)
            except ValueError as exc:
                errors.append(f"{node.id}: {exc}")
        return errors

    def run_tenant(self, id: str, owner: str) -> str:
        with Session(self.engine) as s:
            if not self._fence(s, id, owner):
                raise ValueError("Execution lease is no longer owned by this worker.")
            row = s.get(RunRecord, id)
            assert row is not None  # the fenced job has its run
            return row.tenant_id

    def authorize_run_model(self, id: str, owner: str, config: "LLMConfig") -> None:
        self.authorize_model(config, self.run_tenant(id, owner))

    def resolve_credential(self, id: str, tenant_id: str = "local") -> str:
        with Session(self.engine) as s:
            row = s.get(CredentialRecord, id)
            if not row or row.tenant_id != tenant_id:
                raise ValueError("Credential not found. Choose an existing credential.")
            try:
                return self.cipher.decrypt(row.encrypted.encode()).decode()
            except InvalidToken:
                raise ValueError("Credential cannot be decrypted. Restore the original encryption key.") from None

    def resolve_run_credential(self, id: str, owner: str, credential_id: str) -> str:
        with Session(self.engine) as session:
            if not self._fence(session, id, owner):
                raise ValueError("Execution lease is no longer owned by this worker.")
            # Read both current tenant IDs in one SQL statement: first-account migration
            # may move a running local workflow and its credentials atomically.
            encrypted = session.scalar(
                select(CredentialRecord.encrypted)
                .join(RunRecord, RunRecord.tenant_id == CredentialRecord.tenant_id)
                .where(RunRecord.id == id, CredentialRecord.id == credential_id)
            )
            if not encrypted:
                raise ValueError("Credential not found. Choose an existing credential.")
            try:
                return self.cipher.decrypt(encrypted.encode()).decode()
            except InvalidToken:
                raise ValueError("Credential cannot be decrypted. Restore the original encryption key.") from None

    def create_run(
        self,
        workflow: dict[str, Any],
        message: str,
        tenant_id: str = "local",
        request_id: str | None = None,
        approval_required: bool = False,
    ) -> dict[str, Any]:
        # The accounting contract and its explicit zero baseline are created together: the
        # only place a trusted zero is ever introduced. Older runs have neither.
        data = {
            "approval_required": approval_required,
            "request_id": request_id,
            "id": new_id(),
            "workflow": workflow,
            "message": message,
            "status": "queued",
            "created_at": now(),
            "output": "",
            "error": "",
            "checkpoints": {},
            "accounting_contract": CONTRACT,
        }
        with Session(self.engine) as s:
            s.add(
                RunRecord(
                    id=data["id"],
                    tenant_id=tenant_id,
                    data=data,
                    created_at=data["created_at"],
                    status="queued",
                    name=workflow["name"],
                    accounting=zero_snapshot(),
                )
            )
            s.add(JobRecord(run_id=data["id"], status="queued", tenant_id=tenant_id))
            s.commit()
        return {**data, "events": []}

    @staticmethod
    def _events(s: Session, id: str, tenant_id: str, after: int = -1, limit: int | None = None) -> list[dict[str, Any]]:
        query = (
            select(RunEventRecord)
            .where(RunEventRecord.run_id == id, RunEventRecord.tenant_id == tenant_id, RunEventRecord.seq > after)
            .order_by(RunEventRecord.seq)
        )
        if limit is not None:
            query = query.limit(limit)
        return [{**r.payload, "seq": r.seq, "timestamp": r.timestamp} for r in s.scalars(query)]

    def run(self, id: str, tenant_id: str = "local") -> dict[str, Any]:
        with Session(self.engine) as s:
            row, damage = self._load_run(s, id)
            if not row or row.tenant_id != tenant_id:
                raise KeyError(id)
            from .approvals import listing

            approvals = listing(s, id, tenant_id)
            return {
                **(self._damaged_document(row) if damage else self._document(s, row)),
                "events": self._events(s, id, tenant_id),
                **({"approvals": approvals} if approvals else {}),
            }

    def _load_run(self, s: Session, id: str) -> tuple[RunRecord | None, str]:
        """The run, and "" or the type of the error that makes its saved document unusable.

        A damaged run comes without its JSON columns, so no caller can use them or write over them.
        A database error is not damage, and a lack of memory is not: they propagate.
        """
        try:
            row = s.get(RunRecord, id)
            if row is None or isinstance(row.data, dict):
                return row, ""
            s.expunge(row)
            damage = "TypeError"  # It is JSON, but not an object.
        except SQLAlchemyError as exc:
            if not not_utf8(exc):
                raise
            damage = "UnicodeDecodeError"
        except (ValueError, TypeError, RecursionError) as exc:  # SQLite keeps text that is not JSON.
            damage = type(exc).__name__
        columns = (defer(RunRecord.data, raiseload=True), defer(RunRecord.accounting, raiseload=True))
        return s.get(RunRecord, id, options=columns), damage

    @staticmethod
    def _damaged_document(row: RunRecord) -> dict[str, Any]:
        """The run page of a damaged run: what the columns still say, and the reason."""
        return {
            "id": row.id,
            "workflow": {"name": row.name, "nodes": [], "edges": []},
            "message": "",
            "status": row.status,
            "created_at": row.created_at,
            "output": "",
            "error": DAMAGED_RUN,
            "checkpoints": {},
        }

    def run_status(self, id: str, tenant_id: str = "local") -> str:
        with Session(self.engine) as s:
            status = s.scalar(select(RunRecord.status).where(RunRecord.id == id, RunRecord.tenant_id == tenant_id))
            if status is None:
                raise KeyError(id)
            return status

    def run_events(self, id: str, tenant_id: str = "local", after: int = -1, limit: int = 200) -> list[dict[str, Any]]:
        if type(after) is not int or after < -1 or type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Invalid event cursor or limit")
        self.run_status(id, tenant_id)
        with Session(self.engine) as s:
            return self._events(s, id, tenant_id, after, limit)

    def runs(self, tenant_id: str = "local") -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = self.runs_page(tenant_id)["items"]
        return items

    def runs_page(self, tenant_id: str = "local", cursor: str | None = None, limit: int = 100) -> dict[str, Any]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("History page size must be 1–100")
        query = select(RunRecord.id, RunRecord.created_at, RunRecord.status, RunRecord.name).where(
            RunRecord.tenant_id == tenant_id
        )
        if cursor:
            try:
                if not isinstance(cursor, str) or len(cursor) > 512:
                    raise ValueError()
                value = json.loads(base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True))
                if (
                    not isinstance(value, dict)
                    or set(value) != {"tenant", "created", "id"}
                    or value["tenant"] != tenant_id
                ):
                    raise ValueError()
                if any(not isinstance(value[k], str) or not 1 <= len(value[k]) <= 64 for k in ("created", "id")):
                    raise ValueError()
            except (ValueError, TypeError, KeyError):
                raise ValueError("Invalid history cursor") from None
            query = query.where(
                or_(
                    RunRecord.created_at < value["created"],
                    and_(RunRecord.created_at == value["created"], RunRecord.id < value["id"]),
                )
            )
        with Session(self.engine) as s:
            rows = self._listed(s, query.order_by(RunRecord.created_at.desc(), RunRecord.id.desc()).limit(limit + 1))
        items = [
            row | {"output": row["output"] or "", "error": row["error"] or "", "truncated": bool(row["truncated"])}
            for row in rows[:limit]
        ]
        next_cursor = None
        if len(rows) > limit:
            last = items[-1]
            value = {"tenant": tenant_id, "created": last["created_at"], "id": last["id"]}
            next_cursor = (
                base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode()).decode().rstrip("=")
            )
        return {"items": items, "next_cursor": next_cursor}

    def _listed(self, s: Session, page: Select[Any]) -> list[dict[str, Any]]:
        """The rows of a history page. One document must not hide the other runs.

        One statement reads the status and the document of a run, so both are from the same version of it.
        Python reads the documents: the JSON functions of a database follow other rules. `_load_run` decides
        each document that is not plainly good, so the list and the run page agree.
        """
        # SQLite can hold text that is not UTF-8, so it gives bytes. On PostgreSQL, 10 is the batch size, not a fixed
        # number of rows for each round trip: the driver asks for 1, 9 and then 10 (corrected 2026-12-28, R22).
        on_sqlite = self.engine.dialect.name == "sqlite"
        kind: Any = LargeBinary if on_sqlite else Text
        page = page.add_columns(*(sql_cast(c, kind).label(c.key) for c in (RunRecord.data, RunRecord.accounting)))
        rows: list[dict[str, Any]] = []
        for row in map(dict, s.execute(page, execution_options={"yield_per": 1 if on_sqlite else 10}).mappings()):
            document, spend = saved_object(row.pop("data")), row.pop("accounting")
            usable = document is not None and (spend in (None, b"null", "null") or saved_object(spend) is not None)
            rows.append(row | listed_fields(document or {}) | {"usable": usable})
        for row in rows:
            if not row.pop("usable"):
                run, damage = self._load_run(s, row["id"])
                assert run is not None  # the page found it
                fields = listed_fields({"error": DAMAGED_RUN} if damage else run.data)
                row.update(fields | {"status": run.status})  # The run can end between the two reads.
        return rows

    @staticmethod
    def _event(s: Session, row: RunRecord, event: dict[str, Any]) -> None:
        from .operator_metrics import GuardDecisionRecord

        decision = (
            event.get("answerability") if event.get("kind") == "answerability" and not event.get("cached") else None
        )
        if decision:
            event = {**event, "answerability": decision, "abstention_source": decision.get("abstention_source")}
        # All callers hold the same job-row lock/fence. The composite PK lookup
        # allocates a sequence without loading prior payloads or rewriting state.
        last = s.scalar(
            select(RunEventRecord.seq)
            .where(RunEventRecord.run_id == row.id)
            .order_by(RunEventRecord.seq.desc())
            .limit(1)
        )
        s.add(
            RunEventRecord(
                run_id=row.id,
                seq=0 if last is None else last + 1,
                tenant_id=row.tenant_id,
                timestamp=now(),
                type=event.get("kind", "node"),
                payload={k: v for k, v in event.items() if k not in ("seq", "timestamp")},
            )
        )
        if decision:
            s.add(
                GuardDecisionRecord(
                    run_id=row.id,
                    seq=0 if last is None else last + 1,
                    decision=decision["decision"],
                    reason=decision.get("reason", ""),
                )
            )
        from .operator_metrics import RunTokenRecord, usage_rows

        # Only an event with usage needs the workflow, and the document of a damaged run cannot be read.
        for usage in usage_rows(event, row.data.get("workflow", {}) if event.get("usage") else {}):
            s.add(RunTokenRecord(run_id=row.id, seq=0 if last is None else last + 1, **usage))
        from .operator_metrics import RunAdmissionRecord, admission_values

        admission = admission_values(event)
        if admission:
            s.add(RunAdmissionRecord(run_id=row.id, seq=0 if last is None else last + 1, **admission))

    @staticmethod
    def _compact_loop(s: Session, row: RunRecord, node_id: str, outputs: dict[str, Any]) -> dict[str, Any]:
        """A loop checkpoint that references its item rows instead of embedding results.

        Compacted only when the rows provably hold the results: indexed 0..n-1 and equal
        entry for entry. A loop resumed from document-era progress keeps its results
        embedded. The rows were each committed under the lease before this checkpoint,
        which is written in the same fenced transaction as the loop's success event.
        """
        kinds = {n.get("id"): n.get("type") for n in row.data.get("workflow", {}).get("nodes", [])}
        results = outputs.get("results")
        if kinds.get(node_id) != "for_each" or not isinstance(results, list) or not results:
            return outputs
        if [entry.get("index") for entry in results] != list(range(len(results))):
            return outputs
        stored = {
            item.item_index: item.entry
            for item in s.scalars(
                select(RunLoopItemRecord).where(
                    RunLoopItemRecord.run_id == row.id, RunLoopItemRecord.node_id == node_id
                )
            )
        }
        # The rows must be exactly the results: the same indices, none extra, equal entries.
        if set(stored) != set(range(len(results))) or any(
            stored[index] != entry for index, entry in enumerate(results)
        ):
            return outputs
        return {
            **outputs,
            "results": {"stored_in": LOOP_RESULTS_STORE, "count": len(results), "sha256": results_digest(results)},
        }

    @staticmethod
    def _hydrate_loop(node_id: str, outputs: dict[str, Any], rows: dict[tuple[str, int], Any]) -> dict[str, Any]:
        """The public checkpoint shape of a compact loop checkpoint, or a visible failure.

        Missing or altered rows never become an empty successful loop: the results are
        replaced by a marker whose 'unavailable' reason resume refuses to proceed past.
        """
        import re

        from .iteration import MAX_ITEMS_CEILING

        marker = outputs.get("results")
        if not (isinstance(marker, dict) and marker.get("stored_in") == LOOP_RESULTS_STORE):
            return outputs

        def unavailable(reason: str) -> dict[str, Any]:
            return {
                **outputs,
                "results": {**marker, "unavailable": f"Loop {node_id} cannot be restored: {reason}. Start a new run."},
            }

        # Validate the marker before using it: the count bounds what is read, so it is
        # never trusted to size anything until it is a real item count.
        count, digest = marker.get("count"), marker.get("sha256")
        if type(count) is not int or not 1 <= count <= MAX_ITEMS_CEILING:
            return unavailable("its checkpoint marker has an invalid item count")
        if not (isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)):
            return unavailable("its checkpoint marker has an invalid digest")
        indices = {index for node, index in rows if node == node_id}
        missing = count - len(indices & set(range(count)))
        extra = len(indices - set(range(count)))
        if missing:
            return unavailable(f"{missing} of {count} stored item results are missing")
        if extra:
            return unavailable(f"{extra} stored item result(s) exist beyond the {count} it recorded")
        entries = [rows[(node_id, index)] for index in range(count)]
        if results_digest(entries) != digest:
            return unavailable("stored item results do not match the checkpoint")
        return {**outputs, "results": entries}

    @staticmethod
    def _settle_token_limit(row: RunRecord) -> None:
        """Replace the run's token_limit record with one for its durable spend now.

        Called by every terminal writer (_end for a worker, a cancel and the claim, and
        approvals._close) inside its own transaction. An earlier attempt's record is always removed. An invalid limit
        or unreadable accounting gives no record and never stops the run from finishing.
        """
        from .token_budget import overshoot, run_token_limit

        data = {key: value for key, value in row.data.items() if key != "token_limit"}
        try:
            stored = Store._accounting(row)
            spent = (
                checked_snapshot(stored)["tokens_spent"]
                if row.data.get("accounting_contract") is not None
                else restored_tokens(stored)
            )
            record = overshoot(spent, run_token_limit())
        except (ValueError, TypeError, AttributeError):
            record = None  # A bad limit, AccountingUnavailable, or a malformed legacy copy.
        row.data = {**data, **({"token_limit": record} if record else {})}

    @staticmethod
    def _accounting(row: RunRecord) -> Any:
        """Run-wide spend: the column, or the document copy for runs from before it.

        A run under the accounting contract has only the column: a missing column stays
        missing rather than being masked by a stale document copy.
        """
        if row.data.get("accounting_contract") is not None:
            return row.accounting
        return row.accounting if row.accounting is not None else row.data.get("accounting")

    @staticmethod
    def _set_accounting(row: RunRecord, snapshot: object) -> None:
        """The one checked accounting assignment, under the caller's fence. Never commits.

        No writer may lower tokens_spent: a delayed or stale snapshot is refused, not
        clamped or merged, and the caller's transaction is rolled back with it. An equal
        total is allowed, so an action or approval change can be saved without new tokens.
        A contract run's stored snapshot is checked strictly; an older run's stored total is
        what its restore would use.
        """
        incoming = checked_snapshot(snapshot)
        stored = Store._accounting(row)
        previous = (
            checked_snapshot(stored)["tokens_spent"]
            if row.data.get("accounting_contract") is not None
            else restored_tokens(stored)
        )
        if incoming["tokens_spent"] < previous:
            raise AccountingUnavailable(STALE)
        if stored != incoming:
            row.accounting = incoming

    @staticmethod
    def _document(s: Session, row: RunRecord) -> dict[str, Any]:
        """The run document with state kept outside it merged back in.

        Loop progress: legacy progress lives in the document, new progress in
        run_loop_items, and for the same item the row wins. Loop checkpoints that
        reference their rows are rehydrated. Accounting: the column wins
        over a legacy document copy. Every reader that decides what to skip, whether a
        write settled or what budget remains goes through here, so no store is consulted
        alone.
        """
        document = dict(row.data)
        progress = {node: dict(entries) for node, entries in row.data.get("loop_progress", {}).items()}
        rows: dict[tuple[str, int], Any] = {}
        for item in s.scalars(select(RunLoopItemRecord).where(RunLoopItemRecord.run_id == row.id)):
            progress.setdefault(item.node_id, {})[str(item.item_index)] = item.entry
            rows[(item.node_id, item.item_index)] = item.entry
        if progress:
            document["loop_progress"] = progress
        # Compact loop checkpoints are rehydrated to their public shape: {results, failed,
        # summary}, with results read from the rows they reference.
        checkpoints = row.data.get("checkpoints")
        if checkpoints:
            document["checkpoints"] = {
                node: Store._hydrate_loop(node, outputs, rows) if isinstance(outputs, dict) else outputs
                for node, outputs in checkpoints.items()
            }
        document.pop("accounting", None)
        accounting = Store._accounting(row)
        if accounting is not None:
            document["accounting"] = accounting
        return document

    def _candidates(self, s: Session, eligible: ColumnElement[bool]) -> list[tuple[str, str]]:
        """The oldest jobs that can be claimed now, as (run id, status)."""
        query = select(JobRecord.run_id, JobRecord.status).where(eligible).order_by(JobRecord.created)
        if self.claim_strategy == "skip_locked":
            # One row, locked until this transaction ends. Other claims pass over it and do not wait.
            query = query.limit(1).with_for_update(skip_locked=True)
        else:
            query = query.limit(20)
        return [(id, status) for id, status in s.execute(query)]

    def claim_next(self, owner: str, lease_seconds: float | None = None) -> dict[str, Any] | None:
        """Take the oldest run that a worker can start now, and close the jobs that none may start.

        The decision and its writes commit with the claim: a job with no run fails, a run with a damaged
        document is closed without a change to the document, a cancelled run ends as cancelled, and a run
        that was started too often fails. Only a run to execute returns.
        """
        from .observability import journal

        lease = self.lease_seconds if lease_seconds is None else lease_seconds
        eligible = or_(
            JobRecord.status == "queued", and_(JobRecord.status == "running", JobRecord.lease_until < self.now_sql)
        )
        with Session(self.engine) as s:
            closed = True
            while closed:  # After a closed job, pick again: more candidates can follow it.
                closed = False
                for id, previous in self._candidates(s, eligible):
                    taken = s.execute(
                        update(JobRecord)
                        .where(JobRecord.run_id == id, eligible)
                        .values(
                            status="running",
                            owner=owner,
                            lease_until=self.now_sql + lease,
                            attempts=JobRecord.attempts + 1,
                        )
                        .returning(JobRecord.attempts, JobRecord.cancel_requested)
                        .execution_options(synchronize_session=False)
                    ).one_or_none()
                    if taken is None:
                        continue  # Another worker took it first.
                    row, damage = self._load_run(s, id)
                    if row is not None and damage:  # Before every branch that reads or writes the document.
                        self._close_damaged(s, row, damage, "cancelled" if taken.cancel_requested else "failed")
                        closed = True
                        continue
                    if row is None or taken.cancel_requested or taken.attempts > self.max_claim_attempts:
                        self._close_unclaimed(s, id, row, taken.attempts - 1, cancelled=taken.cancel_requested)
                        closed = True
                        continue
                    row.data = {**row.data, "status": "running"}
                    row.status = "running"
                    self._event(s, row, {"kind": "run", "status": "running", "worker": owner})
                    s.commit()
                    trace = {"run_id": id, "tenant": row.tenant_id, "request_id": row.data.get("request_id")}
                    if previous == "running":
                        journal(event="job.lease_expired", **trace)
                    journal(event="job.lease_acquired", **trace, worker_id=owner)
                    try:
                        document = self._document(s, row)
                    except SQLAlchemyError:
                        raise  # The database failed, not this run. The lease gives the run back.
                    except Exception as exc:
                        # No worker can run it, and an error here would stop every later claim too.
                        advice = UNSETTLED_WRITE if self._unsettled_write(s, row) else "Start a new run."
                        s.rollback()
                        journal(event="job.unreadable", **trace, error_type=type(exc).__name__)
                        self.finish_run(id, owner, "failed", error=f"{UNREADABLE} {advice}")
                        closed = True
                        continue
                    return {**document, "tenant_id": row.tenant_id, "citation_counter": row.citation_counter}
        return None

    def _close_unclaimed(self, s: Session, id: str, row: RunRecord | None, starts: int, *, cancelled: bool) -> None:
        """Commit the end of a job that no worker may start. The caller's claim holds its row.

        A cancel is stronger than the attempt limit. A write marker is never cleared here, so an
        unsettled write still blocks a resume (I7).
        """
        from .observability import journal

        job = s.get(JobRecord, id)
        assert job is not None  # the claim holds its row
        if row is None:
            job.status = "failed"
        elif cancelled:
            self._cancel(s, job, row)
        else:
            error = f"This run was started {starts} times and never finished. It was stopped (max_attempts)."
            if self._unsettled_write(s, row):
                error += f" {UNSETTLED_WRITE}"
            self._end(s, job, row, "failed", {"reason": "max_attempts"}, error=error)
        job.owner = ""
        job.lease_until = 0
        s.commit()
        if row is None:
            journal(event="job.orphan", run_id=id)
        else:
            journal(
                event="run.finish",
                run_id=id,
                tenant=row.tenant_id,
                request_id=row.data.get("request_id"),
                status=row.status,
                reason_code="cancelled" if cancelled else "max_attempts",
            )

    def _close_damaged(self, s: Session, row: RunRecord, damage: str, status: str) -> None:
        """Commit the end of a run whose document cannot be used. The caller holds the job row.

        The document stays as it is, for a person who checks or repairs it. It can hold a write marker
        that nobody can read, so a resume is refused (I7).
        """
        from .observability import journal

        job = s.get(JobRecord, row.id)
        assert job is not None  # the caller holds its row
        self._cancel_approvals(s, row.id)
        row.status = job.status = status
        job.owner = ""
        job.lease_until = 0
        self._event(s, row, {"kind": "run", "status": status, "reason": "unreadable"})
        trace = {"run_id": row.id, "tenant": row.tenant_id}
        s.commit()
        journal(event="job.unreadable", **trace, status=status, error_type=damage)

    def _unsettled_write(self, s: Session, row: RunRecord) -> bool:
        """True when a resume must be refused. A marker that cannot be checked counts as unsettled."""
        markers = row.data.get("write_nodes", [])
        try:
            document = self._document(s, row) if markers else {}
            return any(not self._write_settled(document, id) for id in markers)
        except SQLAlchemyError:
            raise
        except Exception:
            return True

    def _end(
        self, s: Session, job: JobRecord, row: RunRecord, status: str, event: dict[str, Any] | None = None, **data: Any
    ) -> None:
        """The writes that every end of a run makes. The caller holds the job row and commits."""
        row.data = {**row.data, **data, "status": status, "finished_at": now()}
        row.status = status
        Store._settle_token_limit(row)
        Store._set_run_values(row)
        self._event(s, row, {"kind": "run", "status": status, **(event or {})})
        job.status = status

    @staticmethod
    def _set_run_values(row: RunRecord) -> None:
        """Copy the operator values of an ended run to its columns. Every terminal writer uses this guard.

        A document with a part of a wrong type, or with a source that Relay does not write, gives no values:
        they must not keep a run open. A database can refuse any other text, for example U+0000.
        """
        from .execution_policy import TRUNCATION_SOURCES
        from .operator_metrics import run_values

        try:
            values = run_values(row.data)
        except Exception:
            return
        source = values["truncation_source"]
        if not isinstance(source, str) or source not in {"", *TRUNCATION_SOURCES}:
            return
        for key, value in values.items():
            setattr(row, key, value)

    @staticmethod
    def _cancel_approvals(s: Session, id: str) -> bool:
        """Close the approvals of the run that nothing used. True when there was one."""
        from .approvals import ApprovalRecord

        changed = cast(
            CursorResult[Any],
            s.execute(
                update(ApprovalRecord)
                .where(ApprovalRecord.run_id == id, ApprovalRecord.status.in_(("pending", "approved")))
                .values(status="cancelled")
            ),
        )
        return bool(changed.rowcount)

    def _cancel(self, s: Session, job: JobRecord, row: RunRecord) -> None:
        """End a run that no worker executes as cancelled, with the approvals that nothing used."""
        if self._cancel_approvals(s, row.id):
            row.data = {**row.data, "approval_terminal": True}
        self._end(s, job, row, "cancelled")

    def _fence(self, s: Session, id: str, owner: str) -> bool:
        # This UPDATE locks the job row and checks lease ownership in the same transaction.
        result = cast(
            CursorResult[Any],
            s.execute(
                update(JobRecord)
                .where(
                    JobRecord.run_id == id,
                    JobRecord.owner == owner,
                    JobRecord.status == "running",
                    JobRecord.lease_until > self.now_sql,
                )
                .values(owner=owner)
                .execution_options(synchronize_session=False)
            ),
        )
        return bool(result.rowcount)

    def heartbeat(self, id: str, owner: str, lease_seconds: float | None = None) -> bool | None:
        """Renew a live lease in one statement. None: the lease is lost; else whether a cancel was requested."""
        lease = self.lease_seconds if lease_seconds is None else lease_seconds
        # The database computes the new deadline after this moment. A lock can then delay the UPDATE
        # (PostgreSQL) or the COMMIT (SQLite), and the deadline does not move. So a call that takes
        # less than the lease returns before the deadline; a longer call can return after it, when
        # another worker can claim. Two checks find that. This clock covers the commit, but it can
        # stop while the computer sleeps. RETURNING reads the database clock after a row wait, but
        # before the commit.
        started = time.monotonic()
        with Session(self.engine) as s:
            renewed = s.execute(
                update(JobRecord)
                .where(
                    JobRecord.run_id == id,
                    JobRecord.owner == owner,
                    JobRecord.status == "running",
                    JobRecord.lease_until > self.now_sql,
                )
                .values(lease_until=self.now_sql + lease)
                .returning(JobRecord.cancel_requested, (JobRecord.lease_until > self.now_sql).label("live"))
                .execution_options(synchronize_session=False)
            ).one_or_none()
            s.commit()
            if renewed is None or not renewed.live or time.monotonic() - started >= lease:
                return None
            return bool(renewed.cancel_requested)

    def cancel_requested(self, id: str, owner: str) -> bool:
        with Session(self.engine) as s:
            job = s.get(JobRecord, id)
            return not job or job.owner != owner or job.status != "running" or job.cancel_requested

    def worker_event(
        self, id: str, owner: str, event: dict[str, Any], *, accounting: Mapping[str, Any] | None = None
    ) -> bool:
        """Save one event and the state it publishes, with its accounting, in one transaction.

        A checkpoint, loop item or reported usage is reusable or counted work, so on a run
        under the accounting contract it commits only with the snapshot it was produced
        under. None preserves the saved accounting; it never erases it.

        The memory entries of the Agents that the event covers are written here too (DEF-06),
        and are not part of the saved event.
        """
        from .agent_memory import split_entries, write_in

        event, remembered = split_entries(event)
        with Session(self.engine) as s:
            if not self._fence(s, id, owner):
                return False
            row = s.get(RunRecord, id)
            assert row is not None  # the fenced job has its run
            data = row.data
            if accounting is not None:
                self._set_accounting(row, accounting)
            elif data.get("accounting_contract") is not None and publishes(event):
                raise AccountingUnavailable(MISSING)
            checkpoint = None
            if (
                event.get("node_id")
                and event["status"] == "success"
                and "outputs" in event
                and not event.get("transient")
            ):
                checkpoint = self._compact_loop(s, row, event["node_id"], event["outputs"])
            stored = observed(event)
            if checkpoint is not None and checkpoint is not event["outputs"]:
                # The event would otherwise hold a second full copy of the results.
                stored = {**stored, "outputs": checkpoint}
            self._event(s, row, stored)
            from .evidence_registry import source_high_water

            high = source_high_water(event.get("outputs", {}))
            if high > row.citation_counter:  # noqa: PLR1730 - assign only when larger, so an unchanged row stays clean
                row.citation_counter = high
            if event.get("node_id") and event["status"] == "running" and not event.get("transient"):
                dependencies = dict(data.get("vector_dependencies", {}))
                dependencies.pop(event["node_id"], None)
                data = {**data, "vector_dependencies": dependencies}
            if event.get("kind") == "loop_item" and event.get("node_id") and isinstance(event.get("item_result"), dict):
                # Per-item progress is durable so a resumed run skips finished items
                # instead of repeating paid work or an external write. merge makes a
                # repeated event for the same item an update, not a duplicate.
                s.merge(
                    RunLoopItemRecord(
                        run_id=id,
                        node_id=event["node_id"],
                        item_index=int(event["item_index"]),
                        entry=event["item_result"],
                    )
                )
                # The item's result is durable now, so the frames saved under its owner are spent.
                item = f"{event['node_id']}:{int(event['item_index'])}"
                frames = data.get("agent_frames", {})
                if any(v.get("checkpoint_owner") == item for v in frames.values()):
                    data = {
                        **data,
                        "agent_frames": {k: v for k, v in frames.items() if v.get("checkpoint_owner") != item},
                    }
            if checkpoint is not None:
                data = {
                    **data,
                    "checkpoints": {**data.get("checkpoints", {}), event["node_id"]: checkpoint},
                    "agent_frames": {
                        k: v
                        for k, v in data.get("agent_frames", {}).items()
                        if v.get("checkpoint_owner") != event["node_id"]
                    },
                }
            if data is not row.data:
                row.data = data
            if remembered:  # Last, so that a run holds the memory row, which other runs share, for a short time.
                write_in(s, row.tenant_id, remembered)
            s.commit()
            return True

    def record_vector_dependencies(self, id: str, owner: str, node_id: str, sources: list[dict[str, Any]]) -> None:
        with Session(self.engine) as s:
            if not self._fence(s, id, owner):
                raise ValueError("Execution lease is no longer owned.")
            row = s.get(RunRecord, id)
            assert row is not None  # the fenced job has its run
            dependencies = dict(row.data.get("vector_dependencies", {}))
            merged = {source["id"]: source for source in dependencies.get(node_id, [])}
            merged.update({source["id"]: source for source in sources})
            if len(merged) > 120:
                raise ValueError("Agent evidence dependency limit exceeded.")
            dependencies[node_id] = list(merged.values())
            row.data = {**row.data, "vector_dependencies": dependencies}
            s.commit()

    def finish_run(self, id: str, owner: str, status: str, **updates: Any) -> bool:
        with Session(self.engine) as s:
            if not self._fence(s, id, owner):
                return False
            job = s.get(JobRecord, id)
            assert job is not None  # the fence found it
            if job.cancel_requested:
                status = "cancelled"
                updates.pop("output", None)
            row = s.get(RunRecord, id)
            assert row is not None  # the fenced job has its run
            self._end(s, job, row, status, **updates)
            job.lease_until = 0
            s.commit()
            return True

    def release(self, id: str, owner: str) -> bool:
        """Give the run back to the queue. False when this worker no longer holds the lease: nothing changed."""
        with Session(self.engine) as s:
            if not self._fence(s, id, owner):
                return False
            job = s.get(JobRecord, id)
            row = s.get(RunRecord, id)
            assert job is not None and row is not None  # the fence found the job, and it has its run
            job.status = "queued"
            job.lease_until = 0
            job.owner = ""
            row.data = {**row.data, "status": "queued"}
            row.status = "queued"
            s.commit()
            return True

    def request_cancel(self, id: str, tenant_id: str = "local") -> str:
        with Session(self.engine) as s:
            # Lock job first, same lock order as workers.
            s.execute(update(JobRecord).where(JobRecord.run_id == id).values(run_id=id))
            job = s.get(JobRecord, id)
            row, damage = self._load_run(s, id)
            if not row or row.tenant_id != tenant_id:
                raise KeyError(id)
            if not job or job.status not in ("queued", "running", "awaiting_approval"):
                return row.status
            job.cancel_requested = True
            if job.status in ("queued", "awaiting_approval"):
                if damage:
                    self._close_damaged(s, row, damage, "cancelled")
                    return "cancelled"
                self._cancel(s, job, row)
            status = row.status  # The column: a damaged run has no document to read it from.
            s.commit()
            return status

    def reserve_accounting(self, id: str, owner: str, snapshot: Mapping[str, Any] | None) -> bool:
        """Durably reserve spend before an external call. Raises if it cannot.

        Unlike record_accounting this never degrades silently: a reservation that quietly
        does nothing would let the call run on a lease this worker no longer holds.
        """
        with Session(self.engine) as s:
            if not self._fence(s, id, owner):
                raise LeaseLost("Execution lease is no longer owned; the action was not started.")
            row = s.get(RunRecord, id)
            assert row is not None  # the fenced job has its run
            self._set_accounting(row, snapshot)
            s.commit()
            return True

    def record_accounting(self, id: str, owner: str, snapshot: Mapping[str, Any] | None) -> bool:
        """Persist run-wide spend so a resumed run continues from it.

        Budgets and token totals are run-wide, so an interrupted run that came back with
        a fresh ceiling could spend it again simply by being resumed. True only after a
        confirmed commit, an unchanged value included; a lost fence saves nothing and is
        never reported as saved.
        """
        with Session(self.engine) as s:
            if not self._fence(s, id, owner):
                return False
            row = s.get(RunRecord, id)
            assert row is not None  # the fenced job has its run
            self._set_accounting(row, snapshot)
            s.commit()
            return True

    def mark_write(self, id: str, owner: str, node_id: str) -> None:
        with Session(self.engine) as s:
            if not self._fence(s, id, owner):
                raise ValueError("Execution lease is no longer owned.")
            row = s.get(RunRecord, id)
            assert row is not None  # the fenced job has its run
            row.data = {**row.data, "write_nodes": list(set(row.data.get("write_nodes", [])) | {node_id})}
            s.commit()

    def completed_action(self, id: str, identifier: str) -> str | None:
        """The stored result of an external write that already ran, or None."""
        found = self.completed_write(id, identifier)
        return found[0] if found else None

    def completed_write(self, id: str, identifier: str) -> tuple[str, str | None] | None:
        """(result, request digest or None) of an external write that already ran, or None."""
        with Session(self.engine) as s:
            row = s.get(ActionResultRecord, (id, identifier))
            return (row.result, row.payload_sha256) if row else None

    def settle_write(
        self,
        id: str,
        owner: str,
        identifier: str,
        result: str,
        frames: dict[str, Any] | None = None,
        payload_sha256: str | None = None,
    ) -> None:
        """Record a completed external write and clear its marker in one transaction.

        mark_write records intent; this records the resolved outcome, so a finished write
        stops looking unresolved once its owner has not yet checkpointed. The outcome is
        required rather than optional: a marker cleared without a stored result reopens
        the replay window this record exists to close. A tool that genuinely returns
        nothing passes the empty string, which is still a recorded outcome.
        """
        if not isinstance(result, str):
            raise ValueError("A settled write must record its outcome as text.")
        with Session(self.engine) as s:
            if not self._fence(s, id, owner):
                raise ValueError("Execution lease is no longer owned.")
            row = s.get(RunRecord, id)
            assert row is not None  # the fenced job has its run
            if s.get(ActionResultRecord, (id, identifier)) is None:
                s.add(
                    ActionResultRecord(
                        run_id=id, invocation=identifier, result=result, created_at=now(), payload_sha256=payload_sha256
                    )
                )
            remaining = [n for n in row.data.get("write_nodes", []) if n != identifier]
            if len(remaining) != len(row.data.get("write_nodes", [])):
                row.data = {**row.data, "write_nodes": remaining}
            if frames:
                # The Agents on the call path, at the step that sent this write: a resume
                # replays that step and reaches the stored result instead of asking the
                # model again and sending the write at a new invocation (DEF-01).
                row.data = {**row.data, "agent_frames": {**row.data.get("agent_frames", {}), **frames}}
            # One commit: the marker never clears without the outcome and the frames beside it.
            s.commit()

    @staticmethod
    def _write_settled(data: dict[str, Any], identifier: str) -> bool:
        """A write is settled when its owner produced a durable result.

        For a plain node that is its checkpoint. For a loop item ('<node>:<index>') it is
        the persisted item result: the enclosing loop has no checkpoint until every item
        finishes, so requiring one would make a completed item block the whole batch.
        """
        if identifier in data.get("checkpoints", {}):
            return True
        node, separator, index = identifier.rpartition(":")
        if not separator:
            return False
        return index in data.get("loop_progress", {}).get(node, {})

    @staticmethod
    def check_resume_writes(data: dict[str, Any]) -> None:
        if any(not Store._write_settled(data, id) for id in data.get("write_nodes", [])):
            raise ValueError(UNSETTLED_WRITE)

    def resume_run(self, id: str, tenant_id: str = "local") -> dict[str, Any]:
        with Session(self.engine) as s:
            s.execute(update(JobRecord).where(JobRecord.run_id == id).values(run_id=id))
            job = s.get(JobRecord, id)
            row, damage = self._load_run(s, id)
            if not row or row.tenant_id != tenant_id:
                raise KeyError(id)
            if damage:
                raise ValueError(DAMAGED_RUN)
            if row.data.get("approval_terminal"):
                raise ValueError("Rejected or expired approvals cannot be resumed. Start a new run.")
            if row.data["status"] not in ("failed", "cancelled"):
                raise ValueError("Only failed or cancelled runs can be resumed.")
            self.check_resume_writes(self._document(s, row))
            if not job:
                job = JobRecord(run_id=id, tenant_id=row.tenant_id)
                s.add(job)
            job.status = "queued"
            job.owner = ""
            job.lease_until = 0
            job.cancel_requested = False
            job.attempts = 0  # A person asked for a new start.
            # An active run never shows an earlier attempt's token_limit record.
            row.data = {
                **{k: v for k, v in row.data.items() if k != "token_limit"},
                "status": "queued",
                "error": "",
                "output": "",
                "finished_at": None,
                "truncated": False,
                "truncation_reason": "",
                "truncation_source": "",
                "truncation_causes": [],
            }
            row.status = "queued"
            row.duration_seconds = None
            row.grounded = False
            row.abstained = False
            row.truncated = False
            row.truncation_source = ""
            self._event(s, row, {"kind": "run", "status": "queued", "resumed": True})
            s.commit()
            return {**row.data, "events": self._events(s, id, tenant_id)}
