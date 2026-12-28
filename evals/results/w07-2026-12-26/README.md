# W07: claim rules, poison runs, graceful stop (2026-12-26)

Card: `docs/tasks/08-W07-claim-rules-poison-runs-graceful-stop.md`. Spec: `docs/specs/concurrency.md`
§2.2, §2.3 (without the fair pick, which is W15), §2.4; change-list commits 5, 6, 8, 9, 10. Parent:
`bacd066`. Closes C3, C5, C6, DEF-04, DEF-05, DEF-07 and the paused-clock row wait that W06 left open.

**Commits** (added 2026-12-27, review R5). Before: `bacd066c1687cc69f75ca294191778dc69234605`. After:
`3da8a33557676b935a0afac973fa0010f3e558f3`. The runs were made before the second commit existed, so they
record the Git blob ids of the source files. These are the ids in the two commits, for each side of the
claim times. No number changed.

**After the review.** Codex blocked the push (`docs/reviews/W07-review-2026-12-26.md`). The corrections and
their runs are in `review-fix/`. Codex blocked the push again (`docs/reviews/W07-recheck-2026-12-27.md`); the
second corrections are in `review-fix-2/`. Codex blocked it a third time
(`docs/reviews/W07-recheck2-2026-12-28.md`); the third corrections are in `review-fix-3/`. This file describes
`3da8a33`.

Every run used clean scratch copies. The parent copy has the git tree of `bacd066` (`4d9702939c59`). The
copy of the change has the same `backend`, `scripts`, `.github` and `README.md` as this commit
(`diff -r`). Git blob ids of the change: `storage.py` `28948f1157d0`, `worker.py` `4742c541086e`,
`approvals.py` `cc93ccced623`, `auth.py` `eff9e51787c1`. One laptop (Apple M5), Python 3.14.6, on battery
power (78% to 56%), PostgreSQL 17 in a throwaway container on 55433; the timing harness used its own.

## What changed

- **Attempt limit (DEF-04, C5).** `execution_jobs.attempts` (revision `0008_job_attempts`) goes up by one
  in each claim. A claim over `RELAY_MAX_CLAIM_ATTEMPTS` (1–100, default 5) fails the run in the claim's
  transaction with the reason `max_attempts`. It does not clear a write marker (I7): such a run stays
  unresumable. A resume and an approval set the counter to 0.
- **Cancelled and orphan jobs (DEF-05, DEF-07).** The claim ends a cancelled job as `cancelled` and a job
  with no run as `failed`, then takes the next job. A run document that cannot be read is failed; a
  database error is not, and the lease gives that run back. **Corrected 2026-12-27 (review R3, C1):** this is
  true only for a document that is a JSON object with a damaged part. A document of another type, or on
  SQLite text that is not JSON, stopped the queue. `review-fix/` closes this. **Corrected again (re-check
  R7, C3):** a damaged part can stop the queue too, through the approval sweep or the end of a run
  (`checkpoints`, `truncation_source`), and so can a review payload that cannot be read. `review-fix-2/`
  closes this.
- **Claim strategy (C3).** `skip_locked` on PostgreSQL, `cas` on SQLite; `RELAY_CLAIM_STRATEGY` selects one
  on PostgreSQL. New index `(status, created)`.
- **Heartbeat.** Both lease checks (user decision, 2026-12-26): the call's own measured duration, and
  `lease_until > now` in `RETURNING`.
- **Worker (C6).** `SIGTERM` and `SIGINT` give the runs back to the queue. A claim that is in progress at
  the stop is finished, and its run is released. Idle polls go from 0.1 s to 2 s. `RELAY_WORKER_SLOTS` 1–64.
- **For W15.** `execution_jobs.tenant_id` is filled and backfilled. `scheduler_tenants` exists; nothing
  reads or writes it.

Two files are not in the card's list; the user approved both on 2026-12-26:

- `backend/app/auth.py`: the first registration moves a `local` run to the new tenant, and now its job too.
- `.github/workflows/ci.yml`: `postgres-conformance` runs the three new checks and the PostgreSQL cases of
  `test_claim_rules.py`.

`scripts/load/run.py` changes only the settings that a report records (slots, idle poll, strategy).

## Tests first (`tests-first/`)

- `red-on-parent-bacd066.txt`: the final test files on the parent's code. **69 of the 79 new cases fail**,
  and no old case changes. The reasons: 25 claims with no limit (DEF-04), a cancelled run that starts again
  (DEF-05), an orphan job that blocks the queue (DEF-07), "the worker was told that it holds a lease that
  is over", missing columns and settings. 10 new cases pass on the parent, because they protect behavior
  that this change could break: a database error after a claim (3), concurrent claims (3), a commit slower
  than the lease (2), `SIGINT` (2).
- The three old defect tests gave `XPASS(strict)` on the change (`old-defect-tests-on-the-change.txt`).
  They are now in `test_claim_rules.py` with no `xfail`; the old file is deleted.
- `red-storage-checks.txt`: `postgres-poison-run` and `sigterm-release` fail on the parent.
  `postgres-clock-skew` passes on the parent, because W06 made the lease rule that it checks. Its red run
  is the change with `time.time()` in the claim (mutant M02).
- `red-auth-job-tenant.txt`: the registration test before the `auth.py` fix.

## Mutants (`mutants/`)

`summary.json`: **37 of 37 killed** by their planned tests, 6 of 6 controls pass, no invalid row, no
skipped case. M02–M07, M10 are the spec's; M24 and M25 remove one heartbeat lease check each; M26–M52 are
added. M52 is the `auth.py` line.

- **The first complete run had an invalid row (`run1-m46-invalid.json`).** M46 lets a second signal
  interrupt the release. The test sent its next signal after the handlers were gone, so the signal ended
  pytest itself. The test now checks before each signal. All 43 rows ran again after this fix.
- **That run broke the one-heavy-job rule of `AGENTS.md`**: its 26 claim rows ran three at a time (the lease
  and supervision rows ran one at a time). The driver now runs one row at a time, and the claim rows ran
  again with it: the same result in every row (`claim-rows-serial.json`).

## Gates

| Gate | Result | File |
|---|---|---|
| Backend suite with PostgreSQL, `PYTHONHASHSEED` 0–4 | 2,405 passed, 3 xfailed, each seed | `suite/new-N.txt` |
| The parent, the same five seeds | 2,326 passed, 6 xfailed, each seed | `suite/base-N.txt` |
| Per-case comparison | 2,329 shared cases, the same outcome in each seed; 79 added, all passed; 3 removed (moved) | `suite/summary.json`, `suite/per-test-outcomes.tsv` |
| Storage checks (12 on PostgreSQL, 4 on SQLite) | 16 of 16 | `storage/checks.txt` |
| `request_enforcement`: migrations, and 4 cases on each of SQLite and PostgreSQL | pass | `storage/request-enforcement.txt` |
| `scripts.check_postgres` with the `ci.yml` settings, parent and change | pass | `storage/check-postgres.txt` |
| Deployed scenario gate | 40 of 40, exit 0; its 72 source hashes equal this commit | `gate/report.json` |
| ruff format, ruff check, mypy; README claims | pass | — |

The new checks: `postgres-poison-run` stops the run after 5 claims and 5 worker exits, and the healthy run
is done after 1 exit; `sigterm-release` has the second claim 0.11 s after `SIGTERM`; `postgres-clock-skew`
(clocks +60 s and -60 s) has 20 claims for 20 runs; `postgres-four-workers` (16 processes, 500 runs) has
500 claims and no repeated run with each strategy.

The gate used a clean `npm ci --offline` from the lockfile. A first attempt of `check_postgres` without
`AUTH_REGISTRATION_MODE=open`, which `ci.yml` sets, was refused at the second registration.

The suites, the checks and the gate ran one at a time. The 3 remaining xfails are DEF-06, DEF-08 and
DEF-10. No frontend file and no API contract changed; the gate repeats the frontend unit tests,
typecheck, lint and build.

## Claim time, before and after (user decision A)

One session, the same cells, and the order of the sides changes in each pass. PostgreSQL, workflow `w3`,
stub at 0 ms, 500 runs queued before the workers start, 4 slots for each worker, 3 passes. 27 cells,
13,500 claims, no flag, no re-claim. `cas` and `skip_locked` are the change; the parent always uses
compare-and-set. Milliseconds: all claims of the three passes (lowest–highest pass). Files: `claims/`.

| Workers | Side | p50 | p95 | p99 | Lost UPDATEs for each claim | Runs/min, median (range) |
|---|---|---|---|---|---|---|
| 4 | parent | 32.5 (32.4–32.6) | 55.6 (50.2–60.5) | 76.9 (72.0–90.7) | 0.71 | 3,328.1 (2,958.3–3,352.1) |
| 4 | `cas` | 31.4 (30.7–32.0) | 49.0 (46.0–54.8) | 72.4 (70.6–72.9) | 0.54 | 3,473.5 (3,371.3–3,515.9) |
| 4 | `skip_locked` | 30.8 (30.2–31.8) | 37.0 (35.7–37.9) | 67.3 (65.6–72.2) | 0 | 3,527.7 (3,338.8–3,571.1) |
| 16 | parent | 46.4 (44.2–48.4) | 173.5 (168.4–175.8) | 227.3 (219.4–234.5) | 5.73 | 4,757.8 (4,713.8–4,767.4) |
| 16 | `cas` | 45.9 (43.5–47.1) | 167.9 (165.4–173.8) | 214.8 (211.2–216.6) | 5.43 | 4,998.5 (4,875.6–5,068.1) |
| 16 | `skip_locked` | 30.8 (30.4–31.5) | 66.9 (65.3–68.6) | 95.9 (80.6–97.0) | 0 | 5,528.9 (5,421.2–5,556.8) |
| 32 | parent | 60.7 (53.4–66.9) | 272.8 (201.7–325.5) | 382.8 (303.3–411.9) | 11.12 | 3,441.0 (2,915.9–3,639.0) |
| 32 | `cas` | 52.1 (50.1–53.2) | 202.5 (199.9–206.8) | 264.3 (246.8–286.8) | 10.85 | 4,261.7 (4,132.0–4,339.1) |
| 32 | `skip_locked` | **67.8 (65.6–68.9)** | 132.0 (122.5–141.2) | 163.3 (141.8–171.2) | 0 | 4,750.8 (4,524.3–4,915.0) |

- **`skip_locked` stays the PostgreSQL default** (spec §5, commit 8). Against `cas` on the same code it has
  the lower p95 and no lost UPDATE at every worker count, and the higher throughput at 16 and 32 workers.
- **Its p50 at 32 workers is worse**: 67.8 ms against 52.1 ms (`cas`) and 60.7 ms (parent).
- At 4 workers the throughput ranges and the p99 ranges of `cas` and `skip_locked` overlap: no claim.
- 32 workers do fewer runs/min than 16 on every side. The laptop has 10 CPUs for the database, the API and
  the workers.

**Idle queue**, 30 s, one cell for each side and worker count: 9.5 and 9.3 rollbacks/s for each worker
before (4 and 16 workers), 0.7 and 0.7 after.

## Cost of the change

- An idle worker waits up to 2 s between polls (spec §2.4). The first run on an idle queue can wait that long.
  A run whose worker died can wait it too, after its lease: S24 and S28 resumed 31.9 s after the kill. The
  W06 gate, in another session, had 30.2 s and 30.1 s.
- A graceful stop counts as an attempt (user decision, 2026-12-26). A run that is stopped five times with no
  end is failed at the next claim. A person can resume it when it has no unsettled write.

## Not claimed

- **A late heartbeat call is not covered.** The worker waits for its own heartbeat call. If the call is late
  for longer than the lease and no lock holds the row, another worker can claim the run. The fence refuses
  the first worker's writes to the run; it cannot stop a request that was already sent. There is no design
  for this (spec §2.2, `docs/operations.md`).
- A commit that is delayed while the computer sleeps can still answer "held": `lease_until > now` is read
  before the commit, and the monotonic clock can stop.
- `postgres-clock-skew` uses two processes with wrong clocks on one computer, not two hosts.
- Fair scheduling between tenants (W15). The pick is still the oldest job first.
- Capacity, throughput at 4 workers, and any comparison with older numbers. The claim was timed inside the
  worker, on battery power, on one laptop.
- The clean stop covers `python -m backend.app.worker`. The scenario workers (`lab.py`,
  `milestone_worker.py`) have no signal handler of their own; `sigterm-release` starts the real worker.
- Hosted CI has not run this commit. The new `ci.yml` lines were parsed, and their checks ran here.
- The Chromium tests were not run.
