"""One attempt policy for graph nodes, loop bodies and agent-selected callables.

The policy layer owns attempts and retry events. Its callers own final outcome events
and decide whether an ordinary failure means fail, route, continue or a failed item.
Approval, uncertainty and cancellation never become ordinary failure outcomes.
"""

import asyncio
import random
from collections.abc import Awaitable, Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .accounting_state import AccountingUnavailable
from .approvals import ApprovalPause, ReviewPause
from .models import Node, RetryPolicy
from .request_safety import UnsafeExecutionError
from .storage import LeaseLost
from .tool_service import TransientToolError, UncertainWriteError, WriteReplayMismatch

if TYPE_CHECKING:
    from .models import StrictModel
    from .registry import Context

# Outcomes that are not failures of the attempted work, and so must never be retried,
# recovered, or turned into an observation an agent can plan around. Every handler near
# the policy seam re-raises these before any generic clause. It is one exported tuple
# because four defects so far came from a hand-maintained list missing a member.
CONTROL_FLOW = (
    ApprovalPause,
    ReviewPause,
    UnsafeExecutionError,
    UncertainWriteError,
    WriteReplayMismatch,
    asyncio.CancelledError,
    LeaseLost,
    AccountingUnavailable,
)
from . import token_budget

MAX_NODE_RETRY_DELAY = 30.0

# A run's shared state, a node's values, and an event: JSON-shaped dictionaries.
Run = dict[str, Any]
Values = dict[str, Any]
Emit = Callable[[dict[str, Any]], Awaitable[object]]


def retry_delay(attempt: int, base_delay: float) -> float:
    """Full jitter prevents synchronized workers retrying together."""
    return random.uniform(0, min(MAX_NODE_RETRY_DELAY, base_delay * 2 ** min(attempt, 30)))


@dataclass(frozen=True)
class ExecutionIdentity:
    node_id: str
    checkpoint_owner: str
    invocation_id: str
    parent_node_id: str | None = None
    item_index: int | None = None
    # The base of a root Agent's child call IDs, when it is not the checkpoint owner. A Repeat
    # sets it to the invocation ID, because its body and checker share one owner per
    # iteration. None for every other caller, so existing identities do not change.
    child_base: str | None = None

    def event_fields(self, include_invocation: bool = True) -> dict[str, Any]:
        fields: dict[str, Any] = {"node_id": self.node_id}
        if include_invocation:
            fields["invocation_id"] = self.invocation_id
        if self.parent_node_id is not None:
            fields["parent_node_id"] = self.parent_node_id
        if self.item_index is not None:
            fields["item_index"] = self.item_index
        return fields


@dataclass
class ExecutionOutcome:
    status: str
    outputs: Values | None
    error: str | None
    attempts: int
    usage: dict[str, Any] | None
    # A run-wide budget refused an attempt. attempts counts only the attempts that
    # actually executed before the refusal.
    budget_exhausted: bool = False
    # Which budget: 'action' or 'tokens'. Only the loop journal reads it.
    budget_kind: str = ""


class ActionBudgetExhausted(ValueError):
    """The run-wide action budget refused an attempt before it could execute."""


# A node reports that the run did not deliver all its work under this key in its graph
# value. It is not an output: registry.check_port_names rejects any port starting with
# registry.RESERVED_PORT_PREFIX, and binding validation refuses one, so it can never be
# declared or bound. It is read only when the run's completeness is decided.
TRUNCATION_KEY = "_truncation"


TRUNCATION_SOURCES = frozenset({"confirmed", "legacy_checkpoint_unverified"})
MAX_TRUNCATION_REASON = 2000


def truncation(reason: str, source: str = "confirmed") -> dict[str, Any]:
    """The one metadata shape every node uses to report that it did not deliver everything."""
    return checked_truncation({"truncated": True, "truncation_reason": reason, "truncation_source": source})


def checked_truncation(value: Any) -> dict[str, Any]:
    """value, if it is well-formed truncation metadata; ValueError otherwise.

    Exactly the three keys, truncated True, a non-empty reason of bounded length and a
    known source. Anything else is refused where it enters - a node's fresh outputs or a
    restored checkpoint - rather than failing later where the run's verdict is built.
    """
    if not (
        isinstance(value, dict)
        and set(value) == {"truncated", "truncation_reason", "truncation_source"}
        and value["truncated"] is True
        and isinstance(value["truncation_reason"], str)
        and value["truncation_reason"].strip()
        and len(value["truncation_reason"]) <= MAX_TRUNCATION_REASON
        and isinstance(value["truncation_source"], str)
        and value["truncation_source"] in TRUNCATION_SOURCES
    ):
        raise ValueError("Malformed truncation metadata.")
    checked: dict[str, Any] = value
    return checked


def budget_truncation(node_id: str, outcome: ExecutionOutcome) -> dict[str, Any]:
    """The confirmed truncation a node recovering from budget exhaustion reports."""
    if outcome.attempts:
        return truncation(f"{node_id} stopped after {outcome.attempts} attempt(s): {outcome.error}")
    return truncation(f"{node_id} did not run: {outcome.error}")


def accounting_snapshot(run: Mapping[str, Any] | None) -> dict[str, Any]:
    """Run-wide spend, for durable persistence beside checkpoints and loop progress.

    Recorded as it is spent rather than at the end, so an interrupted run resumes with
    its budget already consumed instead of silently replenished.
    """
    state = run or {}
    from .token_budget import tokens_spent

    return {
        "action_budget": deepcopy(state.get("action_budget") or {}),
        "tokens_spent": tokens_spent(state),
        "usage": deepcopy(state.get("usage") or {}),
        "usage_by_invocation": deepcopy(state.get("usage_by_invocation") or {}),
    }


def usage_for(run: Run | None, identity: ExecutionIdentity) -> dict[str, Any] | None:
    """Tokens this invocation spent, or None.

    There is deliberately no fallback to the checkpoint owner's total. Absent usage is
    the normal case for a tool that calls no model, and inheriting the parent's running
    total would report the parent's spend twice: once on the tool event and again on
    the parent's own outcome.
    """
    usage = (run or {}).get("usage_by_invocation", {}).get(identity.invocation_id)
    return deepcopy(usage) if usage else None


def with_own_usage(event: dict[str, Any], run: Run | None, identity: ExecutionIdentity) -> dict[str, Any]:
    """An outcome event carrying this invocation's own usage, or none.

    Each invocation reports only what it spent, so the outcomes of a parent and its
    children never overlap: a parent's spend is never republished to cover a child's.
    """
    usage = usage_for(run, identity)
    return {**event, "usage": usage} if usage else event


class PersistedNodeCancellation(asyncio.CancelledError):
    """Cancellation observed after an invocation's outcome event committed.

    `invocation` names whose outcome it was. Only that invocation's catcher skips its
    cancellation report; every enclosing invocation still reports its own usage.
    """

    def __init__(self, invocation: str | None = None) -> None:
        super().__init__()
        self.invocation = invocation


def outcome_saved(exc: BaseException, identity: ExecutionIdentity) -> bool:
    """True when exc says this invocation's outcome is already saved and must not be reported again."""
    return isinstance(exc, PersistedNodeCancellation) and exc.invocation == identity.invocation_id


def _work_done(run: Run | None) -> int:
    """Work recorded on the run so far: model calls, and platform work the caller counts
    (a request sent, or the stored result of a write already sent). Never a charge."""
    state = run or {}
    calls = sum(totals.get("calls", 0) for totals in (state.get("usage") or {}).values() if isinstance(totals, dict))
    done: int = calls + (state.get("platform_work") or {}).get("count", 0)
    return done


def _error(exc: BaseException, generic: str) -> str:
    return str(exc) if isinstance(exc, ValueError) else generic


ACTION_BEARING = {
    "tool_http",
    "tool_email",
    "tool_jira",
    "tool_confluence",
    "tool_github",
    "tool_python",
    "retrieve",
    "query",
}


def charges_action(node_type: str) -> bool:
    """Whether running this node costs the run-wide action budget.

    Two budgets, two kinds of spend, no overlap:

    * AGENT_RUN_BUDGET counts actions - tool calls, knowledge-base retrieval and query,
      and specialist delegation. First attempts and retries are both charged; replaying
      an attempt already paid for is not.
    * RELAY_RUN_TOKEN_LIMIT counts model spend - every model call, wherever it comes
      from: a standalone LLM node, an agent's planning step, a structured-output repair,
      query generation.

    So an LLM node is not an action, and neither is an agent: the agent is a container
    whose tool calls and delegations are charged individually, and whose planning calls
    are model spend. Charging model calls as actions as well would bill the same call
    twice and make a standalone LLM node cost something an agent's identical call did not.
    """
    return node_type in ACTION_BEARING


def _debit_action(budget: dict[str, Any] | None, key: str | None = None) -> bool:
    """Charge one action. Always charges: whether an attempt is free is decided by the
    caller from what actually happens, not from whether its key was seen before.

    A key already seen does not mean the attempt is free. A read that ran, then crashed
    before its result was recorded, executes again for real on resume and must be charged
    again. Only an attempt served from a stored result, or one whose reservation was
    deferred by an approval pause, is free - and execute_with_policy decides that.
    """
    if budget is None:
        return False
    if budget["remaining"] <= 0:
        ceiling = budget.get("ceiling", budget.get("counter", 0))
        raise ActionBudgetExhausted(
            f"Run-wide agent action budget exhausted ({ceiling} actions; raise AGENT_RUN_BUDGET)."
        )
    budget["remaining"] -= 1
    budget["counter"] += 1
    if key is not None:
        budget.setdefault("charged", []).append(key)
    return True


async def execute_with_policy(
    operation: Callable[[], Awaitable[Values]],
    identity: ExecutionIdentity,
    retry: RetryPolicy,
    run: Run | None,
    emit: Emit,
    generic_error: str = "Node execution failed.",
    action_budget: dict[str, Any] | None = None,
    charge_first_attempt: bool = False,
    include_invocation_in_retry: bool = True,
    delay_for: Callable[[int, float], float] | None = None,
    free_outcome: Callable[[], Awaitable[Values | None]] | None = None,
    eligibility: Callable[[], Awaitable[Values | None]] | None = None,
) -> ExecutionOutcome:
    """Invoke a resolved callable with common retry and budget rules.

    Only retrying events are emitted here. The caller receives a structured terminal
    outcome and is the sole owner of success/failed/paused events.

    free_outcome resolves results that cost nothing - a guard refusal, an abstention with
    no evidence - before any budget check. Refusing to answer must not require budget the
    run has already spent, or an exhausted run could not even decline.

    The token ceiling is deliberately not enforced here. It is checked where spending
    happens - before a provider call in llm_node, and before each agent step - which is
    after every free path has had its chance to resolve. Checking it at this seam would
    block an abstention that needs no model call at all. Its typed refusal is reported
    here, like an action refusal, as a budget-exhausted outcome.
    """
    # Eligibility is control flow, before reservations, retries or free provider paths.
    if eligibility is not None:
        confirmed = await eligibility()
        if confirmed is not None:
            return ExecutionOutcome("success", confirmed, None, 0, usage_for(run, identity))
    if free_outcome is not None:
        free = await free_outcome()
        if free is not None:
            return ExecutionOutcome("success", free, None, 0, usage_for(run, identity))
    attempts = retry.attempts + 1
    delay_for = delay_for or retry_delay
    for attempt in range(attempts):
        debited = False
        work = _work_done(run)
        try:
            if charge_first_attempt or attempt > 0:
                key = f"{identity.invocation_id}#{attempt}"
                settled = (run or {}).get("action_settled")
                deferred = (action_budget or {}).get("deferred", [])
                if settled is not None and await settled(identity.invocation_id):
                    # Served from its stored result: nothing executes, nothing is charged.
                    debited = False
                elif key in deferred:
                    # Reserved before an approval pause and never executed; the approved
                    # execution uses that reservation rather than taking a second one.
                    deferred.remove(key)
                    debited = False
                else:
                    debited = _debit_action(action_budget, key)
                # Reserve before spending: the debit is durable before the external call
                # runs, so a crash in between leaves the budget consumed rather than
                # letting a resumed run spend it again. The same discipline as login
                # budgets, which reserve a slot before the expensive hash.
                persist = (run or {}).get("persist_accounting")
                if debited and persist is not None:
                    await persist(accounting_snapshot(run))
            outputs = await operation()
            return ExecutionOutcome("success", outputs, None, attempt + 1, usage_for(run, identity))
        except CONTROL_FLOW:
            raise
        except ActionBudgetExhausted as exc:
            return ExecutionOutcome(
                "failed", None, str(exc), attempt, usage_for(run, identity), budget_exhausted=True, budget_kind="action"
            )
        except token_budget.TokenBudgetExhausted as exc:
            # The action budget refuses before an attempt starts; the token ceiling refuses
            # inside one, possibly after it retrieved, a model answer was rejected, or an
            # approved write was sent against the reservation made before its pause. Such
            # an attempt did work, so it counts as executed. Never retried: the ceiling is
            # run-wide, so a retry is refused the same way.
            executed = debited or _work_done(run) > work
            return ExecutionOutcome(
                "failed",
                None,
                str(exc),
                attempt + executed,
                usage_for(run, identity),
                budget_exhausted=True,
                budget_kind="tokens",
            )
        except Exception as exc:
            error = _error(exc, generic_error)
            transient = isinstance(exc, TransientToolError)
            if transient and attempt < attempts - 1:
                delay = delay_for(attempt, retry.base_delay)
                # Attempt metadata only. Spend is reported once, on the terminal
                # outcome; repeating a cumulative total here counts it twice.
                event = {
                    **identity.event_fields(include_invocation_in_retry),
                    "status": "retrying",
                    "transient": True,
                    "error": error,
                    "attempt": attempt + 1,
                    "delay_seconds": round(delay, 3),
                }
                await emit(event)
                from .observability import journal

                journal(
                    event="node.retry",
                    node_id=identity.node_id,
                    attempt=attempt + 1,
                    delay_seconds=delay,
                    error_type=type(exc).__name__,
                )
                await asyncio.sleep(delay)
                continue
            return ExecutionOutcome("failed", None, error, attempt + 1, usage_for(run, identity))
    # RetryPolicy.attempts >= 0, so the loop runs at least once and always returns.
    raise AssertionError("unreachable: the attempt loop returns")


async def invoke_attached(
    node: Node,
    input_text: str,
    ctx: "Context",
    identity: ExecutionIdentity,
    emit: Emit,
    depth: int = 0,
    action_budget: dict[str, Any] | None = None,
) -> Values:
    """Dispatch an attached callable from resolved input and one immutable identity."""
    from dataclasses import replace

    from .agent_runtime import execute_agent, tool_outputs
    from .registry import REGISTRY

    definition = REGISTRY[node.type]
    # NodeDefinition's field named `type` hides the builtin in its annotations.
    config_model: type[StrictModel] = definition.config_model
    config = config_model.model_validate(node.config)
    child = replace(
        ctx,
        node_id=node.id,
        node_type=node.type,
        checkpoint_owner=identity.checkpoint_owner,
        execution_identity=identity,
    )
    from .request_safety import guard

    confirmed: Values | None = await guard(child, node, {"input": input_text}, identity)
    if confirmed is not None:
        return confirmed
    if node.type == "agent":
        outputs = await execute_agent(
            node.id, input_text, ctx.workflow, child, emit, depth, action_budget, identity.checkpoint_owner
        )
    elif node.type.startswith("tool_"):
        if ctx.platform is None:
            raise ValueError("Tool execution unavailable.")
        raw = await ctx.platform("tool", node.type, config.model_dump(), input_text, identity)
        outputs = await tool_outputs(child, node.type, config, raw, node.id)
    else:
        outputs = await definition.handler({"query": input_text}, config, child)
    from . import provenance
    from .agent_memory import MEMORY_KEY

    # The callers take memory entries from these outputs, and only an Agent has any. The compiler has
    # the same rule for a flow step.
    if node.type != "agent" and MEMORY_KEY in outputs:
        raise ValueError("Node returned outputs that do not match its declared contract.")

    record = provenance.for_node(
        node,
        definition,
        {"input": input_text},
        outputs,
        {},
        origins=ctx.input_origins or provenance.EvidenceContext(complete=False),
        input_label=ctx.input_label or provenance.GUESSED,
    )
    return {**outputs, provenance.PROVENANCE_KEY: provenance.checked(record)}
