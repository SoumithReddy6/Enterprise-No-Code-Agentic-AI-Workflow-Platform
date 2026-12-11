"""Run-wide token admission limit. Enforcement uses provider-reported counts, never an estimated price.

Tokens are the only figure a provider states exactly, so the limit is denominated in
tokens; monetary conversion stays a reporting concern with its own stale-price caveats.

It is an admission limit, not a hard cap: before each model call, the call is refused once
the run's reported spend has reached the limit. The limit never aborts a call in flight,
so with sequential execution and an unchanged limit the known total can end above it by
at most the last admitted call. Missing counts add nothing (see registry.call_status).
"""

import os

DEFAULT_RUN_TOKENS = 2_000_000
MAX_RUN_TOKENS = 100_000_000


class TokenBudgetExhausted(ValueError):
    """The run token ceiling refused a model call before it was sent.

    Typed, like ActionBudgetExhausted, so work skipped for lack of tokens is never taken
    for a failure the workflow chose to route around: a node that recovers from it leaves
    the run truncated. It stays a ValueError, so every message path shows the same text."""


def run_token_limit():
    """Tokens one run may consume across every model call. 0 disables the ceiling."""
    raw = os.getenv("RELAY_RUN_TOKEN_LIMIT", "").strip()
    if not raw:
        return DEFAULT_RUN_TOKENS
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(f"RELAY_RUN_TOKEN_LIMIT must be an integer between 0 and {MAX_RUN_TOKENS}") from None
    if not 0 <= value <= MAX_RUN_TOKENS:
        raise ValueError(f"RELAY_RUN_TOKEN_LIMIT must be an integer between 0 and {MAX_RUN_TOKENS}")
    return value


def tokens_spent(run):
    """Provider-reported tokens spent by the whole run, across every attempt.

    token_baseline carries what earlier attempts spent, restored on resume; the usage
    dicts hold only this attempt's spend. They are kept apart because they serve different
    readers: the ceiling needs the cumulative figure, while node events must report only
    what this attempt spent, or a resumed node would re-report tokens already reported on
    the event that paused it. Missing usage counts as zero.
    """
    if not isinstance(run, dict):
        return 0
    baseline = run.get("token_baseline")
    total = baseline if type(baseline) is int and baseline > 0 else 0
    for node in (run.get("usage") or {}).values():
        if not isinstance(node, dict):
            continue
        for field in ("prompt_tokens", "completion_tokens"):
            value = node.get(field)
            if type(value) is int and value > 0:
                total += value
    return total


def overshoot(spent, limit):
    """The record of a run whose durable spend ended above a non-zero limit, or None."""
    if not limit or type(spent) is not int or spent <= limit:
        return None
    return {"policy": "admission", "limit": limit, "spent": spent, "over": spent - limit}


def exhausted(run, limit=None):
    """True once the run has reached its ceiling. An unlimited or absent run never exhausts."""
    if run is None:
        return False
    limit = run_token_limit() if limit is None else limit
    return bool(limit) and tokens_spent(run) >= limit


def reason(run, limit=None):
    limit = run_token_limit() if limit is None else limit
    return (
        f"Run token budget exhausted ({tokens_spent(run):,} of {limit:,} provider-reported "
        "tokens; raise RELAY_RUN_TOKEN_LIMIT). Token counts are not a monetary cost."
    )
