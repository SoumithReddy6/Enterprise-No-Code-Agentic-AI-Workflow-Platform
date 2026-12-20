# Load baseline

**This is recorded first-matrix evidence on one laptop, not a control for a later change. Compare a change only with before and after measured on the same cells in the same session (user decision A, 2026-12-20). It is not a capacity claim.** One laptop ran the API, the workers, the model stub and (for PostgreSQL) the database container.

- Commit: `ddd6f59ace9f3e1e711918452503a2e05d8f8fd3` (last change to `backend/app`: `f5b243c21282e94c041b1383173a3827f0cc806e`); dirty: False
- Machine: macOS-26.3.1-arm64-arm-64bit-Mach-O, 10 CPUs, 16 GB; Python 3.14.6
- SQLite 3.53.3; PostgreSQL 17.11 (postgres:17-alpine in Docker on this machine; image defaults except -c max_connections=500 -c shared_preload_libraries=pg_stat_statements)
- Relay settings (fixed in the code): {'slots_per_worker': 4, 'lease_seconds': 30, 'heartbeat_seconds': 0.2, 'idle_poll_seconds': 0.1, 'run_timeout_seconds': 120, 'AGENT_RUN_BUDGET': 200}
- Mode: closed-queue drain: all runs are queued before the workers start
- Command: `.venv/bin/python -m scripts.load.run --db sqlite,postgres --workers 1,4,16,32 --workflow w3,w20,loop50 --latency-ms 0,200 --repeats 3 --out evals/results/load-baseline-2026-12-17`
- Model stub self-test (one client, one connection): 2,648.7 calls/s (1000 calls in 0.38 s)

Columns: runs/min is the median of the repeats, with the minimum and maximum. Drain time runs from the first claim to the last finish. Claim-to-finish is for one run. Commits and updated rows are database-wide deltas divided by completed runs (PostgreSQL only); they include heartbeats, idle polls and the harness's one status query a second.

## Workflow `loop50`

| Database | Latency ms | Workers × slots | Runs | Runs/min (min–max) | Drain s | Claim-to-finish p50 / p95 s | Commits/run | Rows updated/run | Re-claims | Flags |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| postgres | 0 | 1 × 4 | 40 | 83.0 (71.2–83.3) | 28.92 | 2.538 / 3.932 | 229.1 | 351.1 | 0 | — |
| postgres | 0 | 4 × 4 | 40 | 128.5 (123.0–134.3) | 18.68 | 6.797 / 7.767 | 249.4 | 377.4 | 0 | — |
| postgres | 0 | 16 × 4 | 40 | 95.1 (95.1–132.3) | 25.23 | 24.640 / 24.913 | 304.7 | 445.1 | 0 | noisy |
| postgres | 0 | 32 × 4 | 40 | 76.4 (66.8–91.1) | 31.42 | 29.713 / 30.424 | 323.7 | 459.6 | 0 | noisy |
| postgres | 200 | 1 × 4 | 40 | 17.9 (17.4–17.9) | 133.87 | 13.062 / 14.222 | 280.9 | 453.1 | 0 | — |
| postgres | 200 | 4 × 4 | 40 | 58.8 (58.3–59.1) | 40.85 | 13.577 / 15.299 | 283.0 | 453.8 | 0 | — |
| postgres | 200 | 16 × 4 | 40 | 90.2 (87.8–100.5) | 26.61 | 24.940 / 26.375 | 321.7 | 501.4 | 0 | — |
| postgres | 200 | 32 × 4 | 40 | 82.3 (78.1–88.8) | 29.15 | 27.749 / 28.493 | 327.9 | 506.4 | 0 | — |
| sqlite | 0 | 1 × 4 | 40 | 122.8 (110.9–123.6) | 19.54 | 1.910 / 2.457 | unmeasured | unmeasured | 0 | — |
| sqlite | 0 | 4 × 4 | 40 | 128.7 (128.0–137.1) | 18.65 | 6.270 / 11.934 | unmeasured | unmeasured | 0 | — |
| sqlite | 0 | 16 × 4 | 40 | 109.8 (108.1–110.5) | 21.86 | 19.336 / 21.314 | unmeasured | unmeasured | 0 | — |
| sqlite | 200 | 1 × 4 | 40 | 20.2 (20.0–20.5) | 117.18 | 11.612 / 11.775 | unmeasured | unmeasured | 0 | host_sleep: 1 repeat left out |
| sqlite | 200 | 4 × 4 | 40 | 65.9 (65.4–68.7) | 36.42 | 12.070 / 12.796 | unmeasured | unmeasured | 0 | — |
| sqlite | 200 | 16 × 4 | 40 | 87.0 (83.5–92.2) | 27.59 | 23.160 / 25.306 | unmeasured | unmeasured | 0 | — |

## Workflow `w20`

| Database | Latency ms | Workers × slots | Runs | Runs/min (min–max) | Drain s | Claim-to-finish p50 / p95 s | Commits/run | Rows updated/run | Re-claims | Flags |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| postgres | 0 | 1 × 4 | 200 | 240.8 (240.0–247.0) | 49.83 | 0.826 / 1.115 | 47.8 | 76.7 | 0 | — |
| postgres | 0 | 4 × 4 | 200 | 592.7 (517.4–598.9) | 20.25 | 1.382 / 2.003 | 51.4 | 80.1 | 0 | — |
| postgres | 0 | 16 × 4 | 200 | 579.4 (543.1–600.9) | 20.71 | 5.240 / 7.504 | 61.1 | 93.4 | 0 | — |
| postgres | 0 | 32 × 4 | 200 | 542.5 (467.2–585.9) | 22.12 | 8.123 / 12.521 | 62.8 | 96.1 | 0 | noisy |
| postgres | 200 | 1 × 4 | 200 | 210.7 (207.0–223.1) | 56.94 | 0.980 / 1.333 | 49.4 | 78.2 | 0 | — |
| postgres | 200 | 4 × 4 | 200 | 523.2 (518.1–546.3) | 22.94 | 1.677 / 2.179 | 52.5 | 81.3 | 0 | — |
| postgres | 200 | 16 × 4 | 200 | 506.3 (458.0–665.2) | 23.70 | 6.215 / 8.592 | 62.6 | 96.6 | 0 | noisy |
| postgres | 200 | 32 × 4 | 200 | 401.3 (266.8–512.9) | 29.90 | 12.625 / 20.187 | 65.3 | 102.2 | 0 | noisy |
| sqlite | 0 | 1 × 4 | 200 | 280.7 (268.3–281.5) | 42.75 | 0.670 / 1.278 | unmeasured | unmeasured | 0 | — |
| sqlite | 0 | 4 × 4 | 200 | 441.3 (429.8–452.3) | 27.20 | 1.778 / 3.823 | unmeasured | unmeasured | 0 | — |
| sqlite | 0 | 16 × 4 | 200 | 417.2 (403.0–433.0) | 28.77 | 7.114 / 13.102 | unmeasured | unmeasured | 0 | — |
| sqlite | 200 | 1 × 4 | 200 | 263.9 (258.1–267.3) | 45.46 | 0.783 / 1.255 | unmeasured | unmeasured | 0 | — |
| sqlite | 200 | 4 × 4 | 200 | 443.9 (439.8–456.5) | 27.03 | 1.703 / 3.662 | unmeasured | unmeasured | 0 | — |
| sqlite | 200 | 16 × 4 | 200 | 412.3 (400.2–419.2) | 29.10 | 7.423 / 16.684 | unmeasured | unmeasured | 0 | — |

## Workflow `w3`

| Database | Latency ms | Workers × slots | Runs | Runs/min (min–max) | Drain s | Claim-to-finish p50 / p95 s | Commits/run | Rows updated/run | Re-claims | Flags |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| postgres | 0 | 1 × 4 | 200 | 944.5 (832.8–973.8) | 12.71 | 0.171 / 0.307 | 10.9 | 23.4 | 0 | — |
| postgres | 0 | 4 × 4 | 200 | 1,897.9 (1,506.3–2,484.8) | 6.32 | 0.347 / 0.626 | 11.7 | 24.4 | 0 | noisy |
| postgres | 0 | 16 × 4 | 200 | 1,813.5 (1,801.7–1,986.4) | 6.62 | 0.782 / 1.994 | 13.5 | 25.2 | 0 | — |
| postgres | 0 | 32 × 4 | 200 | 1,408.0 (1,319.4–1,450.8) | 8.52 | 1.139 / 3.509 | 14.5 | 25.8 | 0 | — |
| postgres | 200 | 1 × 4 | 200 | 577.5 (576.7–596.6) | 20.78 | 0.344 / 0.423 | 11.9 | 25.4 | 0 | — |
| postgres | 200 | 4 × 4 | 200 | 1,806.5 (1,691.0–1,876.1) | 6.64 | 0.403 / 0.672 | 11.9 | 25.3 | 0 | — |
| postgres | 200 | 16 × 4 | 200 | 1,983.3 (1,158.9–1,989.5) | 6.05 | 0.963 / 1.792 | 14.2 | 27.3 | 0 | noisy |
| postgres | 200 | 32 × 4 | 200 | 1,037.0 (935.5–1,383.4) | 11.57 | 1.855 / 4.522 | 15.5 | 27.5 | 0 | noisy |
| sqlite | 0 | 1 × 4 | 200 | 1,070.9 (1,002.5–1,100.5) | 11.21 | 0.132 / 0.269 | unmeasured | unmeasured | 0 | — |
| sqlite | 0 | 4 × 4 | 200 | 1,524.4 (1,474.0–1,760.4) | 7.87 | 0.294 / 1.161 | unmeasured | unmeasured | 0 | noisy |
| sqlite | 0 | 16 × 4 | 200 | 1,440.8 (1,365.7–1,470.3) | 8.33 | 1.366 / 4.217 | unmeasured | unmeasured | 0 | — |
| sqlite | 200 | 1 × 4 | 200 | 646.5 (633.8–653.6) | 18.56 | 0.295 / 0.373 | unmeasured | unmeasured | 0 | — |
| sqlite | 200 | 4 × 4 | 200 | 1,493.3 (1,479.2–1,531.4) | 8.04 | 0.445 / 1.040 | unmeasured | unmeasured | 0 | — |
| sqlite | 200 | 16 × 4 | 200 | 1,498.3 (1,396.4–1,520.3) | 8.01 | 1.188 / 4.164 | unmeasured | unmeasured | 0 | — |

## Idle load

Workers with an empty queue, for each second and worker (PostgreSQL only). An empty claim poll ends its transaction without a commit, so PostgreSQL counts it as a rollback: the rollback rate is the polling load.

| Database | Workers | Seconds | Commits/s/worker | Rollbacks/s/worker |
|---|---:|---:|---:|---:|
| sqlite | 1 | 30 | unmeasured | unmeasured |
| sqlite | 4 | 30 | unmeasured | unmeasured |
| sqlite | 16 | 30 | unmeasured | unmeasured |
| postgres | 1 | 30 | 0.4 | unmeasured |
| postgres | 4 | 30 | 0.3 | unmeasured |
| postgres | 16 | 30 | 0.2 | unmeasured |
| postgres | 32 | 30 | 0.2 | unmeasured |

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
