# W07 review fix: rollback text, damaged runs, failed release (2026-12-27)

Review: `docs/reviews/W07-review-2026-12-26.md` (R1–R5 by Codex, C1 and C2 by the coordinator). Parent:
`3efe1a6bb2afed90685649988f90ad061163842c`. Its code is the code of W07,
`3da8a33557676b935a0afac973fa0010f3e558f3`: `3efe1a6` adds only the review record.

Every run used clean scratch copies: `git archive` of the parent (Git tree `1bb014ae8763`), and the same with
the changed files. Git blob ids of the change: `storage.py` `6c89476d9e59`,
`worker.py` `a92e9118f8dc`, `approvals.py` `6074b19e1b2c`, `main.py` `5347e12c5900`. One laptop (Apple M5), Python 3.14.6,
PostgreSQL 17 in a throwaway container on 55433; the timing harness used its own.

## What changed

| Item | Change |
|---|---|
| R1 | `docs/operations.md` ("Upgrade to revision 0008, and roll back") and spec §9: stop all processes, back up, downgrade to `0007_action_result_digest` with the **new** build, start the old build. One command. The attempt counts go back to 0; `RELAY_CLAIM_STRATEGY=cas` changes only the pick |
| R2 | Spec §§2.3, 8 and 9: all APIs and workers stop before the upgrade; "no wrong stop" is limited to an old worker's claims. No support for mixed versions |
| R3, C1 | A run whose document is not a JSON object, or on SQLite not JSON or not UTF-8, is closed in the claim, **before** the cancel, the attempt limit and the normal start. `runs.data` is not changed. The journal has `job.unreadable`, and the claim takes the next job. A resume is refused (I7). A database error and a lack of memory still propagate |
| R4 | A failed release during a stop writes one `run.release_failure` line with the run ID and the error type, in the claim path and in the execute path. The stop finishes. The guide says what happens next |
| R5 | Both full commit ids are in `../README.md`. The saved blob ids are the ids in these commits. Nothing was measured again for R5 |
| C2 | Recorded as DEF-12 in `docs/defects.md`, with the reproduction. Not fixed |

**Two files outside `storage.py`, with user approval (2026-12-27):**

- `backend/app/approvals.py`. The worker calls `expire_pending` before each claim. With one damaged run and an
  expired approval it raised each time, so no run started again (`probes/expired_approval-base.txt`). It now
  closes that run and continues. An approval and a rejection of a damaged run give HTTP 409, not 500.
- `backend/app/main.py`. The resume route checks the workflow before it calls the store, so it gave HTTP 500. It
  now gives 409 with the reason. No path and no field of the API changed.

**What a damaged run gives now** (`probes/damaged_runs-base.txt` and `-new.txt`, SQLite and PostgreSQL):

| Call | Before | After |
|---|---|---|
| Run list | 500 for **all** runs when one document is not JSON, or has a listed field that is not UTF-8 (SQLite); no reason for the other forms | 200, with the reason in `error` |
| Run page | 500 | 200: status, name, events and the reason; no nodes and no output |
| Cancel | 500 | 200; the run and its open approval end as `cancelled` |
| Resume | 500 | 409 with the reason |
| Approve, reject | 500, or 409 with the text of a parser error (SQLite, not JSON) | 409 with the reason |
| Claim, approval sweep | Raise in each call; the queue stops | The run is closed; the next run starts |

One choice of this fix: a claim closes a damaged run as `cancelled` when a person had asked for a cancel,
else as `failed`. An expired approval closes it as `cancelled`, as for a healthy run.

R4 also covers two silent errors in the same stop: a claim that fails while the worker stops
(`worker.poll_failure`; that run can hold a lease too) and an execution that ends with an error
(`worker.execution_failure`).

## Tests first (`red/`)

`red-on-3efe1a6.txt`: the final test files on the parent's code. **120 of the 139 new cases fail**, each for
the reviewed reason (`reasons.txt`). The other 19 protect behavior that this fix could break: a database
error is not damage (5), a lack of memory is not damage (3), another tenant sees nothing (9), and an
unsettled write is not sent again after a failed release (2).

The rollback test takes the command from `docs/operations.md` and runs that text on SQLite and PostgreSQL. It
found an error in my first text: the command was indented in the numbered list, so a copy of it did not run.
`probes/rollback_old_build.txt` repeats the full procedure with the real old build (`bacd066`): it refuses
revision 0008, and it starts and claims after the documented command.

## Mutants (`mutants/`)

**76 of 77 mutants are killed** by their planned tests, and **one survived** (R30, first form). All controls
pass; no case is skipped. The rows ran one at a time.

- R01–R40 are new (`mutants.py`): the place of the check, each form of damage, what the close writes, each API
  answer, the two approval paths, the rollback command and each journal line of the stop.
- The 36 M rows are the W07 mutants again, because this fix changes the claim and the worker. M45 is replaced
  by R31: the text that it changed is gone.
- **R30 in its first form survived** (`summary.json`, "INVALID"). It changed `begin()` to `connect()` in the
  rollback command. After a rollback that succeeds, the result is the same on both databases
  (`probes/connect_or_begin.txt`). It is not the same when the last read of the revision fails: the guide's
  command then keeps revision 0008, and the mutant leaves 0007 (review re-check R12,
  `docs/reviews/W07-recheck-2026-12-27.md`). No test of this fix killed it. The present R30 and R40 are two
  other mutants. They make the command read another database than the API; both are killed
  (`summary-r30-r40.json`).
- Before this run I made two tests stricter (a database error and a lack of memory): they would also have
  passed with a wrong fallback. The cancel of a damaged run that a worker holds had no test; it has one now.

## Gates

| Gate | Result | File |
|---|---|---|
| Backend suite with PostgreSQL, `PYTHONHASHSEED` 0–4 | 2,544 passed, 3 xfailed, each seed | `suite/new-N.txt` |
| Per-case comparison with the saved outcomes of `3da8a33` | 2,408 shared cases, the same outcome in each seed; 139 added, all passed; none removed | `suite/summary.json`, `suite/per-test-outcomes.tsv` |
| Storage checks (12 on PostgreSQL, 4 on SQLite) | 16 of 16 | `storage/checks.txt` |
| `request_enforcement`: migrations, and 4 cases on each of SQLite and PostgreSQL | pass | `storage/request-enforcement.txt` |
| `scripts.check_postgres` with the `ci.yml` settings | pass | `storage/check-postgres.txt` |
| Deployed scenario gate | 40 of 40, exit 0; its 72 source hashes equal this commit | `gate/report.json` |
| ruff format, ruff check, mypy; README claims | pass | — |

The suite of the parent was not run again: the comparison uses its saved W07 outcomes (`../suite/`). The heavy
runs ran one at a time (`tools/serial.sh`). `head` in the gate report is the commit of the scratch copy. No
frontend file changed; the gate repeats the frontend unit tests, typecheck, lint and build. The browser tests
were not run.

## Claim time, before and after

The claim now checks the document of each run. One session, 16 workers, PostgreSQL, workflow `w3`, stub at 0 ms,
500 runs, 3 passes for each side, the order of the sides changes in each pass. 12 cells, 6,000 claims, no
flag, no re-claim, on battery power. Before is `3da8a33557676b935a0afac973fa0010f3e558f3`. Milliseconds: all
claims of the three passes (lowest–highest pass). `claims/summary.json` has every pass.

| Strategy | Side | p50 | p95 | p99 | Lost UPDATEs for each claim | Runs/min, median (range) |
|---|---|---|---|---|---|---|
| `skip_locked` | before | 33.0 (31.3–34.2) | 71.6 (70.0–73.5) | 99.5 (90.3–110.1) | 0 | 5,209.4 (5,142.8–5,225.5) |
| `skip_locked` | after | 32.4 (31.5–32.9) | 69.5 (68.1–70.0) | 83.6 (82.4–85.0) | 0 | 5,183.9 (5,158.1–5,241.5) |
| `cas` | before | 50.0 (46.3–55.1) | 189.9 (179.5–206.1) | 253.4 (237.5–258.4) | 5.59 | 4,602.6 (4,477.2–4,744.9) |
| `cas` | after | 48.5 (45.4–51.5) | 173.0 (171.0–174.4) | 225.9 (218.2–253.0) | 5.55 | 4,682.3 (4,596.7–4,904.1) |

**No cost is visible.** With `skip_locked`, the default, the p50 and throughput ranges overlap and the p95
ranges touch at 70.0 ms. The lower p95 and p99 after the fix are not claimed as a gain: the change adds work
to a claim and has no reason to make it faster. Other worker counts were not measured.

## Not claimed

- **Nested damage.** *Corrected after the re-check (R7).* This file said that a document with a damaged part
  does not stop the queue. That is true for the normal claim (for example `loop_progress` as a list: the claim
  fails the run). It is **not** true for the approval sweep: an expired approval of a run with `checkpoints`
  as a list raised in each sweep, before the claims, so no worker started a run. `../review-fix-2/` fixes it.
  The run page, cancel and resume of a run with nested damage can still give HTTP 500.
- On SQLite, the run list shows no reason when the bytes that are not UTF-8 are outside the listed fields. The run
  page shows it.
- A document that gets damaged while a live worker executes the run. The next claim closes it after the lease.
- A database from before the job queue (no job row) with a damaged document that is still `queued` or
  `running`. The startup backfill reads that document. Not tested.
- Mixed old and new processes on revision 0008. Not supported and not tested here; the review has the
  reproduction. The docstring of `0008_job_attempts.py` and one test comment still say that an old API can
  queue runs. This is true, but it is not support.
- The hosted `postgres-conformance` job does not run the PostgreSQL case of the rollback test. The local suites
  ran it.
- The late heartbeat call of W07 (`../README.md`) stays open. A graceful stop still counts as an attempt.
- Capacity, and any comparison of the claim times with older numbers.
