# DEF-06 re-check evidence, 2026-12-28 review series

[Review](../../../docs/reviews/def06-recheck-2026-12-28.md). The re-check ran locally on 2026-12-29. These are scratch results for 94e6017. Python 3.14.6, SQLite and disposable PostgreSQL 17 on loopback 55433. No live provider, external write service, real workspace data or hosted CI. I used separate test schemas and ran one job at a time.

## Read the results

- [runs.txt](runs.txt) and [verify.txt](verify.txt) show red and green counts, the exact test groups, source checks and saved gate totals. I reran the [original probes](extra_probes.py) unchanged. [extra.txt](extra.txt) shows both commits. In the repeated-delegation output, “requested” comes from the events. “sends” counts fixture deliveries. The repeated-delegation control has no intervening review and expects two sends. The interrupted cases expect three.
- [edges.txt](edges.txt) gives the [additional probes](edges.py). HEAD passed 30 of 34. The other four cases are two synthetic caller-retry boundaries on each database. On the earlier trees I ran only the eight retry cases. Six failed on each tree. Parameters and assertions are in the source. A “failed” row is an assertion about the result, not a pytest infrastructure error.
- [normal.txt](normal.txt) gives the [six retry controls](normal_retry.py) through the current provider and tool retry policies. A run that stops after three provider refusals is the expected outcome. In every case the receiver saw exactly one send.
- [history.py](history.py) uses the actual approval exception from each archived Agent implementation. It replaces the model and the platform call, not the frame builder. The historical test puts those saved frames and invocation IDs into current-schema runs, with the accounting marker absent for pre-contract releases. It checks both a completed approval and an approved but unstarted write. This does not test a physical database migration.
- [planned.txt](planned.txt) records the first, short pass with 94 specified failures and two full controls. [full.txt](full.txt), [full_check.txt](full_check.txt) and [full_ids.json](full_ids.json) cover the separate approved full replay. They retain the case identities without raw XML or machine paths.
- [checks.txt](checks.txt) shows collection, the README checker, five fresh pairs of healthy-sandbox tests on each tree at seed 3, write-resume tests, workspace bounds, strict expected failures and PostgreSQL skips with the URL unset. The full seed results in verify.txt are from submitted logs. [database.txt](database.txt) records container removal.

## Reproduce from a temporary directory

1. Use git archive to make sibling directories named head (94e6017), base (6675090) and prior (a4a28e4). Copy base to red. Put HEAD's test_agent_frame_restore.py and test_agent_memory_commit.py under backend/tests in red and prior. The runtime in each stays as archived. Supply a separate archive of backend/app for each of 021517e, b2a7101 and f3771b3, named by its short hash. Keep a copy of this reviewer directory named out. Work only in this temporary root.
2. Export ROOT as that directory, PY as the scratch interpreter with the development requirements, DATA_DIR as fresh scratch storage and E as the archived evals/results/def06-2026-12-28/review-fix directory. Use absolute values. Unset DATABASE_URL and PYTHONPATH. Set RELAY_TEST_POSTGRES_URL and MILESTONE_POSTGRES_URL explicitly to the temporary server on 55433. Never use a default URL. Remove the server afterwards.
3. Run one command at a time. The extra runs with expected failures return 1. The replay script records each child exit. The verification script checks cases and reports. The first historical fixtures use the code of those releases only to generate old-format data.

```bash
bash out/replay.sh >out/runs.txt
bash out/history.sh
bash out/edges.sh head
bash out/edges.sh red -k retry
bash out/edges.sh prior -k retry
"$PY" out/read_edges.py head red prior >out/edges.txt
bash out/normal.sh
"$PY" out/read_edges.py normal >out/normal.txt
bash out/checks.sh >out/checks.txt
"$PY" out/planned.py >out/planned.txt
"$PY" out/verify.py >out/verify.txt
```

4. The full serial replay requires separate approval for its duration. The user approved this review run. Start with fresh planned and full directories that do not yet exist. The submitted driver creates a separate disposable Git repository for each variant.

```bash
"$PY" -u "$E/mutants/mutants.py" "$ROOT/head" "$ROOT/full" "$PY" >out/full.txt
"$PY" out/check_full.py >out/full_check.txt
```
