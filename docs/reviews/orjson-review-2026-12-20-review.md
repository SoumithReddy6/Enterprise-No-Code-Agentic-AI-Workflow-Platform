# orjson exception closure review — 2026-12-20

Reviewed commits: `e8db638dd2c6b197862cf0fd6f6327543d868301..5fb020f84aa3f3f183b3d806cad625d4fcb12b81` (`codex/retrieval-answerability-safety`).
Card: none. Evidence: `evals/results/orjson-review-2026-12-20/`.
Reviewer: Codex (ChatGPT app, local repository). Coordinator: Claude Code.

## Review (as received)

**Verdict:** approve after changes (R1–R2). The dependency replacement, empty exception file,
fresh installation, ordinary gate results and measured tracing behavior all hold. The two
findings concern the evidence driver and the scope of the new regression test.

### Findings

| Id | Severity | File:line | Finding |
|---|---|---|---|
| R1 | P2 | `evals/results/orjson-review-2026-12-20/mutants/mutants.py:30` | The committed driver accepts a control with every test skipped and a control whose child exits 1. |
| R2 | P2 | `backend/tests/test_pip_audit_gate.py:222` | The exclusion test accepts a valid direct orjson requirement with a nonexact specifier and accepts upstream downgrades that restore orjson transitively. |

**R1 — Evidence driver accepts invalid controls.**

- **Steps to reproduce:** In a scratch archive of 5fb020f, run the committed driver with
  `child_wrapper.py` as its Python argument, as in the reviewer evidence. The wrapper
  runs the actual pytest command. In M00 it adds `-p skip_review_control`, which marks
  every collected test skipped; in M04 it returns exit 1 after pytest completes normally.
  M01–M03 run without these modifications. The four driver arguments are the head archive,
  an empty work directory, the executable wrapper and the parent exception JSON.
- **Expected:** The M00 control must run its test bodies and pass. The M04 control must
  complete successfully. The driver must reject skipped controls and unexpected exits.
  This follows the no-test-run guard in AGENTS.md and the evidence README §Mutants.
- **Actual:** M00 pytest reports `53 skipped`, but the driver describes it as
  `ran: 53, failed: [], verdict: passes`. M04's wrapper returns 1, but its verdict is
  also `passes`. The driver exits 0 and reports 3 kills. At lines 30–32 the child return
  code is discarded and any JUnit case with no failure/error element is labeled passed,
  including skipped cases. See `driver-child-results.txt`,
  `driver-probe.txt`, `driver-M00.xml`, `driver-M04.xml`, `driver-summary.json`.
- **Reproduced:** yes. The independent mutation run below uses an exact 53-case check,
  rejects skipped/error cases and checks subprocess exit status. Its real controls
  and all three stated kills pass. R1 is an evidence-driver defect.
- **Resolution:** Reject nonexecution/skip/error in controls, unexpected child exits,
  missing or duplicate cases and incomplete results. Require the planned assertion
  failures with exit 1 for these three mutants and exit 0 with every case passed for
  controls. Rerun the ordinary and adverse driver probes.

**R2 — Direct dependency exclusion has a narrow oracle.**

- **Steps to reproduce:** In a scratch head archive, make either of these changes to
  `backend/requirements.txt`: append `orjson>=3.12.0`; or replace
  `langsmith==0.16.11` with `langsmith==0.12.2` and
  `langgraph-sdk==0.4.16` with `langgraph-sdk==0.4.6`, leaving the meteorjson pin
  and without adding an explicit orjson line. Run `python -m pytest
  backend/tests/test_pip_audit_gate.py -q` in each copy. See
  `probe_mutants.py`, `mutant-probes/R-extra-nonexact.txt` and
  `mutant-probes/R-extra-transitive.txt`.
- **Expected:** The direct-file exclusion claim in `docs/security-hardening.md:108`
  covers a valid orjson requirement, and a regression of the upstream substitution
  is detected independently of readding the old direct pin.
- **Actual:** Both variants report 53 passed, exit 0. Lines 224–228 only recognize
  requirements containing literal `==` and inspect their left-hand strings.
  The test checks only that the two upstream names occur. Live PyPI metadata confirms
  the old upstream releases require orjson; restoring these pins alone would pull
  orjson back into a fresh CPython install. M03 as committed restores the direct
  orjson pin too, so it is killed by the same assertion as M01. The unmodified live
  audit policy still rejects all four orjson findings if it receives them.
- **Reproduced:** yes. The actual head install contains no orjson. The gap is in the
  regression test and its documented coverage.
- **Resolution:** Check the names of valid direct requirements using requirement
  syntax, and prove the installed CPython dependency set has neither an orjson
  distribution nor an importable orjson module. Include a separate upstream-only
  regression mutant or narrow the test's stated guarantee.

### What I ran

All execution was in `git archive` scratch copies. The fresh environment used macOS,
Python 3.14, and `backend/requirements-dev.txt`. The old tracing comparison used the
existing old dependency installation read-only, with bytecode writes disabled, from
a parent archive. All public network requests were within the approved PyPI/OSV scope.
Outputs and probe sources are in `evals/results/orjson-review-2026-12-20-review/`.

| Check | Result |
|---|---|
| Live PyPI and OSV lookups | 39 langsmith and 11 langgraph-sdk published versions from the old pins through the selected versions checked. OSV four original records and meteorjson query checked. |
| Publication provenance | PyPI attestations for the installed macOS arm64 CPython 3.14 wheel and manylinux x86_64 CPython 3.12 wheel name `trailofbits/meteorjson`, workflow `artifact.yaml`, environment `pypi`. |
| Scratch `pip install -r backend/requirements-dev.txt` | Exit 0, 18.6 s. |
| Scratch `pip check` and exact pin inspection | Exit 0, all 74 direct pins match, orjson distribution and module absent. |
| Red on parent with new test file | 2 failed at the intended assertions, 51 passed, exit 1. |
| Planned mutants and controls | M00/M04 53 passed, exit 0 each. M01/M02/M03 52 passed, one planned assertion failure each, exit 1. No skip/error; all 53 distinct cases present per run. 3/3 killed. |
| Adverse driver and additional mutants | R1 and R2 reproduced. |
| Real Relay graph with tracing off and on (mock transport) | Old and new versions agree across seven env combinations. Real trace serialization exercised with synthetic text. No network trace request. |
| Saved audit report replay | 106 audited dependencies, 0 findings, 0 skipped; red stale 4, green pass, expiry-day pass and next-day 4 expired; old report with empty exceptions fails on all 4 findings. |
| Backend suite seed 0, first scratch run | 2,236 passed, 3 skipped, 7 xfailed, 39 failures due to missing scratch git HEAD and blocked loopback sockets (137.25 s pytest time). |
| Targeted recovery of the two affected test files, scratch-only | 74 passed, exit 0 in 9.2 s after providing throwaway git metadata and loopback permission. This covers every initial failure; no single fresh all-pass suite run was recorded. |
| README claims | Exit 0 from `scripts.check_readme_claims`. All five saved backend seed logs say 2,275 passed, 3 skipped, 7 xfailed. |
| Not run | Seeds 1–4 independently, PostgreSQL, deployed scenario and frontend gates, live pip-audit invocation (its saved full report replayed, plus independent OSV/PyPI lookups), hosted CI, exploit testing of meteorjson, cryptographic attestation verification. |

### Claims checked against the evidence

**1. Lowest releases and resolved installation**

PyPI confirms the current orjson latest release is 3.13.0, and all four OSV records
still list both 3.12.0 and 3.13.0. No fixed ecosystem version appears in the records.
PYSEC-2026-4406 has a git fix event and subsequent introduction; the ecosystem
range still includes 3.13.0.

The first non-yanked stable upgrade releases in the inspected interval whose metadata
requires meteorjson and drops orjson are langsmith **0.16.11** and langgraph-sdk
**0.4.16**, published on 2026-12-10. The old releases have active orjson
dependencies. The live PyPI evidence includes every intermediate version and its
JSON-library requirements (`pypi-osv-metadata.json`).

- [LangSmith 0.16.11 PyPI metadata](https://pypi.org/pypi/langsmith/0.16.11/json)
- [LangGraph SDK 0.4.16 PyPI metadata](https://pypi.org/pypi/langgraph-sdk/0.4.16/json)
- [OSV 4403](https://osv.dev/vulnerability/PYSEC-2026-4403), [4404](https://osv.dev/vulnerability/PYSEC-2026-4404), [4405](https://osv.dev/vulnerability/PYSEC-2026-4405), [4406](https://osv.dev/vulnerability/PYSEC-2026-4406)

The exact two new upstream releases themselves declare `meteorjson>=3.13.0`
(LangSmith on non-PyPy). The four active inbound requirements match the locked
versions: langgraph requires SDK >=0.4.2,<0.5.0, langchain-core requires
langsmith >=0.3.45,<1.0.0, and both updated packages accept meteorjson 3.13.0.
Mypy references orjson only with its inactive faster-cache extra. Meteorjson's
orjson extra is inactive. All 74 direct pins match the installed versions;
`pip check` finds no broken requirements. The meteorjson distribution has only
its own module and dist-info top-level paths. In a fresh process, after
`import langgraph.graph`, meteorjson, langsmith and langgraph_sdk are loaded,
and orjson is neither importable nor loaded. See `installed.txt`.

**2. Upstream provenance and risk**

PyPI's meteorjson project URLs point to the [Trail of Bits source repository](https://github.com/trailofbits/meteorjson).
Both wheel-specific publication provenance endpoints identify the GitHub repository
`trailofbits/meteorjson`, workflow `artifact.yaml` and environment `pypi`.
The subject SHA-256 in each returned statement matches the corresponding PyPI
wheel file digest. This records the publisher shown by PyPI; no independent
signature verification or source-code audit was performed. The CI wheel exists.
See `exact-provenance.txt`, `provenance-macos.json`, `provenance-linux.json`.

- [PyPI project](https://pypi.org/project/meteorjson/3.13.0/)
- [PyPI macOS wheel provenance](https://pypi.org/integrity/meteorjson/3.13.0/meteorjson-3.13.0-cp314-cp314-macosx_15_0_arm64.whl/provenance)
- [PyPI Linux wheel provenance](https://pypi.org/integrity/meteorjson/3.13.0/meteorjson-3.13.0-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl/provenance)

The single release dates to 2026-12-09 and carries an alpha classifier. The live
OSV package/version query returns no records. The dated paragraph and gap-audit
changelog explicitly record the risk of a new fork and the limits of that evidence.
The review makes no claim that meteorjson is free of the four bugs.

**3. Relay compatibility and tracing**

The only direct application LangGraph import is in `backend/app/compiler.py:10`.
No direct use of langsmith, langgraph_sdk, or RemoteGraph was found in Relay runtime
or scripts. LangGraph imports the SDK's BaseUser protocol and LangSmith internals
through its callback path. The SDK auth-types module is unchanged between these
installed versions. The relevant LangSmith tracing helper resolves explicit context
and global overrides before the environment; Relay has no code that sets them.
Both versions have the same environment fallback and precedence in
`tracing_is_enabled`.

I ran a real Relay chat-input → prompt → response graph under both stacks with
synthetic content and a mocked requests transport. With all trace variables absent,
there were zero tracer POST/PATCH and zero JSON serialization calls. Each of the
four variables set separately to literal `true` yielded four POST, four PATCH,
eight serializer calls and the same response. The conflicting V2/legacy and
LangSmith/LangChain cases gave the same disabled behavior. This exercises the
actual non-batched trace serialization path without API keys or a server.
See `probe_trace.py`, `trace-old.txt`, `trace-new.txt`. Batched/remote hosted
tracing, other environment configurations and the full upstream SDK API were
outside this probe.

**4. Policy and evidence**

The original live-file test asserted exact reviewed IDs, package and dates.
Replacing it with an empty parsed exception list is the correct expected state for
the user decision. The exception policy string and evaluator are unchanged, as
are the generic expiry, stale, fix, malformed-report and exact-advisory tests. No
runtime source or other tests changed. The two new test assertions fail on the
parent for the stated reasons. All three named mutants and the two controls
reproduce under the independent runner. R1 and R2 describe specific limitations
in the committed evidence and the new exclusion oracle.

The saved raw audit report contains exactly 106 dependency records with no finding
or skip and the new package versions. The stale and expiry cases reproduce
against the actual evaluator. The saved audit and the dated text state no known
findings in that particular pip-audit run. They do not claim the fork is safe.

An independent OSV batch lookup over the review venv's 87 installed distributions
returned three advisory IDs. Two are aliases for the same pip vulnerability in
the review venv's bootstrap pip 26.1.2. The CI pip pin is 26.2.1 and the saved
audit used 26.3.1; the affected range ends at 26.2.0. Neither is affected.
The third is [GHSA-3fx2-cqw9-xr3c](https://osv.dev/vulnerability/GHSA-3fx2-cqw9-xr3c)
for the existing langgraph 1.2.11 pin. Its details condition RemoteGraph v3
exposure on an SDK older than 0.4.6; Relay already pinned 0.4.6 at the parent
and now pins 0.4.16. The installed SDK encodes the four affected path parameters,
and Relay has no RemoteGraph call. PyPI's specific langgraph 1.2.11 vulnerability
metadata returns an empty list. This explains why the saved PyPI-based pip-audit
result and OSV batch differ; an unqualified claim of zero known advisories across
all sources would be incorrect. Neither OSV result establishes a regression in
the reviewed dependency substitution. Evidence: `osv-batch.json`, the three
advisory JSONs and `pypi-*-vulnerabilities.json`.

**5. Documentation and counts**

All five saved suite summaries total 2,285 (2,275 passed + 3 skipped + 7 xfailed).
The README claim checker passed on the new tree. My first scratch suite encountered
four loopback-permission failures and 35 failures because the archived tree lacked
git metadata. All 74 tests in those two files passed after providing the required
scratch context. The implementer's five successful full runs remain recorded
evidence. The new security-hardening paragraph and gap-audit changelog accurately
describe the removal, date, versions, empty exceptions, stale rejection and
meteorjson's residual risk, subject to R2's overbroad direct-test claim.

## Recorded after the review

<!-- The coordinator fills this part. -->

| Id | Reproduced by the coordinator | Action |
|---|---|---|
| R1 | Yes, by reading `mutants/mutants.py` at `5fb020f`: the pytest `subprocess.run` result is discarded (no return-code check), and every JUnit case without a `failure` or `error` element is labeled `passed`, so skipped cases count as passed; the guard only checks that some case exists. | Fix: the driver checks the child exit code (0 for controls, 1 for mutants), rejects skipped, error, missing or duplicate cases, requires exactly 53 cases, and exits non-zero on any of these. Re-run, plus an adverse probe that shows a skipped control is rejected. |
| R2 | Yes. Two scratch copies of `5fb020f`, test file run with `.venv`: (a) `orjson>=3.12.0` appended to `backend/requirements.txt`: 53 passed; (b) `langsmith==0.12.2` and `langgraph-sdk==0.4.6` restored, no orjson line: 53 passed. Both regressions go undetected. | Fix: parse requirement names with `packaging.requirements.Requirement` (any specifier); assert the `langsmith` and `langgraph-sdk` pins are at least 0.16.11 and 0.4.16; add a test that the installed environment has no `orjson` distribution and no importable `orjson` module. New mutants for (a) and (b) as separate rows; M03 no longer also re-adds the direct pin. |

Hosted CI on the final commit: unverified (not pushed).
