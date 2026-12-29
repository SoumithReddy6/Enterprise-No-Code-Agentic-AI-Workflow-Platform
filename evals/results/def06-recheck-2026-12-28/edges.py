"""Independent frame checks. Only fixture receivers and model replies. No live provider."""

import json
from pathlib import Path
import os
import pytest
from sqlalchemy.orm import Session
from backend.app import registry, providers, agent_runtime
from backend.app.accounting_state import AccountingUnavailable, LEGACY_MODEL, LEGACY_APPROVED_WRITE
from backend.app.approvals import ApprovalRecord
from backend.app.execution_policy import TransientToolError
from backend.tests import test_agent_frame_restore as f
from backend.tests import test_agent_memory_commit as m
from backend.tests.conftest import python_sandbox_available

client = m.client
ROOT = Path(os.environ["ROOT"])


def observation(**kw):
    print("RESULT " + json.dumps(kw, ensure_ascii=False))


def configure(team, **edits):
    wf = team.workflow()
    for node in wf.nodes:
        node.config.update(edits.get(node.id, {}))
    team.workflow = lambda: wf


@pytest.mark.asyncio
async def test_six_pauses(client, monkeypatch):
    plans = {
        "agent": lambda item: [
            m.call("mid", item + " A"),
            m.call("review", f.ticket(item)),
            m.call("mid", item + " B"),
        ],
        "mid": lambda task: [m.call("low", task)],
    }
    team = f.Team(client, monkeypatch, plans, "approval pause", levels=3, body="loop")
    configure(team, post={"approval": True})
    run = await team.begin()
    pending = []
    while run["status"] == "awaiting_approval" and len(pending) < 8:
        pending.append(next(a["id"] for a in run["approvals"] if a["status"] == "pending"))
        assert len(m.answers(team.store)) == 2 * ((len(pending) - 1) // 3)
        run = await team.go_on()
    observation(status=run["status"], pauses=len(pending), **team.outcome())
    tasks = ["PROJ-0 A", "PROJ-0 B", "PROJ-1 A", "PROJ-1 B"]
    f.finished(run)
    assert (
        len(set(pending)) == 6
        and team.started("mid") == team.started("low") == team.started("spec") == tasks
    )
    assert team.tickets == [tasks[0], "PROJ-0", tasks[1], tasks[2], "PROJ-1", tasks[3]]
    assert m.answers(team.store) == ["answer " + t for t in tasks] and not run["agent_frames"]
    m.assert_key_is_never_saved(team.store)


@pytest.mark.asyncio
@pytest.mark.parametrize("style", ["template", "envelope"])
async def test_real_resume_task(client, monkeypatch, style):
    text = "  {input} \r\n e\u0301 🧭 「試」 \\  "
    raw = text if style == "template" else json.dumps(dict(question=text, passages=[]), ensure_ascii=False)
    template = "Ticket=[{input}]\nAgain={input}"
    rendered = template.replace(
        "{input}", text if style == "template" else agent_runtime.render_evidence(json.loads(raw))
    )
    team = f.Team(client, monkeypatch, {"agent": lambda _: [m.call("mid", raw)]}, "settled write")
    configure(team, mid={"user_prompt": template})
    calls = []

    def reply(prompt):
        t = json.loads(prompt)
        names = [n["id"] for n in t[0]["available_targets"]]
        if "mid" in names:
            return (
                m.call("mid", raw)
                if len(t) == 1
                else m.final(
                    "done"
                    if style == "template"
                    else json.dumps(dict(answer="", citations=[], abstain=True, reason="none"))
                )
            )
        if not names:
            return m.final("memo")
        calls.append((t[0]["task"], len(t)))
        if len(t) == 1:
            return m.call("spec", "memo") if len(calls) == 1 else m.call("post", f.ticket("X"))
        if len(t) == 3:
            return m.call("post", f.ticket("X"))
        if len(calls) == 3:
            return AccountingUnavailable("stop after settlement")
        return m.final(
            "finished"
            if style == "template"
            else json.dumps(dict(answer="", citations=[], abstain=True, reason="none"))
        )

    m.model_by_prompt(monkeypatch, reply)
    run = await team.begin()
    assert run["status"] == "failed" and team.tickets == ["X"]
    page = client.get("/api/runs/" + team.run_id).json()
    frames = page["agent_frames"]
    assert frames["agent:0:agent"]["action"]["input"] == raw
    assert frames["agent:1:mid"]["transcript"][0]["task"] == rendered
    run = await team.go_on()
    observation(
        status=run["status"],
        same_prompt=all(t == rendered for t, _ in calls),
        steps=[i for _, i in calls],
        sent=team.tickets,
        memory=m.answers(team.store),
    )
    f.finished(run)
    assert (
        calls == [(rendered, i) for i in (1, 3, 5, 5)]
        and team.tickets == ["X"]
        and m.answers(team.store) == ["memo"]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("v", ["021517e", "b2a7101", "f3771b3", "prior", "head"])
@pytest.mark.parametrize("state", ["completed", "approved"])
async def test_historical(client, monkeypatch, v, state):
    """Use actual archived frame JSON in a current schema. Keep trust appropriate to the release."""
    real = registry.llm_node
    team = f.Team(
        client,
        monkeypatch,
        {"agent": lambda _: [m.call("mid", "first")]},
        "pause in progress",
        model={"provider": "ollama", "model": "fixture"},
    )
    team.store.allow_model("ollama", "fixture", "")
    workflow = team.workflow()
    workflow.nodes = [n for n in workflow.nodes if n.id not in ("review", "spec")]
    workflow.edges = [e for e in workflow.edges if e.source != "review" and e.target != "spec"]
    team.workflow = lambda: workflow
    m.script_model(monkeypatch, [m.call("mid", "first"), m.call("post", f.ticket("first"))])
    assert (await team.begin())["status"] == "awaiting_approval"
    if state == "completed":
        m.script_model(monkeypatch, [AccountingUnavailable("stop")])
        assert (await team.go_on())["status"] == "failed" and team.tickets == ["first"]
    frames = json.loads((ROOT / (v + ".json")).read_text())
    old = v in ("021517e", "b2a7101")
    with Session(team.store.engine) as s:
        a = s.query(ApprovalRecord).filter_by(run_id=team.run_id).one()
        a.invocation = frames["agent:1:mid"]["invocation"]
        s.commit()

    def restore(data):
        if old:
            data.pop("accounting_contract")
        data["agent_frames"] = frames
        return data

    f.edit_run(team.store, team.run_id, restore)
    seen = []

    async def generate(model, system, prompt, *args, **kw):
        t = json.loads(prompt)
        seen.append(len(t))
        return m.call("post", f.ticket("first")) if len(t) == 1 else m.final("done")

    monkeypatch.setattr(registry, "llm_node", real)
    monkeypatch.setattr(providers, "ollama_chat", generate)
    run = await team.go_on()
    observation(
        version=v,
        before=state,
        status=run["status"],
        provider_inputs=seen,
        approvals=len(run.get("approvals", [])),
        sends=team.tickets,
        reason=run.get("error"),
    )
    assert len(run.get("approvals", [])) == 1
    if old:
        assert (
            run["status"] == "failed"
            and not seen
            and team.tickets == (["first"] if state == "completed" else [])
        )
        assert run["error"] == (LEGACY_MODEL if state == "completed" else LEGACY_APPROVED_WRITE)
    else:
        f.finished(run)
        assert seen == [3, 3] and team.tickets == ["first"]


@pytest.mark.asyncio
@pytest.mark.parametrize("retry", [False, True])
async def test_retry_after_consuming_frame(client, monkeypatch, retry):
    """Caller resumes INSIDE the child. The caller's next model operation can request a retry."""
    team = f.Team(
        client, monkeypatch, {"agent": lambda _: [m.call("mid", "first")]}, "settled write", retry=1
    )
    team.fail("mid", "first", 2, AccountingUnavailable("stop"))
    assert (await team.begin())["status"] == "failed" and team.tickets == ["first"]
    if retry:
        team.fail("agent", "", 1, TransientToolError("fixture retry"))

    def changed(prompt):
        tr = json.loads(prompt)
        if tr[0]["task"] == "first" and tr[0]["available_targets"]:
            if len(tr) == 1:
                return m.call("post", f.ticket("first"))
            return m.final("done")
        return team.reply(prompt)

    m.model_by_prompt(monkeypatch, changed)
    run = await team.go_on()
    retried = [e["node_id"] for e in run["events"] if e["status"] == "retrying"]
    called = [
        e.get("invocation_id")
        for e in run["events"]
        if e.get("node_id") == "post" and e["status"] == "running"
    ]
    observation(status=run["status"], retried=retried, invocations=called, **team.outcome())
    f.finished(run)
    assert retried == (["agent"] if retry else [])
    assert team.tickets == ["first"] and m.answers(team.store) == ["answer first"]


@pytest.mark.asyncio
@pytest.mark.parametrize("constant", [False, True])
async def test_retry_prompt_collision(client, monkeypatch, constant):
    """Different raw inputs to the same step. Does the new delegation run?"""
    team = f.Team(
        client,
        monkeypatch,
        {"agent": lambda _: [m.call("mid", "first"), m.call("review", f.ticket("review"))]},
        "approval pause",
        retry=1,
    )
    if constant:
        configure(team, mid={"user_prompt": "fixed"})
    assert (await team.begin())["status"] == "awaiting_approval"
    team.fail("agent", "", 2, TransientToolError("fixture retry"))
    team.plans["agent"] = lambda _: [m.call("mid", "other"), m.call("review", f.ticket("review"))]
    fresh = []

    def changed(prompt):
        tr = json.loads(prompt)
        if "spec" in [t["id"] for t in tr[0]["available_targets"]] and len(tr) == 1:
            fresh.append(tr[0]["task"])
            return m.final("new answer")
        return team.reply(prompt)

    m.model_by_prompt(monkeypatch, changed)
    run = await team.go_on()
    asked = [
        e["inputs"]["input"]
        for e in run["events"]
        if e.get("node_id") == "mid" and e["status"] == "running"
    ]
    observation(status=run["status"], requested=asked, new_model_start=fresh, **team.outcome())
    f.finished(run)
    assert asked == ["first", "other"] and any(e["status"] == "retrying" for e in run["events"])
    assert len(fresh) == 1 and not m.answers(team.store)
