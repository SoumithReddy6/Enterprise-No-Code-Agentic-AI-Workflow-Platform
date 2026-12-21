# Load baseline

**This is recorded first-matrix evidence on one laptop, not a control for a later change. Compare a change only with before and after measured on the same cells in the same session (user decision A, 2026-12-20). It is not a capacity claim.** One laptop ran the API, the workers, the model stub and (for PostgreSQL) the database container.

- Commit: `7bcdc8e53e5fd058c3ec9217d027243b21bfa5a9` (last change to `backend/app`: `7bcdc8e53e5fd058c3ec9217d027243b21bfa5a9`); dirty: False
- Machine: macOS-26.3.1-arm64-arm-64bit-Mach-O, 10 CPUs, 16 GB; Python 3.14.6
- SQLite 3.53.3; PostgreSQL 17.11 (postgres:17-alpine in Docker on this machine; image defaults except -c max_connections=500 -c shared_preload_libraries=pg_stat_statements)
- Relay settings (fixed in the code): {'slots_per_worker': 4, 'lease_seconds': 30, 'heartbeat_seconds': 0.2, 'idle_poll_seconds': 0.1, 'run_timeout_seconds': 120, 'AGENT_RUN_BUDGET': 200}
- Mode: closed-queue drain: all runs are queued before the workers start
- Command: `.venv/bin/python -m scripts.load.run --db postgres --idle-seconds 0 --repeats 1 --out <scratch>/load/before-2 --workers 4,16 --workflow w3,w20 --latency-ms 0`
- Model stub self-test (one client, one connection): 3,942.0 calls/s (1000 calls in 0.25 s)

Columns: runs/min is the median of the repeats, with the minimum and maximum. Drain time runs from the first claim to the last finish. Claim-to-finish is for one run. Commits and updated rows are database-wide deltas divided by completed runs (PostgreSQL only); they include heartbeats, idle polls and the harness's one status query a second.

## Workflow `w20`

| Database | Latency ms | Workers × slots | Runs | Runs/min (min–max) | Drain s | Claim-to-finish p50 / p95 s | Commits/run | Rows updated/run | Re-claims | Flags |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| postgres | 0 | 4 × 4 | 200 | 802.1 (802.1–802.1) | 14.96 | 0.974 / 1.173 | 48.9 | 77.2 | 0 | — |
| postgres | 0 | 16 × 4 | 200 | 947.7 (947.7–947.7) | 12.66 | 3.357 / 4.333 | 57.2 | 87.6 | 0 | — |

## Workflow `w3`

| Database | Latency ms | Workers × slots | Runs | Runs/min (min–max) | Drain s | Claim-to-finish p50 / p95 s | Commits/run | Rows updated/run | Re-claims | Flags |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| postgres | 0 | 4 × 4 | 200 | 3,143.5 (3,143.5–3,143.5) | 3.82 | 0.181 / 0.256 | 10.5 | 23.1 | 0 | — |
| postgres | 0 | 16 × 4 | 200 | 3,798.2 (3,798.2–3,798.2) | 3.16 | 0.436 / 0.816 | 12.0 | 24.1 | 0 | — |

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
