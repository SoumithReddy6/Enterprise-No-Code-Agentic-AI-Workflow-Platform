# Vite 8.2.6 review — 2026-12-20

Reviewed commits: `0d69c507bfee76ac8aae1c2e4890712ba87da6e3..df92e61d4164757e44ee61bfe383475366d16549` on `codex/retrieval-answerability-safety`.
Card: none (PR #18 frontend CI security fix).
Evidence: `evals/results/vite-8.2.6-2026-12-20/`.
Reviewer: Codex (ChatGPT app, local repository). Coordinator: Claude Code.

## Review (as received)

**Verdict:** pending required independent verification. No defect reproduced in the checks completed so far. Network and browser approval requested from the user. The fresh install, live audit and browser gate are pending.

### Findings

| Id | Severity | File:line | Finding |
|---|---|---|---|
| — | — | — | No reproduced finding in the completed checks. |

### What I ran

All execution probes ran in temporary archives of the specified commits. Reviewer outputs are in
`evals/results/vite-8.2.6-review-2026-12-20/`.

| Check | Result |
|---|---|
| Pin, entire lockfile and policy comparison | Pass. `probe-lock.cjs`, `probe-lock.txt`. |
| All declared inbound WASM-runtime ranges and all resolved incident ranges of changed packages | Pass. 53 resolved head ranges. |
| Published Vite versions, local npm cache | Cached registry response dated 2026-12-20 21:28:14 UTC lists 8.2.4 and 8.2.6, omits 8.2.5. Latest is 8.4.4. `cached-registry-check.txt`. Fresh registry and advisory lookup pending. |
| Installed dependency versions (copied to a separate archive) | 277 package paths match the head lock, 90 absent optional entries, zero missing required entries, zero version mismatches. `offline-installed-versions.txt`. |
| Frontend `npm test` | 132 passed, 0 failed, exit 0. `offline-test.txt`. |
| Frontend typecheck | Exit 0. `offline-typecheck.txt`. |
| Frontend lint | Exit 0. `offline-lint.txt`. |
| Frontend build | Exit 0, Vite 8.2.6 banner. `offline-build.txt`. |
| Saved implementer logs | Gates, install attempts and red output agree with the recorded aggregate counts. `saved-evidence-check.txt`. |
| Fresh `npm ci` and live `node scripts/audit-gate.mjs` | Pending user approval for network access. The four executed frontend commands used copied dependencies. |
| `npm run test:browser` | Pending user approval. Implementer log records 68/68. |
| Backend, deployed scenario gate, mutants | Outside the dependency-only fix scope. No runs. |
| Hosted CI | Pending push. Unverified. |

### Claims checked against the evidence

1. **Lowest published fix.** For the recorded range `>=8.2.0 <8.2.5`, npm SemVer matches 8.2.4 and excludes 8.2.6.
   The local cache corroborates the missing 8.2.5 and existing 8.2.6. The saved option C install
   reports ETARGET for 8.2.5. This is good corroboration from saved inputs. Independent live advisory,
   registry and publish-time checks remain pending.
2. **Lock scope.** The complete lock comparison finds 19 existing package version changes, four
   new package entries, four flag-only changes and the root pin change. There are 364 entries
   before and 368 after, including the root. No removed entry or changed top-level lock key.
   Every changed package is `vite` or reachable from it through resolved dependency, optional
   dependency or peer dependency edges. The manifest changes exactly the Vite pin. In detail:

   - `vite` 8.2.4 → 8.2.6; `rolldown` 1.2.7 → 1.2.19; each of its 15 existing platform bindings
     1.2.7 → 1.2.19.
   - `@oxc-project/types` 0.148.0 → 0.156.0; `@napi-rs/wasm-runtime` 1.2.3 → 1.2.6.
   - Four additions: `@rolldown/binding-wasm32-wasi` 1.2.19 and its nested
     `@emnapi/core` and `@emnapi/runtime` 2.0.0-beta.2 plus `@emnapi/wasi-threads` 2.2.0.
   - The top-level `@emnapi/core`, `@emnapi/runtime`, `@emnapi/wasi-threads` and
     `@tybys/wasm-util` drop their `dev` flags with their versions intact. The production
     `vinext` has a `vite` peer range of `^8.0.0`, which supplies the production path.
     `vitefu` remains 1.1.3.
   - Every dependent of `@napi-rs/wasm-runtime` in the head lock was checked, including
     the new binding (exact 1.2.6) and the existing optional Tailwind wasm32 binding
     (`^1.1.1`, which includes 1.2.6). Tailwind also declares the runtime in its bundle.
     The runtime's peer ranges (`^1.7.1 || 2.0.0-beta.2`) match its resolved locked
     `@emnapi/core` 1.10.0 and `@emnapi/runtime` 1.11.3. This is a lock compatibility
     check; the optional wasm32 binaries were not exercised on macOS.

3. **Audit policy.** No `overrides` in the manifest, no changes to the audit gate, and
   `frontend/audit-exceptions.json` is byte-for-byte unchanged with an empty exceptions array.
   No backend or application-source changes. All changes in scope.
4. **Red run and gates.** The saved red log shows exit 1, 5 moderate and 1 critical, and
   names GHSA-p4f5-76q4-ffq7. The saved green log shows exit 0 and 5 moderate, 5 total.
   The saved frontend logs show 132/132, typecheck/lint/build exit 0 and 68/68 browser.
   The four copied-tree frontend runs reproduce the corresponding results. The live red
   run was not repeated, and the fresh install and live green audit remain pending.
5. **README and security-hardening.** Both explicitly say the frontend audit is not clean.
   The lock scope and recorded aggregate gate counts agree. The five moderate findings
   are package findings, with the advisory objects potentially more numerous. The detailed
   affected-package and advisory counts were not independently checked against a raw live
   report yet. The resolver debug logs, original registry version/time response and the
   6,029 removed browser warning lines were not committed, so the specific historical
   counts and dates cannot all be cross-checked from saved logs. The report appropriately
   limits its claims about the cause of the resolver loop and hosted CI.

## Recorded after the review

| Id | Reproduced by the coordinator | Action |
|---|---|---|
| — | No finding to reproduce. Before the commit the coordinator compared every lock version with `0d69c50` (vite, rolldown and its 15 bindings, `@oxc-project/types`, `@napi-rs/wasm-runtime`, 4 new wasm32 entries; no other version change; `@napi-rs/wasm-runtime` 1.2.6 is inside `^1.1.1` of `@tailwindcss/oxide-wasm32-wasi`) and re-ran `node scripts/audit-gate.mjs`: passed, 5 moderate. | None. |

The three items the review left pending (fresh `npm ci`, live audit gate, browser tests) were
closed by hosted CI instead of a reviewer network run (user decision A, 2026-12-20): the branch was
pushed after the review, and CI ran these on clean GitHub runners at `df92e61`.

- `frontend` (push run 50685309526): `npm ci` "added 277 packages" (matches the 277 package paths
  in the review's installed-version probe); `node scripts/audit-gate.mjs` "passed, no high or
  critical advisories (reported: 5 moderate, 5 total)". The PR run 50685315685 also passed.
- `browser-layout` (push run 50685309526): `npm run test:browser` 68 passed. The PR run also passed.

Hosted CI on the final commit `df92e61`: 12 of 12 checks passed (six jobs, push and PR runs:
Regression checks 50685309526 and 50685315685, Production workflow scenarios 50685309468 and
50685315678). The audit is not clean: 5 moderate findings remain.
