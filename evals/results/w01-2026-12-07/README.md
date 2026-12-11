# W01: Python tooling baseline (2026-12-07)

Card: `docs/tasks/05-W01-python-tooling-baseline.md`. Spec: `docs/gap-audit.md` W01 (closes Q1, Q5).
Parent commit: `8d669b2`. Tools: ruff 0.17.6, mypy 2.4.1, pytest-cov 7.1.0, coverage 7.18.0
(pinned in `backend/requirements-dev.txt`). Local Python 3.14.6; CI and the mypy target are 3.12.

## User decisions (2026-12-07)

1. Ruff scope: `backend/app` only (61 files). The card's file list said `backend/app/*.py`; its
   verify command said `backend scripts`. Tests and scripts keep their layout, so the unchanged
   tests check the format commit.
2. Lint rules: the default rule set of ruff 0.17.6, except TRY004 and BLE001, whose fixes change
   behavior (exception types; deliberate broad `except` at boundaries). `fastapi.Depends` is
   marked immutable for B008. B023: prove each fix behavior-free or keep it with a `noqa` and a reason.
3. mypy: strict on `storage.py`, `worker.py`, `approvals.py`, `accounting_state.py`,
   `execution_policy.py`; other modules `ignore_errors`. Calls from the core into unannotated
   modules are allowed by `untyped_calls_exclude` (15 modules; each one is needed, checked by
   removing it).
4. `None` narrowing: `assert x is not None` (an `AssertionError` replaces an `AttributeError` on
   the same impossible path).
5. ORM columns of `storage.py` and `approvals.py`: `Mapped[...] = mapped_column(...)` with the same
   arguments, proven by a schema dump (below). Rejected: keep `Column` with `type: ignore`.
6. Commits: the user makes every commit. Commits 3–12 were built and tested in a scratch clone and
   applied by the user as patches; the user's tree after commit 12b equals the tested tree
   (`71da61cd`).

## Commits

| # | Commit | What | Proof |
|---|---|---|---|
| 1 | `be35d7f` | `pyproject.toml`, requirements split (runtime / dev), CI and setup docs install the dev file, AST script and 8 tests | Tests failed on `8d669b2` (`red-ast-script-tests.txt`: ImportError); 8 of 8 pass |
| 2 | `93ea379` | `ruff format backend/app` (60 files), nothing else | `ast-proof-93ea379.txt`: 365 Python files compared, 0 differences |
| 3 | `2916fdb` | Unused names (F401, F841, F541, RUF059, RUF100). Kept with a reason: the imports that register feature tables, the `compiler.MAX_NODE_RETRY_DELAY` re-export (read by `test_node_error_policy.py`) | Suite |
| 4 | `4e762f0` | Import order (I001), 47 files | `lint/import-order-proof.txt`: code without imports and imported names per scope equal (0 differences); control on commit 3 reports 10 |
| 5 | `e0af364` | UP017, UP041, UP035 | The aliases are the same objects at run time (`asyncio.TimeoutError is TimeoutError`, `datetime.UTC is timezone.utc`); `Callable` only in dataclass annotations |
| 6 | `8ee3c2a` | SIM102, SIM103, SIM117, C408, FURB136, RUF012. PLR1730 kept with a reason: `max()` would assign the ORM attribute on every event | Merged `if`s have no `else`; `ClassVar` on plain classes; suite |
| 7 | `e9bb621` | B023, 17 uses on 13 lines: all kept with `noqa`. Each closure runs only within its loop iteration (`execute_with_policy` awaits its callables and keeps none; `visit`, `emit`, `field` are called in the same iteration) | `lint/b023-comment-only-proof.txt`: 0 differences |
| 8–12 | `e89e99c` … `2a70032` | Types: accounting_state, execution_policy, storage, approvals, worker | mypy per commit below; schema dump; suite |
| 12b | `f5b243c` | One `noqa` comment on the table-registration import (commit 4 had joined two) | `lint/commit-12b-comment-only-proof.txt`: 0 differences |
| 13 | this commit | CI steps, evidence, docs | — |

Behavior notes on the type commits: `assert` narrowing (decision 4) is placed right after the
lookup in fenced functions (no code deletes run, job or approval rows, and a fenced job always has
its run); in `decide` and `expire_pending` it is placed where the old code first used the row, so
every earlier error path is unchanged. `registry` is imported for types only. `pause()` uses a
new local name for the checked snapshot. `worker.py` imports `PersistedNodeCancellation` from its
defining module. Three `*args` platform calls keep `type: ignore[call-arg]` with a reason, because
unpacking would change the exception a malformed call raises.

## Card checks (red before, green after)

| Check | Before | After |
|---|---|---|
| `ruff format --check backend/app` | exit 1 at `be35d7f`: 60 files would be reformatted (`red-ruff-format-check.txt`) | 61 files already formatted |
| `ruff check backend/app` | 137 findings at `93ea379` (`ruff-check-after-format.txt`); 120, 38, 30, 17 after commits 3–6 | 0 after commit 7 |
| `mypy` (strict, five files) | at `be35d7f` it stops at 2 syntax errors (`mypy-at-be35d7f.txt`); **430 errors** after the format (`mypy-after-format.txt`); 401, 361, 133, 51 after commits 8–11 | 0 after commit 12 |
| `pytest --cov=backend/app --cov-branch` | not configured | `coverage/summary.txt` (below) |

## Schema proof (commits 10 and 11, `ddl/`)

`ddl/dump_schema.py` writes, for every table: CREATE TABLE and CREATE INDEX for SQLite and
PostgreSQL, and per column the type, nullable, keys, index, unique, autoincrement, defaults
(a callable default by module, qualified name and bytecode digest) and constraints.
`schema-before.json` (commit 9 tree) and `schema-after.json` (commit 12 tree) are byte-equal:
22 tables, 115 columns. `ddl/controls.py`: M00 control gives the same dump; M01 (a default),
M02 (nullability), M03 (a length) are each detected (`controls-output.txt`).

## AST script mutants (`mutants/`)

`mutants.py` on `be35d7f`, oracle `backend/tests/test_check_format_is_behavior_free.py`: M00 control
passes; M01–M08 killed, each by its planned test (`mutants/results/summary.json`).

## Coverage (`coverage/`, tree after commit 12, seed 0)

| | Lines | Branches |
|---|---|---|
| `backend/app` total | 89.5% (9,186 / 10,264) | 82.9% (3,263 / 3,936) |
| `storage.py` | 94.3% (777 / 824) | 87.8% (244 / 278) |
| `worker.py` | 88.9% (296 / 333) | 89.8% (97 / 108) |
| `approvals.py` | 88.7% (283 / 319) | 71.7% (86 / 120) |
| `accounting_state.py` | 95.6% (87 / 91) | 87.5% (21 / 24) |
| `execution_policy.py` | 98.2% (160 / 163) | 90.9% (40 / 44) |

## Gates

| Gate | Result |
|---|---|
| Backend suite, `PYTHONHASHSEED` 0–4, at `f5b243c` | 2,202 passed, 3 skipped, 7 xfailed at each seed (`gate-backend-seeds.txt`) |
| Deployed scenario gate `--all` at `f5b243c` | 40 of 40 rows passed, `source_files_changed: []`, 272 s (`gate-deployed-report.json`) |
| `request_enforcement` on PostgreSQL (55433) | 9 of 9 rows passed at `f5b243c`, 28 s, throwaway `postgres:17-alpine` on 55433 (stopped after the run). The row "PostgreSQL migrations round trip and model parity" reports `metadata_diff: []`: the `Mapped[...]` models match the Alembic schema on PostgreSQL. `source_files_changed: []`. Report: `gate-request-enforcement-report.json` |
| `scripts.check_readme_claims` | passes (2,212 tests collected) |
| Frontend | not run: no frontend or API contract file changed |

## Not claimed

- Coverage is in-process only: the API and worker subprocesses that some tests start are not
  measured, so the real coverage of `worker.py` and the API is not known from this number.
- The runs with coverage print 484 warnings (ResourceWarning for unclosed SQLite connections);
  without coverage the suite prints 4. Not investigated.
- Lint and format cover `backend/app` only; `backend/tests`, `backend/migrations` and `scripts`
  are not formatted or linted. mypy is strict on five files only; the other 56 modules are
  analysed but their errors are not reported.
- 83 line-number citations in `docs/gap-audit.md` (50), `docs/resume-evidence.md` (17),
  `docs/status-report.md` (15) and `docs/design.md` (1) point at lines from before the format
  commit. They were not updated in this item.
- The hosted CI run of the new steps has not happened yet (the user pushes).
