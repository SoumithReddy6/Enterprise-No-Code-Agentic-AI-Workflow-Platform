# orjson exception closure re-check — 2026-12-20

Reviewed commits: `5fb020f84aa3f3f183b3d806cad625d4fcb12b81..d661463bfdacf8d8301ef159cf4980c0fe063d5e` (`codex/retrieval-answerability-safety`).
Card: none. Prior review: `docs/reviews/orjson-review-2026-12-20-review.md`.
Evidence: `evals/results/orjson-review-2026-12-20/README.md` (Review fixes R1 and R2) and `mutants/r1-r2/` within that evidence folder.
Reviewer: Codex (ChatGPT app, local repository). Coordinator: Claude Code.

## Review (as received)

**Verdict:** approve after changes. R2 is closed. The original R1 failure modes are fixed, and the six ordinary mutants and both controls reproduce. R1 remains open for a narrow case-identity defect in the driver.

### Findings

| Id | Severity | File:line | Finding |
|---|---|---|---|
| R1 (remaining) | P2 | `evals/results/orjson-review-2026-12-20/mutants/mutants.py:124`, `:138` | The driver accepts a different test case with the same leaf name as an expected case. |

**Steps to reproduce.** In scratch archives of the head and the original pre-closure commit
`e8db638`, prepare a fresh requirements-dev venv. Run the fixed driver with an empty work
directory and the reviewer `identity_wrapper.py` as the interpreter argument. The wrapper
expects the scratch venv at `venv/bin/python` beside it. Use the original pre-closure
`backend/audit-exceptions.json` as the final argument. The wrapper passes every command
through unchanged except the M04 pytest invocation. In that scratch copy it renames
the original module-level `test_clean_report_passes` to a non-test function and adds
`TestReviewReplacement.test_clean_report_passes`, whose body is `assert True`. The real
pytest run reports 55 passed, with the replacement case in its JUnit XML.

- **Expected:** The original full case ID is missing and a different case ID is present.
  M04 must be INVALID and the driver must return 1, per the evidence claim that case
  names must equal those collected from the unmutated tree.
- **Actual:** The driver returns 0, reports six kills and two passing controls, with
  M04 `cases: 55, passed: 55, verdict: passes, problems: []`. The normal collection
  contains `backend/tests/test_pip_audit_gate.py::test_clean_report_passes`.
  The substituted collection contains
  `backend/tests/test_pip_audit_gate.py::TestReviewReplacement::test_clean_report_passes`.
  The actual JUnit classnames differ. Although `junit_cases` reads the classname,
  `collect_names` and `run` both use `split('::')[-1]`, so the driver loses this
  distinction. See `identity-proof.txt`, `normal/M04.xml`,
  `identity-substitution/M04.xml` and `identity-substitution/summary.json`.
- **Reproduced:** yes. This is a limitation of the evidence oracle. The ordinary
  unmodified M04 and all other planned runs pass their stated checks.
- **Resolution:** Compare complete normalized case identities, including class/module
  and parameterized name, across collection and JUnit; use the same identities for
  the planned failures. Add the same-leaf substitution as an adverse probe.

### What I ran

All probes ran in temporary `git archive` copies of the named commits. Mutant repositories
were throwaway repositories within scratch. The fresh Python 3.14 venv was installed from
`backend/requirements-dev.txt` with the user's network approval. The older local venv
was read only, with bytecode and pytest cache writes disabled, for one negative test.
Outputs are in `evals/results/orjson-review-2026-12-20-recheck/`.

| Check | Result |
|---|---|
| Fresh venv install | Exit 0, 19.4 s. `pip check` exit 0. |
| Installed environment | LangSmith 0.16.11, SDK 0.4.16, meteorjson 3.13.0; no orjson distribution or module. After `import langgraph.graph`, orjson is absent from `sys.modules`. |
| Ordinary fixed mutant driver | Exit 0; 55 distinct cases per row; M00/M04 pass; M01/M02/M05/M06/M07/M08 killed by exactly their planned tests. |
| Previous reviewer wrapper, unchanged | Driver exit 1. The wrapper had captured rather than forwarded collection stdout; the new collection guard rejected the zero-name collection. |
| Previous wrapper with stdout/stderr forwarded | Driver exit 1; only M00 (55 skipped) and M04 (child exits 1) INVALID. Other rows valid. Fault injection logic unchanged. |
| Extended adverse driver probe | Driver exit 1; M00 setup error, M02 missing case, M04 extra case, M05 wrong mutant exit, M06 same-count renamed case, M07 same-count duplicated name, M08 missing report all INVALID. M01 valid. |
| Same-leaf case substitution | Driver exit 0; 55 cases but one different full identity in M04. R1 remaining. |
| R2 parent red probes | Nonexact direct requirement and upstream-only downgrade both pass the old 53-test file, reproducing the original gap. |
| R2 head probes | Nonexact, uppercase name with extras and marker, each individual upstream downgrade and both downgrades fail the intended test. Old M03 composite fails two tests. |
| Environment negative tests | M07 module-only and M08 distribution-only mutations independently fail the environment test. Existing old venv with real orjson 3.12.0 fails the distribution check, exit 1. |
| README claims | Exit 0; backend count 2,287. Five saved suite logs each report 2,277 passed, 3 skipped and 7 xfailed, exit 0. |
| Not run | Full backend suite at seeds 0–4, deployed scenario gate, PostgreSQL, frontend, live pip-audit or advisory queries, hosted CI. The changes under review affect tests, evidence and documentation; no runtime or dependency pin changed. |

### Claims checked against the evidence

**R1 — original failure modes fixed.** The fresh ordinary run reproduces all six kills
with 54 passed and exactly one failed test per mutant. Both controls have 55 passed.
Each row's exit status, exact count and named failure set match the saved summary.
The independently replayed previous wrapper required one adaptation to forward actual
collection output; the unchanged wrapper also fails closed. The extended probe exercises
additional fault paths with real pytest or, for the duplicate case and missing report,
an explicitly damaged JUnit report.

| Probe | Observed driver result |
|---|---|
| M00, all cases skipped | INVALID; 55 skipped with child exit 0 |
| M00, real test setup error | INVALID; error case `test_clean_report_passes` |
| M04, child exits 1 after 55 passes | INVALID |
| M05, child exits 0 after expected failure | INVALID |
| M02, one deselected unrelated case | INVALID; 54 cases, missing expected name |
| M04, one added test | INVALID; 56 cases, unexpected name |
| M06, replaced unrelated case with different leaf name | INVALID; 55 cases, missing and unexpected names |
| M07, duplicated name and displaced original name | INVALID; 55 cases, repeated and missing names |
| M08, JUnit removed | INVALID; no report, no test ran |
| M04, different class with original leaf name | Passes incorrectly; R1 remains |

**R2 — closed.** The new parser checks all requirement names using
`packaging.requirements.Requirement` and canonicalizes names. The exact pin checks
also independently reject a downgraded LangSmith or SDK. The independently installed
fresh venv passed the environment test and direct distribution/module checks. M07 and
M08 fail at different assertions, and the old local venv fails as expected. The
old local environment was left intact.

The original M03 restored both old upstream pins and the direct orjson pin.
Dropping it is justified: M01 and M06 independently isolate these regressions.
I also replayed the original composite against the new test file, obtaining
53 passed and exactly the two intended failures. The original live exception test
remains an empty-list invariant, the policy JSON and dependency pins are unchanged,
and no existing generic gate-policy test was removed or weakened.

**Counts and docs.** The diff only adds two new tests and strengthens one existing
test, taking the audit-gate file from 53 to 55 cases and the suite from 2,285 to
2,287 collected. The fresh README claim checker agrees, as do all five saved seed
summaries. The gap-audit changelog's six kills, two controls and four saved adverse
probe results reproduce or agree with the saved records. The new security-hardening
paragraph describes all three R2 guards and warns about stale local venvs. The
prior meteorjson residual-risk paragraph remains in place. The evidence README
retains the original findings and historical mutant table, marks the old driver's
limitations, and records the new results separately. The claim of complete equality
of collected case names has the R1 limitation described above.

## Recorded after the review

<!-- The coordinator fills this part. -->

| Id | Reproduced by the coordinator | Action |
|---|---|---|
| R1 (remaining) | Yes, by reading `mutants/mutants.py` at `d661463`: `junit_cases` builds `classname::name` (line 95), but `collect_names` (line 124), `run` (line 138) and the status grouping (line 154) keep only `split('::')[-1]`, so a case in another class or module with the same leaf name is counted as the expected case. | Fix: compare full normalized case IDs (module path, class, parametrized name) between collection and JUnit, use them for planned failures, and add the same-leaf substitution as a fifth adverse probe. |

Hosted CI on the final commit: unverified (not pushed).
