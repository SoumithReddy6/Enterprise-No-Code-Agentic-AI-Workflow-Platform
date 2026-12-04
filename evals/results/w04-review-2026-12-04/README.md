# W04 independent review evidence — 2026-12-04

Reviewed range: `4c1644877239fa5c75128782389a698720304f1a..d78866e9214b6fa4fd7fe0ee08577ac955e0b988`.
Review: `docs/reviews/w04-review-2026-12-04.md`.

## Result

The CI wiring, scope and recorded local mutant kills hold. Two P2 findings concern the new local evidence runner:

1. It exits 0 for a surviving mutant and for a failed M00 control.
2. Its child-result handling ignores a real PostgreSQL integrity failure and an unexplained nonzero lab exit.

No product-runtime finding was reproduced. Hosted CI is **not run or verified**.

## Fresh real oracle runs

| Run | Result | Total seconds |
|---|---|---|
| M00 | 23 first-lab rows pass; `postgres-repeat-sigkill` passes | 132.425 |
| M01 | S16 fails, as planned; S03/S04 fail too; 20 other rows pass | 109.049 |
| M02 | `postgres-repeat-sigkill` fails because saved row 0 is overwritten | 35.292 |

`fresh-mutants/<id>/` retains the runner result, per-row reports, small oracle logs and process result. `fresh-mutants.json` collects the results. Each run used an unmodified copy of the two implementer scripts. Their original SHA-256 hashes are in `scratch.json`.

The runner archived a scratch repository made from the reviewed head, then committed each variant in its own throwaway repository. The hash in a process report is therefore a temporary commit, not the reviewed repository's commit. `static-checks.json` checks the committed evidence's source hashes against the supplied parent. M00 has no mismatch; M02 differs only in `backend/app/repeat.py`.

## Guard probes

`probe_guards.py` uses tiny throwaway repositories and controlled child results. It does not run a service or use a database. Its outputs are `guard-results.json` and `guard-console.txt`.

- Zero and two mutation targets are refused for M01 and M02.
- Empty lab rows, a missing S16, empty PostgreSQL rows, a wrong PostgreSQL row and a missing planned result are refused.
- Passing lab rows with child exit 17 are accepted.
- Passing PostgreSQL rows with report `passed: false`, a source-integrity failure and child exit 1 are accepted.
- A surviving mutant and a failed M00 write false outcome flags but both commands exit 0.

The negative child-result cases are fault injection, not observations of the normal M00 run. They test the wrapper's refusal behavior. The real integrity experiment below confirms the PostgreSQL case without stubbing its child result.

## Real PostgreSQL integrity experiment

`probe_pg_integrity.py` ran the real storage check against the disposable PostgreSQL on 55433. It created one unused marker source in scratch. It changed that file only after the API log existed, which is after the storage check captures source hashes. The marker is removed in `finally`.

Observed:

```json
{
  "child_exit": 1,
  "report_passed": false,
  "source_files_changed": ["scripts/w04_review_integrity_marker.py"],
  "row_results_returned_by_oracle": {"postgres-repeat-sigkill": "passed"},
  "errors_returned_by_oracle": {},
  "oracle_accepts_as_passed": true
}
```

This took 33.414 seconds. See `pg-integrity-real/`. A legitimate planned row failure, such as M02, must remain distinguishable from an integrity or infrastructure failure.

## Count and scope checks

- `static-checks.json`: exact range, changed paths, triggers, job names, PostgreSQL check names and committed source-hash checks.
- `readme-claims.txt`: the repository's README checker passes, including 2,204 backend tests and 34 scenarios.
- `readme-tests.txt`: six targeted backend tests pass.
- `frontend-unit.txt`: 132 unit tests pass.
- `browser-list.txt`: 68 tests listed in 11 files. They were **not executed**.
- `count-checks.json`: exit codes and durations for these four commands.
- `environment.json`: local versions and the explicit verification limits.

## Safe reproduction

Use the existing dependency environment. Do not install or download anything. The guard probe takes less than a minute. Prepare a new scratch directory from the repository root:

```bash
REPO="$PWD"
SCRATCH="$(mktemp -d -t relay-w04-recheck)"
mkdir "$SCRATCH/head" "$SCRATCH/runner"
git archive d78866e9214b6fa4fd7fe0ee08577ac955e0b988 | tar -x -C "$SCRATCH/head"
cp evals/results/w04-2026-12-04/mutants/mutants.py "$SCRATCH/runner/"
cp evals/results/w04-2026-12-04/mutants/first_lab.py "$SCRATCH/runner/"
cp evals/results/w04-review-2026-12-04/probe_guards.py "$SCRATCH/"
"$REPO/.venv/bin/python" "$SCRATCH/probe_guards.py" "$SCRATCH" "$SCRATCH/guard-output"
```

For the real oracle runs, first give `head/` its own throwaway git commit. Use a cached PostgreSQL 17 image and a disposable database on **55433**, as required by AGENTS.md. Do not use 55432. `run_mutant.py` reads only the synthetic compose database settings from the scratch copy. Run M00, M01 and M02 **one at a time**. Each supervisor has a 270-second process-group limit:

```bash
cp evals/results/w04-review-2026-12-04/run_mutant.py "$SCRATCH/"
"$REPO/.venv/bin/python" "$SCRATCH/run_mutant.py" "$SCRATCH" M00
"$REPO/.venv/bin/python" "$SCRATCH/run_mutant.py" "$SCRATCH" M01
"$REPO/.venv/bin/python" "$SCRATCH/run_mutant.py" "$SCRATCH" M02
```

For R2, with the same scratch setup and disposable PostgreSQL, copy `probe_pg_integrity.py` into scratch and run it with the scratch root as its argument. The observed run took about 34 seconds. The reviewer used an outer two-minute process-group limit.

## Preservation and not claimed

- Only the review file and this evidence directory were written in the original repository. The original evidence scripts and their `summary.json` were not executed in place or overwritten.
- `preservation-before.json` and `preservation-after.json` record the tracked-tree fingerprint, the index fingerprint, the original status, and allowed review additions. All original tracked files, HEAD, index and pre-existing untracked status are preserved.
- The cached Docker image was used with `--pull=never`. The review's named disposable container was stopped and removed. No user container, running Relay, `.data/`, external service or API key was used.
- No run exceeded five minutes. The full five-seed suite and full `--all` gate were not run. Frontend typecheck, lint, build and browser execution were not run.
- No push, GitHub query, hosted mutant branch or hosted CI result is claimed. The separate Part 3 implementation review was outside this range.
