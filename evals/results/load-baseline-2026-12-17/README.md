# Load baseline, 2026-12-17 (W05 phase A)

The full matrix of the spec: `w3`, `w20` and `loop50`; SQLite and PostgreSQL; 1, 4 and 16 worker
processes, and 32 on PostgreSQL; model and receiver latency 0 and 200 ms; 3 repeats; one idle
cell for each database and worker count. Harness: `scripts/load/`. Spec:
`docs/specs/load-baseline-harness.md`. Harness change evidence: `evals/results/w05-loop50-2026-12-14/`.

**This is recorded first-matrix evidence on one laptop, not a control for a later change. Compare a
change only with before and after measured on the same cells in the same session (user decision A,
2026-12-20). It is not a capacity claim.**
One laptop (Apple M5, 10 CPUs, 16 GB, macOS 26.3.1, Python 3.14.6) ran the API, every worker
process, the model stub, the receiver and, for PostgreSQL, the database container
(postgres:17-alpine 17.11 in Docker; image defaults except `max_connections=500` and
`shared_preload_libraries=pg_stat_statements`). With 16 or 32 worker processes the machine has
more processes than CPUs.

- Source under test: commit `ddd6f59`; the last change to `backend/app` is `f5b243c` (W01).
  `backend/app` had no uncommitted change (`dirty: false`). The harness files were uncommitted.
- Run: 2026-12-17 18:31–19:58 UTC, under `caffeinate -i`. 126 cells, 18,480 runs.
- Fixed settings: 4 slots for each worker, lease 30 s, heartbeat 0.2 s, idle poll 0.1 s, run
  timeout 120 s, `AGENT_RUN_BUDGET=200`.
- Model stub self-test: 2,648.7 calls/s (1,000 calls, one client).

## Correctness (spec section 2.6)

| Check | Result |
|---|---|
| Runs that ended `success` | 18,480 of 18,480 |
| Runs with two `success` events | 0 |
| Re-claims | 0 in the 125 awake cells; 4 in the one cell that spans a host sleep (below) |
| Model stub calls = runs × calls for each run | true in every awake cell |
| Receiver `GET /item` requests = runs × 50 (`loop50`) | true in every awake cell |
| Worker log lines with `database is locked` or `poll_failure` | 0 |
| Wall clock minus monotonic clock, awake cells | at most 0.01 s |

## Host sleep in one cell

The lid closed from 13:54:03 to 14:04:07 local time (power log: "Clamshell Sleep"). The cell
`sqlite-w01-loop50-200ms-r2` ran then: its wall clock ran 602.29 s ahead of its monotonic clock,
and it has the flag `host_sleep` (3.3 runs/min, 4 re-claims after the leases expired). The report
leaves that repeat out of the median and says so in the row. The cell ran again on an awake host
in `rerun-host-sleep/`: 20.4 runs/min, 0 re-claims, every check true (repeats 1 and 3 of the
matrix: 20.0 and 20.5).

An earlier attempt on 2026-12-14 slept for most of its time (lid closed, then repeated thermal
sleep). It is not a measurement. It is kept in
`evals/results/w05-loop50-2026-12-14/invalid-run-host-sleep/` with the power log lines. The
`host_sleep` flag was added after it.

## Results: drain throughput, runs/min (median of 3 repeats; full tables in `summary.md`)

Model and receiver latency 0 ms:

| Workflow (runs) | Database | 1 worker | 4 workers | 16 workers | 32 workers |
|---|---|---:|---:|---:|---:|
| `w3` (200) | PostgreSQL | 944.5 | 1,897.9 (noisy) | 1,813.5 | 1,408.0 |
| `w3` (200) | SQLite | 1,070.9 | 1,524.4 (noisy) | 1,440.8 | not run |
| `w20` (200) | PostgreSQL | 240.8 | 592.7 | 579.4 | 542.5 (noisy) |
| `w20` (200) | SQLite | 280.7 | 441.3 | 417.2 | not run |
| `loop50` (40) | PostgreSQL | 83.0 | 128.5 | 95.1 (noisy) | 76.4 (noisy) |
| `loop50` (40) | SQLite | 122.8 | 128.7 | 109.8 | not run |

Latency 200 ms:

| Workflow (runs) | Database | 1 worker | 4 workers | 16 workers | 32 workers |
|---|---|---:|---:|---:|---:|
| `w3` (200) | PostgreSQL | 577.5 | 1,806.5 | 1,983.3 (noisy) | 1,037.0 (noisy) |
| `w3` (200) | SQLite | 646.5 | 1,493.3 | 1,498.3 | not run |
| `w20` (200) | PostgreSQL | 210.7 | 523.2 | 506.3 (noisy) | 401.3 (noisy) |
| `w20` (200) | SQLite | 263.9 | 443.9 | 412.3 | not run |
| `loop50` (40) | PostgreSQL | 17.9 | 58.8 | 90.2 | 82.3 |
| `loop50` (40) | SQLite | 20.2 (2 repeats; `host_sleep`) | 65.9 | 87.0 | not run |

`noisy`: the spread of the repeats is over 15% of the median.

Database cost on PostgreSQL (database-wide deltas ÷ completed runs, 0 ms):

| Workflow | Workers | Commits/run | Rows updated/run | Claim-to-finish p50 / p95, s |
|---|---:|---:|---:|---:|
| `w3` | 1 | 10.9 | 23.4 | 0.171 / 0.307 |
| `w3` | 32 | 14.5 | 25.8 | 1.139 / 3.509 |
| `w20` | 1 | 47.8 | 76.7 | 0.826 / 1.115 |
| `w20` | 32 | 62.8 | 96.1 | 8.123 / 12.521 |
| `loop50` | 1 | 229.1 | 351.1 | 2.538 / 3.932 |
| `loop50` | 32 | 323.7 | 459.6 | 29.713 / 30.424 |

Idle load on PostgreSQL (`idle-rollbacks/`, a second idle run on 2026-12-17 that also records
rollbacks; the matrix's own idle table has commits only):

| Workers | Commits/s/worker | Rollbacks/s/worker |
|---:|---:|---:|
| 1 | 0.7 | 9.8 |
| 4 | 0.3 | 9.7 |
| 16 | 0.2 | 9.4 |
| 32 | 0.2 | 9.2 |

An empty claim poll (`backend/app/worker.py:536`, every 0.1 s; `storage.py:1116`) ends its
transaction without a commit, so PostgreSQL counts it as a rollback. Commits on an idle queue
come from `worker_seen` and `expire_pending`, once every 5 s (`worker.py:522`). The spec's idle
metric (Δ `xact_commit`) alone misses the polls.

## What the numbers show

- Throughput is highest at 4 worker processes for every workflow at 0 ms, on both databases.
  At 16 and 32 workers it is the same or lower (PostgreSQL `w3`: 1,897.9 → 1,813.5 → 1,408.0),
  and the time for one run rises (`w3` p50 0.171 s at 1 worker → 1.139 s at 32).
- Commits for each run rise with the worker count (`w3` 10.9 → 14.5; `w20` 47.8 → 62.8;
  `loop50` 229.1 → 323.7).
- A 50-item loop costs about 229 commits and 351 row updates for each run at 1 worker, about
  4.6 commits for each item.
- With 200 ms latency, the 50 sequential item calls set the time for one `loop50` run
  (about 12 s at 1 worker), and more workers help up to 16.
- An idle worker costs about 9.5 database transactions a second (rollbacks of empty polls).
- The cause of the flat scaling above 4 workers is **not determined**. Candidates: more
  processes than CPUs on one machine; claim contention; the single SQLite writer.

## Not claimed

- Repeatability of the harness (spec section 6: two full runs on the same machine within 15% for
  every cell that is not `noisy`): **one full run only**. The 2026-11-16 baseline is not a
  second run: `backend/app` changed in between (`24e659c` → `f5b243c`), and its `w3` used 600 runs.
  On 2026-12-20, after the W05 review (R4), the user decided that a fixed baseline is not
  accepted on this laptop (spec section 6 note). This matrix is first-matrix evidence, not a
  control: later cards measure before and after on the same cells in the same session.
- Latency below saturation (open-loop arrival), claim latency as its own number, the event
  stream, a worker killed in a cell: phase B.
- Several hosts, a real model, approvals, tuned PostgreSQL settings, a database on its own host.
- SQL statement counts on SQLite.
- Capacity of any deployment.

## Files

- `results.json`: every cell and repeat, the conditions, the stub self-test, the statement mix
  (`pg_stat_statements` top 15 for each PostgreSQL cell), the clock gap of each cell.
- `summary.md`: one table for each workflow, the idle table, the limits of each number.
- `rerun-host-sleep/`, `idle-rollbacks/`: the two follow-up runs, each with its own
  `results.json` and `summary.md`.
- `console.txt`: one line for each cell.
- `logs/`: API and worker logs for each cell (125 MB). Not committed.
- The `command` fields of the `results.json` files were rewritten on 2026-12-17 to drop the local
  absolute path of `run.py` (now `.venv/bin/python -m scripts.load.run ...`). No other field changed.
  `summary.md` was then generated again with `python -m scripts.load.report` (the report now
  leaves out `host_sleep` repeats).

## Commands

```bash
caffeinate -i .venv/bin/python -u -m scripts.load.run --db sqlite,postgres --workers 1,4,16,32 --workflow w3,w20,loop50 --latency-ms 0,200 --repeats 3 --out evals/results/load-baseline-2026-12-17
```
```bash
caffeinate -i .venv/bin/python -u -m scripts.load.run --db sqlite --workers 1 --workflow loop50 --latency-ms 200 --repeats 1 --idle-seconds 0 --out evals/results/load-baseline-2026-12-17/rerun-host-sleep
```
```bash
caffeinate -i .venv/bin/python -u -m scripts.load.run --db postgres --workers 1,4,16,32 --idle-only --out evals/results/load-baseline-2026-12-17/idle-rollbacks
```
```bash
.venv/bin/python -m scripts.load.report evals/results/load-baseline-2026-12-17
```
