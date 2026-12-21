# W05 phase A: harness completion (2026-12-14 to 2026-12-17)

Card: `docs/tasks/06-W05-load-baseline-harness.md`. Spec: `docs/specs/load-baseline-harness.md`.
Parent commit: `ddd6f59`. No file under `backend/app` changed. The baseline that this harness
produced is in `evals/results/load-baseline-2026-12-17/`.

## Decision recorded

The spec's `loop50` (an HTTP GET whose list feeds For each) does not pass the validator on
`ddd6f59`:

```text
each: items must come from a list; fetch.text provides string.
```

The HTTP node has only a `text` (string) output. The user chose, on 2026-12-14, a Jira search on
the same receiver (`tool_jira`, output `items: array<object>`), the pattern of the gate's batch
scenario. The Jira projection reads all 50 issues with no truncation (tested). Spec §2.2 has a
dated note.

## What changed (`scripts/load/`)

| File | Change |
|---|---|
| `workflows.py` | `loop50`; each workflow is a `Spec(build, model_calls, item_requests, runs)`; builders take the cell's connection ids |
| `fixtures.py` | `Receiver` (Jira search with 50 issues, `GET /item` after the latency, counts); the model stub answers `/api/tags` and `/api/show` and counts only `/api/chat`; `self_test` (1,000 calls) |
| `stack.py` | Receiver port for the lab's fixture host, `jira` and `http` connections, `AGENT_RUN_BUDGET=200`, worker log scan for `database is locked` and `poll_failure` |
| `measure.py` | `success` events for each run (double-success check), `cell_flags` (spec §2.6), `per_run`, `idle_rates` (commits and rollbacks), `pg_stat_statements` top 15, `host_sleep` |
| `run.py` | `matrix` (32 workers only on PostgreSQL), default runs for each workflow (200, 200, 40), idle cells, `--idle-only`, SQLite file sizes, clock gap for each cell, command recorded without a local path |
| `report.py` | Idle table with rollbacks, stub self-test line, limits of each number, `host_sleep` repeats left out of the median |

## Tests first (`backend/tests/test_load_harness.py`, 26 tests)

| Step | Red on | Output |
|---|---|---|
| H01–H08 and the flag, stub, receiver and matrix tests (20 tests) | `ddd6f59` harness + new test file: 16 failed, 4 passed | `red-parent.txt` |
| Action budget and `success_events` (2 tests) | the same parent: 2 failed | `red-parent.txt` (end) |
| `host_sleep` (2 tests and 1 parametrized case), added after the first matrix attempt slept | the harness before the change: 11 failed | `red-host-sleep.txt` |
| Sleep repeat left out of the median, idle rollbacks, command without a local path (3 tests), added after the first valid matrix | the harness before the change: 3 failed; the first failure shows the defect of the real row: the median and range `20.0 (3.3–20.5)` include the sleep repeat | `red-report-fixes.txt` |

H08 (one real cell: SQLite, 1 worker, `w3`, 0 ms, 10 runs) takes about 4.5 s.

## Mutants (`mutants/`)

At `4643da5`: M00 and 20 mutants (`mutants.py` of that commit), each in a fresh scratch copy of a
throwaway repository; oracle: the 26 harness tests; every result recorded (`summary.json`,
`results/`). M00 (no change) passes; **18 of 20 mutants killed**, each by its planned test.
(Corrected after the W05 review R3: this README said "19 of 21", which counted the passing M00
control as a kill.) M13 (the model call count replaced by 10) and M17 (the clock gap replaced by
0) survived. They are not equivalent in general: H08 uses exactly 10 runs on an awake host. The
review fixes below add tests that kill both; see the serial re-run.

## Gates

| Gate | Result | File |
|---|---|---|
| Backend suite, PYTHONHASHSEED 0–4 (final test file) | 2,271 passed, 3 skipped, 7 xfailed, each seed | `suite-seed0.txt` … `suite-seed4.txt` |
| First seed-0 run, before the README count was updated | 1 failed (`test_backend_test_count_in_readme_matches_collection`): the README stated 2,264 | `suite-seed0-before-readme-count.txt` |
| README claims | match (2,281 backend tests) | `python -m scripts.check_readme_claims` |
| Deployed scenario gate | 40 of 40, 277 s, at `ddd6f59` with the harness change of 2026-12-14 (the gate does not import `scripts/load`; not run again after the later harness-only changes) | `deployed-gate.json` |
| Real `loop50` probe cells | 3 runs at 0 ms: 150 item requests; 2 runs at 200 ms: 100; no re-claim, no flag | console only (not kept) |
| Frontend checks | not run: no frontend or API contract file changed | — |
| `request_enforcement` on PostgreSQL | not run: the write path, storage and approvals did not change | — |

## Review fixes, 2026-12-20 (`review-fixes-2026-12-20/`)

Codex reviewed `4643da5` (`docs/reviews/w05-review-2026-12-17.md`); the coordinator reproduced
R1–R4. One commit on top of `4643da5` fixes them.

| Id | Change |
|---|---|
| R1 | `measure.cell_flags`: fewer receiver item requests than runs × items is `item_request_mismatch` even after a re-claim (a re-claim can repeat a request, never remove one); the exact count is still required only with 0 re-claims. Model calls are unchanged (judged only with 0 re-claims). |
| R2 | `mutants/mutants.py`: the oracles run one at a time; the pytest exit code must agree with the results (0: all passed, 1: some failed); the run prints "N of M mutants killed", the M00 state and the survivors, and exits 1 when M00 fails or a planned test does not kill its mutant. M06 now mutates the new model-call condition; M21 and M22 cover the R1 condition. |
| R3 | Two wiring tests of `run.run_cell` with fake processes and clocks: 3 runs report 3 model calls and no flag (kills M13); a 600 s wall-clock gap reports a gap over 599 s and `host_sleep` (kills M17). The mutant count above is corrected. |
| R4 | User decision A (2026-12-20): spec §6 note; a fixed baseline is not accepted on this laptop; later cards measure before and after on the same cells in the same session. `docs/gap-audit.md` W05 row, `docs/resume-evidence.md` §10 and the baseline README follow it. No matrix run. |

Tests: `backend/tests/test_load_harness.py` now has 29 tests (3 new).

| Step | Result | File |
|---|---|---|
| Red run: the new test file on the `4643da5` source | the R1 regression test fails (1 re-claim, 1,999 item requests: flags `[]`); the two wiring tests pass on `4643da5`, as planned: they pin wiring that is already correct, and their red is the mutant kills of M13 and M17 | `red-4643da5.txt` |
| Harness tests after the fix | 29 passed in 7.0 s | `harness-tests.txt` |
| Driver guards, offline (fake oracles, no real cells) | at most 1 oracle at a time; exit 0 when all good; exit 1 on a failed M00; exit 1 on a planned test that does not kill, with the survivor printed | `driver_probe.py`, `driver-probe.json` |
| Mutants, serial re-run with the fixed driver | **22 of 22 mutants killed, M00 control passes**; every planned test kills its mutant; 29 tests ran in each oracle; driver exit 0; 3 min 14 s | `mutants/console.txt`, `mutants/summary.json`, `mutants/results/` |
| Backend suite, PYTHONHASHSEED 0–4 | 2,274 passed, 3 skipped, 7 xfailed, each seed | `suite-seed0.txt` … `suite-seed4.txt` |
| README claims | match (2,284 backend tests) | `python -m scripts.check_readme_claims` |
| Deployed scenario gate, PostgreSQL, frontend | not run: the change touches only `scripts/load/measure.py` (imported only by the harness tests), tests and docs | — |

The mutant oracles ran from a throwaway repository: `git archive 4643da5` with the fixed
`measure.py` and test file copied in and committed. Local paths in the saved outputs are replaced
with `<repo>`, `<scratch>` and `<tmp>`; `/Users/someone` in `M20/oracle.txt` is the test's own fake
path.

## Re-check fix, 2026-12-20 (`recheck-fixes-2026-12-20/`)

Codex re-checked `b0b5a55` (`docs/reviews/w05-recheck-2026-12-20.md`): R1–R3 resolved; one R4
wording issue remained, reproduced by the coordinator. The report generator, spec §7 and the
baseline README still called the matrix "a relative baseline for later changes", against
decision A. One commit on top of `b0b5a55` fixes it.

| Change | Detail |
|---|---|
| `scripts/load/report.py` | The first paragraph of `summary.md` now says: recorded first-matrix evidence on one laptop, not a control for a later change; compare a change only with before and after measured on the same cells in the same session (user decision A, 2026-12-20); not a capacity claim. |
| Spec §7, baseline README line 8 | The same wording. |
| Three summaries (main, `rerun-host-sleep/`, `idle-rollbacks/`) | Generated again with `python -m scripts.load.report <dir>`. Only line 3 (the first paragraph) changed in each; no number changed; no `results.json` changed (`summary-diff.txt`). No matrix run. |
| `docs/gap-audit.md` W05 row | The stray ")" after `f5b243c` is removed. |

| Step | Result | File |
|---|---|---|
| Red run: the extended first-paragraph test (`test_a_missing_counter_is_null_not_zero`) on the `b0b5a55` source | 1 failed: the first paragraph has no "not a control for a later change" | `red-b0b5a55.txt` |
| Harness tests after the fix | 29 passed | `harness-tests.txt` |
| Mutants, serial, fixed driver; new M23 restores the old wording in the generator | **23 of 23 mutants killed, M00 control passes**; M23 killed by its planned test; 29 tests in each oracle; exit 0; 3 min 23 s | `mutants/` |
| README claims | match (2,284 backend tests) | `python -m scripts.check_readme_claims` |
| Backend suite, deployed gate, PostgreSQL, frontend | not run: only the harness report, its test and docs changed | — |

Caution, one rule broken: the harness test file (29 tests, 7 s, one real H08 cell) ran once while
the mutant run was in progress. Every oracle failed only its planned tests and M00 passed, so the
overlap caused no timing failure, but the two runs were not fully serial.

Second re-check (`docs/reviews/w05-recheck2-2026-12-20.md`, one P3 doc issue), doc-only commit on top of `4c08d92`: `docs/tasks/README.md` says each performance change measures its own before and after on the same cells in the same session with the W05 harness; dated decision A notes added (original text kept) in `docs/gap-audit.md` W05 design and acceptance, W06 measurement and the P1 row, and in `docs/resume-evidence.md` §7 draft bullet; `check_readme_claims` passes; a grep of `docs/` (without `docs/reviews/`) for "before-number", `has a "before"`, "after-numbers", "baseline for later" and "tolerance" finds only lines that carry the note, plus one unrelated hit (partial-failure tolerance in `docs/superpowers/specs/2026-10-24-parallel-branches-design.md`). No code, test or load run.

## The invalid first attempt (`invalid-run-host-sleep/`)

The first matrix run (2026-12-14, 16:48 local) ran with the lid closed from 16:57, then through
repeated thermal sleep until 19:49 (`pmset-sleep-wake.txt`). 57 cells finished, most with drains
of about 1,000 s and re-claims. It is not a measurement and no number from it is used. It led to
the `host_sleep` flag. Its logs (3 hours) were not kept.

## Not claimed

- The repeatability check of spec §6 (two full runs within 15%): one full run only. By user
  decision A (2026-12-20) a fixed baseline is not accepted on this laptop; this is not pending.
- The R1 fix is not re-checked on a real re-claimed cell: the 125 awake cells had 0 re-claims, so
  no recorded flag changes: the fixed `cell_flags` recomputes the same flags for all 127 drain
  cells of the two saved `results.json` files (main matrix and the re-run cell), 0 differ.
- `ruff` and `mypy` on `scripts/load/`: CI checks only `backend/app`.
- A sleep during an idle cell is not flagged (only drain cells record the clock gap).
- Phase B (open-loop arrival, claim timestamps, the event stream, a worker killed in a cell).
