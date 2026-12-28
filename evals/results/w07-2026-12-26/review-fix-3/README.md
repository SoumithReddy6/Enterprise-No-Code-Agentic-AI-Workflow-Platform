# W07 third review fix: truncation source, one reading path for the run list, lost lease after a pause (2026-12-28)

Re-check: `docs/reviews/W07-recheck2-2026-12-28.md` (R13–R18 by Codex, and the decisions in "Recorded after the
review"). Parent: `9d0d5e86035929c89e4023eac506230d5a4b1728`. Its code is the code of the second fix,
`b9b2fb68e72bd59bb92dda097379fc89c7a47e9a`: `9d0d5e8` adds only the re-check record.

Every run used clean scratch copies: `git archive` of the parent (Git tree `2ddcf3439ce3`), and the same with the
changed files. Git blob ids of the change: `storage.py` `179907fe9d4e`, `worker.py` `314a390b1f8a`. One laptop
(Apple M5, mains power), Python 3.14.6, PostgreSQL 17 in a throwaway container on 55433. The heavy runs ran one at
a time (`tools/serial.sh`).

## What changed

| Item | Change |
|---|---|
| R13 | `Store._set_run_values` copies the operator values only when the source is empty or in `execution_policy.TRUNCATION_SOURCES`. For any other source it copies none. The run still ends, and the write marker stays |
| R14 | The run list has one reading path. PostgreSQL returns `runs.data` and `runs.accounting` as text, in the same statement as the status, and Python reads them, as on SQLite. The projection with the JSON functions of PostgreSQL is gone |
| R15 | The second way after a `DataError` is gone. Each database error propagates |
| R16 | The status and the output of a row come from one statement. When a document is not plainly good, the list reads that run again, and takes the status **and** the fields from this second read |
| R17 | After a failed approval pause, the worker checks the result of `finish_run`. A refused write adds one `job.lease_lost` line. The `approval.pause_failure` line stays |
| R18 | The sentence on memory in `../review-fix-2/README.md` is corrected |
| Docs | DEF-13 and DEF-14 are in `docs/defects.md` and in `README.md`. They are not fixed |

**R16 was on SQLite too.** The second read of a row took the output from the new version and kept the old status.
A run with an accounting value that Python can read but that is not an object (for example `3`) showed `running` with
its final output when it ended between the two reads. The status now comes from the second read. The new test has this
case on both databases.

No existing test checked the old projection. In one test, a message that named the old order of the reads has a new
text; its assertion is the same.

## Tests first (`red/`)

`red-on-9d0d5e8.txt`: the final test files on the parent's code. **53 of the 69 new cases fail**, and 9 of the 12
cases of the extended table test, each for the stated reason (`reasons.txt`). No other case fails. The 16 new cases
that pass on the parent protect behavior that this fix could break: a known source is still copied (12), a worker that
holds its lease writes no `job.lease_lost` line (2), and the list on SQLite with a very long integer (2).

- R13: U+0000, half of a surrogate pair and an unknown text, for the sweep, the attempt limit, the cancel in the claim
  and `request_cancel`, on SQLite and on both PostgreSQL strategies. A run of another tenant waits. The run document
  has a write marker. On SQLite, U+0000 did not stop the run on the parent; there the case is red because the value
  was copied.
- The table test has three more values for each field: U+0000, half of a surrogate pair and an integer of 5,000
  digits. On SQLite it also has `1e999`. On PostgreSQL that value is left out, because it stops each claim (DEF-13).
  On the parent, 2 of 264 cases on PostgreSQL and 1 of 288 on SQLite stop the sweep, the attempt limit and the cancel.
- R16: the run ends directly after the list query (PostgreSQL), or before the second read of its row (both
  databases), for `/api/runs` and `/api/runs/page`. SQLite does not have the first case: a writer waits for the
  reader.

## Mutants (`mutants/`)

**36 of 37 mutants are killed** by their planned tests, and **one survived** (T09). The 5 control rows pass, and no
case is skipped. The rows ran one at a time (`summary.json`, `console.txt`).

- T01–T17 are new: the guard of the source (T01–T05, T13), the one reader (T06–T09), the error of the database (T10),
  one version of a run (T11, T12) and the lost lease after a pause (T14–T17).
- 20 rows are earlier mutants (S and R) in the functions that this fix changed. Seven of them have a new text for the
  same fault or a new planned test (`MOVED`). Five earlier rows have no code any more; `RETIRED` names the row that has
  their place. The other 95 earlier rows did not run again; a check showed that each of their points still occurs once.
- **T09 survived.** The list accepts the JSON text `null` as accounting without a second read. T09 removes this for
  PostgreSQL. My planned test has only runs with an object there, so it could not fail, and `summary.json` shows the
  row as not valid for this reason. A probe with such a run (`probes/null_accounting.txt`) gives the same row of the
  list with and without T09; with T09, PostgreSQL reads the run a second time. No test protects this read count on
  PostgreSQL. After the run, `mutants.py` changed in one point: T09 is not in the default list, because it is a known
  survivor.

## Gates

| Gate | Result | File |
|---|---|---|
| Backend suite with PostgreSQL, `PYTHONHASHSEED` 0–4 | 2,694 passed, 3 xfailed, each seed | `suite/new-N.txt` |
| Per-case comparison with the saved outcomes of `b9b2fb6` | 2,628 shared cases, the same outcome in each seed; 69 added, all passed; none removed | `suite/summary.json`, `suite/per-test-outcomes.tsv` |
| Storage checks (12 on PostgreSQL, 4 on SQLite) | 16 of 16 | `storage/checks.txt` |
| `request_enforcement`: migrations, and 4 cases on each of SQLite and PostgreSQL | pass | `storage/request-enforcement.txt` |
| `scripts.check_postgres` with the `ci.yml` settings | pass | `storage/check-postgres.txt` |
| Deployed scenario gate | 40 of 40, exit 0; its 72 source hashes equal this change | `gate/report.json` |
| ruff format, ruff check, mypy; README claims | pass | — |

The suite of the parent was not run again: the comparison uses its saved outcomes. Without PostgreSQL, 47 of the 69
new cases are skipped, so 230 cases of the suite need PostgreSQL (before: 183). `head` in the gate report is the commit
of the scratch copy. The gate repeats the frontend unit tests, typecheck, lint and build.

**Codex's probes.** Copies of `edges.py`, `limit.py` and `http_race.py` ran on the new code
(`probes/codex-probes.txt`). A run with a bad source ends, and the healthy run starts. The list and the page agree on the
integer of 5,000 digits. The injected `DataError` propagates. The list shows `running` with no output for the run that
finishes after the query. The failed pause with a lost lease writes one `job.lease_lost` line.

## The run list on PostgreSQL, before and after (`list_cost/`)

100 runs on one page, the median of 7 reads (lowest–highest), alone on the laptop. The sides ran in two orders; the
table has both rounds. The peak is the Python memory of one more read (`tracemalloc`).

**Corrected 2026-12-28 (R22).** 10 is the batch size (`yield_per`), not a fixed number of rows for each round trip: the
driver asks for 1, 9 and then 10 rows (`../../w07-recheck3-2026-12-28/fetch.txt`). The first text said "10 rows for each
round trip". The measurements did not change.

**Workload 1, quoted text (named 2026-12-28).** The text in these documents is `some words of a "document"` with a line
break, 30 times in each checkpoint. JSON writes each quote and each line break with a backslash.

| Size of each document | Before | After, batch size 10 (chosen) | After, batch size 1 |
|---|---|---|---|
| 22 KB | 12.2 and 11.6 ms, 0.08 MB | 14.6 and 15.0 ms, 0.54 MB | 34.2 and 34.9 ms, 0.16 MB |
| 967 KB | 482 and 487 ms, 0.08 MB | 533 and 534 ms, 20.6 MB | 544 and 548 ms, 3.3 MB |

**Choice: batch size 10 (`yield_per`).** With documents of a normal size, batch size 1 takes more than twice
the time of batch size 10. Its advantage is memory with documents of about 1 MB: 3.3 MB in place of 20.6 MB for one request.

**Cost of this fix:** about 3 ms more for a page of 100 runs with 22 KB documents, and about 50 ms more (10%) with
967 KB documents, for this text. On SQLite the reading path did not change, and the times are the same (3.9 → 3.8 ms,
144 → 145 ms).

**Workload 2, plain text (added 2026-12-28 from `docs/reviews/W07-recheck3-2026-12-28.md`).** The same 100 runs on
PostgreSQL and the same size of each row (942–967 KB), but the text is only the letter `p`, so JSON writes no backslash.
The median of 7 reads, batch size 10. The two workloads are not one average.

| Measured by | Before → after, first pair | Before → after, second pair |
|---|---|---|
| Coordinator (order: before, after, after, before) | 362.3 → 478.1 ms (+32%) | 369.8 → 478.3 ms (+29%) |
| Codex (`../../w07-recheck3-2026-12-28/timing.txt`, `timing-reverse.txt`) | 371.7 → 483.9 ms (+30%) | 365.0 → 527.1 ms (+44%) |

Thus the added cost depends on the text: about 10% for the quoted text above, and 29% to 44% for this plain text.
These two examples are not a limit for other text. The memory was not measured for workload 2.

## The claim time was not measured again

The normal claim path did not change. `_set_run_values` runs only when a run ends, `_listed` only for the run list, and
the change in `worker.py` only after a failed approval pause. The last measurement is in `../review-fix-2/claims/`.

## Not claimed

- **DEF-13 is open.** On PostgreSQL, `1e999` in the document of a queued run stops each claim. No test shows it as an
  expected failure yet.
- **DEF-14 is open.** 100 failed runs with an approved but unused review keep later reviews from expiring.
- No test checks the batch size (corrected 2026-12-28, R22). A change of `yield_per` changes the memory and the time, and
  no test fails.
- The peak memory is for 10 documents of about 1 MB at the same time in one request. Larger documents and more than
  one request at the same time were not measured. The memory of the PostgreSQL server was not measured.
- The returned fields (output, error, end time) add up to the page limit. Long outputs were not measured here; Codex
  measured them (R18).
- Half of a surrogate pair in the output or in the error of a saved run still gives HTTP 500 for the list and the page.
- The live event stream still sends `NaN` as it is. The run page, cancel and resume of a run with nested damage can
  still give HTTP 500.
- The open points of the second fix that this task does not name did not change (`../review-fix-2/README.md`, "Not
  claimed").
- The browser tests were not run. No frontend file changed.
