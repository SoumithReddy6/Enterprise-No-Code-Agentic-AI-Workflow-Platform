# Independent orjson exception review — 2026-12-11

Range: `47fad6e..9a16c95c204da75a97016c434f7ef040287c197b`.
No card. Scope and expiry come from the 2026-12-11 gap-audit changelog and the user's review request.

Application/test probes run against Git archives in temporary storage. No implementation file, prior evidence or original Git state is changed. The only original-checkout writes are this folder and the requested review file.

## Findings reproduced

`policy_probes.py` creates each synthetic input and evaluates the archived gate. `policy-probes.json` records controls and failures. `check_cli_failures.py` confirms all three malformed cases also make `main()` return **0**, using a fake audit runner; these do not consume a network audit.

1. **Repeated JSON members are silently overwritten.** `duplicate-expiry-exceptions.json` has both the approved expiry and a later expiry on each entry. On 2026-12-26, the gate accepts all four. `duplicate-fix-report.json` has nonempty `fix_versions` followed by an empty duplicate member; the gate accepts the advisory. Both decoders use the default last-member-wins `json.loads` behavior before schema checks.
2. **Skipped-record branch ignores explicit vulnerability records.** `skip-hides-unlisted-report.json` appends an unreviewed package with an unlisted, fixed advisory and `skip_reason: null`. The gate discards its vulns, reports `unreviewed-package: None`, and succeeds. A skipped-record string and a resolved vulnerability-bearing record must not be conflated.

`test_policy_contract.py`: **3 passed, 3 failed**, as expected on the reviewed head. The controls pass; the independent malformed-input assertions fail. Output: `policy-contract-tests.txt`. These are synthetic malformed-input defects, not a claim that today's normal pip-audit output contains these shapes.

To reproduce with a new archive, pass its path to `policy_probes.py`; it reads that archive's gate/policy and writes the inputs/results here. Then run the regression test file from a scratch checkout with the project's Python environment.

## Supplied red run, tests and mutants

- `red-parent.txt`: the head test file copied into an archive of 47fad6e fails collection with the stated ImportError (gate absent), exit 2.
- `tests.txt`: **42 passed**, exit 0 on the head.
- `mutants-console.txt`, `mutants/summary.json`, `mutants/results/`: independent rerun of **M00 and all 14 mutants** against an archived head committed in a throwaway repository. Every run selects 42 tests; M00 passes; all 14 mutants are killed by every planned test. Mutation-point and no-test guards are present. I inspected the resulting summary rather than relying only on the runner's exit code.

These 42 tests and mutants do not cover the two parser gaps above.

## Policy controls

The unchanged policy contains exactly four entries, each for orjson, reviewed 2026-12-11, expiring 2026-12-25. Ordinary unlisted IDs, wrong packages, expired entries, stale entries, published fixes and wildcard/missing fields are covered by the passing supplied tests. The policy probe also confirms: four accepted now; accepted on the expiry day; rejected on 2026-12-26; no report rejected; an ordinary unlisted record rejected; a separate explicit fixed finding rejected.

## One real audit (approved network run)

`run_real_gate.py` calls the archived gate with a recording runner, which runs the exact gate audit command **once**, with no ignore flag. No package install or resolution is run. The runner uses a 240-second timeout and redirects pip's HTTP cache to scratch. The gate date is injected as the client date, 2026-12-11.

- `real-audit.json`, `real-audit.stderr.txt`, `real-audit-command.json`, `real-gate.txt`, `real-gate-summary.json`.
- **65 findings in six packages**: aiohttp 17, filelock 40, msgpack 1, multidict 1, opentelemetry-api 2, orjson 4.
- **Four orjson advisories accepted; 61 other findings rejected. Gate exit 1.** This matches the saved local-environment evidence and is correct enforcement, not a clean audit or a new scope finding.
- `saved-ci-set-evaluation.json`: offline replay of the implementation's saved CI-set report accepts exactly four and no others. Its macOS/Python 3.14 resolution is not proof of Ubuntu/Python 3.12 hosted CI. I did not resolve or download a second environment.

## Reachability

- Repository search finds no orjson/langsmith/langgraph_sdk import in backend/app or scripts. The one LangGraph import is in compiler.py (`from langgraph.graph`). No runtime app file changes in this review range.
- `import-check.txt`: in a fresh process, importing langgraph.graph loads orjson, langgraph_sdk and langsmith.
- Installed source inspected: langgraph/runtime.py imports langgraph_sdk.auth.types; SDK package/client imports its HTTP implementations; SDK HTTP encode/decode functions call orjson. Relay uses its local graph, not RemoteGraph or SDK transport APIs.
- langsmith/_internal/_serde.py calls its orjson wrapper for trace serialization. utils.tracing_is_enabled checks context, a current run and global fallbacks before the environment. The environment is not the library's only possible switch, but Relay does not configure the other switches either.
- `reachability_probe.py` / `reachability.json`: a benign Relay greeting workflow with tracing environment variables removed, outbound socket access blocked, and orjson loads/dumps instrumented completes with tracing false and **zero orjson calls**. Versions match the pins: orjson 3.12.0, langsmith 0.12.2, langgraph 1.2.11, SDK 0.4.6.

This supports the stated default local-workflow reading. It is not an exploitability proof or exhaustive proof for every workflow, callback, environment, process or future dependency version. No tracing-enabled upload, API key or exploit payload was used. No additional advisory-site network request was made; saved advisory records and the one live audit are the evidence sources.

## README and saved gates

- `readme-claims.txt`: README claims checker passes.
- `collection.txt`: **2,254 tests collected**, matching the new 42 tests and README.
- `saved-suite-summary.json`: the five supplied seed logs each state **2,244 passed, 3 skipped, 7 xfailed**. Full suites were not independently rerun in this review.
- No existing backend test changed; only test_pip_audit_gate.py was added. Runtime app files and requirement pins are unchanged.

## Not run / not claimed

- Full backend suites, deployed scenario gate, PostgreSQL and frontend/browser checks: not rerun. This review uses the focused new tests, mutants, independent parser probes, collection and saved suite evidence.
- Hosted CI: not run and not verified.
- Fresh CI-set install/resolution, dependency downloads, or additional real audits: not run.
- A current PyPI latest-version lookup or live re-reading of the Trail of Bits/OSV pages: not performed. The saved records and live audit's empty orjson fix lists support the reviewed snapshot; no claim of independent full advisory research is made.
- No remediation was applied. The coordinator must reproduce the findings before making changes.
