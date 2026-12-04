# The `braces` audit exception: review on its expiry date (2026-12-04)

Parent commit: `901e819` (main). The exception for GHSA-vfj7-8cjw-p6xm in
`frontend/audit-exceptions.json` expired on 2026-12-04. The policy says that an exception is
never extended automatically and that a renewal is a new review. This is that review.

## Finding: the advisory is withdrawn

`advisory.json` (GitHub advisory API, read 2026-12-04):

- `withdrawn_at: 2026-10-23T12:53:02Z`. The description says the advisory "has been withdrawn
  because it's not a practically exploitable vulnerability".
- `first_patched_version: null`; `braces` 3.0.3 is still the latest release (`latest-versions.txt`).

Because the advisory is withdrawn, `npm audit` no longer reports `braces` (`npm-audit.json`:
0 high, 0 critical, 5 moderate). The live gate already passed without using the exception
(`gate.txt`). So the exception was unused, and a renewal would accept a risk that no longer
exists.

## Decision: remove the exception, do not renew it

| File | Change |
|---|---|
| `frontend/audit-exceptions.json` | `exceptions: []` (the policy text is unchanged) |
| `frontend/tests/fixtures/audit-exceptions-braces.json` | New: the removed exception, as reviewed on 2026-10-05, marked as a test fixture |
| `frontend/tests/audit-gate.test.ts` | Reads the fixture instead of the live file. No assertion changed |
| `frontend/tests/audit-gate-cli.test.ts` | Runs the CLI on a copy of the two gate scripts next to a chosen exceptions file. The date-dependent branch is replaced by two fixed tests (an exception 30 days ahead is accepted; one that expired yesterday fails). Three new tests on the live file (below) |
| `docs/security-hardening.md`, `docs/design.md`, `docs/platform-reference.md`, `docs/status-report.md` | Say that no exception is in force, and why |
| `README.md` | 132 frontend unit tests (was 128; the 4 new tests) |

No gate code (`frontend/scripts/`) changed.

## New tests

| Test | On the parent's exceptions file (`red-parent-exceptions.txt`) |
|---|---|
| `the live policy no longer excepts the withdrawn braces advisory` | Fails |
| `if the braces advisory is published again, the live gate fails closed` | Fails: the parent accepts it |
| `the live gate passes a report with only moderate findings, and does not call it clean` | Passes (a guard) |
| `an expired exception fails through the real CLI and is not extended` | Passes (a guard; see M01) |

## Mutants (scratch copies of the gate scripts and tests)

| Id | Mutant | Result |
|---|---|---|
| M00 | No change | 34 of 34 pass (`mutant-m00-control.txt`) |
| M01 | The expiry check in `audit-gate-core.mjs` removed | Killed by the new CLI expiry test and the existing evaluator test (`mutant-m01-expiry.txt`) |

## Gates

| Gate | Result |
|---|---|
| Live audit gate (`gate.txt`) | Passed, no high or critical advisories (5 moderate, 5 total) |
| Frontend unit tests (`frontend-tests.txt`) | 132 passed |
| `npm run typecheck`, `npm run lint` | Pass |
| `python -m scripts.check_readme_claims` | Pass |

## Not done (follow-up)

The 5 moderate findings are below the gate's threshold and are not fixed here:
`fast-uri` and `terser` (non-breaking fixes available), and `satori` / `@vercel/og` through
`vinext` (fixed by `vinext` 1.4.7; the project is on `1.0.0-beta.9`). `vinext` 1.4.7 still
depends on `vite-plugin-commonjs` ^0.10.4 (`vinext-latest.json`), so the old `braces` chain
stays either way.
