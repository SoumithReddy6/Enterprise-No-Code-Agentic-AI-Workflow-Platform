# W07 third re-check — 2026-12-28

[Review and verdict](../../../docs/reviews/W07-recheck3-2026-12-28.md) · [Submitted results](../w07-2026-12-26/review-fix-3/README.md).

## Reproduction

Use a fresh scratch directory for each replay. Do not run these probes in the checkout. The scripts take their current directory as the scratch root.

1. Extract source archives with Git, excluding evals/results. Use these labels.

| Directory | Commit | Use |
|---|---|---|
| head | 30a592a10ee7317a68e9c8662c315adabd58793d | Reviewed build |
| base | 9d0d5e86035929c89e4023eac506230d5a4b1728 | Immediate parent |
| old | bacd066c1687cc69f75ca294191778dc69234605 | Only to date older behavior |
| red | base plus the two HEAD files test_claim_rules.py and test_worker_supervision.py under backend/tests | Failing controls |

2. Extract evals/results/w07-2026-12-26 separately from HEAD. Export E as the absolute path to its review-fix-3 subdirectory. The drivers import their siblings. Copy this evidence directory to out. Use a copy of the development environment. Set PY to its absolute Python executable, DATA_DIR to an empty temporary directory and PYTHONDONTWRITEBYTECODE to 1. Unset DATABASE_URL and PYTHONPATH.
3. Use a disposable PostgreSQL 17 container on loopback 55433. Set RELAY_TEST_POSTGRES_URL and MILESTONE_POSTGRES_URL to that server only. Each PostgreSQL fixture gets a separate schema. Run the following commands one at a time. Keep the raw logs, JUnit XML, temporary databases and mutant repositories in scratch. Remove the container after the last probe.
4. Run `bash out/tests.sh red` (expected exit 1), then `bash out/tests.sh head` (expected exit 0). The selections are identical.
5. **Long run. Obtain approval first.** Run `"$PY" -u out/replay.py >out/replay.txt`. Each row gets a new local repository. The replay uses each mutant's planned IDs and the union of those IDs for each control's file group. The submitted summaries cover the larger file selections. T09 runs last, with two planned passes expected. A mismatch prints INVALID and leaves a local diagnostic log. Check every row before accepting the result.
6. Run `bash out/counts.sh` after the replay. It checks collection, skips and README claims. The audit compares the full JUnit identities and dispositions, both saved outcome tables, planned IDs, mutation sites, gate hashes and saved counts. See audit.txt, readme.txt, outcomes.tsv, red-reasons.txt and kill-reasons.txt.
7. Run `bash out/probes.sh` once. Run `bash out/perf.sh >out/timing.txt` separately. Use the same machine without other heavy work. Absolute timings will vary.

## What the probes measure

- limit.py uses five actual claims and releases, a malformed source and a retained marker. optional.py exercises expiry, cancellation and exhaustion. sources.py checks both raw metadata and the resulting operator columns. edges.py repeats the original failures on both builds, including a real SQLSTATE 22012 injected on the PostgreSQL history query.
- fetch.py traces actual psycopg FETCH requests, the counts returned and page boundaries. second.py intervenes between reads. Its repair cases simulate an administrator changing a damaged row during a list request. http_race.py creates runs with the real API and commits a worker result while each history route is reading.
- t09.py uses two JSON nulls, one SQL NULL and one object. It counts the extra reads and isolates a concurrent finish and an injected read error. The variant comes directly from the replay. nesting.py checks the recursion boundary in the two HTTP readers.
- pause.py checks a held, cancelled, expired and acquired-by-another-worker lease. The last case also makes the terminal call raise a database error. All tool sends are stubbed. markers.py checks uncertain writes. locks.py covers tenant checks and real contention. health.py compares both builds on the same fixture rows. damage.py compares both JSON columns after the list, detail, user actions, expiry and claim.
- space.py traces memory for projected and unprojected fields. timing.py uses the submitted 100-run checkpoint fixture and an equal-serialized-size variant with plain repeated text. It records seven reads after a warm-up in each cell. The order of builds is reversed for the second shape. This is a content sensitivity check. It does not reconstruct the coordinator's exact data.

All reported builds and environment values are local to the review. No hosted CI status is inferred.

## Additional controls

- Run the submitted probes/null_accounting.py with the copied interpreter from head and variants/T09, passing the labels fix and T09 respectively. Concatenate stdout and compare it with the submitted null_accounting.txt. I got the same bytes. For the second performance pass run timing.py with the pairs base plain, head plain, head quoted and base quoted, in that order. See timing-reverse.txt.
- The first T09 trial also tried to commit a SQLite finish synchronously while the first reader still held the cursor. The writer timed out with “database is locked”. I confined that exact schedule to PostgreSQL and repeated both builds. The second-read schedule works on both engines after the page cursor drains.
- The repair-after case restores the original JSON just before the metadata-only SELECT, then calls the real fenced finish. It never edits the status directly. The repair-before control does this before the first ORM read. Both are deliberately external repairs.
- The timing script compares equal numbers of serialized JSON bytes per corresponding row. It varies the text and its representation, which can also affect compression. The figures are for the whole store page read, excluding HTTP serialization.

For points.txt run `"$PY" "$E/mutants/mutants.py" "$PWD/head" "$PWD/point-check" "$PY" check` in scratch. This collects cases and checks all mutation sites. The default 41 rows exclude the separately replayed survivor.
