# DEF-06 and W07 follow-up review probes, 2026-12-28

All runs were serial in temporary archives. Python 3.14.6, PostgreSQL 17.11 on disposable loopback port 55433, SQLite, Node 24.14.0 and Playwright 1.63.0. The worker, storage, HTTP test client and database transactions were real. The model, knowledge lookup, Jira and outbound HTTP service used fixtures. No remote model or delivery service was called. See [the review](../../../docs/reviews/def06-review-2026-12-28.md).

## Results

- [extra.txt](extra.txt) gives the independent [probes](extra_probes.py). On HEAD, 24 passed and 10 failed. Six failures concern stale frames and four concern non-Agent metadata. On the parent I repeated just these two groups, including their controls. Ten passed and six failed. Exit 1 was expected for both commands. Each failure was a result assertion. There were no errors or skips.
- In `test_repeated_delegation` the parameters are database, interruption and first caller failure. False means no interruption, True means an approval pause, and settled means an outer write followed by a failed model call and resume. The events give the requested tasks. The triples record the task seen by the middle Agent and its number of completed steps. The pairs record actual memory specialist calls. The page probe distinguishes a missing field from an empty list. The no-pause control uses two distinct write payloads. The approval or outer write adds a third expected send.
- In `test_only_agent` the parameters are database, whether the replacement Query handler adds the reserved key, and its position. A plain Query result is the control. The check concerns what a handler may return. It does not simulate a user setting an undeclared output port in a workflow.
- [evidence.txt](evidence.txt) gives the red and green results, the saved gate checks and the comparison of each mutation with its plan. [ids.json](ids.json) records planned and additional failed IDs. The [driver output](replay.txt) matched the submitted results.txt byte for byte. Each of the 25 JUnit reports had exactly the green run's 36 IDs. Each mutant changed one backend Python file, each control zero.
- [checks.txt](checks.txt) covers fresh collection, README checks, the bounded memory test, both strict xfails and the PostgreSQL skips without a URL. The final two lines compare the sets of collected IDs.
- [browser.txt](browser.txt) matched the saved check_width.txt byte for byte. [repair.txt](repair.txt) repeats the W07 repair race on the follow-up. [database.txt](database.txt) records removal of the temporary server.

## Repeat in scratch only

1. From the repository, archive 81b24e2 as `prior`, a4a28e4 as `base` and 8739d5d as `head` under one temporary root. Copy base as `red` and overlay only head's backend/tests/test_agent_memory_commit.py. Put these reviewer files in `out` beside the trees. The scratch source trees can omit evals/results if the two submitted evidence directories are extracted separately.
2. Work from that temporary root. Export ROOT as the root, PY as the scratch interpreter with requirements-dev installed, E as the submitted def06-2026-12-28 directory and W as the submitted w07-followup-2026-12-28 directory. Use absolute values. Set a fresh DATA_DIR. Unset DATABASE_URL and PYTHONPATH. Set RELAY_TEST_POSTGRES_URL and MILESTONE_POSTGRES_URL explicitly to the disposable instance on 55433 only. Remove that container after the checks. Use a new variants directory for each replay.
3. Run these commands separately. The two extra runs return 1 on the reviewed trees. The full serial mutant replay took over five minutes and had user approval. Respect the repository time limit for future runs.

```bash
bash out/tests.sh
"$PY" -u "$E/mutants/mutants.py" "$ROOT/head" "$ROOT/variants" "$PY" >out/replay.txt
"$PY" out/evidence.py >out/evidence.txt
bash out/extra.sh head
bash out/extra.sh red -k 'repeated_delegation or only_agent'
"$PY" out/summary.py head red >out/extra.txt
(cd base && "$PY" "$W/def15/repair_race.py") >out/repair.txt
bash out/checks.sh
```

4. For the browser replay use disposable Git repositories in prior and base, copied frontend dependencies, offline npm and an installed Chromium. The submitted script changes and restores the test and CSS in those copies only.

```bash
npm_config_offline=true "$PY" -u "$W/browser/check_width.py" "$ROOT/prior/frontend" "$ROOT/base/frontend"
```

The outputs exclude machine paths, database URLs, raw pytest logs and full XML. The two submitted READMEs and gate reports are unchanged.
