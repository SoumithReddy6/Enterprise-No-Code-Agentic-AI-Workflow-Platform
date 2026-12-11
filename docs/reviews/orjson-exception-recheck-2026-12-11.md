# orjson exception re-check — 2026-12-11

Reviewed commits: `9a16c95..5c9dca3` (head `5c9dca3786ec6b99880774044c6b7e85eac03f7e`).
Card: none. Re-check of R1/R2 in `docs/reviews/orjson-exception-review-2026-12-11.md`.
Implementation evidence: `evals/results/orjson-exception-2026-12-11/`, updated R1/R2 section.
Independent outputs: `evals/results/orjson-exception-recheck-2026-12-11/`.
Reviewer: Codex (ChatGPT app, local repository). Coordinator: Claude Code.

## Review (as received)

**Verdict:** approve

### Findings

No new reproduced finding in this range. **R1 and R2 are resolved.**

### R1 — Repeated JSON members

Both document parsers now use the same object_pairs_hook decoder. It checks each object's members before building the dictionary and raises on repetition. Both callers catch that error and return a gate failure.

I reran the original `policy_probes.py` and `check_cli_failures.py` against the archived fixed gate. The duplicate-expiry and duplicate-fix cases now return `ok=False`, with no accepted findings. Their `main()` calls return **1**, with a repeated-member diagnostic. The two previously failing independent regression assertions pass.

Nearby checks also reject equal-value duplicates, top-level duplicates, dependency/advisory field duplicates, nested duplicates and escaped-key collisions such as expires/\u0065xpires. Ordinary repeated field names in separate objects still work. No remaining R1 bypass was reproduced.

### R2 — Malformed skipped records

The skip branch now requires exactly name and skip_reason, with a nonempty string reason. A mixed record containing version or vulns is refused before it can discard an explicit finding.

The original unlisted-advisory/skip_reason probe now returns `ok=False`, no accepted findings, and a malformed-skipped-record diagnostic. Its `main()` call returns **1**. The third previously failing independent assertion passes.

I generated an actual skipped-record JSON document with the installed **pip-audit 2.10.1 formatter** and `SkippedDependency` type. It passes alone with a clean report/status 0 and also beside the four accepted findings/status 1. The skip explanation remains visible. Two legitimate skipped records also pass together. This was an offline formatter test, not a network audit.

Null, blank, whitespace, numeric, boolean, list/object and NaN skip reasons fail. Missing/blank names, missing reasons, extra fields, and duplicate or escaped skip_reason members also fail. **All 45 nearby cases match expectations**: 41 malformed variants rejected, four valid controls accepted. No new defect was reproduced near R2.

### What I ran

| Check | Result |
|---|---|
| Original reviewer policy and CLI scripts | R1/R2 malformed cases rejected; all three main exits are **1**. Scripts copied unchanged; outputs redirected by their new location. |
| Prior independent contract regressions | **6 passed**; previously 3 failed. |
| Gate test file at the head | **52 passed**, exit 0. |
| Head test file on archived 9a16c95 | **9 failed, 43 passed**, exit 1; stated red run reproduced. |
| New fix mutants | M00 passes; **7/7 killed**, every planned test kills its mutant; 52 tests each run. |
| Original mutants against the fixed gate | M00 passes; **14/14 killed**, every planned test kills its mutant; 52 tests each run. |
| Nearby malformed/valid inputs | **45/45 match expectations**, including real formatter skipped records. |
| Saved real reports, offline replay | CI set: pass, four accepted. Prior local environment: fail, four accepted and 61 unaccepted. No new malformed-report rejection. |
| README checker / collection | Pass; **2,264 collected**, matching the ten added tests. |
| Full backend execution | Not rerun. Five saved seed logs checked: each **2,254 passed, 3 skipped, 7 xfailed**. |
| Network audit / deployed / PostgreSQL / frontend / hosted CI | Not run; hosted CI remains **unverified**. |

### Scope and evidence

The gate diff is confined to repeated-member decoding, skipped-record validation and explanatory text. Existing gate tests remain intact; ten cases were appended. Runtime app code, approved exception entries, requirement pins and CI workflow are unchanged in this range. No invariant or existing test was weakened.

The fix does not extend the four exceptions or alter their expiry. It does not make the accepted advisories safe or turn the local dependency audit into a clean audit. The original policy controls, saved reports and original mutant kills retain their expected behavior.

Probes ran only against scratch archives. The original source, prior review/evidence, index and HEAD were not changed. Only this re-check and its evidence folder were written.

### Claims checked against the evidence

- Red on 9a16c95: **checked and independently reproduced** (9 failed, 43 passed).
- R1/R2 reproductions now fail closed: **checked**, including command exit results.
- Real skipped-record compatibility: **checked with pip-audit's formatter**, alone and alongside accepted findings.
- Planned mutants killed by their planned tests: **checked and independently reproduced** for seven new and fourteen original mutants, with both controls passing.
- README and docs counts: **checked** by collection, README checker and saved seed summaries. Full seed executions remain implementation evidence, not fresh reviewer runs.
- Hosted CI: **not verified**.

## Recorded after the review

<!-- The coordinator fills this part. -->

| Id | Reproduced by the coordinator | Action |
|---|---|---|
| R1 (re-check) | Yes, resolved. On `5c9dca3` the duplicate-`expires` and duplicate-`fix_versions` probes fail closed; the 52 gate tests pass; the head tests on `9a16c95` give 9 failed, 43 passed. | None. Closed by `5c9dca3`. |
| R2 (re-check) | Yes, resolved. On `5c9dca3` the `skip_reason: null` probe with an unlisted advisory fails closed; a real skipped record (`name` plus a nonempty `skip_reason`) still passes. | None. Closed by `5c9dca3`. |
| New findings | None reported. | None. |

Seeds 0–4 on `5c9dca3`: the implementer's saved logs give 2,254 passed, 3 skipped, 7 xfailed at every seed (`saved-seed-summaries.json` in the re-check folder).

Hosted CI on the final commit: **not run or verified by this re-check**.
