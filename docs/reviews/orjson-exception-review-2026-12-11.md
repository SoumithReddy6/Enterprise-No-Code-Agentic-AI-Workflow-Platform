# orjson exception review — 2026-12-11

Reviewed commits: `47fad6e..9a16c95` (head `9a16c95c204da75a97016c434f7ef040287c197b`).
Card: none. Scope: user decision in `docs/gap-audit.md`, changelog 2026-12-11.
Implementation evidence: `evals/results/orjson-exception-2026-12-11/`.
Independent evidence: `evals/results/orjson-exception-review-2026-12-11/`.
Reviewer: Codex (ChatGPT app, local repository). Coordinator: Claude Code.

## Review (as received)

**Verdict:** approve after changes

### Findings

| Id | Severity | File:line | Finding |
|---|---|---|---|
| R1 | P2 | `scripts/pip_audit_gate.py:70` (also 118) | Default JSON decoding silently overwrites repeated members, so conflicting expiry/fix data passes instead of failing as malformed. |
| R2 | P2 | `scripts/pip_audit_gate.py:128` | Any skip_reason member discards the dependency's explicit vulnerabilities, even when the skip record is malformed. |

These are narrow malformed-input defects in the advertised fail-closed contract. I did not reproduce a bypass with the unchanged policy and normal live pip-audit output. The one real audit correctly rejected all 61 unaccepted findings.

#### R1 — Reject repeated JSON members before policy/report validation

- **Steps to reproduce:** In a scratch archive of the head, run the supplied reviewer `policy_probes.py <archive-path>`. It writes the exact inputs and `policy-probes.json`. For `duplicate-expiry`, each policy entry contains both `"expires": "2026-12-25"` and a later `"expires": "2099-12-25"`; evaluate the ordinary four-advisory report with today `2026-12-26`. For `duplicate-fix`, keep the unchanged policy and provide a report whose advisory contains `"fix_versions": ["3.14.0"], "fix_versions": []`.
- **Expected:** Reject the conflicting/ambiguous JSON as malformed. A repeated member must not silently replace reviewed expiry or published-fix data before validation.
- **Actual:** Both `json.loads` calls use last-member-wins decoding. The duplicate expiry is treated as 2099-12-25; the fix list is treated as empty. Each probe returns `ok=True`, no failures, four accepted advisories. `check_cli_failures.py` confirms `main()` returns **0** in both cases with a fake audit runner. The two corresponding independent regression assertions fail.
- **Reproduced:** yes. Inputs: `duplicate-expiry-exceptions.json`, `duplicate-fix-report.json`. Outputs: `policy-probes.json`, `cli-malformed-results.json`, `policy-contract-tests.txt` in the reviewer evidence.
- **Change needed:** Detect and reject repeated object members while decoding both files; add regression tests for conflicting duplicate expiry and fix lists. This needs no change to the four approved ordinary entries.

#### R2 — Validate skipped records before skipping their vulnerability list

- **Steps to reproduce:** Run the same reviewer probe. `skip-hides-unlisted-report.json` contains the normal four orjson findings plus this dependency:

  ```json
  {"name":"unreviewed-package","version":"1.0.0","vulns":[{"id":"GHSA-aaaa-bbbb-cccc","fix_versions":["1.0.1"]}],"skip_reason":null}
  ```

  Use the unchanged checked-in policy, today 2026-12-11, and pip-audit status 1.
- **Expected:** Fail the malformed mixed record, or process its unlisted finding and fail. The pinned pip-audit JSON formatter emits skipped dependencies as name/skip_reason records and resolved dependencies as name/version/vulns records; null is not a valid skip explanation.
- **Actual:** The key-presence branch runs before the version/vulns checks. It appends `unreviewed-package: None`, discards the explicit advisory, and returns `ok=True` with four accepted orjson advisories. `main()` also returns **0** with the fake audit runner. Removing skip_reason from the same dependency makes the ordinary unlisted-control probe fail as expected.
- **Reproduced:** yes. Outputs: `policy-probes.json`, `cli-malformed-results.json`, and the third failing independent assertion in `policy-contract-tests.txt`.
- **Change needed:** Validate the skipped-record variant, including a nonempty string reason and no contradictory resolved/vulnerability fields, before continuing. Preserve the intended handling of legitimate skipped dependencies.

### What I ran

| Check | Result |
|---|---|
| New gate tests on archived head | **42 passed**, exit 0. |
| New test file on archived parent | ImportError because pip_audit_gate is absent; exit 2, matching the stated red reason. |
| M00 and 14 supplied mutants | Independent rerun: **42 tests per run; M00 passes; 14/14 killed; every planned test kills its mutant**. Result summaries checked independently. |
| Independent malformed-input regressions | **3 passed, 3 failed**: baseline, no-report and ordinary-expiry controls pass; duplicate expiry, duplicate fix list and mixed skip-record assertions expose R1/R2. |
| Policy controls | Exactly four IDs/packages/dates; ordinary unlisted, wrong-package, expired, stale, fixed and wildcard/malformed cases fail; expiry day remains accepted. No report fails closed. |
| One approved real network audit | **Gate exit 1**: 65 findings in six local-environment packages; four orjson accepted, 61 others rejected. Exact gate audit command run once, no ignore flag. Raw report and output preserved. |
| Saved CI-set report, offline replay | Passes with exactly four accepted advisories. This is the saved macOS/Python 3.14 resolution, not hosted Ubuntu/Python 3.12 CI. |
| Reachability probe | Fresh LangGraph import loads orjson/SDK/langsmith. Benign Relay greeting workflow, tracing off and network blocked: **zero instrumented loads/dumps calls**, expected output. |
| README checker and collection | Pass; **2,254 collected**, matching the addition of 42 tests. |
| Full backend suites / deployed gate / PostgreSQL / frontend/browser | Not independently rerun. Five saved backend seed summaries inspected: each 2,244 passed, 3 skipped, 7 xfailed. |
| Hosted CI / fresh CI dependency resolution | Not run; not verified. No additional network audit, install or advisory-site request. |

All probes used a scratch archive. The original source, test files, prior evidence, index and HEAD were not changed. Only this review and its evidence folder were written.

### Reachability and security-review reading

Repository search supports that Relay directly imports neither orjson, langgraph_sdk nor langsmith; compiler.py imports `langgraph.graph`. The installed dependency chain matches the review: LangGraph runtime imports SDK auth types, loading the SDK package and HTTP implementations. Relay compiles a local graph and does not select RemoteGraph or SDK transport APIs. LangSmith's serializer calls its orjson wrapper for trace data.

The environment is not the library's only way to enable tracing: `tracing_is_enabled` first checks context/current-run/global overrides. Relay does not configure those switches, so this does not establish a new Relay exposure beyond the review's stated operator/configuration caveat. The default-workflow probe supports the reading, but neither that probe nor source reading proves the four advisories unreachable for every input/configuration. No exploit payload or tracing upload was attempted.

The live audit still reports the four orjson advisories without fix versions. The saved OSV records and security review are the advisory snapshot inspected here. I did not independently re-query the latest PyPI release or the linked Trail of Bits/OSV pages. The exception is accepted residual vulnerability, not a clean audit and not proof of non-exploitability.

### Scope and evidence

The diff changes the CI audit step, gate/policy, new tests, evidence and documentation. No backend/app code or requirement pin changes. Existing tests and I1–I8 are not weakened. Running without ignore flags is consistent with stale/fixed-entry detection and keeps the full findings visible. The policy currently contains exactly the four approved entries through 2026-12-25; this review requests parser hardening, not broader acceptance or a renewed expiry.

The supplied tests and 14 mutant kills are genuine, but they do not cover R1 or R2. The local environment is not the CI install set; the evidence correctly discloses that distinction and the extra local vulnerabilities. README counts match collection and the saved seed totals. The broader suites were inspected as saved evidence, not claimed as fresh reviewer runs.

### Claims checked against the evidence

- Red run on the parent: **checked and independently reproduced**.
- Planned mutants killed by their planned tests: **checked and independently reproduced**, including M00 and the 42-test counts.
- README and docs counts: **checked** by collection, README checker and saved suite summaries.
- No-report failure: **independently reproduced** without network; the real command is also confirmed to run once without ignore flags.
- Unlisted/expired/stale/fixed/wildcard handling: **passes for ordinary well-formed inputs**; malformed-input claim needs R1/R2 changes.
- Hosted CI: **not verified**.

## Recorded after the review

<!-- The coordinator fills this part. -->

| Id | Reproduced by the coordinator | Action |
|---|---|---|
| R1 | Yes (2026-12-11), with `evaluate()` at `9a16c95`. Control: the checked-in policy with today 2026-12-26 fails (expired); the four findings with `fix_versions: ["3.14.0"]` fail (fixed). Probe: each entry with `"expires": "2026-12-25", "expires": "2099-12-25"` and today 2026-12-26 gives `ok = True`; each advisory with `"fix_versions": ["3.14.0"], "fix_versions": []` gives `ok = True`. Cause: `json.loads` keeps the last repeated member (`scripts/pip_audit_gate.py:70`, `:118`) | Real. Implementer fix: reject repeated members in both files (`object_pairs_hook`), with regression tests for both probes |
| R2 | Yes (2026-12-11). Control: an unlisted `GHSA-aaaa-bbbb-cccc` in `unreviewed-package` without `skip_reason` fails. Probe: the same record with `"skip_reason": null` gives `ok = True`. Cause: the `'skip_reason' in dep` branch (`scripts/pip_audit_gate.py:128`) runs before the version and vulns checks | Real. Implementer fix: a skipped record must have a nonempty string reason and no `version` or `vulns`; anything else is malformed; regression test |

Hosted CI on the final commit: **not run or verified by this review**.
