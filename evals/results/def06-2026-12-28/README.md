# DEF-06: the memory entry of an Agent commits with the Agent's checkpoint (2026-12-28)

**Review.** Codex blocked the push of this commit (R1 to R3, `docs/reviews/def06-review-2026-12-28.md`). The fix and its
evidence are in [`review-fix/`](review-fix/README.md). The numbers below are for the first commit (`8739d5d`).

Card: `docs/tasks/09-DEF-06-fenced-memory-write.md`. Parent: `a4a28e4`. The runs used clean scratch copies
(`git archive` of the parent, and the same with the changed files), on one laptop (Apple M5), with PostgreSQL 17 in
a throwaway container on port 55433.

## What changed

| File | Change |
|---|---|
| `agent_memory.py` | `write_in(session, tenant, entries)` appends entries in the caller's transaction. `MEMORY_KEY` (`_memory`) is the reserved key; `split_entries` removes it from the outputs |
| `agent_runtime.py` | The Agent returns its entry beside its outputs. It does not call `memory_write`. It also returns the entries of its specialists, and saves them in its frame |
| `compiler.py` | The success event carries the entries. Only an Agent can return the key. The key goes out of the outputs before the checks and the checkpoint |
| `storage.py` | `Store.worker_event` writes the entries after the fence, as the last statements before the commit |
| `worker.py` | The `memory_write` action is removed |
| `iteration.py` (not in the card's file list) | The `loop_item` event carries the entries. The card's For each test needs this |
| `registry.py` (not in the card's file list) | `Context.unsaved_memory`: a specialist still reads the entries of the specialists that finished before it in the same run |

`grep -rn "memory_write" backend/app` returns nothing. No schema change, no new or changed route, no frontend change.

**Corrected 2026-12-28 (review R3).** The first text said "no API change". The run page (`GET /api/runs/{id}`) returns the
saved frames of a run, and a frame has a new field: `agent_frames.*.memory_entries`. While a caller waits for an approval
or for a resume, this field shows the entries that are not saved yet, with their input and answer. The reserved key
`_memory` is not in the page.

## Where the code of the card is now

The line numbers of the card are from an older commit. "Parent" is `a4a28e4`.

| Card | Function | Parent | With the change |
|---|---|---|---|
| `agent_runtime.py:486-489` | `_execute_agent`, the end | 888–889 | 904–905 |
| `compiler.py:769-812` | `compile_workflow`: the handler `invoke`, and the success event | 1073–1099, 1164–1238 | 1074–1101, 1166–1240 |
| `compiler.py:282-283,360-361` | `repeat_errors`, `branch_errors` (memory Agents refused) | 381–385, 492–496 | the same |
| `storage.py:703-738` (also I4) | `Store.worker_event` | 1499–1573 | 1499–1581 |
| `storage.py:688-691` (I1) | `Store._fence` | 1448–1464 | the same |
| `agent_memory.py:19-27` (cited in `docs/defects.md`) | `MemoryService.write` | 30–44 | 73–81; `write_in` 45–61 |
| `worker.py:219` | `platform_resolver`, `memory_write` action | 393–394 | removed |
| `worker.py:194-206` (I2) | the call of `Store.mark_write` | 364 | 364 |
| `storage.py:826-846` (I3) | `Store.settle_write` | 1694–1733 | 1702–1741 |
| `storage.py:625-638` (I5) | `Store._set_accounting` | 1204–1223 | the same |
| `approvals.py:148-149`, `worker.py:181-183` (I6) | digest checks; "The resumed action differs" | `approvals.py` 333, 335; `worker.py` 318 | the same |
| `storage.py:862-864` (I7) | `Store.check_resume_writes` | 1751–1753 | 1759–1761 |
| `approvals.py:59-96` (I8) | `pause` | 129–212 | the same |

The card names `test_memory_stays_bounded_and_workspace_scoped`. Its real name is
`test_platform_integration.py::test_memory_is_workspace_scoped_and_bounded`. It is not changed and it passes.

## Decisions

1. **A specialist.** The card does not say where the entry of a memory specialist goes, and validation permits such a
   specialist outside branches and Repeats. A specialist has no checkpoint. From the goal of the card, its entry is
   written in the commit of the Agent that called it. The frame of that Agent (approval pause, settled write) keeps
   the entries of the specialists that finished, because they do not run again.
2. **A behavior change.** If the Agent that called the specialist fails, the entry of the specialist is not saved.
   Before, it stayed. A failed For each item saves no entry either. On a resume, a caller that starts from the beginning
   runs the specialist again. A caller that continues from its frame does not: the frame keeps the entry (precision
   added 2026-12-28, review R3).
3. **A row lock and not the global lock.** The card says that the row key and the fence are sufficient. The fence
   orders the writers of one run. Two runs with one memory key need one more thing, or one entry is lost: M06 below
   shows it. `write_in` locks the memory row (`FOR UPDATE`), and takes several keys in sorted order.
4. **Precision to `docs/defects.md`.** The old write did check the lease, but in an earlier transaction
   (`Store.run_tenant`). The write itself had no fence. This does not change the defect or the fix.

## Tests first (`tests-first/`)

`backend/tests/test_agent_memory_commit.py` has 36 cases: 18 on SQLite and the same 18 on PostgreSQL. The defect test
moved there without `xfail`. **Corrected 2026-12-28 (review R3):** the first text said "with no change to its body". The
setup is different: the workflow comes from the shared helper `memory_flow()`, with other edge IDs and shared imports. The
last 16 statements, with the fault and the assertions, are the same.

| Commit | Result |
|---|---|
| Parent `a4a28e4` with the new test file | 26 failed, 10 passed |
| With the change | 36 passed |

- 20 of the 26 fail because of the defect: two entries for one run, or an entry with no checkpoint, or an entry from
  a worker that lost the lease.
- **6 of the 26 are not evidence of the defect.** The two-run cases send the new event key, which the parent does not
  know. They protect the new code (M06 to M08).
- The 10 that pass on the parent protect behavior that must stay: the workspace of the run, the reserved key, a
  restored Agent, and the entries that later specialists read.

## Mutants (`mutants/`)

`mutants.py` makes each mutant in its own copy. The rows ran one at a time. A row counts only when the same 36 cases ran, with no skip. Two
controls (M00) pass. **23 of 23 mutants are killed**, each by its planned tests (`mutants/results.txt`,
`mutants/summary.json`).

| Mutants | What they break |
|---|---|
| M01 | The card's mutant "written in its own commit" (after the checkpoint) |
| M02, M03 | The card's mutant "written before the fence": in its own transaction, and in the same one |
| M04 | The entry goes to the wrong workspace |
| M05, M17, M19, M22 | The reserved key stays in an event or in a checkpoint |
| M06, M07, M08, M09 | No row lock; a plain insert; keys not sorted; the global lock in the fenced transaction |
| M10, M11, M12 | The frame of the calling Agent does not keep or does not restore the entries |
| M13, M14, M15 | A later specialist does not see the entries that are not saved yet |
| M16, M18, M21 | The entries of a specialist, a step or an item are dropped |
| M20 | Each node type can return the key |
| M23 | The entries stay when the Agent fails |

The first runs were not correct, and I changed the tests and the plan, not the product code:

- **M06 survived.** The test stopped the first run after its `UPDATE`, where the insert of the second run waits
  already. The test now stops the first run between its read and its write.
- **M17 and M22 survived.** The check "the key is never saved" read `str(row)`. SQLAlchemy leaves out the middle of a
  long value there, so the check could not see the key. It now reads the full values.
- **M02 had a planned test that could not fail** for this mutant. The plan now names the commit test and the lease test.

## Gates

| Gate | Result | File |
|---|---|---|
| Backend suite with PostgreSQL, `PYTHONHASHSEED` 0 to 4 | 2,730 passed, 2 xfailed at each seed | `suite/seed-0.txt` … `seed-4.txt` |
| The outcome of each case, seeds 1 to 4 against seed 0 | the same 2,732 cases, the same outcome in each | `suite/compare.txt` |
| Backend suite without PostgreSQL, seed 0 | 2,482 passed, 248 skipped, 2 xfailed; the 248 are the PostgreSQL cases | `suite/seed-0-no-postgres.txt` |
| ruff format, ruff check, mypy, README claims | pass | `suite/static.txt` |
| `request_enforcement` on SQLite and PostgreSQL | 8 of 8 pass | `storage/request-enforcement.txt` |
| `scripts.check_postgres` | pass | `storage/check-postgres.txt` |
| `scripts.check_milestone_storage`, the 12 checks of the CI job | 12 of 12 pass | `storage/checks.txt` |
| Deployed scenario gate, `--all` | 40 of 40 pass | `gate/console.txt`, `gate/report.json` |

The 2 remaining xfails are DEF-08 and DEF-10. No test failed in a seed run and none was repeated for a failure.

**One heavy job at a time.** My first runs broke this rule of `AGENTS.md`: six mutant rows at the same time, the red run
beside the green run, and seeds 1 to 4, the run without PostgreSQL and the storage checks in parts at the same time.
They had the same outcomes, but they are not the evidence here. I ran each of them again alone, one after the other, on
a clean copy of the final files (`suite/serial.sh`, `suite/serial-order.txt`). Seed 0 and the deployed gate are not
repeated: no other heavy job ran beside them (the short lint, type and README checks ran during the gate). Their backend and script files are the same as in the final copy.

## Not claimed

- **CI does not run the new PostgreSQL cases.** The job `postgres-conformance` gives a PostgreSQL URL to
  `test_parallel_accounting.py` and `test_claim_rules.py` only. In CI, the 18 SQLite cases run. The row lock (M06, M07)
  and the key order (M08) are checked on this laptop only. `ci.yml` is not in the card, so it is not changed.
- No load was measured. `write_in` adds up to three statements for each memory key, only for a run with a memory
  Agent. Two runs with one key now wait for each other for the end of one commit.
- S10 (`docs/gap-audit.md`) stays open: memory is still one row for each workspace and key, and the approval rate limit is
  still for the whole workspace. Only the global lock of all workspaces is gone from the runs.
- `MemoryService.write` still has its own transaction and the global lock. Only tests and `scripts/check_postgres.py`
  use it.
- Entries that an old version wrote two times are not corrected.
- Frontend tests were not run: no frontend file and no API contract file changed.
