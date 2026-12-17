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

21 mutants (`mutants.py`), each in a fresh scratch copy of a throwaway repository; oracle: the 26
harness tests; every result recorded. M00 (no change) passes. 19 of 21 killed, each by its
planned test (`summary.json`). Two survive, both equivalent for the one real cell that the suite
runs:

- M13: the model call count is replaced by 10. H08 expects exactly 10 calls.
- M17: the clock gap is replaced by 0. H08 runs on an awake host.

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

## The invalid first attempt (`invalid-run-host-sleep/`)

The first matrix run (2026-12-14, 16:48 local) ran with the lid closed from 16:57, then through
repeated thermal sleep until 19:49 (`pmset-sleep-wake.txt`). 57 cells finished, most with drains
of about 1,000 s and re-claims. It is not a measurement and no number from it is used. It led to
the `host_sleep` flag. Its logs (3 hours) were not kept.

## Not claimed

- The repeatability check of spec §6 (two full runs within 15%): one full run only.
- `ruff` and `mypy` on `scripts/load/`: CI checks only `backend/app`.
- A sleep during an idle cell is not flagged (only drain cells record the clock gap).
- Phase B (open-loop arrival, claim timestamps, the event stream, a worker killed in a cell).
