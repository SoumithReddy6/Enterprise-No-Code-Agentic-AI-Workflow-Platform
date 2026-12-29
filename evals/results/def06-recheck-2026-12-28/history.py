"""Save a real approval frame from the archived Agent runtime. No model or service is contacted."""

import asyncio, json, sys
from backend.app import registry, agent_runtime
from backend.app.models import Workflow
from backend.app.approvals import ApprovalPause


async def run():
    nodes = [
        dict(id=k, type="agent", config={"provider": "ollama", "model": "fixture"})
        for k in ("agent", "mid")
    ]
    nodes.append(
        dict(
            id="post",
            type="tool_http",
            config=dict(
                connection_id="fixture", method="POST", enable_writes=True, body="{input}", approval=True
            ),
        )
    )
    flow = Workflow.model_validate(
        dict(
            name="old",
            version=1,
            nodes=nodes,
            edges=[
                dict(
                    id="d",
                    source="agent",
                    target="mid",
                    kind="agent",
                    sourceHandle="agents",
                    targetHandle="input",
                ),
                dict(id="p", source="post", target="mid", kind="tool", targetHandle="tools"),
            ],
        )
    )

    async def emit(event):
        pass

    async def platform(op, *args):
        assert op == "tool"
        last = args[-1]
        raise ApprovalPause("post", "agent", getattr(last, "invocation_id", last), {})

    steps = iter([("mid", "first"), ("post", json.dumps({"ticket": "first"}))])

    async def model(*args, **kwargs):
        target, task = next(steps)
        return {"text": json.dumps(dict(action="call", target=target, input=task)), "provider": "ollama"}

    registry.llm_node = model
    ctx = registry.Context("", lambda _: None, platform=platform, workflow=flow, emit=emit, run={})
    try:
        await agent_runtime.execute_agent("agent", "", flow, ctx, emit)
    except ApprovalPause as p:
        assert len(p.frames) == 2
        print(json.dumps(p.frames))
        return
    raise AssertionError("no pause")


asyncio.run(run())
