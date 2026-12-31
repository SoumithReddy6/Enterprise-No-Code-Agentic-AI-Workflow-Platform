# DEF-06 review fix: R1 (with DEF-18), R2 and R3 (2026-12-28)

Review: `docs/reviews/def06-review-2026-12-28.md` (Codex, verdict: block). Parent of this fix: `6675090`. The runs used
clean scratch copies on one laptop (Apple M5), with PostgreSQL 17 in a throwaway container on port 55433.

## What changed

| Finding | File | Change |
|---|---|---|
| R1, DEF-18 | `backend/app/agent_runtime.py` | New `saved_by_this_call`. `_execute_agent` uses a saved frame only when this call saved it. Otherwise it starts from the beginning, and it does not take the memory entries of the frame |
| R2 | `backend/app/execution_policy.py` | `invoke_attached`, the shared path of a For each body, an attached tool and a specialist, refuses the key `_memory` from a node that is not an Agent. The error text is the one that a flow step gives |
| R3 | `docs/defects.md`, `../README.md` | The three statements are corrected, each with its date |

No schema change. The form of a frame does not change. No new or changed route, no frontend change.

## R1 and DEF-18: which call saved the frame

A frame has the key `<checkpoint owner>:<depth>:<node>`. Two delegations of one caller to one specialist have the same
key. The frame also has the `invocation` of the saved step. For a specialist, this value starts with the invocation of
the delegation, and that has the step of the caller in it. So it is different for each delegation.

The check has two parts:

1. **The invocation.** The saved invocation must be the one that this call would give to the saved step. This is the
   coordinator's trial.
2. **The task (added to the trial).** The task of a specialist must be the same as in the frame. A caller that starts
   again uses the same invocations again, so part 1 alone cannot tell the two calls apart.

Part 2 is a precaution. A caller starts again in one process only when an Agent raises a retry error, and no Agent does
that today. The test makes this error with a fixture.

Equal memory entries are not removed. Two delegations with the same task give two entries, and a test holds this.

### The cases that the request names

| Case | Result | Test in `test_agent_frame_restore.py` |
|---|---|---|
| The next delegation, after an approval pause and after a settled write with a resume | It does its own task. Three writes sent, one entry for each delegation | `test_def18_the_next_delegation_does_its_own_task[first succeeds]` |
| The same, when the middle Agent failed first | The entry of the failed delegation does not come back | `…[first fails]` |
| Three Agent levels | Correct when the middle Agent delegates two times, and when the first Agent does | `test_def18_three_agent_levels` |
| A For each item | Correct for each item | `test_def18_a_for_each_item` |
| A root Agent | Its frame still matches (`<owner>:<step>:<target>`). Each test here has one, because the first Agent continues from its own frame | all |
| A real resume of the delegation in progress, two and three levels | No Agent starts again, and the settled write is not sent again | `test_the_delegation_in_progress_continues_and_sends_nothing_again` |
| A Repeat | It saves no frame today, because it refuses writes and memory Agents. The test gives a frame directly to the Agent and checks the call form that a Repeat uses (`child_base`) | `test_a_repeat_iteration_matches_its_own_child_calls` |
| A paused run of a release before DEF-06 | The frame has no `memory_entries`. It matches, and the run continues | `test_a_paused_run_of_a_release_before_def06_continues` |
| A paused run of a release before `b2a7101` (2026-09-27) | The frame of a specialist does not match (see below). Nothing is sent again | `test_a_frame_with_a_counter_invocation_sends_nothing_again` |

### An older frame that does not match

Before `b2a7101`, an invocation had an action counter (`<owner>:<counter>:<target>`). For a specialist, this is not the
form that the check expects, so its frame is not used. This cannot cause a second send:

1. Each run of such a release is older than the accounting contract (`f3afb25`, 2026-10-31).
2. For a run without this contract, Relay refuses each model request, and it refuses an approved write that did not start.
3. A specialist that starts from the beginning needs a model request before it can ask for a write.

The test has the state "tokens left" and the state "no tokens left". Mutant M13 removes the refusal of the model request,
and the test fails. So the test sees the rule that prevents the second send.

Each release that saved frames (since `021517e`, 2026-09-21) has the two fields that the check reads.

## Tests first (`tests-first/`)

`test_agent_frame_restore.py` is new and has 43 cases. `test_agent_memory_commit.py` has 8 more cases, for R2 (now 44).
All cases run on SQLite and on PostgreSQL, except the one Repeat case, which needs no database.

| Commit | Tests | Result |
|---|---|---|
| `6675090` (HEAD before the fix) | both files | 31 failed, 56 passed |
| `a4a28e4` (before DEF-06) | the DEF-18 cases and the two equal tasks | 24 failed of 24 |
| With the fix | both files | 87 passed |

- On `6675090`, 24 of the 31 failures are R1 with DEF-18: the second task is skipped, its write is not sent, and the run
  ends with `success`. 2 are the retried caller: its new first task is skipped. 4 are R2: the run accepts the entry of a
  Query node. 1 is the Repeat call form: the Agent uses a frame whose invocation has
  another form.
- On `a4a28e4` the second task is skipped too. The first entry is there one time and not two times. So the skipped task is
  older than DEF-06, and the double entry is new in DEF-06.
- The cases that pass on `6675090` protect behavior that must stay, for example the delegation in progress.

The reviewer's probes (`extra_probes.py`, run from a copy; the reviewer's folder is not changed):

| Commit | Result |
|---|---|
| `6675090` | 10 failed, 24 passed (the same as in the review) |
| With the fix | 34 passed |

## Mutants (`mutants/`)

**13 of 13 mutants are killed**, each by its planned tests. The two controls pass. Each row ran the same 87 cases, alone,
with no skip.

| Mutant | What it breaks |
|---|---|
| M01 (asked) | The frame check is removed |
| M02 (asked) | A frame is never restored |
| M03, M04 | One of the two parts of the check is removed |
| M05 | The step of the first Agent is not compared (three levels) |
| M06 (asked) | The Agent-only check is removed |
| M07 | The Agent-only check refuses an Agent too |
| M08 | The call form of a Repeat is not used |
| M09 | The frame is not used, but its memory entries come back |
| M10, M11, M12 | The frame mutants of the first commit, again on the final code |
| M13 | A run without the accounting contract can call the model |

- M08 did not start in its first run: its text occurred two times in the file. I corrected the plan, not the code.
- M13 came after the first rows. `summary.json` joins the three runs. The source and the tests are the same in all of them.
- The other mutants of the first commit (M01 to M09 and M13 to M23 there) did not run again.

## Gates

All ran alone, one after the other, on a clean committed copy of the final source and test files (`suite/serial.sh`,
`suite/serial-order.txt`). The static checks ran in the repository, after the other gates.

| Gate | Result | File |
|---|---|---|
| Backend suite with PostgreSQL, `PYTHONHASHSEED` 0 to 4 | Seeds 0, 1, 2, 4: 2,781 passed, 2 xfailed. **Seed 3: 1 failed in the first run**; 2,781 passed, 2 xfailed in the second run | `suite/seed-0.txt` … `seed-4.txt`, `suite/seed-3-repeat.txt` |
| The outcome of each case against seed 0 | the same 2,783 cases; the same outcome in each, except the one failure of the first seed 3 run | `suite/compare.txt` |
| Backend suite without PostgreSQL, seed 0 | 2,508 passed, 273 skipped, 2 xfailed; the 273 are the PostgreSQL cases | `suite/seed-0-no-postgres.txt` |
| `request_enforcement` on SQLite and PostgreSQL | 8 of 8 pass | `storage/request-enforcement.txt` |
| `scripts.check_postgres` | pass | `storage/check-postgres.txt` |
| Deployed scenario gate, `--all` | 40 of 40 pass, no source file changed during the run | `gate/console.txt`, `gate/report.json` |
| ruff format, ruff check, mypy, README claims | pass | `suite/static.txt` |

The 2 xfails are DEF-08 and DEF-10.

**The failure at seed 3 (corrected 2026-12-29, re-check R6).** `test_sandbox.py::test_a_healthy_sandbox_is_ok` got
`probe_timeout`. The probe has a limit of 3 seconds for three short shell scripts. The first text gave times for this
test: 3.006 s in this run, and 0.28 to 0.40 s at the other four seeds. The saved files do not contain these times, so
they cannot be checked. This fix does not change `sandbox.py` or its test. After the failure:

- The two "healthy sandbox" tests passed 20 of 20 times at seed 3, with the fix and on `6675090`. The slowest took 0.38 s
  (`suite/sandbox-20-at-seed-3.txt`).
- The full suite passed at seed 3 in a second run, alone.

The failure did not recur. Its cause is not known. These runs do not show that the seed or this fix has no part in it.
The test can fail again.

## Not claimed

- **CI does not run the new PostgreSQL cases.** The job `postgres-conformance` names two other test files. In CI, the
  SQLite cases run.
- A frame that is not used stays in the run document, and on the run page, until the checkpoint of its owner. This is as
  before.
- A run that already ended with a skipped task on an older version is not corrected, and Relay does not find such runs.
- When a delegation fails after its write, and the caller asks for the same task again, the new delegation sends its own
  write. This is the same as in a run with no stop.
- The retried caller is tested only with a fixture. A Repeat with a frame is tested only at the Agent, not in a run.
- The model and the receivers in these tests are fixtures. No load was measured.
- `scripts.check_milestone_storage` and the frontend checks did not run again: the storage code, the frontend and the API
  contract files did not change in this fix.
