# W06: database-clock leases and heartbeat (2026-12-21)

Card: `docs/tasks/07-W06-database-clock-leases-and-heartbeat.md`. Spec: `docs/specs/concurrency.md`
§2.1, §2.2, change-list commits 1–4. Parent: `d119f8e`. Closes C1, C2, DEF-09 and part of C4.

Every run used clean scratch copies in throwaway repositories: `7bcdc8e` is the parent `d119f8e`
(`git archive`), `b744342` is the change. `backend/`, `scripts/` and `README.md` of `b744342` are
identical to the files in this commit (`diff -r`). One laptop (Apple M5), PostgreSQL 17 in a
throwaway container on 55433; the load harness used its own container.

## What changed

- `storage.py`: `db_epoch`, `Store.now_sql`; the claim, the fence and the heartbeat set and compare
  `lease_until` in SQL. `RELAY_LEASE_SECONDS` (integer 5–600, default 30). The heartbeat is one
  `UPDATE … RETURNING cancel_requested` and one commit: `None` lost, `False` held, `True` cancel.
- `worker.py`: heartbeat at lease/3 ±10%; a `finally` stops the graph task on every exit path (DEF-09).
- `main.py`: the cancel route waits up to lease/3 + 1 s in steps of 0.25 s. It reads the status column
  (`run_status`), not the whole run document, because it now polls for longer.
- `readiness.py`: the live-lease check uses the database clock. The probe answers "a lease is live" with
  a constant, not a time: a database time compared with the API host's clock would bring skew back.
- `approvals.py`: a comment only (approval expiry stays on the host clock, spec §2.1).
- `scripts/load/run.py`: the recorded `heartbeat_seconds` metadata, 0.2 → 10. Not in the card's file
  list; the old value would be false in every later result. No measurement code changed.

I1: the fence is still an `UPDATE` in the same transaction as each worker write, with the same
conditions. Only the clock expression changed.

## Tests first

`red-d119f8e.txt`: 27 cases on the parent, SQLite and PostgreSQL: **23 failed, 4 passed**. The 4 that
pass (cancel route, lost lease; 2 databases each) protect behavior that the longer interval could
break. They are killed by M12 and M18. On the change: 27 passed.

Two existing tests changed in setup only; every assertion is the same (user decision, 2026-12-21):

| Test | Why | Setup change |
|---|---|---|
| `test_durable.py::test_expired_claim_can_be_recovered_and_stale_owner_is_fenced` | It moved Python's clock by 31 s, which no longer ends a lease | The controlled clock drives `store.now_sql` |
| `test_parallel_accounting.py::test_a03_…` | It watched `store.cancel_requested`, which the loop no longer calls | It watches `heartbeat` return `True`, with a 5 s lease |

`backend/tests/defects/test_def09_…` moved to `test_worker_supervision.py` without `xfail`. Before the
move it gave `XPASS(strict)` on the change.

## Mutants (`mutants/`)

13 of 13 killed by their planned tests on both databases; 3 controls pass; 27 cases in every run, none
skipped. M01–M04 and M11 are the card's. M12–M19 are added: route wait, expired renewal, jitter,
interval, lease length, readiness clock, lost lease, setting bounds.

- **First run (`run1-weak-guard.json`): M18 survived.** M18 ignores a lost lease. The test's 30 s hang
  guard cancelled the worker, the worker absorbed the cancel, and the test saw a normal end. The guard
  now fails the test when it expires (15 s). `summary.json` is the complete rerun after that fix.
- The spec also names `postgres-stale-lease` as a killer of M03. It cannot be one: its probe makes five
  stale calls and none is a heartbeat. The unit test kills M03.

## Gates

| Gate | Result | File |
|---|---|---|
| Backend suite with PostgreSQL, `PYTHONHASHSEED` 0–4 | 2,307 passed, 6 xfailed, each seed | `suite/` |
| ruff format, ruff check, mypy | pass | — |
| `postgres-*` checks of the card and `populated-downgrade` | 9 of 9; `postgres-stale-lease` refused 5 of 5 | `postgres/a–d.txt` |
| `request_enforcement`, SQLite and PostgreSQL | pass | `postgres/enforcement.txt` |
| `scripts.check_postgres` (CI) | pass | `postgres/check_postgres.txt` |
| Deployed scenario gate | 40 of 40, exit 0 | `gate/report.json` |

S15, S16, S24 and S28 pass with the default 30 s lease. S24 and S28 resumed 30.2 s and 30.1 s after the
kill, 0.109 s and 0.010 s after the lease ended.

The first gate run failed (`gate/run1-no-node-modules.json`): 36 rows passed and the 4 frontend rows
exited with "command not found", because the scratch copy had no `node_modules`. The complete second run
is the result above. The five seeds ran in parallel, each in its own copy; the PostgreSQL checks ran in
four parallel parts. The gate and the load cells ran alone.

## Load, before and after (user decision A)

PostgreSQL, same session, same cells, sides alternating (before, after, after, before, before, after),
on AC power, no other job. 14 cells, 0 flags, 0 re-claims, every run `success`. `load/summary.json`.

**Heartbeat.** `w3` with a 30 s model call, 16 runs on 4 workers × 4 slots, one cell for each side.
Heartbeats are the calls of the statement that sets only `lease_until` (`pg_stat_statements`).

| | Before | After |
|---|---|---|
| Heartbeat commits/s for each active run | 4.686 (2,265 in 16 × 30.2 s) | 0.114 (55 in 16 × 30.2 s) |
| All commits for each 30 s run | 157.9 | 18.4 |
| All rollbacks for each 30 s run | 159.8 | 18.6 |

The 0.114 includes the first heartbeat, at the start of each run; the steady rate is one in 9–11 s.

**Drain, 0 ms stub, 200 runs, 3 passes.** Median (range).

| Cell | Runs/min before | Runs/min after | Commits/run before → after |
|---|---|---|---|
| `w3`, 4 workers | 3,143.5 (3,073.3–3,260.6) | 3,268.6 (3,246.3–3,324.2) | 10.5 → 10.4 |
| `w3`, 16 workers | 3,859.5 (3,798.2–3,974.5) | 4,041.4 (4,014.2–4,246.1) | 11.9 → 11.1 |
| `w20`, 4 workers | 804.5 (802.1–827.3) | 830.4 (818.8–832.3) | 49.4 → 45.8 |
| `w20`, 16 workers | 947.7 (905.3–948.6) | 1,109.9 (1,099.6–1,120.1) | 57.5 → 46.5 |

At 4 workers the ranges overlap: no throughput claim. At 16 workers they do not overlap (`w3` +5%,
`w20` +17%). Three passes on one laptop; not a capacity claim.

## Cost of the change

A worker learns of a cancel at its next heartbeat: up to 11 s at the default lease, against about 0.2 s
before. The run can continue to spend tokens or send a write in that time. The spec chose this. A
shorter `RELAY_LEASE_SECONDS` reduces it.

## Not claimed

- The ±60 s two-process skew check (`postgres-clock-skew`, spec §6.4) is change-list commit 10 (W07).
  Here one process's Python clock moves by ±1 hour; no run used two hosts.
- Cancel latency as a percentile, claim latency, and 1 or 32 workers: unmeasured.
- C4 is closed only in part: the loop makes one store call in a thread. The other synchronous store calls
  in `_execute` and in the API routes are unchanged.
- `worker_heartbeats.last_seen` (readiness of an idle worker) still uses the host clocks. It is not a lease.
- CI does not run the PostgreSQL cases of the two new test files; `ci.yml` was not in the card. They ran here.
- Hosted CI and the Chromium tests were not run. No frontend file and no API contract changed.
