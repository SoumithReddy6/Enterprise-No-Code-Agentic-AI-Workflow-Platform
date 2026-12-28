# W07 second re-check, 2026-12-28

[Review and verdict](../../../docs/reviews/W07-recheck2-2026-12-28.md) · [Submitted results](../w07-2026-12-26/review-fix-2/README.md).

## Isolation

Run only in a fresh temporary directory. Extract Git archives for the following versions. Exclude evals/results from each source copy. Keep the archived evidence separate. The older builds serve only as controls for attribution and rollback.

| Folder | Commit |
|---|---|
| old | bacd066c1687cc69f75ca294191778dc69234605 |
| w07 | 3da8a33557676b935a0afac973fa0010f3e558f3 |
| base | 9f58467dfcd220a9886d1823dbb44b6e8d5a6a40 |
| head | b9b2fb68e72bd59bb92dda097379fc89c7a47e9a |
| red | base with the three HEAD files in backend/tests named test_claim_rules.py, test_schema_migrations.py and test_worker_supervision.py |

1. Use a copy of the Python development environment in venv. Copy this folder to out. Set PY to the absolute path of the copied venv/bin/python. Set DATA_DIR to an empty scratch folder and PYTHONDONTWRITEBYTECODE to 1. Unset DATABASE_URL and PYTHONPATH. Use no live configuration.
2. Extract evals/results/w07-2026-12-26 from HEAD and set E to the absolute path of its review-fix-2 subdirectory. Preserve sibling directories.
3. Use only a disposable PostgreSQL 17 container on loopback port 55433. Set RELAY_TEST_POSTGRES_URL and MILESTONE_POSTGRES_URL to that instance. The fixtures create disposable schemas. Keep local environment values and raw logs in scratch.
4. Run one job at a time from the scratch root. All writes and signals target fixtures, local copies or the probe process. Tool sends use stubs. Remove the disposable instance afterwards.

## Commands

- Run `bash out/tests.sh red` (expected exit 1), then `bash out/tests.sh head` (exit 0). The two commands use the same selection. Run `bash out/rest.sh` for the complementary selection. Keep all XML in scratch.
- **Long run. Obtain approval first.** Run `"$PY" out/replay.py >out/replay.txt`. Each row runs in its own temporary repository. Each mutant runs its planned IDs. Each control runs the union of the planned IDs for the same file group. Check every JUnit identity, disposition and process exit. S42 has two passes and exit zero. This differs from running all sibling tests on every mutant. The saved reports cover the larger groups.
- Run `bash out/counts.sh`. This checks README claims and collection, runs PostgreSQL selections without their URL to count skips, then compares JUnit, TSV, source hashes, plans, controls and claim samples. The audit also regenerates both timing summaries, tables and pass files. The README prints zero without the decimal place. See audit.txt, outcomes.tsv, red-reasons.txt and readme.txt.
- Run `bash out/probes.sh` once. Each script has a corresponding text output. Run `"$PY" out/known.py old` and `"$PY" out/known.py head` separately for the disclosed limits.

## Reading the probes

- edges.py takes one archive name. It holds the worker at the approval or terminal write, tests short strings in optional metrics, checks large integers in stored JSON and injects one server error on an isolated PostgreSQL connection. The error probe substitutes a SELECT that raises division by zero. It does not claim the production query divides by zero.
- optional.py changes only the source string in its control. snapshot.py commits a worker result on another connection immediately after the history SELECT. space.py traces Python allocations with 64,000 characters in a projected or unprojected field.
- rollback.py uses separate builds and the exact command from the guide. Its second archive changes the downgrade context to connect. verification.py fails the separate read. faults.py injects a commit failure and interrupts SQLite through the native progress handler. prior.py repeats the failed revision read with the old guide.
- damage.py compares both JSON columns before and after the actions. The first three answers are the two list routes and detail. “reason” means the safe error with empty output. health.py restores fixture data between the two builds. sweep.py starts the worker loop. payload.py checks both decisions and expiry. locks.py checks contended updates and tenant boundaries. Concurrent ordering can vary.
- markers.py checks uncertain sends, stale.py checks an expired lease during stop and stop.py uses two signals and failing releases in a child process. The original re-check probes were copied and adapted only in scratch.
- Run `"$PY" out/http_race.py` to repeat snapshot.py via both HTTP routes. Run `"$PY" out/limit.py TREE` for old, w07, base and head in that order and concatenate stdout for limit.txt. This uses five real claims and releases. For comparison.txt run `(cd head && "$PY" "$E/probes/begin_or_connect.py")`. Compare it with the submitted begin_or_connect.txt.
- An initial scratch helper called http.py shadowed the Python standard library during imports. I renamed it to http_race.py and reran all six affected probes successfully. Only their completed results are included.
