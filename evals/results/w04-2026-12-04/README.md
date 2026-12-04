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
| `docs/status-report.md` | 9 named PostgreSQL checks; the gate trigger; the Part 3 review is pending |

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
| M02 | `rows = checked_rows(...)` → `rows = []` (A6.1 Part 3 mutant G7) | `postgres-repeat-sigkill` | **Killed** (33.1 s): row 0 is overwritten with `draft 2`, so "row 0 was reused" fails |

Files: `mutants/summary.json`, `mutants/console.txt`, `mutants/results/<id>/` (row results,
the lab and check logs; synthetic data only).

## Gates

| Gate | Result |
|---|---|
| `python -m scripts.check_readme_claims` | passed (README claims match) |
| Workflow YAML | both files parse; triggers `push`, `pull_request`, `workflow_dispatch` |
| Backend suite, deployed `--all` gate, frontend | not run: no source, test or frontend file changed |
| GitHub CI on the branch (six jobs) | **not run yet** (needs the push) |
| CI mutant runs on a scratch branch | **not run yet** (needs the push) |

## Not claimed

- Six green jobs on GitHub, and the two CI mutant runs: they need the push. The card's "Done
  when" is open until they are recorded in the pull request text.
- CI wall time for each job, before and after: needs the GitHub API (network). Not yet in
  `docs/status-report.md`.
- The A6.1 Part 3 review: pending Codex (`24e659c`).
- `sqlite-repeat-sigkill` and the other SQLite crash twins are still not in CI (out of the card).
- `docs/resume-evidence.md`: unchanged; no new verified number.
