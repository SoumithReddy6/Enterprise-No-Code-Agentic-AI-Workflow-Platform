# W04: CI completeness (2026-12-04)

Card: `docs/tasks/04-W04-ci-completeness.md`. Spec: `docs/gap-audit.md` §2.1 and W04.
Parent commit: `4c16448`.

## Change

| File | Change |
|---|---|
| `.github/workflows/production-scenarios.yml` | Triggers `push` and `pull_request` added; `workflow_dispatch` kept |
| `.github/workflows/ci.yml` | `postgres-repeat-sigkill` added to the `check_milestone_storage --checks` list of `postgres-conformance` |
| `README.md` | Verification row and §5 rows: the gate runs in CI on each push and pull request; the PostgreSQL row names the Repeat SIGKILL. "five CI jobs" stays true for `ci.yml` (`check_readme_claims` counts `ci.yml` only) |
| `docs/gap-audit.md` | §2.1 rows, §11 row, changelog |
| `docs/status-report.md` | 9 named PostgreSQL checks; the gate trigger; the Part 3 review (`docs/reviews/a61-part3-review-2026-12-04.md`) |

No source or test code changed.

## User decisions (2026-12-04)

1. Part 3 review: the card asked the implementer to write `docs/reviews/a61-part3-review-<date>.md`.
   AGENTS.md lets only the reviewer write review files, and the implementation review of
   `24e659c` was never done (only the design review and its recheck, recorded inside
   `docs/superpowers/specs/2026-11-16-bounded-loops-scenarios-design.md`). Decision: Codex
   reviews `24e659c` and writes the file. This commit writes no review file.
2. Mutant proof: local scratch copies first (below); then the user pushes a scratch branch
   with each mutant, reads CI, and deletes the branch. The mutant commits are never merged.
3. Trigger: `push` on all branches plus `pull_request`, the same as `ci.yml` (the spec said
   push to `main`; the card said `push`).

## Card drift

The card cites `mark_write` at `worker.py:203`. At `4c16448` the call is at
`backend/app/worker.py:216`. The mutant targets the call by its exact text.

## Mutants (local, `mutants/`)

`mutants.py` applies one exact replacement to a fresh `git archive` of `4c16448`, committed in a
throwaway repository, one mutant at a time. Oracle `lab1` (`first_lab.py`): the first lab of the
deployed gate, which holds S16; every row recorded. Oracle `pg`:
`scripts.check_milestone_storage --checks postgres-repeat-sigkill` on a throwaway PostgreSQL 17
container on 55433. An oracle that does not run its planned row stops the run.

| Id | Mutant | Planned row | Result |
|---|---|---|---|
| M00 | none | — | Control passes: 23 of 23 lab rows, `postgres-repeat-sigkill` passed (33.1 s) |
| M01 | `self.store.mark_write(id,owner,marker)` → `pass` | S16 | **Killed.** S16 fails: after the kill the run never leaves `running` (no intent marker, so the uncertain write is not detected). S03 and S04 fail too. The other 20 rows pass |
| M02 | `rows = checked_rows(...)` → `rows = []` (A6.1 Part 3 mutant G7) | `postgres-repeat-sigkill` | **Killed** (33.0 s): row 0 is overwritten with `draft 2`, so "row 0 was reused" fails |

Files: `mutants/summary.json`, `mutants/console.txt`, `mutants/results/<id>/` (row results,
the lab and check logs; synthetic data only).

### Review fix (R1, R2), 2026-12-04

Review: `docs/reviews/w04-review-2026-12-04.md`. Both findings were in the runner, not in product
code or CI.

- R1: the runner exited 0 when M00 failed or a planned mutant survived. Now it writes the
  evidence, then exits 1 (`failed: [ids]`).
- R2: the oracles read only the rows. Now `lab1` refuses a child exit other than 0 (`first_lab.py`
  exits 0 whenever it wrote rows.json) and a `LAB` infrastructure row. `pg` refuses a missing
  report, a non-empty `source_files_changed`, and a report `passed` or child exit that disagrees
  with the rows (the checker exits 0 only when every row passed and no source changed). A planned
  row failure with `passed: false` and exit 1 (M02) is still a kill.

Guard tests, written first: `mutants/guards/test_runner_guards.py` (7, no database). They run a
copy of the runner's real `__main__`; only the two oracle child processes are fakes that write a
chosen rows.json or report.json and exit status.

| Test | On `d78866e` (`guards/red-d78866e.txt`) | Fixed (`guards/green.txt`) |
|---|---|---|
| passing control exits 0 | passed | passed |
| surviving mutant exits nonzero after the evidence | **failed**: exit 0 | passed |
| failed control exits nonzero after the evidence | **failed**: exit 0 | passed |
| passing row with a changed source is refused | **failed**: exit 0 | passed |
| unexplained child failure is refused (`lab1`, exit 17) | **failed**: exit 0 | passed |
| unexplained child failure is refused (`pg`, exit 17) | **failed**: exit 0 | passed |
| planned row failure with exit 1 is a kill (M02) | passed | passed |

The refusal tests also assert the refusal message, so a crash cannot pass as a refusal.

Re-run with the fixed runner at `d78866e` (product code equal to `4c16448`), one mutant at a
time, a new throwaway PostgreSQL 17 on 55433 (stopped afterwards): M00 control passes (23 of 23
lab rows; `postgres-repeat-sigkill` passed in 33.1 s, report `passed: true`, no changed source);
M01 killed (S16, also S03 and S04; 20 rows pass); M02 killed (`postgres-repeat-sigkill`, 33.0 s,
report `passed: false`, no changed source, exit 1). Runner exit 0. `mutants/results/` and
`mutants/console.txt` are from this run; the first run's files are in git at `d78866e`.

## Gates

| Gate | Result |
|---|---|
| `python -m scripts.check_readme_claims` | passed (README claims match) |
| Runner guard tests | 7 passed (5 failed on `d78866e` for the stated reason) |
| Workflow YAML | both files parse; triggers `push`, `pull_request`, `workflow_dispatch` |
| Backend suite, deployed `--all` gate, frontend | not run: no source, test or frontend file changed |
| GitHub CI on the branch (six jobs) | 6 of 6 passed at `834bba3` (see Hosted CI) |
| CI mutant runs on scratch branches | M01 failed at S16; M02 failed at `postgres-repeat-sigkill` (see Hosted CI) |

## Hosted CI (read by the coordinator with `gh`, 2026-12-04)

| Run | Commit | Result |
|---|---|---|
| `ci.yml` 47446159503 | `834bba3` (branch) | 5 of 5 passed |
| `production-scenarios` 47446159564 | `834bba3` | `isolated-deployment` passed. Six of six in all |
| `production-scenarios` 47446171742 | `89150ad`: M01, skip `mark_write` | **Failed at S16** ("Kill worker after receiver accepts a write"); S03 and S04 also failed |
| `ci.yml` 47446171537 | `89150ad` | Extra kills: `backend` 4 write-resume tests (`KeyError: 'write_nodes'`); `postgres-conformance` "uncertain" checks on SQLite and PostgreSQL |
| `ci.yml` 47446181693 | `845cac0`: M02, resume ignores saved Repeat rows | **`postgres-conformance` failed only at `postgres-repeat-sigkill`** (row 0 = "draft 2"); the other 8 checks passed. Extra kills: `backend` 14 `test_repeat.py` tests |
| `production-scenarios` 47446181787 | `845cac0` | Extra kill: failed at S28 |

The mutant branches are deleted; their commits were never merged. CI wall time per job, before
(`4c16448`, run 47380084443) and after (`834bba3`): `docs/status-report.md`.

## Not claimed

- `sqlite-repeat-sigkill` and the other SQLite crash twins are still not in CI (out of the card).
- The wall times are one run each, not averages. The `backend` change (8:55 → 11:56) is runner
  variance: W04 did not change that job.
- The A6.1 Part 3 review's runs are not re-verified here (`docs/reviews/a61-part3-review-2026-12-04.md`).
- `docs/resume-evidence.md`: only the CI job count changed (six jobs); no new number.
