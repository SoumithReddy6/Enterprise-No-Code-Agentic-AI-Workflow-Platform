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

3 of 3 killed, both controls pass (`mutants/summary.json`). Superseded: the driver that produced
this table did not check the pytest exit code and counted skipped cases as passed (review R1);
see "Review fixes R1 and R2" below for the re-run with the fixed driver.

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

## Review fixes R1 and R2 (on top of `5fb020f`)

Review: `docs/reviews/orjson-review-2026-12-20-review.md` (Codex; both findings reproduced by
the coordinator). Reviewer evidence: `evals/results/orjson-review-2026-12-20-review/` (not
edited).

- **R1.** `mutants/mutants.py` now checks, for every run: exactly 55 JUnit cases, with full case
  IDs equal to those collected from the unmutated tree (no repeated, missing or unexpected case;
  full IDs since the re-check fix below, only leaf names at `d661463`); no skipped or errored case; a control exits 0 with every case passed; a mutant exits 1 and fails exactly its
  planned tests. Any violation marks the row INVALID, and the driver exits 1 at the end.
- **R2.** `backend/tests/test_pip_audit_gate.py`:
  1. `test_backend_requirements_do_not_pin_orjson` parses every line of
     `backend/requirements.txt` with `packaging.requirements.Requirement` (comments stripped; an
     invalid line or a repeated name fails), so `orjson` with any specifier fails.
  2. New `test_langsmith_and_langgraph_sdk_pins_are_releases_without_orjson`: each is one exact
     pin, and `packaging.version` gives `langsmith` >= 0.16.11 and `langgraph-sdk` >= 0.4.16.
  3. New `test_installed_environment_has_no_orjson`: `importlib.metadata.distribution('orjson')`
     raises `PackageNotFoundError`, and `importlib.util.find_spec('orjson')` is `None`.

### Red on `5fb020f` (`red-r2-5fb020f.txt`)

Scratch copies of `5fb020f`; `.venv` (which still holds orjson 3.12.0) used read-only with no
bytecode and no cache.

| Tree | Test file | Interpreter | Result |
|---|---|---|---|
| (a) `orjson>=3.12.0` appended | at `5fb020f` | scratch venv | 53 passed, exit 0 (the R2 gap) |
| (a) same | new | scratch venv | 1 failed: `test_backend_requirements_do_not_pin_orjson` (`'orjson' not in ...`), exit 1 |
| (b) `langsmith==0.12.2`, `langgraph-sdk==0.4.6`, no orjson line | at `5fb020f` | scratch venv | 53 passed, exit 0 (the R2 gap) |
| (b) same | new | scratch venv | 1 failed: the pin test (`Version('0.12.2') >= Version('0.16.11')`), exit 1 |
| (c) `5fb020f` unchanged | new | `.venv` (orjson installed) | 1 failed: `test_installed_environment_has_no_orjson` (`DID NOT RAISE PackageNotFoundError`), exit 1 |
| control: `5fb020f` unchanged | new | scratch venv | 55 passed, exit 0 |

On the unchanged `5fb020f` tree with the scratch venv the three tests pass: the defect was in the
oracle, not in the tree, so red applies only to the mutated trees and to an environment with orjson.

### Mutants, fixed driver (`mutants/r1-r2/`)

Throwaway repositories of `git archive 5fb020f` plus the new test file. 55 cases in every run.

| Id | Mutation | Exit | Result | Failed (exactly the planned tests) |
|---|---|---|---|---|
| M00 | none (control) | 0 | passes, 55 passed | – |
| M01 | add `orjson==3.12.0` back | 1 | killed | `test_backend_requirements_do_not_pin_orjson` |
| M02 | restore the four entries | 1 | killed | `test_live_exceptions_file_holds_no_exception` |
| M03 | dropped: it restored the old upstream pins and the old direct pin together; the direct pin is M01 and the upstream pins alone are M06 | – | – | – |
| M04 | a commented `# orjson==3.12.0` line (control) | 0 | passes, 55 passed | – |
| M05 | append `orjson>=3.12.0` (R2) | 1 | killed | `test_backend_requirements_do_not_pin_orjson` |
| M06 | old `langsmith` / `langgraph-sdk` pins only, no orjson line (R2) | 1 | killed | `test_langsmith_and_langgraph_sdk_pins_are_releases_without_orjson` |
| M07 | an importable `orjson.py` at the repository root, no distribution | 1 | killed | `test_installed_environment_has_no_orjson` |
| M08 | an `orjson-3.12.0.dist-info` record at the repository root, no module | 1 | killed | `test_installed_environment_has_no_orjson` |

6 of 6 killed, 2 controls pass, driver exit 0 (`mutants/r1-r2/driver-output.txt`,
`summary.json`, one pytest log per row). M07 and M08 each break one of the two assertions of the
environment test.

### Adverse driver probes (`mutants/r1-r2/adverse/`)

`adverse/child_wrapper.py` stands in for the interpreter and injects one fault per run
(`skip_all_plugin.py` marks every case skipped). Every other row runs unchanged.

| Probe | Fault | Driver verdict | Driver exit |
|---|---|---|---|
| `skip-M00` | M00 with all 55 cases skipped (pytest exits 0) | M00 INVALID: "skipped cases [...]" | 1 |
| `exit1-M04` | M04 passes, then the child exits 1 | M04 INVALID: "pytest exit 1, expected 0 for a control" | 1 |
| `exit0-M05` | M05 fails its planned test, then the child exits 0 | M05 INVALID: "pytest exit 0, expected 1 for a mutant" | 1 |
| `deselect-M02` | M02 with one unrelated case deselected | M02 INVALID: "54 cases, expected exactly 55", "missing cases ['test_clean_report_passes']" | 1 |

In each probe only the faulted row is INVALID.

### R1 re-check fix: full case IDs (on top of `d661463`, `mutants/r1-recheck/`)

Re-check: `docs/reviews/orjson-review-2026-12-20-recheck.md` (Codex; confirmed by the coordinator).
Reviewer evidence: `evals/results/orjson-review-2026-12-20-recheck/` (not edited).

**Defect.** At `d661463` the driver compared only the last part of each case name, so a test in
another class with the same name counted as the expected test. The two sections above were
produced by that driver; the runs below replace them.

**Fix.** The driver uses the full pytest node ID (`path/to/module.py::Class::name[param]`) in the
collection, the JUnit results, the expected-set comparison and the planned failures. `junit_id()`
maps the JUnit `classname` and `name` to that form; a classname from another module stays
unmapped, so it cannot match. Before the mutants, the driver runs the unmutated tree once and stops
the run from passing unless both ID lists are equal: 55 collected, 55 in JUnit, equal
(`case-ids.json`, parametrized names included).

Source tree: `git archive d661463`; same scratch venv (new pins, no orjson).

| Run | Result | Driver exit |
|---|---|---|
| Normal | 6 of 6 mutants killed by exactly their planned tests; controls M00 and M04 pass; 55 cases in every run | 0 |
| `skip-M00` | M00 INVALID: skipped cases | 1 |
| `exit1-M04` | M04 INVALID: "pytest exit 1, expected 0 for a control" | 1 |
| `exit0-M05` | M05 INVALID: "pytest exit 0, expected 1 for a mutant" | 1 |
| `deselect-M02` | M02 INVALID: 54 cases, `test_clean_report_passes` missing | 1 |
| `same-leaf-M04` (new) | M04 INVALID: `...::test_clean_report_passes` missing, `...::TestReplacement::test_clean_report_passes` unexpected | 1 |
| `same-leaf-M04` with the driver of `d661463` (red) | M04 "passes", 6 of 6 kills reported: the defect | 0 |

`same-leaf-M04` replaces the module-level `test_clean_report_passes`, in the throwaway copy only,
with a class test of the same name that asserts `True` (55 cases, all passed). In each probe only
the faulted row is INVALID. Outputs: `mutants/r1-recheck/` and `mutants/r1-recheck/adverse/`.

Not claimed: the driver compares test identity, not test content. A test whose body is weakened but
keeps its full ID is not detected by the ID check. The backend suite was not run again: this fix
changes only the evidence driver, its probe and this README.

### Gates

| Gate | Result | File |
|---|---|---|
| Gate tests (scratch venv) | 55 passed | `gate-tests-r1r2.txt` |
| Backend suite, `PYTHONHASHSEED=0` | 2,277 passed, 3 skipped, 7 xfailed, exit 0 (141 s) | `suite-r1r2-seed0.txt` |
| Backend suite, `PYTHONHASHSEED=1` | 2,277 passed, 3 skipped, 7 xfailed, exit 0 (139 s) | `suite-r1r2-seed1.txt` |
| Backend suite, `PYTHONHASHSEED=2` | 2,277 passed, 3 skipped, 7 xfailed, exit 0 (141 s) | `suite-r1r2-seed2.txt` |
| Backend suite, `PYTHONHASHSEED=3` | 2,277 passed, 3 skipped, 7 xfailed, exit 0 (140 s) | `suite-r1r2-seed3.txt` |
| Backend suite, `PYTHONHASHSEED=4` | 2,277 passed, 3 skipped, 7 xfailed, exit 0 (140 s) | `suite-r1r2-seed4.txt` |
| `scripts.check_readme_claims` (README 2,285 → 2,287 collected, 2,275 → 2,277 passed) | "README claims match", exit 0 | `readme-claims-r1r2.txt` |

The suite ran in the scratch venv with the new pins (no orjson), not in `.venv`.

### Not claimed (R1/R2)

- That `.venv` passes: it still holds orjson 3.12.0, so `test_installed_environment_has_no_orjson`
  fails there until `.venv/bin/python -m pip install -r backend/requirements-dev.txt` and
  `.venv/bin/python -m pip uninstall orjson` are run. That is the user's step; `.venv` was not
  changed.
- That the pin test covers other upstream packages that could start to require orjson later; the
  environment test covers that case for the environment that runs the tests (CI's fresh install).
- That pip-audit's "no finding" holds across all advisory sources: the reviewer's OSV batch query
  lists GHSA-3fx2-cqw9-xr3c for `langgraph` 1.2.11 (not in PyPI's metadata for that release;
  the reviewer explains why it does not apply to Relay's SDK pin). Not re-checked here.
- Hosted CI, a Codex re-check, the deployed scenario gate, PostgreSQL and frontend checks: not run.
