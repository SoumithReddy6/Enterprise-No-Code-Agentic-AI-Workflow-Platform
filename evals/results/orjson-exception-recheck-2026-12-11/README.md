# orjson exception R1/R2 independent re-check — 2026-12-11

Range: `9a16c95..5c9dca3786ec6b99880774044c6b7e85eac03f7e`.
Original findings: `docs/reviews/orjson-exception-review-2026-12-11.md`.
Updated implementation evidence: `evals/results/orjson-exception-2026-12-11/README.md`, R1/R2 section.

## R1 and R2 replay

The original `policy_probes.py`, `check_cli_failures.py` and `test_policy_contract.py` were copied byte-for-byte into this new folder, so their output paths and scratch-location lookup point here. Their hashes are in `copied-probe-hashes.json`. The prior reviewer evidence was not changed.

All probes import the gate from a Git archive of 5c9dca3. `locations.json` records its temporary location.

- `policy-probes.txt` / `policy-probes.json`: duplicate expiry fails as a malformed exceptions file; duplicate fix_versions fails as a malformed report; skip_reason hiding an explicit unlisted finding fails as a malformed skipped record. No accepted findings are returned for these malformed cases. The ordinary policy/expiry/unlisted/fixed controls keep their expected results.
- `cli-probes.txt` / `cli-malformed-results.json`: **all three `main()` calls return 1**, using the unchanged fake-audit probe. Previously all returned 0. No network audit runs.
- `prior-contract-tests.txt`: **6 passed**, including the three independent assertions that previously failed.

**R1 and R2 are resolved in the reviewed head.**

## Legitimate skipped records and nearby malformed inputs

`nearby_probes.py`, `nearby-results.json`: **45 cases match expectations** (41 rejected malformed variants and four passing controls).

R1 boundaries: repeated top-level policy/exceptions/dependencies/fixes, repeated entry fields, repeated dependency/vulnerability fields, equal-value duplicates, nested object duplicates, and Unicode-escaped spellings of the same key. All are refused. Identical key names in separate objects remain valid.

R2 boundaries: null/empty/whitespace/numeric/boolean/list/object/NaN reasons; missing or blank names; a missing reason; extra version/vulns/aliases/ignore_all fields; duplicated and escaped skip_reason fields. All are refused.

A real record was generated offline with the installed **pip-audit 2.10.1** `JsonFormat` and `SkippedDependency` classes, rather than hand-written to resemble the expected schema. `formatter-skipped-report.json` holds its exact output. It passes alone with an empty exception policy and exit status 0; it also passes beside the four accepted findings with status 1. Its explanation is retained in the skipped output. Two legitimate skipped dependencies also pass together. This tests the real formatter's record shape, not a new network audit.

## Supplied tests, red run and mutants

- `gate-tests.txt`: **52 passed**, exit 0.
- `red-parent-fixed-tests.txt`: head test file copied into the 9a16c95 archive gives **9 failed, 43 passed**, exit 1, matching the implementation's stated red run. The valid-skip control already passes on the parent.
- `fix-mutants/`, `fix-mutants-console.txt`: M00 passes; **M15–M21 all killed**, every planned test fails, 52 tests selected in each run.
- `original-mutants/`, `original-mutants-console.txt`: M00 passes; **M01–M14 all killed**, every planned test fails, 52 tests selected in each run.
- Mutation runners use the archived head committed in a throwaway repository. Every summary was checked for the control/kill result, each planned test and the 52-test count. The runner's process exit alone was not used as proof.

## Saved reports and README counts

- `saved-report-replay.json`: offline replay of the saved CI-set report passes with four accepted findings; replay of the previous review's local-environment report fails with four accepted and 61 unaccepted findings. Neither produces a malformed-input error. Well-formed real reports therefore retain the earlier results.
- `readme-claims.txt`: README checker passes.
- `collection.txt`: **2,264 tests collected**, matching the ten new cases.
- `saved-seed-summaries.json`: all five implementation seed logs contain **2,254 passed, 3 skipped, 7 xfailed**. These logs were inspected, not independently rerun.
- Runtime app code, exception entries, requirement pins and CI workflow have no diff in this range. Existing gate tests were retained; ten cases were appended.

## Scope and integrity

Only the new re-check file and this evidence folder were written in the original checkout. Source, existing tests, prior review/evidence, index and HEAD were not edited. Initial/final status snapshots and `checkout-integrity.txt` record the final checks.

No new finding was reproduced near the fixes. This is approval of R1/R2 remediation, not a clean dependency audit or proof that the accepted orjson vulnerabilities are not exploitable.

## Not run

No network audit, package install/download, API key use, full backend execution, deployed scenario gate, PostgreSQL, frontend/browser checks or hosted CI. The change is rechecked with focused tests, original and new mutants, prior reviewer regressions, 45 boundary probes and offline report replay. Hosted CI remains unverified.
