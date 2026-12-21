# orjson mutant driver re-check 2 — 2026-12-20

Reviewed commits: `d661463bfdacf8d8301ef159cf4980c0fe063d5e..b8ea49f463bf395bcba0d2809f9e1a7bf07ff556`.
Card: none. Scope: R1 (remaining) in `docs/reviews/orjson-review-2026-12-20-recheck.md`.
Evidence: `evals/results/orjson-review-2026-12-20/README.md` and its `mutants/r1-recheck/` results.
Reviewer: Codex (ChatGPT app, local repository). Coordinator: Claude Code.

## Review (as received)

**Verdict:** approve. R1 is closed. The driver rejected the original same-name substitution and identified both affected pytest node IDs.

### Findings

No open findings in this commit.

### What I ran

I used temporary Git archives and the prior review's scratch Python 3.14.6 environment with pytest 9.1.1 and no importable orjson. The normal run used the complete head archive. The adverse runs used an archive of the same backend, scripts, pytest configuration and Git ignore rules. These inputs are identical at both ends of the range. I ran the parent driver against the same inputs for the red check. M02 used the four original exceptions from `e8db638` as its fixture.

| Check | Result |
|---|---|
| Original reviewer `identity_wrapper.py` on parent | M04 reported 55 passes. The driver accepted the substitution and exited 0. |
| Same wrapper on head | M04 alone was INVALID. Pytest still exited 0 with 55 passes. The driver exited 1. |
| Independent collection and raw JUnit comparison | 55 unique IDs, including 33 parametrized cases. All matched the unmutated JUnit report and all eight ordinary rows. |
| Normal driver | Exit 0. Both controls passed. All six mutants exited 1 with exactly their planned failure. |
| Five individual adverse runs from the README | Each driver exited 1. Only the targeted row was INVALID in each run. All five summaries matched the saved evidence. |
| Prior extended reviewer wrapper | All seven injected faults were rejected, including the setup error, duplicate, extra and missing cases, and missing report. The untouched M01 row stayed valid. |
| Additional identity probes | The driver rejected a same-name failing test in nested classes, a foreign JUnit module, and a changed parameter ID containing `::`. |
| Scope | All 109 changed paths are under `evals/` (108) and `docs/reviews/` (1). The comparison disabled rename detection to check both sides of any move. |
| Not run | Full suites, live dependency audits, deployed scenarios, PostgreSQL and frontend gates. This commit changes review records and evidence only. Hosted CI remains unverified. |

### Claims checked against the evidence

**Case identity.** Collection retains each full pytest node ID. The driver maps the JUnit module to its file path, preserves nested class components and the complete test name including parameters, and marks foreign modules as unmapped. It compares these IDs for duplicates, missing and unexpected cases, status groups and exact planned failures. The added unmutated run also checks that its sorted ID list equals the collected list. I independently converted collected IDs to raw JUnit classname/name pairs and compared their multiplicities. The saved and regenerated ID lists agree, including empty and whitespace parameter labels.

**Original reproduction.** The parent missed the replacement. At head the driver reported the missing `backend/tests/test_pip_audit_gate.py::test_clean_report_passes` and unexpected `backend/tests/test_pip_audit_gate.py::TestReviewReplacement::test_clean_report_passes`. The original wrapper ran unchanged. The separate implementer wrapper used `TestReplacement` and produced the same verdict. The README accurately limits this check to case identity. A body edit that preserves the ID falls outside that guarantee.

**Counts and guards.** M00 and M04 passed 55/55. M01, M02, M05, M06, M07 and M08 each had 54 passes and one planned failure. The normal summary matched the saved JSON. The five individual probes covered skips, wrong control and mutant exits, deselection and the same-name replacement. The nested-class probe additionally confirmed that an unrelated failure with the expected leaf name cannot count as a planned kill.

Reviewer outputs are in `evals/results/orjson-review-2026-12-20-recheck2/`. Start with `checked.txt` for the independent comparisons and `changed.txt` for scope. The `parent-identity/` and `identity/` directories contain the red and fixed results. The reproduction script groups the additional `more.py` probe with the other runs. I ran that probe separately after the other nine.

## Recorded after the review

<!-- The coordinator fills this part. -->

| Id | Reproduced by the coordinator | Action |
|---|---|---|
| R1 (remaining) | Closed. Before the commit the coordinator read `mutants.py` at `b8ea49f` (full node IDs via `junit_id` in collection, JUnit, expected set and planned failures), checked `case-ids.json` (55 collected IDs equal 55 JUnit IDs) and the five adverse probes (each driver exit 1; the same-leaf probe is INVALID with the missing full ID, and exit 0 on the old `d661463` driver). | None. Review cycle closed (R1, R2). |

Hosted CI on the final commit: unverified (local review before push).
