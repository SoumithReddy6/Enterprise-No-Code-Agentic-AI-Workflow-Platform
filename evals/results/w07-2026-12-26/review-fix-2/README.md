# W07 second review fix: rollback proof, approvals, run list, lost lease (2026-12-27)

Re-check: `docs/reviews/W07-recheck-2026-12-27.md` (R6–R12 by Codex, C3 by the coordinator, and the decisions
in "Recorded after the review"). Parent: `9f58467dfcd220a9886d1823dbb44b6e8d5a6a40`. Its code is the code of the
first fix, `e2e5810628461e2303557d6fdc5c512a92ea9fc9`: `9f58467` adds only the re-check record.

Every run used clean scratch copies: `git archive` of the parent (Git tree `e7fff5d2c4a0`), and the same with the
changed files. Git blob ids of the change: `storage.py` `307544da7d5a`, `worker.py` `96d403a92293`,
`approvals.py` `38a17c018dff`, `main.py` `5a786b232b79`. One laptop (Apple M5), Python 3.14.6, PostgreSQL 17 in a
throwaway container on 55433; the timing harness used its own.

**Two days.** The user decided the open part of R9 (the HTTP run page with `NaN`) on 2026-12-28, and `main.py`
changed after the runs of 2026-12-27. On 2026-12-28 the red run, the suites, the storage checks,
`request_enforcement`, `check_postgres` and the deployed gate ran again on the final files; the files here are from
those runs. The laptop was on battery power on the first day, and on mains power at the start of the second. The mutants S01–S44 and the earlier rows, the claim times and the list cost are from 2026-12-27:
`storage.py`, `worker.py`, `approvals.py` and the guide did not change after them.

## What changed

| Item | Change |
|---|---|
| R6 | The rollback command in `docs/operations.md` reads the revision on a new connection, after the commit, and prints it then. The guide says: continue only if the exit code is 0 **and** the revision is `0007_action_result_digest`; else restore the backup and do not start the old build |
| R7 | One guard, `Store._set_run_values`, copies the operator values for `_close` (approvals) and `_end` (all other ends). A value of a wrong type gives no operator values; the run still ends |
| C3 | The approval sweep does not load the payload, so a damaged payload cannot stop it. The payload stays as it is. The run page shows such a review with no payload, and the page then blocks the decision |
| R7 c | An error in the sweep writes one `approval.sweep_failure` line (worker ID, error type). The claims continue |
| R8 | Bytes that are not UTF-8 in `runs.accounting` (SQLite) give the same result as in `runs.data`. Both values stay |
| R9 | The rule is in the spec: a document is damaged when Python cannot read it as an object. PostgreSQL checks the shape before it reads a field; if it still refuses the page (for example U+0000), Python reads each document. On SQLite, Python reads each document of the page, so the list and the page use one rule. `NaN` is not damage: the run goes on, and the HTTP run page shows `null` for `NaN` and `Infinity`, because JSON has neither (`RunPage` in `main.py`). The saved document does not change |
| R10 | On SQLite, only the UTF-8 decoding error is damage. Each other database error propagates, also for a damaged document |
| R11 | `Store.release` returns `True` or `False`. When the fence refuses a write, the worker writes one `job.lease_lost` line and no `run.finish` line. The fence did not change |
| R12 | The first fix has 76 killed and 1 survivor (R30, first form). Corrected in `../review-fix/README.md`, `../review-fix/mutants/mutants.py`, `../README.md` and `docs/gap-audit.md`; also the statement on nested damage |

**One choice for R11.** The re-check names `release` and the cancel path. The success path and the failed path had
the same error (`run.finish` after a refused `finish_run`). They use the same helper now.

**Found by the new table test.** `truncated: true` with a `truncation_source` of a wrong type stopped the claim
itself, through the attempt limit and the cancel, on both databases. The re-check did not list this case. The
guard of R7 closes it.

**R9 was not only for damaged runs.** On PostgreSQL, a normal `POST /api/runs` with U+0000 in the message gives
201, and then the run list gave HTTP 500 for every run. It gives 200 now.

**R9 and `NaN`.** The re-check record calls the page of its control "correct". Over HTTP it gave 500, because the
JSON encoder of the response refuses `NaN`. The page first uses the same encoder as before; only when that encoder
refuses the document, it writes the document again with `null`. Thus the page of each other run has the same bytes as
before. `probes/not_finite-*.txt` has the page, two claims and the event stream, before and after.

## Tests first (`red/`)

`red-on-9f58467.txt`: the final test files on the parent's code. **64 of the 81 new cases fail**, each for the
stated reason (`reasons.txt`). No earlier case in these files fails. The other 17 protect behavior that this fix
could break: a worker that holds its lease still reports `run.finish` (4), a normal claim with a wrong type (3), a
database error in the approvals of a page is not damage (3), and documents that the parent already listed (7).

- The two tests with `NaN` read each response with the rule of a browser: a bare `NaN` in the body is an error.

- The table test (`test_a_wrong_type_in_any_field_does_not_stop_the_queue`) sets each field of the saved document,
  and the accounting column, to each wrong type: 192 cases for each of the sweep, the claim, the attempt limit and
  the cancel. A healthy run of another tenant waits behind them. On the parent, 10 of 192 cases stop the sweep, and
  2 of 192 stop the attempt limit and the cancel.
- `test_one_bad_approval_does_not_stop_the_worker` uses the real worker loop. The waiting run belongs to another
  tenant.
- The rollback test takes the command from the guide and makes the commit fail, on SQLite and PostgreSQL.

## Mutants (`mutants/`)

**73 of 74 mutants are killed** by their planned tests, and **one survived** (S42). The 9 control rows pass, and no
case is skipped. The rows ran one at a time.

- S01–S50 are new. S42 runs alone (`summary-s42.json`).
- S45–S50 change the run page. S25 ran again with them, because its planned test changed (`summary-page.json`).
  A first run of these seven rows used three groups at the same time. It gave the same verdicts, but the rule is one
  row at a time, so they ran again and only the second run is kept.
- 24 rows are earlier mutants (R and M) in functions that this fix changed. The other 46 earlier rows did not run
  again; a check showed that each of their points still occurs once. Seven rows have no code any more; `RETIRED` in
  `mutants.py` names the new row with the same fault.
- **S42 survived.** It is R30 in its first form: `connect()` in place of `begin()` in the rollback command. With the
  new command, both forms gave the same exit code, text and database in three cases on each database: a normal
  rollback, a commit that fails, and a last read that fails (`probes/begin_or_connect.txt`). This does not prove
  that the two forms are the same in all cases.
- The laptop slept from 13:48 to 17:44 while S41 ran. S41 ran again after that, with a control: killed
  (`summary-s41-repeat.json`).

## Gates

| Gate | Result | File |
|---|---|---|
| Backend suite with PostgreSQL, `PYTHONHASHSEED` 0–4 | 2,625 passed, 3 xfailed, each seed | `suite/new-N.txt` |
| Per-case comparison with the saved outcomes of `e2e5810` | 2,547 shared cases, the same outcome in each seed; 81 added, all passed; none removed | `suite/summary.json`, `suite/per-test-outcomes.tsv` |
| Storage checks (12 on PostgreSQL, 4 on SQLite) | 16 of 16 | `storage/checks.txt` |
| `request_enforcement`: migrations, and 4 cases on each of SQLite and PostgreSQL | pass | `storage/request-enforcement.txt` |
| `scripts.check_postgres` with the `ci.yml` settings | pass | `storage/check-postgres.txt` |
| Deployed scenario gate | 40 of 40, exit 0; its 72 source hashes equal this commit | `gate/report.json` |
| ruff format, ruff check, mypy; README claims | pass | — |

The first gate run of 2026-12-28 failed: the scratch copy had no `node_modules`, so the four frontend steps could not
start (exit 127, "command not found"). Its 36 other checks passed. The packages were added, and the full gate ran
again; `gate/` has that second run.

On 2026-12-27, a first run at seed 0 had one failure: the README still had the old test count. The count was
corrected, and all five seeds ran on a new copy. The suite of the parent was not run again: the comparison uses its saved outcomes.
`head` in the gate report is the commit of the scratch copy. No frontend file changed; the gate repeats the frontend
unit tests, typecheck, lint and build. The browser tests were not run.

## Claim time, before and after (`claims/`)

16 workers, PostgreSQL, `skip_locked`, workflow `w3`, stub at 0 ms, 500 runs, 3 passes for each side, the order of
the sides changes. No flag and no re-claim. Before is `e2e5810628461e2303557d6fdc5c512a92ea9fc9`. Milliseconds: all
claims of the three passes (lowest–highest pass). `passes.json` has the raw durations.

| Session | Side | p50 | p95 | p99 | Lost UPDATEs for each claim | Runs/min, median (range) |
|---|---|---|---|---|---|---|
| 2 | before | 31.2 (28.5–33.7) | 70.9 (68.1–77.8) | 98.5 (88.0–105.4) | 0 | 5,218.5 (5,000.6–5,408.7) |
| 2 | after | 33.1 (32.5–33.6) | 69.9 (68.9–70.2) | 88.9 (82.1–137.2) | 0 | 5,241.1 (5,128.0–5,298.2) |
| 1 | before | 39.4 (30.9–57.2) | 117.1 (72.8–149.9) | 196.1 (155.4–226.9) | 0 | 4,960.6 (3,353.7–5,144.0) |
| 1 | after | 33.5 (31.5–35.4) | 71.4 (67.6–75.0) | 121.9 (93.1–147.2) | 0 | 5,115.2 (5,083.4–5,432.7) |

**Use session 2.** In session 1 other work ran on the laptop, and the second "before" pass was slow (p95 149.9 ms).
The full set ran again with nothing beside it. **No cost is visible**: all ranges of session 2 overlap. No gain is
claimed.

## Cost of the run list on SQLite (`list_cost/`)

The list now reads and parses each document of a page in Python. For a page of 100 runs, two reads on each side:

| Size of each document | Before | After | Peak memory, before → after |
|---|---|---|---|
| 22 KB | 2.0 and 1.4 ms | 4.2 and 3.9 ms | 0.08 → 0.17 MB |
| 967 KB | 48.7 and 46.2 ms | 168.3 and 187.7 ms | 0.08 → 4.29 MB |

It reads the documents in a stream, one at a time. The fields that it returns (output, error and end time) add up,
up to the page limit of 100 runs, so long outputs need more memory (corrected 2026-12-28, second re-check R18). PostgreSQL parses
in Python only when it refuses a page. That cost was not measured.

## Not claimed

- **On PostgreSQL, one queued document with a number that Python reads as Infinity (`1e999`) stops each claim**,
  before and after (`probes/not_finite-*.txt`). Python writes the document back with `Infinity`, PostgreSQL refuses
  it, and the claim raises for every run behind it. Relay cannot save such a number itself: PostgreSQL refuses
  `Infinity`. It needs a document that a person or another program wrote. A fix changes the claim in `storage.py`
  and needs a decision. On SQLite the run goes on.
- **The live event stream still sends `NaN` as it is**, before and after. A browser cannot read that one event. The
  page gets the full run at the end of the stream, and it is correct then.
- The browser tests did not run, and no test opens the screen with a `null` in place of a number. No frontend file
  changed.
- **100 failed runs, each with an approved but unused review, stop later reviews from expiring in the sweep**, before
  and after. The sweep reads 100 rows, and these rows stay in the selection. A decision on such a review still checks
  the deadline.
- Half of a surrogate pair in the output or in the error of a saved run gives HTTP 500 for the list and the page,
  before and after. The API refuses such text in a new message (422).
- The run page, cancel and resume of a run with nested damage can still give HTTP 500.
- An approval or a rejection with a payload that cannot be read is refused, but with the text of a parser error (409)
  or HTTP 500.
- The run page reads the payload of each review in its own query. This cost was not measured.
- When a run succeeds while a cancel waits, the journal can say `success` and the run ends as `cancelled`. Found by
  reading; not reproduced.
- The hosted `postgres-conformance` job does not run the PostgreSQL cases of the rollback test. The local suites ran
  them.
- DEF-12 (Alembic command line) and mixed old and new processes: not changed. The late heartbeat call of W07 stays
  open. A graceful stop still counts as an attempt.
- Capacity, other worker counts, `cas`, and any comparison of these times with older numbers.
