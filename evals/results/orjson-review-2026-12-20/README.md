# orjson exception review: removed by replacement (2026-12-20)

Base: `e8db638` on `codex/retrieval-answerability-safety`. No card. The four orjson exceptions
(PYSEC-2026-4403 … 4406, reviewed 2026-12-11) expire on 2026-12-25; after that the pip-audit
gate fails CI. Previous evidence: `evals/results/orjson-exception-2026-12-11/`.

User decision (2026-12-20): option A. Network approved for read-only lookups (PyPI, OSV,
pip-audit), the wheel downloads, a scratch venv with the CI install set and the 10-minute
suite run.

## Lookups (2026-12-20, read-only)

| Question | Answer | File |
|---|---|---|
| Fixed orjson on PyPI? | No. Latest is 3.13.0 (2026-10-07). | `lookups/pypi-summary.json` |
| OSV records | Modified 2026-12-14. All four still list 3.12.0 and 3.13.0; none names a fixed release (4406 has a git `fixed` commit, then a later `introduced`; 3.13.0 stays affected). | `lookups/osv-*.json` |
| What langsmith needs | 0.12.2 (pinned): `orjson>=3.9.14`. 0.16.11 (2026-12-10) is the lowest release with `meteorjson>=3.13.0` instead; latest 0.18.0 is the same. | `lookups/pypi-summary.json` |
| What langgraph-sdk needs | 0.4.6 (pinned): `orjson>=3.11.5`. 0.4.16 (2026-12-10) is the lowest release with `meteorjson>=3.13.0` instead; latest 0.4.17 is the same. | `lookups/pypi-summary.json` |
| Do the other pins accept them? | Yes. `langgraph` 1.2.11: `langgraph-sdk>=0.4.2,<0.5.0`. `langchain-core` 1.6.2: `langsmith>=0.3.45,<1.0.0`. | (PyPI JSON, read in the session) |
| Other users of orjson | `mypy` 2.4.1, only through its `faster-cache` extra, which the dev requirements do not install. | (installed metadata) |
| Module names | `meteorjson` 3.13.0 installs only the `meteorjson` module. langsmith 0.16.11 does `from meteorjson import ...`; langgraph-sdk 0.4.16 does `import meteorjson as orjson`. No `orjson` module is needed. | `lookups/wheel-inspection.txt` |
| Published for CI? | `meteorjson` 3.13.0 has cp312 wheels for manylinux x86_64 and macOS (and an sdist). Checked with the PyPI file list before pinning. | (PyPI JSON) |
| meteorjson advisories | OSV query: none. | (OSV query, empty result) |

## Re-check of the 2026-12-11 reading (before the change)

- Relay never imports orjson: no match in `backend/app`, `scripts`, `backend/tests` (except the
  gate and its tests, which only name it).
- Loading path unchanged: `backend/requirements.txt` was last changed in `be35d7f`, before the
  12-11 review; after `import langgraph.graph` in `.venv`, `orjson`, `langgraph_sdk` and
  `langsmith` were in `sys.modules`; `langgraph/runtime.py` still imports
  `langgraph_sdk.auth.types`; `langsmith` tracing is still gated by the environment only.

## Change

| File | Change |
|---|---|
| `backend/requirements.txt` | `langgraph-sdk` 0.4.6 → 0.4.16, `langsmith` 0.12.2 → 0.16.11, `meteorjson==3.13.0` added, `orjson==3.12.0` removed |
| `backend/audit-exceptions.json` | The four entries deleted; `exceptions` is an empty list; policy text unchanged |
| `backend/tests/test_pip_audit_gate.py` | `test_live_exceptions_file_holds_exactly_the_four_reviewed_orjson_ids` replaced by `test_live_exceptions_file_holds_no_exception`; new `test_backend_requirements_do_not_pin_orjson` (53 tests in the file) |
| `docs/security-hardening.md` | Exception marked closed; how it was closed; residual risk of `meteorjson` |
| `docs/gap-audit.md` | Changelog line |
| `README.md` | Backend tests 2,284 → 2,285 collected, 2,274 → 2,275 passed |

The changed live-file test is an existing test, but it only pinned the four entries that this
change removes; it is replaced, not weakened. No runtime code changed (`backend/app` is not in
the diff).

## Red on the parent

`red-e8db638.txt`: the new test file in a `git archive e8db638` copy. Both new tests fail for the
stated reason: the live file holds 4 entries (`assert entries == []`), and
`backend/requirements.txt` pins `orjson`.

## Gate, real run (scratch venv, CI install set)

Scratch venv: Python 3.14, `pip install -r backend/requirements-dev.txt pip-audit==2.10.1` with
the new pins; `pip check` reports no broken requirements; `orjson` is not installed
(`real-run/venv-freeze.txt`). After `import langgraph.graph`: `meteorjson`, `langgraph_sdk`,
`langsmith` loaded, `orjson` not loaded.

| Step | Result | File |
|---|---|---|
| Red: gate with the four entries still listed | FAILED, exit 1: 4 stale exceptions ("pip-audit no longer reports it. Delete the entry.") | `real-run/gate-red-stale.txt` |
| Raw pip-audit report | 106 dependencies, 0 vulnerabilities, 0 skipped | `real-run/audit-after.json` |
| Green: gate after the deletion | "passed, no known vulnerabilities", exit 0 | `real-run/gate-green.txt` |
| Expiry, offline: the 12-11 CI report through `evaluate()` with the old exceptions | 2026-12-25: passes as accepted residual risk; 2026-12-26: FAILED, 4 expired. This is what CI would do from 2026-12-26 without this change. | `real-run/expiry-offline.txt` |

## Mutants

`mutants/mutants.py`, in throwaway repositories (`git archive e8db638` plus the changed files,
committed there). Oracle: `backend/tests/test_pip_audit_gate.py` via JUnit XML. The run stops
when no test ran or when a planned test is missing from the results.

| Id | Mutation | Result | Planned tests that failed |
|---|---|---|---|
| M00 | none (control) | passes, 53 ran | – |
| M01 | add `orjson==3.12.0` back | killed | 1 of 1 |
| M02 | restore the four entries | killed | 1 of 1 |
| M03 | restore the old langsmith / langgraph-sdk / orjson pins | killed | 1 of 1 |
| M04 | a commented `# orjson==3.12.0` line (control: must pass) | passes | – |

3 of 3 killed, both controls pass (`mutants/summary.json`).

## Gates

| Gate | Result | File |
|---|---|---|
| Gate tests | 53 passed | `gate-tests.txt` |
| Backend suite, first run, `PYTHONHASHSEED=0` | 1 failed (README count 2,284, repository 2,285: the README was not yet updated), 2,274 passed; run stopped | `suite-seed0-before-readme.txt` |
| Backend suite, `PYTHONHASHSEED=0` | 2,275 passed, 3 skipped, 7 xfailed, exit 0 (139 s) | `suite-seed0.txt` |
| Backend suite, `PYTHONHASHSEED=1` | 2,275 passed, 3 skipped, 7 xfailed, exit 0 (140 s) | `suite-seed1.txt` |
| Backend suite, `PYTHONHASHSEED=2` | 2,275 passed, 3 skipped, 7 xfailed, exit 0 (140 s) | `suite-seed2.txt` |
| Backend suite, `PYTHONHASHSEED=3` | 2,275 passed, 3 skipped, 7 xfailed, exit 0 (139 s) | `suite-seed3.txt` |
| Backend suite, `PYTHONHASHSEED=4` | 2,275 passed, 3 skipped, 7 xfailed, exit 0 (139 s) | `suite-seed4.txt` |
| `scripts.check_readme_claims` | "README claims match", exit 0 | `readme-claims.txt` |

The suite ran in the scratch venv (new pins), not in `.venv`, which still holds the old pins.
Scratch paths in the copied outputs are replaced with `<scratch>`.

## Not claimed

- That `meteorjson` is free of the four bugs or of others. It is a fork first published on
  2026-12-09 (classifier "Development Status :: 3 - Alpha"). No OSV record is no evidence of
  safety; no fuzz or exploit test was run.
- That langsmith 0.12.2 → 0.16.11 changes nothing Relay relies on. The suite passes at five
  seeds, but tracing is off in the tests, so the trace-serialization path is not exercised.
- That the scratch venv is the hosted CI set: it was resolved on macOS with Python 3.14, not on
  ubuntu with Python 3.12. The wheel for the CI platform was checked in the PyPI file list only.
- That `.venv` was upgraded: it was not touched (`pip install -r backend/requirements.txt` there
  is the user's step).
- The deployed scenario gate, PostgreSQL checks and frontend checks: not run. The change is a
  dependency swap of libraries that Relay code does not call; no runtime, storage or frontend
  file changed.
- A hosted CI run with this change.
- A Codex review of this change.
