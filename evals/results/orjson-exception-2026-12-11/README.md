# orjson exception and pip-audit gate (2026-12-11)

Base: `47fad6e` on `codex/retrieval-answerability-safety`. No card. User decision (2026-12-11): a
dated exception for exactly PYSEC-2026-4403, -4404, -4405 and -4406 in `orjson` 3.12.0, expiring
2026-12-25, until a fixed orjson ships.

Trigger: CI job `backend` failed at `python -m pip_audit` on PR #17 (runs 48835655212 and
48835671295). These runs were not re-read in this session; the IDs and the run numbers are from
the task statement.

## Change

| File | Change |
|---|---|
| `scripts/pip_audit_gate.py` | New gate: runs pip-audit once (`--format json --aliases`, no `--ignore-vuln`) and decides from the full report |
| `backend/audit-exceptions.json` | New: the four orjson entries (id, package, reason, reviewed, expires) |
| `backend/tests/test_pip_audit_gate.py` | New: 42 tests, fake pip-audit results and an injected date |
| `.github/workflows/ci.yml` | `python -m pip_audit` → `python -m scripts.pip_audit_gate` |
| `docs/security-hardening.md` | The gate, the exception, its expiry, the removal rule, the reachability reading |
| `docs/gap-audit.md` | Changelog line |
| `README.md` | Backend test counts 2,212 → 2,254 collected, 2,202 → 2,244 passed |

No runtime code changed (`backend/app` is not in the diff).

### Design note: no `--ignore-vuln`

The task said to run pip-audit "with `--ignore-vuln` only for unexpired entries". The gate
instead runs pip-audit with no ignore flag and applies the exceptions to the full JSON report.
Reason: pip-audit drops ignored findings from its report, so with `--ignore-vuln` the gate
could not see a stale entry or a published fix for a listed finding. The effect on unexpired
entries is the same (they pass); an expired entry fails the gate outright instead of only
losing its ignore. The frontend gate (`frontend/scripts/audit-gate.mjs`) works the same way: it
reads the full `npm audit` report.

## Red on the parent

`red-47fad6e.txt`: the new test file in a `git archive 47fad6e` copy fails at collection with
`ImportError: cannot import name 'pip_audit_gate' from 'scripts'`. Reason: the gate does not
exist on the parent, so nothing can accept a reviewed exception, and CI can only run the plain
`pip_audit`, which fails on the four orjson findings.

## Tests (42)

Unlisted finding fails; no exceptions at all fails; listed and unexpired passes as accepted
residual risk; clean report passes; expired fails (injected date 2026-12-26); holds on its expiry
day (2026-12-25); stale entry fails and is listed; same id in another package fails; published
fix fails; one unlisted among four listed fails; 19 malformed-file cases (including wildcard,
prefix and empty id, unknown key, bad date, review in the future, duplicate id); 8 untrusted
pip-audit results (no output, not JSON, bad shape, exit 0 with a finding, exit 1 with none, exit
2); skipped dependency is listed; `main` runs pip-audit once with no ignore flag, uses the
injected date, and fails when pip-audit cannot start; the live exceptions file holds exactly the
four IDs, reviewed 2026-12-11, expiring 2026-12-25.

## Mutants

`mutants/mutants.py`, in a throwaway repository (`git archive 47fad6e` plus the changed files,
committed there). Oracle: `backend/tests/test_pip_audit_gate.py` via JUnit XML. The run stops
when no test ran, and every planned test must be among the results.

| Id | Mutation | Result | Planned tests that failed |
|---|---|---|---|
| M00 | none (control) | passes, 42 ran | – |
| M01 | ignore the expiry check | killed | 2 of 2 |
| M02 | expire one day early (`>=`) | killed | 1 of 1 |
| M03 | accept an unlisted id | killed | 2 of 2 |
| M04 | ignore all findings | killed | 2 of 2 |
| M05 | match the id only, not the package | killed | 1 of 1 |
| M06 | ignore stale entries | killed | 1 of 1 |
| M07 | ignore a published fix | killed | 1 of 1 |
| M08 | accept any id text (blanket ignore) | killed | 3 of 3 |
| M09 | trust any pip-audit exit status | killed | 3 of 3 |
| M10 | do not report a malformed file | killed | 3 of 3 |
| M11 | allow unknown keys in an entry | killed | 1 of 1 |
| M12 | allow a review date in the future | killed | 1 of 1 |
| M13 | pass `--ignore-vuln` to pip-audit | killed | 1 of 1 |
| M14 | drop skipped dependencies from the output | killed | 1 of 1 |

14 of 14 killed; each planned test killed its mutant. Per-mutant results: `mutants/results/`,
`mutants/summary.json`.

## Gates

| Gate | Result | File |
|---|---|---|
| New tests | 42 passed | (included in the suite) |
| Backend suite, `PYTHONHASHSEED=0` | 2,244 passed, 3 skipped, 7 xfailed, exit 0 (131 s) | `suite-seed0.txt` |
| Backend suite, `PYTHONHASHSEED=1` | 2,244 passed, 3 skipped, 7 xfailed, exit 0 (128 s) | `suite-seed1.txt` |
| Backend suite, `PYTHONHASHSEED=2` | 2,244 passed, 3 skipped, 7 xfailed, exit 0 (129 s) | `suite-seed2.txt` |
| Backend suite, `PYTHONHASHSEED=3` | 2,244 passed, 3 skipped, 7 xfailed, exit 0 (129 s) | `suite-seed3.txt` |
| Backend suite, `PYTHONHASHSEED=4` | 2,244 passed, 3 skipped, 7 xfailed, exit 0 (130 s) | `suite-seed4.txt` |
| `scripts.check_readme_claims` | "README claims match", exit 0 | `readme-claims.txt` |
| Mutants | 14 of 14 killed, M00 passes | `mutants/` |
| Gate, local `.venv` (network, user approved) | FAILED: 65 findings in 6 packages; the 4 orjson accepted, 61 unaccepted in `aiohttp`, `filelock` 3.32.6, `msgpack` 1.2.2, `multidict`, `opentelemetry-api` | `real-run/gate-local-venv.txt` |
| Gate evaluator on the CI install set (network) | passed with accepted residual vulnerability: exactly the 4 orjson findings, no other finding | `real-run/gate.txt`, `real-run/audit.json`, `real-run/ci-set.txt` |

The local `.venv` holds packages that `backend/requirements*.txt` does not declare (none of the
five is pinned there), as `docs/security-hardening.md` warns. To audit what CI installs, the CI
set was resolved with `pip install --dry-run --ignore-installed --report` for
`-r backend/requirements-dev.txt pip-audit==2.10.1` (106 packages, macOS, Python 3.14), then
audited with `pip_audit -r ci-set.txt --no-deps --disable-pip --format json --aliases`, and the
report was passed to `evaluate()` with today 2026-12-11. In that set `filelock` is 4.5.1 and
`msgpack` 1.2.4, and `aiohttp`, `multidict` and `opentelemetry-api` are absent. A first attempt
listed `pip` twice; pip-audit refused the file and printed no report, and the gate failed closed
("printed no JSON report") as designed.

No runtime code changed, so the deployed scenario gate, PostgreSQL and frontend checks were not run.

## Reachability (a reading, not a test)

See `docs/security-hardening.md`, "Accepted residual vulnerability (Python)". In short: Relay
code never imports orjson; `langgraph/runtime.py` imports `langgraph_sdk`, whose package imports
orjson, so orjson is loaded in every backend process (one import check: after
`import langgraph.graph`, `orjson`, `langgraph_sdk` and `langsmith` are in `sys.modules`);
`langgraph_sdk` is the remote-server client, unused by Relay; `langsmith` uses orjson for trace
serialization, which is off unless `LANGSMITH_TRACING[_V2]` / `LANGCHAIN_TRACING[_V2]` is `true`
in the environment. Relay has no setting that turns tracing on and does not clear these
variables.

## Not claimed

- That the four advisories are not exploitable in Relay. The reachability section is a code
  reading; no exploit or fuzz test was run. The OSV records were read (copies in `real-run/osv-*.json`);
  the Trail of Bits post was read as a summary only.
- That orjson is unreachable: it is loaded in every backend process, and tracing would route
  workflow state through it if an operator sets the tracing variables.
- That a fixed orjson will ship before 2026-12-25. On 2026-12-11 OSV gave `last_affected` 3.13.0
  for all four (PYSEC-2026-4404 lists versions 3.12.0 and 3.13.0) and PyPI's latest was 3.13.0.
- That the CI install set is exactly the hosted one: it was resolved on macOS with Python 3.14, not
  on ubuntu with Python 3.12, and the resolver picked `pip` 26.3.1 where CI first pins 26.2.1.
- The local `.venv` findings (`aiohttp`, `filelock` 3.32.6, `msgpack` 1.2.2, `multidict`,
  `opentelemetry-api`): not declared, not in the CI set, not reviewed here.
- The deployed scenario gate, PostgreSQL checks and frontend checks: not run (no runtime, storage
  or frontend change).
- A hosted CI run with the gate.
- That the gate can take an exception for every finding. Entry ids must be PYSEC or GHSA ids,
  but the local `.venv` run shows pip-audit can report a finding whose primary id is a CVE id
  (for example in `filelock`). Such a finding fails the gate and cannot be excepted until the
  id rule is widened in a reviewed change.

## Review fixes R1 and R2 (on top of `9a16c95`)

Review: `docs/reviews/orjson-exception-review-2026-12-11.md` (Codex; both findings reproduced by
the coordinator). Reviewer evidence: `evals/results/orjson-exception-review-2026-12-11/` (not
edited).

- **R1.** Both files are now decoded with an `object_pairs_hook` that raises on a repeated
  member. A repeated member makes the exceptions file malformed ("repeated member 'expires'") or
  the report malformed ("report has a repeated member 'fix_versions'"), and the gate fails.
- **R2.** A record with `skip_reason` is skipped only when its keys are exactly `name` and
  `skip_reason` and the reason is nonempty text. Any other record with `skip_reason` is a
  malformed report ("malformed skipped record"), so its `vulns` are never dropped. Real skipped
  records are listed as before.

### Tests (10 new, 52 in the file)

| Test | Red on `9a16c95` |
|---|---|
| repeated `expires` (2026-12-25, then 2099-12-25), today 2026-12-26 | fails: `ok=True`, accepted until 2099-12-25 |
| repeated `fix_versions` (`["3.14.0"]`, then `[]`) | fails: `ok=True`, finding accepted |
| unlisted vuln in a record with `skip_reason` null | fails: `ok=True`, skipped `unreviewed-package: None` |
| same record with `skip_reason` "" | fails: `ok=True` |
| same record with a real reason beside `version` and `vulns` | fails: `ok=True` |
| name-only record with `skip_reason` null, "", " ", 5 (4 cases) | fails: `ok=True` |
| valid skipped record beside an accepted finding still passes | passes (control) |

Output: `red-r1-r2-9a16c95.txt` (9 failed, 43 passed). The name-only cases were added beyond the
requested list: without them a mutant that checks only the keys (M19) would survive.

### Mutants (`mutants-r1-r2/`)

Same harness as `mutants/`, in a throwaway repository of `9a16c95` plus the fix. Oracle: the
gate test file (52 tests each run); M00 control; the run stops when no test ran; every planned
test must be among the results.

| Id | Mutation | Result | Planned tests that failed |
|---|---|---|---|
| M00 | none (control) | passes, 52 ran | – |
| M15 | plain `json.loads` for the exceptions file | killed | 1 of 1 |
| M16 | plain `json.loads` for the report | killed | 1 of 1 |
| M17 | the hook keeps the last repeated member | killed | 2 of 2 |
| M18 | no skipped-record validation (the reviewed code) | killed | 3 of 3 |
| M19 | check the keys only, not the reason | killed | 4 of 4 |
| M20 | check the reason only, not the keys | killed | 1 of 1 |
| M21 | reject every skipped record | killed | 2 of 2 |

7 of 7 killed. The original 14 mutants (`mutants/mutants.py`) were also re-run against the fixed
code: M00 passes and 14 of 14 are killed, each by its planned tests
(`mutants-r1-r2/original-14-rerun-summary.json`).

### Gates

| Gate | Result | File |
|---|---|---|
| Gate tests | 52 passed (42 + 10) | (included in the suite) |
| Backend suite, `PYTHONHASHSEED=0` | 2,254 passed, 3 skipped, 7 xfailed, exit 0 (132 s) | `suite-r1-r2-seed0.txt` |
| Backend suite, `PYTHONHASHSEED=1` | 2,254 passed, 3 skipped, 7 xfailed, exit 0 (129 s) | `suite-r1-r2-seed1.txt` |
| Backend suite, `PYTHONHASHSEED=2` | 2,254 passed, 3 skipped, 7 xfailed, exit 0 (129 s) | `suite-r1-r2-seed2.txt` |
| Backend suite, `PYTHONHASHSEED=3` | 2,254 passed, 3 skipped, 7 xfailed, exit 0 (131 s) | `suite-r1-r2-seed3.txt` |
| Backend suite, `PYTHONHASHSEED=4` | 2,254 passed, 3 skipped, 7 xfailed, exit 0 (131 s) | `suite-r1-r2-seed4.txt` |
| `scripts.check_readme_claims` (README counts 2,254 → 2,264 collected, 2,244 → 2,254 passed) | "README claims match", exit 0 | `readme-claims-r1-r2.txt` |
| Saved real reports through the fixed evaluator (offline) | CI set: passes, 4 accepted, no failure. Reviewer's local `.venv` report: fails, 4 accepted, 61 unaccepted, no malformed-input failure (same as before the fix) | `replay-r1-r2.txt` |

No runtime code changed (`backend/app` is not in the diff). Not run for this fix: the
real network audit (the fix changes only how malformed input is decoded; the saved real report
`real-run/audit.json` is well formed), hosted CI.
