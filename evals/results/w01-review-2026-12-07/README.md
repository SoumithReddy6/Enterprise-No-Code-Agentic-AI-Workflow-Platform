# W01 independent reviewer evidence

Review range: `8d669b2..9d77f7f1192d5cd39e3c01ec653bec2e3d5ab5f4`.
Review executed on 2026-12-09. The requested review/evidence filenames retain 2026-12-07.

All application and test execution used a `git archive` scratch copy. Original Git objects were read for comparisons. The original checkout's source, tests, implementation evidence and Git state were not edited. The only intended original-checkout writes are this evidence folder and `docs/reviews/w01-review-2026-12-07.md`.

## Format-only check

- `ast-format.txt`: archived `scripts/check_format_is_behavior_free.py` run on `be35d7f..93ea379`; 365 Python files, zero differences.
- `format.txt`: final Ruff format check; 61 files formatted.
- `red-format.txt`: pre-format config commit fails; 60 files need formatting.
- `ast-tests.txt`: eight new tests pass. `red-parent-ast-tests.txt`: the same test file copied into an archive of `8d669b2` fails collection because the implementation module is absent.
- `mutant-run.txt` and `mutants/`: M00 passes, M01–M08 die at every planned test. The harness refuses missing tests and missing/ambiguous mutation points. Scratch mutation repositories only.

## Lint behavior

- `import-order.txt`: 47 files; zero non-import-code/import-name differences. Supplemented by code review, fresh imports and full tests, since sorting imports can change side effects even with equal names.
- `b023-ast.txt`, `12b-ast.txt`: zero AST differences for each comment-only commit.
- `alias-identities.txt`: UTC/timezone.utc and asyncio.TimeoutError/TimeoutError are identical objects.
- `lint.txt`: final clean; `red-lint.txt`: 137 pre-fix findings.
- `behavior-review.md`: all four B023 closure sites and each simplification inspected.

## Type behavior

- `exclude-summary.json` and `exclude-*.txt`: removing each of the 15 exclusions independently reproduces a no-untyped-call error.
- `mypy.txt`: zero issues in five files; `red-mypy.txt`: 430 errors after the format, before type fixes.
- `type-runtime-diff.txt`: annotation-stripped AST diff used to inspect non-annotation edits. This is an inspection aid, not an equivalence proof.
- `assert-inventory.json` and `behavior-review.md`: all 25 None assertions plus the policy's separate unreachable-loop assertion reviewed.
- `variadic-calls.txt`: all three platform call ASTs stay identical.
- `orm-arguments.txt`: all 68 ORM declarations retain their exact column argument ASTs.
- `schema-pre-orm.json`, `schema-head.json`: independent equal dumps, 22 tables / 115 columns; SQLite and PostgreSQL DDL, column attributes and defaults. `schema-controls.txt`: M00 equal; default, nullability and length mutations detected.
- `import-*.txt`: nine fresh-process core imports pass.
- `python312-syntax.json`: all 61 runtime files parse with the Python 3.12 grammar. This is not execution under Python 3.12. Actual runtime/tool versions are in `versions.txt`.

## Gates

- `backend-seeds-summary.json`: all five seeds give 2,202 passed, 3 skipped, 7 xfailed. Seed 0 includes coverage; seeds 1–4 do not. Full outputs are `backend-seed0-coverage-with-git.txt` and `backend-seed1.txt` through `backend-seed4.txt`.
- `readme.txt`: README test/scenario/job/stack claims pass the repository checker. `collection.txt`: 2,212 tests collected.
- `saved-gate-integrity.json`: the saved PostgreSQL request_enforcement report has 9/9 passed rows, empty metadata_diff and all 72 source hashes equal to the final archive. The saved deployed report has 40/40 passed rows at f5b243c, 271.85 seconds, with no runtime/test/script diff between that commit and the reviewed head.

- Fresh deployed `--all` retry: **40/40 rows pass**, 282.41 seconds; `deployed/report.json` and `deployed-verified-summary.json` show no source changes and all 72 source hashes match the original reviewed head. Includes 35 scenario rows plus backend, frontend unit tests, typecheck, lint and build. `deployed-approved-console.txt` records the run.

## Coverage

Saved values and arithmetic match the implementation README and resume-evidence table. `saved-coverage-summary.json` records those values.

Fresh passing seed-0 run: 9,187/10,264 lines (89.5%), 3,263/3,936 branches (82.9%). Worker lines are 297/333 (89.2%) versus the saved 296/333 (88.9%); every other core numerator/denominator and every branch count matches. `coverage-line-delta.txt` identifies the one extra executed worker exception-handler line (533). `coverage-comparison.json` records each comparison. Snapshot variation is not treated as a false measurement in the saved report. The fresh run has 486 warnings versus 484 in the saved coverage run; plain suite runs have four warnings.

## Review setup failures retained

1. `backend-seed0-coverage.txt` and `coverage.json`: initial archive lacked `.git`. Thirty-five admission-evidence tests failed at `git rev-parse HEAD`; 2,167 passed. Creating a throwaway Git repository in the archive fixed the setup; `scratch-git-control.txt` gives 45/45 admission-evaluation tests passing, followed by the successful complete coverage run. No application change was made.
2. `deployed-console.txt`: sandbox denied the localhost fixture server's socket bind before any scenario. The user approved both local gates, including long runs; the retry uses localhost socket permission. This initial failure is not a product finding.

## Reproduction scripts

- `run_short_probes.py`: parent/red checks, AST mutants, DDL controls and fresh imports.
- `run_gates.py`: sequential seeds 1–4 and initial sandboxed deployed attempt.
- `run_deployed.py`: localhost-permitted deployed retry.
- `check_excludes.py`: independent removal check for every configured untyped-call exclusion.
- `locations.json`: ephemeral scratch location; scripts derive the original checkout from their own path.

## Not claimed

- Hosted CI: not run, not verified. The commits have not been pushed.
- Fresh PostgreSQL execution: not run. Saved 9/9 report, source hashes and metadata parity inspected; independent offline DDL comparison rerun.
- Browser tests, live providers, network downloads, dependency audit, or API key use: not run.
- Coverage of API/worker subprocesses: not measured.
- Complete retargeting/validation of historical documentation line citations: not performed; their staleness is disclosed by the implementation.
- Earlier user-conversation provenance: not authenticated; recorded decisions checked for consistency with the final config/diff.
