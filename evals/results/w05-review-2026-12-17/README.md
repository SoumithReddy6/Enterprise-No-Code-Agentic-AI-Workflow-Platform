# W05 independent review evidence — 2026-12-17

Range: `ddd6f59..4643da5`. Card: `docs/tasks/06-W05-load-baseline-harness.md`.
All application/test execution used temporary `git archive` copies. Original Git objects were read for scope checks. Only the requested review and this directory were written in the source checkout.

## Correctness flag counterexample

`probe_flags.py` / `reclaimed-item-count-probe.json`: a complete loop50 cell (40 success, no timeout, no double success/log error/clock gap) with 1,999 or 2,001 item requests flags item_request_mismatch when reclaims is zero. Set reclaims to one and both return **[]**. Spec §2.6 exempts model calls after re-claims, but states the receiver requests invariant separately without that exemption. This is an unflagged synthetic correctness breach, not a breach found in the saved awake matrix.

## M13/M17 are non-equivalent survivors

`probe_survivors.py` / `survivor-counterexamples.json` execute the real run_cell orchestration with bounded fake I/O/clock adapters. These are deterministic wiring probes, not throughput measurements and not a simulation of an exploit.

- Control: three runs, three observed stub calls -> three reported calls, flags [].
- M13: same inputs -> ten reported calls and a false model_call_mismatch.
- Control with an injected 600-second wall/monotonic gap -> host_sleep.
- M17: same gap -> reported 0.0, flags [].

They agree with the original only on its one ten-run, awake H08 case. This is insufficient test coverage, not behavioral equivalence. No actual host sleep was induced.

## Mutants and driver protocol

`run_mutants_sequential.py` reran the supplied run() function one mutant at a time. No heavy jobs overlapped. Child pytest exits, planned test failures, test counts and control/kill results were checked independently. `mutants/verified-summary.json` and per-mutant oracle/result files show:

- M00: pass, 26 tests, child exit 0.
- M01–M12, M14–M16, M18–M20: **18 killed**, every planned test fails, child exit 1, 26 tests each.
- M13 and M17: survive, 26 tests, child exit 0.

The supplied summary has **21 entries including M00**, hence **20 actual mutants, 18 kills, 2 survivors**. `recorded-mutant-counts.json` records this count. The evidence/docs claim 19 of 21 mutants killed counts the passing control as a kill.

The first sequential batch stopped at the reviewer's 220-second runtime guard after M17. `mutant-rerun-console.txt` retains that stop. The final three cases completed separately in `mutant-rerun-final-three.txt`; no case was omitted.

`probe_mutant_driver.py` executes the supplied driver's exact AST main block with small fake oracle results (no real parallel workers). `driver-guard-probes.json` shows it completes normally when M00 fails and when a planned test ran but did not kill M01. It also schedules three oracles simultaneously. The real oracle includes H08, which starts real API/worker processes; its default ThreadPoolExecutor(3) conflicts with AGENTS.md's one-heavy-job rule. These probes do not invalidate the independently verified saved kills; they expose missing enforcement in the runner.

## Red runs and focused tests

- `run_focused.py`, `head-tests.txt`: final harness tests, **26 passed**, 6.20 s pytest time.
- `parent-tests.txt`: final test file copied into ddd6f59 gives **22 failed, 4 passed**, 5.10 s pytest time, due to absent loop50/Spec, APIs and metrics.
- Original red-parent.txt describes an earlier 20-case test snapshot (16 failed/4 passed), then two selected later assertions. Its additional host-sleep/report red files describe later uncommitted intermediate trees. Those logs were inspected. Their exact intermediate source snapshots are not retained as commits, so those stage-specific counts were not independently replayed as exact snapshots. They do not contradict the final-file red run above.

## Matrix, reporting and scope

`check_artifacts.py` / `artifact-checks.json`:

- Matrix keys cover 126 expected cells, with 200 runs for w3/w20 and 40 for loop50: **18,480 completed successes**.
- All success-event counts equal requested runs; double successes are zero.
- Every saved rate equals round(completed / drain_seconds × 60, 1).
- Recomputed flags match all 126 cells. The one sleep cell is flagged; 125 awake cells are unflagged and have exact model/item counts.
- All three saved summaries (matrix, rerun-host-sleep and idle-rollbacks) regenerate **byte-for-byte** in scratch. The summary-diff files are empty.
- `diff-scope.json`: no backend/app file changed; its tree hash is identical at parent and head. The application source therefore stays unchanged for Phase A.
- `old-loop50-workflow.json`, `old-loop50-validator.txt`: the original HTTP text -> For each shape fails on the parent with exactly the documented list-type error. The chosen Jira shape validates, reads all 50 projected issues without truncation, and the real loop cell below makes 2,000 item requests.

## Two short real SQLite cells

`run_short_cells.py`, `short-cell-console.txt`, `short-cell-results.json`: one worker, 0 ms, one repeat, actual default workload sizes. No idle phase or full matrix.

| Workflow | Runs | Runs/min | Versus recorded median | Correctness |
|---|---:|---:|---:|---|
| w3 | 200 | 1,146.1 | +7.0% | all success, 200 model calls, no re-claim/double success/flag |
| loop50 | 40 | 108.8 | -11.4% | all success, 2,000 item requests, no re-claim/double success/flag |

Both cells together took **42.37 seconds**. `review-execution-budget.json` sums the reported oracle/test times and short-cell runtime; the conservative bound for all real-cell work, including H08 in mutant runs, is below five minutes. Git/archive overhead is not benchmark-cell time. No single reviewer command was allowed to run beyond five minutes.

These single repeats are not a repeatability test. The coordinator's reported +15–39% rerun and these differing rates concern separate snapshots. Neither invalidates saved counts/arithmetic. They do prevent interpreting unmatched before/after rates as a causal improvement.

## Documentation and acceptance

The raw rates, medians and explicitly limited snapshot claims are supported. The main baseline README restricts its four-worker peak claim to 0 ms; `recorded-scaling-peaks.json` confirms it. The unqualified draft/status wording should retain that condition if reused: several 200 ms groups peak at 16 workers.

Spec §6 requires two full same-machine matrices within 15% for non-noisy cells. Only one full valid matrix is recorded, and the READMEs/resume evidence explicitly disclaim repeatability. The acceptance condition is therefore pending despite the gap-audit row's “Phase A done” wording. No new full matrix was run or requested by this review; the status can be made precise without doing a 90-minute run during review.

The reported absolute figures are snapshots, not stable capacity or speedup guarantees. Using the draft bullet's future after-number requires a contemporaneous/paired baseline or successful repeatability validation, not just the historical table.

## README and saved gates

`readme.txt`: checker passes. `collection.txt`: **2,281 tests collected**. `saved-suite-summaries.json`: each of the five saved backend seeds states 2,271 passed, 3 skipped, 7 xfailed. No existing invariant test was weakened; the old validity assertions now also check loop50.

The saved deployed result is a 19-line summary of 40/40 at ddd6f59 with the December 14 harness tree. It was inspected, not rerun or independently authenticated as the final harness gate. Later changes are confined to the harness/report/tests/docs; no app source changes.

## Not run / not claimed

- Full matrix or second matrix: not run.
- Full backend suites, PostgreSQL, idle cells, deployed gate, frontend/browser checks or hosted CI: not rerun; hosted CI unverified.
- External network, downloads, API key use or live providers: not used.
- Exact replay of the uncommitted intermediate red snapshots: not claimed.
- Independent reconstruction of 18,480 raw runs from databases/logs: not possible from committed aggregates; the 125 MB matrix logs were not committed. Aggregate consistency and harness behavior were checked.
- Stable machine capacity, a causal explanation of scaling, or a measured optimization: not claimed.
