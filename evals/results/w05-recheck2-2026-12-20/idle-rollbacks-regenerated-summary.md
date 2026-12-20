# Load baseline

**This is recorded first-matrix evidence on one laptop, not a control for a later change. Compare a change only with before and after measured on the same cells in the same session (user decision A, 2026-12-20). It is not a capacity claim.** One laptop ran the API, the workers, the model stub and (for PostgreSQL) the database container.

- Commit: `ddd6f59ace9f3e1e711918452503a2e05d8f8fd3` (last change to `backend/app`: `f5b243c21282e94c041b1383173a3827f0cc806e`); dirty: False
- Machine: macOS-26.3.1-arm64-arm-64bit-Mach-O, 10 CPUs, 16 GB; Python 3.14.6
- SQLite 3.53.3; PostgreSQL 17.11 (postgres:17-alpine in Docker on this machine; image defaults except -c max_connections=500 -c shared_preload_libraries=pg_stat_statements)
- Relay settings (fixed in the code): {'slots_per_worker': 4, 'lease_seconds': 30, 'heartbeat_seconds': 0.2, 'idle_poll_seconds': 0.1, 'run_timeout_seconds': 120, 'AGENT_RUN_BUDGET': 200}
- Mode: closed-queue drain: all runs are queued before the workers start
- Command: `.venv/bin/python -m scripts.load.run --db postgres --workers 1,4,16,32 --idle-only --out evals/results/load-baseline-2026-12-17/idle-rollbacks`
- Model stub self-test (one client, one connection): 4,050.4 calls/s (1000 calls in 0.25 s)

Columns: runs/min is the median of the repeats, with the minimum and maximum. Drain time runs from the first claim to the last finish. Claim-to-finish is for one run. Commits and updated rows are database-wide deltas divided by completed runs (PostgreSQL only); they include heartbeats, idle polls and the harness's one status query a second.

## Idle load

Workers with an empty queue, for each second and worker (PostgreSQL only). An empty claim poll ends its transaction without a commit, so PostgreSQL counts it as a rollback: the rollback rate is the polling load.

| Database | Workers | Seconds | Commits/s/worker | Rollbacks/s/worker |
|---|---:|---:|---:|---:|
| postgres | 1 | 30 | 0.7 | 9.8 |
| postgres | 4 | 30 | 0.3 | 9.7 |
| postgres | 16 | 30 | 0.2 | 9.4 |
| postgres | 32 | 30 | 0.2 | 9.2 |

## Limits of each number

- Runs/min: drain of a full queue; worker start-up to the first claim is reported for each cell, not included in the drain.
- Queue wait: dominated by the drain order in this mode; reported, not a latency claim.
- Claim-to-finish: includes the stub latency. Percentiles are nearest-rank; with 200 runs p99 is the 198th value.
- Commits and rows for each run: database-wide, so they include heartbeats, idle polls and the harness's own status query (at most one a second; its count is `harness_queries` in results.json).
- A flag `degraded` means a run did not end `success` or a worker logged a lock error or a poll failure; `model_call_mismatch`, `item_request_mismatch` and `double_success` are the correctness checks of the spec, section 2.6. `host_sleep` means the wall clock ran more than 5 s ahead of the monotonic clock during the cell: the machine slept, and the cell is not a measurement.

## What this does not show

- Latency below saturation (open-loop arrival): unmeasured.
- Claim latency as its own number: unmeasured (no claim timestamp column exists; queue wait in a drain is the drain order).
- Behavior on several hosts, with a real model, with approvals or the event stream: unmeasured.
- SQL statement counts on SQLite: unmeasured.
- Throughput with tuned PostgreSQL settings or a database on its own host: unmeasured.
