# vite 8.2.6, 2026-12-20

CI on PR #18 failed in the frontend job: the npm audit gate reported the critical advisory
[GHSA-p4f5-76q4-ffq7](https://github.com/advisories/GHSA-p4f5-76q4-ffq7) (vite, a network-exposed
dev server permits remote code execution; published 2026-12-16; affects >=8.2.0 <8.2.5; the
advisory names 8.2.5 as the first fix). `frontend/package.json` pinned vite 8.2.4. Not caused by W05.

**Status: done.** `vite` is pinned at **8.2.6**, the lowest fixed release that is published on
npm (8.2.5 does not exist there). Plain pin change (option B); no `overrides`, no audit exception,
no `--force`, no `--legacy-peer-deps`. The audit gate passes with 5 moderate findings: **the
frontend audit is not clean**.

## Red

`node scripts/audit-gate.mjs` on the lock at `0d69c50` (vite 8.2.4 installed): FAILED, 5 moderate
and 1 critical; "Unaccepted critical advisory GHSA-p4f5-76q4-ffq7 in vite (>=8.2.0 <8.2.5)"
(`red-audit-gate.txt`).

## What happened

1. `npm install vite@8.2.5 --save-exact` (npm 11.9.0, Node 24.14.0) ran for 72 minutes with no
   end. The npm debug log reached about 207,000 lines. It repeated one cycle: place `vite@8.2.5`
   for the root; place `vitefu@1.1.4` for `@vitejs/plugin-rsc@0.5.34` (an attempt to move vitefu
   1.1.3 -> 1.1.4); place `vite@8.4.4` for vitefu (its peer range `^3.0.0 || … || ^8.0.0` accepts
   8.2.5); replace it with 8.2.5 again. The process was stopped. `package.json` and
   `package-lock.json` were unchanged; vite 8.2.4 and vitefu 1.1.3 stayed installed.
2. Option B with 8.2.5: the pin was edited by hand to `"vite": "8.2.5"`, then `npm install
   --no-audit --no-fund` ran once with a 10-minute limit. npm printed `ERESOLVE overriding peer
   dependency` warnings, then the debug log showed the same vitefu 1.1.4 / vite 8.4.4 cycle (about
   49,000 lines). The limit stopped it at 600 s (exit 130; `option-b-npm-install.txt`). The pin was
   edited back; the lock stayed byte-identical.
3. Option C with 8.2.5: `"vite": "8.2.5"` plus `"overrides": {"vite": "$vite"}`, then one
   install. It failed after 1 s: `ETARGET No matching version found for vite@8.2.5`
   (`option-c-npm-install.txt`). `package.json` was edited back; the lock stayed byte-identical.
4. Root cause: `npm view vite versions` lists `8.2.4` and then `8.2.6`; **8.2.5 is not
   published.** Publish times: 8.2.4 on 2026-10-06, 8.2.6 on 2026-11-09, latest 8.4.4 on
   2026-12-15. The audit range is `<8.2.5`, so 8.2.6 is outside it (npm's own `fixAvailable` is
   8.4.4). Without an 8.2.5 to fetch, attempts 1 and 2 kept trying other placements and did not
   converge.
5. Option B with 8.2.6 (user decision): `"vite": "8.2.6"`, no other edit, one `npm install
   --no-audit --no-fund` with the 10-minute limit: "added 5 packages, and changed 4 packages in
   3s", exit 0 (`option-b-8.2.6-npm-install.txt`). **This worked; option C was not needed.**

## Change

`frontend/package.json`: `"vite": "8.2.4"` -> `"8.2.6"`, nothing else.

`frontend/package-lock.json`, every entry that changed (versions before -> after):

| Package | Change | Why |
|---|---|---|
| `vite` | 8.2.4 -> 8.2.6 | the fix |
| `rolldown` | 1.2.7 -> 1.2.19 | vite's dependency |
| `@rolldown/binding-*` (15 platform bindings) | 1.2.7 -> 1.2.19 | rolldown's optional dependencies |
| `@rolldown/binding-wasm32-wasi` and its nested `@emnapi/core`, `@emnapi/runtime` (2.0.0-beta.2), `@emnapi/wasi-threads` (2.2.0) | new | new optional wasm32 binding of rolldown 1.2.19 |
| `@oxc-project/types` | 0.148.0 -> 0.156.0 | rolldown's dependency |
| `@napi-rs/wasm-runtime` | 1.2.3 -> 1.2.6 | the wasm32 binding pins 1.2.6 |
| top-level `@emnapi/core`, `@emnapi/runtime`, `@emnapi/wasi-threads`, `@tybys/wasm-util` | `dev` flag only, no version change | now also reached through `vinext` (a production dependency) -> vite |
| root | `devDependencies.vite` | the pin |

A script walked the new lock from `node_modules/vite` and found every changed entry inside vite's
dependency subtree. `vitefu` stays 1.1.3; no other package changed version; no top-level lock key
changed. One shared package: `@napi-rs/wasm-runtime` is also a dependency of
`@tailwindcss/oxide-wasm32-wasi` 4.2.1, which asks for `^1.1.1` (1.2.6 matches); that package is
optional, wasm32-only and not installed on this machine.

## Gates (after the change)

| Gate | Result | File |
|---|---|---|
| `node scripts/audit-gate.mjs` | passed: no high or critical advisories (reported: 5 moderate, 5 total) | `gate-audit-gate.txt` |
| `npm test` | 132 tests, 132 pass, 0 fail | `gate-test.txt` |
| `npm run typecheck` | exit 0 | `gate-typecheck.txt` |
| `npm run lint` | exit 0 | `gate-lint.txt` |
| `npm run build` | exit 0; the build banner says `vinext build (Vite 8.2.6)` | `gate-build.txt` |
| `npm run test:browser` | 68 passed (1.3 min); 6,029 known React Flow "Couldn't create edge" warning lines removed from the saved file (AGENTS.md "Known noise") | `gate-test-browser.txt` |

## Remaining findings

5 moderate: `fast-uri` 3.0.0–3.1.8 (4 advisories), `terser` 5.0.0–5.51.2, `satori` 0.0.27–0.33.4
through `@vercel/og` and `vinext`. **The audit is not clean.** The gate fails only on high and
critical advisories.

## Not claimed

- Why 8.2.5 is missing from npm (never published or removed): not checked.
- The exact path inside npm's resolver for the loops: the cycle is observed in the debug logs only.
- That 8.2.6 has no other advisory beyond what `npm audit` reports today.
- Hosted CI on the new commit: not run yet.
- The backend suite and the deployed gate: not run (no backend or script change).
