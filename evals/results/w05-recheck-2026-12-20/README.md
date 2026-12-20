# W05 R1–R4 independent re-check — 2026-12-20

Range: `4643da5..b0b5a55`. Findings: `docs/reviews/w05-review-2026-12-17.md`.
Implementation evidence: `evals/results/w05-loop50-2026-12-14/README.md`, “Review fixes, 2026-12-20”.
All app/test execution used Git archives in temporary storage or per-mutant throwaway archive repositories. Original source, index, HEAD and prior reviewer evidence were not changed.

## R1 — receiver-item flags

The unchanged prior `probe_flags.py` was copied here and executed against the fixed archive. Its assertion expected the old missing-request bug, so it now fails as expected (`raw-probe_flags.txt`). It was not edited to hide that result. `prior-probe-hashes.json` records the byte-identical copies.

`check_fixed_observers.py` repeats its observations with fixed-policy assertions:

- 1,999 item requests for 40×50 expected requests is flagged with zero, one or seven re-claims.
- Exact 2,000 passes.
- Excess requests fail without re-claims and pass after re-claims, as the documented fix permits repeated reads.
- Model-call exemption after a re-claim remains unchanged.

`near_r1.py` / `near-r1-results.json`: **876 boundary cases and six flag-composition cases pass**. They cover zero/one/forty runs, zero/one/fifty items per run, zero/one/seven re-claims, model counts above/below/exact, timeout handling, and missing/equal/excess receiver counts. Missing items also remain flagged beside sleep, log failures, double success or a cancelled run. Timed-out incomplete cells remain explicitly invalid and do not compare partial call totals.

## R2 — driver protocol

The original `probe_mutant_driver.py` was copied unchanged and rerun (`raw-probe_mutant_driver.txt`). Its old assertion expects three simultaneous oracles; that assertion now fails because the driver is serial. Its original fake sys object also lacks exit(), which the fixed driver now calls on failure.

`check_fixed_observers.py` supplies sys.exit and changes observer expectations, without modifying the driver:

- All-good: exit 0, peak one oracle.
- Failed M00: exit 1, peak one.
- Planned test ran but did not kill: exit 1, peak one.
- One of two planned tests killed but the other did not: exit 1, even though the mutant has a failure.

`fixed-driver-observations.json` records the outputs. `child-exit-guards.json` records seven lower-level cases: successful oracle and expected kill accepted; failed tests with exit 0, passed tests with exit 1, exit 2, signal exit and no tests refused. These guard probes use lightweight fakes, no real parallel workers.

## R3 — former survivors and serial result

The original `probe_survivors.py` runs unchanged and still distinguishes the bad mutations from correct wiring (`raw-probe_survivors.txt`, `survivor-counterexamples.json`). This does not mean they still survive: the new supplied wiring tests now kill both M13 and M17.

`run_serial_mutants.py` invokes the fixed script's actual serial entrypoint against the archived head committed in a throwaway repository. `mutants-console.txt`, `mutants/summary.json`, per-mutant oracle/results and `mutants-run.json` show:

- **22/22 actual mutants killed; M00 passes; driver exit 0**.
- 23 entries including M00, **29 selected tests in every oracle**.
- Every planned test is among each mutant's actual failures.
- Fresh run: **265.20 seconds**, below the 270-second process limit. No full matrix runs; H08 is the small ten-run smoke cell in each oracle. The process-group timeout was not needed.

`saved-mutant-verification.json` independently checks the implementation's corresponding saved summary and that each planned failure appears in its oracle text. The historical result is now correctly documented as 18/20 plus the passing M00; the new result is separately 22/22 plus M00.

## Tests, red run and recorded data

`run_tests.py`: **29 passed** on head; the same test file against parent gives **1 failed, 28 passed**. The sole red is the missing-item regression. The two wiring tests correctly pass on the parent because their red cases are M13/M17, not an existing defect in the original good wiring.

`readme.txt`: README checker passes. `collection.txt`: **2,284 tests collected**. `saved-suite-verification.json`: the five supplied seed logs each contain **2,274 passed, 3 skipped, 7 xfailed**; full suites were not rerun.

`saved-cell-flags.json`: fixed logic reproduces the saved flags of **127** matrix/follow-up drain cells, zero differences. `data-integrity.json`: all three saved results.json files are byte-identical across this fix. No backend/app source changes (`app-scope.txt`).

## R4 — decision A is accepted; wording is not fully reconciled

The new §6 note replaces the earlier repeatability acceptance gate: no fixed baseline is accepted on this laptop; later cards need before/after measurements on the same cells in the same session. The gap-audit status, resume-evidence §10 and later baseline README note correctly record that decision. Repeatability is not pending, and this re-check does not ask for another matrix.

However, the current report generator at scripts/load/report.py:27 still writes “This is a relative baseline for later changes on the same machine.” The same introduction remains in:

- the main baseline README:8;
- the main summary:3;
- rerun-host-sleep/summary.md:3;
- idle-rollbacks/summary.md:3.

Spec §7 still requires that “relative baseline for later changes” wording in the first paragraph. The later same-session note does not appear in the standalone generated reports.

This was reproduced by copying the saved JSON to `regenerated-report/` and generating a fresh summary with the fixed archive's reporter. Its first paragraph still advertises use for later changes, with no same-session/no-historical-control condition. `decision-a-document-hits.json` and `decision-a-status.json` record both the corrected policy locations and the remaining mismatches.

R4 therefore remains open for this documentation consistency issue. Update the template/mandatory wording and report introductions while preserving the measured data. Historic reviewer reports and raw numeric artifacts are not current comparison instructions and were not treated as documents to rewrite.

The user-noted stray ')' after f5b243c in the gap-audit row remains. It is a known cosmetic issue, not a new runtime finding.

## Not run / not claimed

- No full matrix, new throughput benchmark, PostgreSQL/idle measurement, full backend suite, deployed scenario gate, frontend/browser check or hosted CI.
- No external network audit, package install/download, API key or live-provider use. Localhost sockets were used only by the authorized focused/H08 tests.
- Hosted CI remains unverified. No exploitability or capacity conclusion is made.
- No remediation was applied. Only this new evidence directory and the requested re-check file were written in the original checkout.
