"""Reviewer probes. Run from the archived repository with the new test helpers installed."""

from dataclasses import replace
import json
import threading

import pytest
from backend.tests.conftest import python_sandbox_available  # Use the suite default.
from backend.tests import test_agent_memory_commit as m
from backend.app.approvals import decide
from backend.app.registry import REGISTRY
from backend.app.execution_policy import TransientToolError

client = m.client


def check_data(c, store, rid):
    m.assert_key_is_never_saved(store)
    page = c.get("/api/runs/" + rid)
    assert page.status_code == 200 and '"_memory"' not in page.text
    assert '"_memory"' not in c.get("/api/runs").text
    frames = page.json().get("agent_frames", {})
    if frames:
        print("page memory_entries field", {k: "memory_entries" in v for k, v in frames.items()})
    return {
        k: [e["answer"] for e in v.get("memory_entries", [])]
        for k, v in page.json().get("agent_frames", {}).items()
    }


def approve(store, rid):
    row = store.run(rid)
    assert row["status"] == "awaiting_approval", (row["status"], row.get("error"))
    a = next(a for a in row["approvals"] if a["status"] == "pending")
    decide(store, rid, "local", a["id"], a["digest"], "approve")


@pytest.mark.asyncio
@pytest.mark.parametrize("pause,fail", [(False, False), (True, False), (True, True), ("settled", False)])
async def test_repeated_delegation(client, monkeypatch, pause, fail):
    """Mid settles its own write. Root then optionally pauses before a second, different delegation."""
    s, w, conn, sent = m.setup(client, monkeypatch)
    graph = m.specialist_flow({"connection_id": conn, "approval": False}).model_dump()
    graph["nodes"] += [{"id": "mid", "type": "agent", "config": {"provider": "demo"}}]
    graph["edges"] = [e for e in graph["edges"] if e["kind"] != "agent"]
    next(e for e in graph["edges"] if e["id"] == "t")["target"] = "mid"
    graph["edges"] += [m.delegation("agent", "mid"), m.delegation("mid", "spec")]
    if pause:
        post = next(n for n in graph["nodes"] if n["id"] == "post")
        graph["nodes"].append(
            {**post, "id": "review", "config": {**post["config"], "approval": pause is True}}
        )
        graph["edges"].append(
            {"id": "r", "source": "review", "target": "agent", "kind": "tool", "targetHandle": "tools"}
        )

    async def receiver(*args, **kw):
        sent.append("approved")
        return "accepted"

    monkeypatch.setattr(w.tools, "execute_prepared", receiver)
    calls = []

    def reply(prompt):
        tr = json.loads(prompt)
        ids = [t["id"] for t in tr[0]["available_targets"]]
        task = tr[0]["task"]
        done = sum("tool_result" in part or "tool_error" in part for part in tr)
        if "mid" in ids:
            if pause == "settled" and done == 2 and "outer failed" not in calls:
                calls.append("outer failed")
                return ValueError("outer failure")
            return [
                m.call("mid", "first"),
                *([m.call("review", m.X)] if pause else []),
                m.call("mid", "second"),
                m.final("done"),
            ][done]
        if "spec" in ids:
            if fail and done == 2 and "mid failed" not in calls:
                calls.append("mid failed")
                return ValueError("mid failed after settling")
            calls.append(("mid", task, done))
            return [
                m.call("spec", task),
                m.call("post", json.dumps({"ticket": task})),
                m.final("finished " + task),
            ][done]
        calls.append(("spec", task))
        return m.final("answer " + task)

    m.model_by_prompt(monkeypatch, reply)
    rid = m.start(client, m.Workflow.model_validate(graph))
    await m.attempt(s, w)
    if pause:
        print("saved frames on page", check_data(client, s, rid), "memory", m.answers(s))
        if pause == "settled":
            assert s.run(rid)["status"] == "failed"
            await m.resume(client, s, w, rid)
        else:
            approve(s, rid)
            await m.attempt(s, w)
    run = s.run(rid)
    asked = [
        e["inputs"]["input"]
        for e in run["events"]
        if e.get("node_id") == "mid" and e.get("status") == "running"
    ]
    print(
        "repeat",
        pause,
        "requested",
        asked,
        run["status"],
        run.get("error"),
        calls,
        "sends",
        len(sent),
        "answers",
        m.answers(s),
    )
    check_data(client, s, rid)
    assert run["status"] == "success"
    assert asked == ["first", "second"]
    assert m.answers(s) == (["answer second"] if fail else ["answer first", "answer second"])
    assert len(sent) == 2 + int(bool(pause))


async def loop(client, w, conn, monkeypatch, body):
    from backend.tests.test_execution_safety import jira_payload

    jira = client.post(
        "/api/connections",
        json={
            "name": "Jira",
            "provider": "jira",
            "endpoint": "https://jira.example.com",
            "username": "bot",
            "secret": "fixture",
        },
    ).json()["id"]

    async def prepared(*a, **kw):
        return jira_payload(2)

    monkeypatch.setattr(w.tools, "execute_prepared", prepared)
    g = m.loop_agent_flow(jira, conn).model_dump()
    g["nodes"] = [body if n["id"] == "agent" else n for n in g["nodes"] if n["id"] != "post"]
    g["edges"] = [e for e in g["edges"] if e["source"] != "post"]
    return m.Workflow.model_validate(g)


@pytest.mark.asyncio
@pytest.mark.parametrize("place", ["loop", "attached"])
@pytest.mark.parametrize("inject", [False, True])
async def test_only_agent(client, monkeypatch, place, inject):
    s, w, conn, _ = m.setup(client, monkeypatch)

    async def handler(inputs, config, ctx):
        output = {"text": "ok", "provider": "demo", "sources": "[]", "grounding": "{}"}
        if inject:
            output["_memory"] = [{"key": "k", "input": "from query", "answer": "non-agent"}]
        return output

    monkeypatch.setitem(REGISTRY, "query", replace(REGISTRY["query"], handler=handler))

    async def resolve(*a, **kw):
        return {}

    monkeypatch.setattr(w.kbs.management, "call", resolve)
    monkeypatch.setattr(client.app.state.knowledge_services.management, "call", resolve)
    query = {"id": "agent", "type": "query", "config": {"provider": "demo", "knowledge_base_id": "kb"}}
    if place == "loop":
        flow = await loop(client, w, conn, monkeypatch, query)
    else:
        g = m.specialist_flow().model_dump()
        g["nodes"] = [n for n in g["nodes"] if n["id"] != "spec"] + [{**query, "id": "q"}]
        g["edges"] = [e for e in g["edges"] if e["kind"] != "agent"] + [
            {"id": "t", "source": "q", "target": "agent", "kind": "tool", "targetHandle": "tools"}
        ]
        flow = m.Workflow.model_validate(g)
        m.script_model(
            monkeypatch,
            [
                m.call("q", "lookup"),
                m.final(json.dumps(dict(answer="", citations=[], abstain=True, reason="no evidence"))),
            ],
        )
    rid = m.start(client, flow)
    await m.attempt(s, w)
    row = s.run(rid)
    print("query", place, row["status"], row.get("error"), m.answers(s))
    if not inject:
        assert row["status"] == "success"
    assert not m.entries(s)


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [False, True])
async def test_ack_lost(client, monkeypatch, body):
    s, w, conn, _ = m.setup(client, monkeypatch)
    f = await loop(client, w, conn, monkeypatch, m.memory_agent("agent")) if body else m.memory_flow()
    rid = m.start(client, f)
    real = s.worker_event
    lost = []

    def save(i, owner, event, **kwargs):
        val = real(i, owner, event, **kwargs)
        if event.get("_memory") and not lost:
            lost.append(val)
            raise RuntimeError("acknowledgement lost")
        return val

    monkeypatch.setattr(s, "worker_event", save)
    m.script_model(monkeypatch, [m.final("one"), m.final("two")])
    await m.attempt(s, w)
    assert s.run(rid)["status"] == "failed" and lost == [True] and m.answers(s) == ["one"]
    run = await m.resume(client, s, w, rid)
    print("lost ack", body, run["status"], m.answers(s))
    assert run["status"] == "success" and m.answers(s) == (["one", "two"] if body else ["one"])
    check_data(client, s, rid)


@pytest.mark.asyncio
async def test_true_retry(client, monkeypatch):
    s, w, conn, _ = m.setup(client, monkeypatch)
    g = m.specialist_flow().model_dump()
    next(n for n in g["nodes"] if n["id"] == "agent")["retry"] = {"attempts": 1, "base_delay": 0}
    rid = m.start(client, m.Workflow.model_validate(g))
    m.script_model(
        monkeypatch,
        [
            m.call("spec", "one"),
            m.final("first"),
            TransientToolError("retry"),
            m.call("spec", "two"),
            m.final("second"),
            m.final("ok"),
        ],
    )
    await m.attempt(s, w)
    run = s.run(rid)
    print("transient retry", run["status"], run.get("error"), m.answers(s))
    assert run["status"] == "success" and m.answers(s) == ["second"]
    assert any(e.get("status") == "retrying" for e in run["events"])
    check_data(client, s, rid)


@pytest.mark.asyncio
@pytest.mark.parametrize("approval", [False, True])
async def test_frame_after_fault(client, monkeypatch, approval):
    """Fail caller after write, then fail checkpoint after flush. Recover twice."""
    s, w, conn, sent = m.setup(client, monkeypatch)

    async def receive(*a, **kw):
        sent.append(m.X)
        return "accepted"

    monkeypatch.setattr(w.tools, "execute_prepared", receive)
    rid = m.start(client, m.specialist_flow({"connection_id": conn, "approval": approval}))
    calls = []

    def reply(prompt):
        tr = json.loads(prompt)
        if not tr[0]["available_targets"]:
            calls.append("spec")
            return m.final("kept")
        n = sum("tool_result" in part for part in tr)
        if n == 2 and "failure" not in calls:
            calls.append("failure")
            return ValueError("fail after send")
        return [m.call("spec", "once"), m.call("post", m.X), m.final("done")][n]

    m.model_by_prompt(monkeypatch, reply)
    await m.attempt(s, w)
    if approval:
        check_data(client, s, rid)
        assert not sent and not m.entries(s)
        approve(s, rid)
        await m.attempt(s, w)
    assert s.run(rid)["status"] == "failed" and sent == [m.X] and not m.entries(s)
    frames = check_data(client, s, rid)
    assert list(frames.values()) == [["kept"]]
    commits = m.Commits(monkeypatch, s, m.agent_done, fail_first=True)
    failed = await m.resume(client, s, w, rid)
    assert commits.failed and failed["status"] == "failed" and not m.entries(s)
    assert check_data(client, s, rid) == frames
    done = await m.resume(client, s, w, rid)
    print("resumes", approval, done["status"], calls, len(sent), m.answers(s))
    assert done["status"] == "success" and calls == ["spec", "failure"] and sent == [m.X]
    assert m.answers(s) == ["kept"] and not check_data(client, s, rid)


@pytest.mark.parametrize("existing", [False, True])
def test_overlap_rollback(client, monkeypatch, existing):
    """One transaction fails after flush while another writer waits. Both use two keys."""
    s = client.app.state.store
    if existing:
        m.MemoryService(s).write("k", "pre", "old", "local")
    a, b = m.claimed(s, "A"), m.claimed(s, "B")
    snap = {**m.zero_snapshot(), "tokens_spent": 7}
    old = ["old"] if existing else []
    flushed, entered, finished, release = (threading.Event() for _ in range(4))
    real = m.Session.commit
    sqls = []

    def before(conn, cursor, sql, *args):
        if threading.current_thread() is threads[0]:
            sqls.append(sql)
        if threading.current_thread() is threads[1] and "UPDATE execution_jobs" in sql:
            entered.set()

    def commit(session):
        if threading.current_thread() is threads[0]:
            session.flush()
            flushed.set()
            assert release.wait(15)
            raise IOError("reject after flush")
        return real(session)

    def save(run, owner):
        keys = ["k", "z"] if owner == "A" else ["z", "k"]
        assert s.worker_event(run, owner, m.checkpoint_event(*[(k, owner) for k in keys]), accounting=snap)

    def first():
        with pytest.raises(IOError):
            save(a, "A")

    def second():
        assert flushed.wait(15)
        save(b, "B")
        finished.set()

    threads, errors = m.in_threads(first, second)
    m.sa_event.listen(s.engine, "before_cursor_execute", before)
    monkeypatch.setattr(m.Session, "commit", commit)
    for t in threads:
        t.start()
    try:
        assert flushed.wait(5) and entered.wait(5)
        assert not finished.wait(0.15) and m.answers(s) == old
        assert m.saved(s, a)[:2] == (False, False)
    finally:
        release.set()
        for t in threads:
            t.join(20)
        m.sa_event.remove(s.engine, "before_cursor_execute", before)
    assert not errors and finished.is_set(), errors
    assert sqls[0].startswith("UPDATE execution_jobs")
    assert m.answers(s) == old + ["B"] and m.answers(s, "z") == ["B"]
    assert m.saved(s, a)[:2] == (False, False) and all(m.saved(s, b))
    assert s.run(a)["accounting"]["tokens_spent"] == 0 and s.run(b)["accounting"]["tokens_spent"] == 7
    save(a, "A")
    assert s.run(a)["accounting"]["tokens_spent"] == 7 and all(m.saved(s, a))
    assert m.answers(s) == old + ["B", "A"] and m.answers(s, "z") == ["B", "A"]
    print("rollback and retry", existing, m.answers(s), m.answers(s, "z"), "first statement fenced")


@pytest.mark.asyncio
async def test_failed_loop_item(client, monkeypatch):
    s, w, conn, _ = m.setup(client, monkeypatch)
    g = (
        await loop(
            client, w, conn, monkeypatch, {"id": "agent", "type": "agent", "config": {"provider": "demo"}}
        )
    ).model_dump()
    g["nodes"].append(m.memory_agent("spec"))
    g["edges"].append(m.delegation("agent", "spec"))
    next(n for n in g["nodes"] if n["id"] == "each")["config"]["on_item_error"] = "continue"
    flow = m.Workflow.model_validate(g)
    rid = m.start(client, flow)
    m.script_model(
        monkeypatch,
        [
            m.call("spec", "first"),
            m.final("discard"),
            ValueError("bad caller"),
            m.call("spec", "second"),
            m.final("keep"),
            m.final("ok"),
        ],
    )
    await m.attempt(s, w)
    run = s.run(rid)
    statuses = [x["status"] for x in run["loop_progress"]["each"].values()]
    print("loop", statuses, m.answers(s))
    assert statuses == ["failed", "success"] and m.answers(s) == ["keep"]
    check_data(client, s, rid)


@pytest.mark.asyncio
async def test_pause_per_item(client, monkeypatch):
    """Both items pause after delegation, then finish. A rejected second commit requires a resume."""
    s, w, conn, sent = m.setup(client, monkeypatch)
    g = (
        await loop(
            client, w, conn, monkeypatch, {"id": "agent", "type": "agent", "config": {"provider": "demo"}}
        )
    ).model_dump()
    team = m.specialist_flow({"connection_id": conn, "approval": True}).model_dump()
    g["nodes"] += [n for n in team["nodes"] if n["id"] in ("spec", "post")]
    g["edges"] += [e for e in team["edges"] if e["kind"] in ("agent", "tool")]
    original = w.tools.execute_prepared

    async def deliver(prepared, *a, **kw):
        if prepared.get("connection_id") == conn:
            sent.append("approved")
            return "accepted"
        return await original(prepared, *a, **kw)

    monkeypatch.setattr(w.tools, "execute_prepared", deliver)
    calls = []

    def reply(prompt):
        tr = json.loads(prompt)
        if not tr[0]["available_targets"]:
            calls.append(tr[0]["task"])
            return m.final(calls[-1])
        tag = next(k for k in ["PROJ-0", "PROJ-1"] if k in tr[0]["task"])
        return [m.call("spec", tag), m.call("post", m.X), m.final("ok")][sum("tool_result" in p for p in tr)]

    m.model_by_prompt(monkeypatch, reply)
    rid = m.start(client, m.Workflow.model_validate(g))
    fault = m.Commits(monkeypatch, s, m.item_done(1), fail_first=True)
    for count in range(2):
        await m.attempt(s, w)
        assert len(sent) == count and len(m.answers(s)) == count
        check_data(client, s, rid)
        approve(s, rid)
    await m.attempt(s, w)
    assert fault.failed and s.run(rid)["status"] == "failed" and m.answers(s) == ["PROJ-0"]
    run = await m.resume(client, s, w, rid)
    print("two approvals and refused item commit", run["status"], calls, "sends", len(sent), m.answers(s))
    assert run["status"] == "success" and len(sent) == 2 and calls == m.answers(s) == ["PROJ-0", "PROJ-1"]
    assert not check_data(client, s, rid)
