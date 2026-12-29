"""Exercise provider and read-tool retry classes without raising tool errors at a model boundary."""

import json
import pytest
from backend.app import registry, providers
from backend.app.accounting_state import AccountingUnavailable
from backend.app.execution_policy import TransientToolError
from backend.tests import test_agent_frame_restore as f
from backend.tests import test_agent_memory_commit as m
from backend.tests.conftest import python_sandbox_available

client = m.client


@pytest.mark.asyncio
@pytest.mark.parametrize("cause", ["provider_busy", "provider_exhausted", "tool_busy"])
async def test_normal_retry(client, monkeypatch, cause):
    real = registry.llm_node
    team = f.Team(
        client,
        monkeypatch,
        {"agent": lambda _: [m.call("mid", "first")]},
        "settled write",
        retry=1,
        model={"provider": "ollama", "model": "fixture"},
    )
    team.store.allow_model("ollama", "fixture", "")
    flow = team.workflow()
    if cause == "tool_busy":
        tool = next(n for n in flow.nodes if n.id == "review")
        tool.config = dict(connection_id=team.connection, method="GET")
        tool.retry.attempts = 1
        tool.retry.base_delay = 0
        team.workflow = lambda: flow
    team.fail("mid", "first", 2, AccountingUnavailable("stop"))
    assert (await team.begin())["status"] == "failed" and team.tickets == ["first"]
    attempts = []
    reads = []

    async def generate(model, system, prompt, *a, **kw):
        t = json.loads(prompt)
        if "post" in [v["id"] for v in t[0]["available_targets"]]:
            return m.call("post", f.ticket("first")) if len(t) == 1 else m.final("done")
        attempts.append(len(t))
        if cause == "tool_busy":
            return m.call("review", "read") if len(t) == 3 else m.final("ok")
        if cause == "provider_exhausted" or len(attempts) == 1:
            raise providers.ProviderBusy("fixture provider", retry_after=0)
        return m.final("ok")

    execute = team.runner.tools.execute

    async def receive(kind, settings, *a, **kw):
        if settings.get("method") == "GET":
            reads.append(1)
            if len(reads) == 1:
                raise TransientToolError("fixture read tool")
            return "read"
        return await execute(kind, settings, *a, **kw)

    monkeypatch.setattr(team.runner.tools, "execute", receive)
    monkeypatch.setattr(registry, "llm_node", real)
    monkeypatch.setattr(providers, "ollama_chat", generate)
    run = await team.go_on()
    retry = [e["node_id"] for e in run["events"] if e["status"] == "retrying"]
    print(
        "RESULT",
        json.dumps(
            dict(
                status=run["status"],
                reason=run.get("error"),
                reads=len(reads),
                root_prompts=attempts,
                retried=retry,
                sent=team.tickets,
                memory=m.answers(team.store),
            )
        ),
    )
    assert team.tickets == ["first"]
    if cause == "provider_exhausted":
        assert run["status"] == "failed" and attempts == [3] * 3 and not retry
    else:
        f.finished(run)
        assert m.answers(team.store) == ["answer first"]
        if cause == "tool_busy":
            assert retry == ["review"] and len(reads) == 2
        else:
            assert attempts == [3, 3] and not retry
