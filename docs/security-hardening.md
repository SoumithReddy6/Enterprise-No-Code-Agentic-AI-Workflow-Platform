# Dependency and authentication hardening

## Registration

`AUTH_REGISTRATION_MODE` is read at server startup. Restart the API after changing it.

| Mode | Policy |
| --- | --- |
| `closed` (default) | Only initial setup can create an account. Existing accounts and sessions remain valid. |
| `invite` | Every registration, including initial setup, requires an unused, unexpired invitation. |
| `open` | Explicit local-development choice; every valid registration may create a workspace. |

Invalid mode values fail startup. Unauthorized registrations receive the same 403 message before password hashing or checking email availability. The public status endpoint exposes setup/policy for the sign-in UI, not an account directory. A transaction protects initial ownership and invitation consumption; concurrent redemptions cannot create multiple accounts. Failed account creation rolls back token consumption.

From the repository root, generate a token for one person (shown once on stdout; send it privately):

```bash
.venv/bin/python -m scripts.auth_admin invite --email colleague@example.com --hours 24
```

Tokens contain 256 bits of randomness; only SHA-256 digests are stored. An optional email binding restricts redemption. Expiry is 1–168 hours, default 24. The command does not change the registration mode or create an account. Set `AUTH_REGISTRATION_MODE=invite` and restart to redeem. Switch back to `closed` afterward if desired. Newly created accounts still receive separate workspaces; invitations do not grant access to an existing workspace.

## Login budgets and recovery

Both normalized account email and ASGI client IP have persistent budgets. Unknown emails use the same budget and dummy password-hash path as known accounts. Before hashing, a short transaction reserves an attempt against both budgets. This prevents a concurrent burst from racing the counters. Requests denied during cooldown perform no PBKDF2 and receive HTTP 429 with `Retry-After`; they do not extend the cooldown. The application returns immediately rather than occupying worker threads with sleeps.

After attempts five through nine, cooldowns are 1, 2, 4, 8, and 16 seconds. The tenth allowed attempt sets a 900-second lockout. Budgets expire after 15 minutes without an admitted attempt. To accumulate ten failures, attempts must respect the earlier cooldowns. Ten immediate requests instead yield five password checks and five cooldown responses. The eleventh admitted-sequence request is denied before hashing, even if its password is correct. This policy was explicitly selected by the user.

A successful login clears that account's reservation and a same-account IP budget when no newer attempt has arrived. It cannot erase concurrent newer attempts or an IP budget containing attempts against other accounts. Resets are ordered by attempt admission: a later successful login clears older reservations even if an older hash finishes afterward, while a success admitted earlier cannot erase later reservations. This boundary is regression-tested. In-flight attempts count conservatively until success, so bursty legitimate logins may also receive cooldown responses. Expired budget rows are cleaned in bounded batches. Budget subjects are stored as hashes, not plaintext email/IP; hashes are pseudonymous, not anonymous.

A locked legitimate user can wait for `Retry-After` to expire, or ask the machine/database operator to run:

```bash
.venv/bin/python -m scripts.auth_admin unlock --email owner@example.com --ip 127.0.0.1
```

Use the actual ASGI peer address. Either argument can be used alone, but another blocking budget may remain. This command only clears budgets; it does not change passwords, grant sessions, or disable authentication. There is no public unlock endpoint. Operator database access is required.

The CLI loads `.env` without overriding existing environment variables and uses `DATABASE_URL`, or `DATA_DIR/workflows.db` (default `.data/workflows.db`). For an explicit database:

```bash
.venv/bin/python -m scripts.auth_admin --database-url sqlite:////absolute/path/workflows.db unlock --email owner@example.com --ip 127.0.0.1
```

### Client IP boundary

The application uses `request.client.host`; it never trusts raw `X-Forwarded-For` or `X-Real-IP`. A deployment may configure its ASGI server to accept client addresses only from explicitly trusted proxies that overwrite incoming forwarding headers. Never use an unrestricted proxy allowlist.

The bundled frontend proxy remains loopback-only and does not forward caller-supplied IP headers. Consequently its users share a loopback IP budget; per-account budgets still work. This is conservative for the current single-user local deployment. Public multi-user deployment needs a trusted reverse-proxy configuration that establishes the real client address. Application budgets mitigate guessing/hash work; they do not replace ingress connection/request limits for distributed denial-of-service protection. Existing authenticated sessions are not revoked by a login lockout.

## Dependencies and Chroma retirement

The live audit found four distinct Chroma advisories and a pip advisory (duplicate advisory aliases may appear in the JSON). [GHSA-f4j7-r4q5-qw2c](https://github.com/advisories/GHSA-f4j7-r4q5-qw2c) records no patched version. Following the authorized fallback, Chroma was removed from installation requirements, adapter code, backend capabilities and indexing settings, and uninstalled from this virtual environment. No advisory exclusions were added.

Existing original documents and metadata are not deleted or silently migrated. Existing Chroma search/build requests fail with an instruction to rebuild with FAISS. Open the KB configuration, select FAISS and its `flat` index method, and rebuild; original uploads remain available. Authorized index cleanup after rebuild/deletion removes the retired per-segment directory directly, without importing Chroma, and preserves other index directories. No existing user KB was rebuilt during these tests.

pip is upgraded to 26.2.1. As of 2026-10-05 the backend pins `urllib3` 2.8.0 and `pypdf` 6.19.0 (six advisories in the previous pins; `pypdf` parses uploaded PDFs). On 2026-10-05 the frontend pinned `@cloudflare/vite-plugin` 1.62.5 and `wrangler` 4.147.0 to bring `undici` 7.29.1. On 2026-10-06 [GHSA-wq5f-xc86-pv6w](https://github.com/advisories/GHSA-wq5f-xc86-pv6w) (`sharp` <0.35.5) reached the same chain through `miniflare`, which pins `sharp` to exactly 0.35.4 in every published release. Neither package was used: the Vite config does not register the Cloudflare plugin, and no script runs `wrangler`. Both were removed instead of overriding `miniflare`'s pin or adding an exception, which removed 86 packages and changed no remaining version. `@cloudflare/workers-types` stays as type declarations only. The formatter `oxfmt` is pinned at 0.72.0, which brings `tinypool` 2.2.0, and `source-map-js` is updated to 1.2.2; these two chains were the high advisories outside the reviewed exception, and they were cleared by updating the parents, not by an exception. The unused `shadcn` scaffolding CLI was removed (`@shadcn/react` remains); run `npx shadcn@latest` when adding components. No change used `--force` or `--legacy-peer-deps`.

On 2026-11-11 the gate failed closed on [GHSA-xqc2-xf4c-x3h3](https://github.com/advisories/GHSA-xqc2-xf4c-x3h3) (critical, published 2026-11-10: unauthenticated remote code execution in React Server Components; `react-server-dom-webpack` >=19.2.0 <19.2.9). `react-server-dom-webpack` is a direct dependency (the RSC runtime of `@vitejs/plugin-rsc`). It is pinned at the lowest fixed release, 19.2.9; its peer range `^19.2.9` moves `react` and `react-dom` to 19.2.9 as well. The lockfile changed only these three versions. No exception was added.

On 2026-12-20 the gate failed closed on [GHSA-p4f5-76q4-ffq7](https://github.com/advisories/GHSA-p4f5-76q4-ffq7) (critical, published 2026-12-16: a network-exposed Vite dev server permits remote code execution; `vite` >=8.2.0 <8.2.5). The advisory names 8.2.5 as the first fix, but 8.2.5 is not published on npm; `vite` is pinned at 8.2.6, the lowest fixed release that is published. The lockfile changed only `vite` and its own dependency subtree (`rolldown` 1.2.7 → 1.2.19 with its platform bindings, `@oxc-project/types`, `@napi-rs/wasm-runtime`, and a new optional wasm32 binding); `vitefu` and every other package kept their versions. No override and no exception were added. After the change the gate passes with 5 moderate findings (`fast-uri`, `terser`, `satori` through `@vercel/og` and `vinext`): the frontend audit is not clean. Evidence: `evals/results/vite-8.2.6-2026-12-20/`.

On 2026-12-23 both gates failed closed on two advisories that GitHub published on 2026-12-22:

- [CVE-2026-150312](https://github.com/advisories/GHSA-vxwm-8m4v-3m2w) (high; `pypdf` <7.2.0). `pypdf` split a whole `/ToUnicode` CMap line into tokens before it checked the size limit. Relay reaches this code: text extraction of an uploaded PDF reads the CMaps. A 13.9 KB test PDF raised the extractor process from 41 MB to 283 MB; with the new version the peak is 86 MB.
- [GHSA-mc5p-3gj7-h877](https://github.com/advisories/GHSA-mc5p-3gj7-h877) (high; `es-toolkit` >=1.26.0 <1.53.1): code injection through the options of `template` in `es-toolkit/compat`. Relay does not reach it: only `recharts` 3.8.0 uses `es-toolkit`, it does not import `template`, and no page imports the chart component. The lockfile entry moves from 1.52.0 to 1.53.1, the lowest fixed release, inside the range that `recharts` accepts. No other package changed.

`pypdf` is pinned at **7.4.2**, not at 7.2.0, the lowest release that satisfies the gate. The `pypdf` project published six more advisories after 7.2.0, and 7.4.2 is the lowest release that fixes all of them. On 2026-12-23 the databases that pip-audit reads did not list them, so the gate alone does not show the difference. Text extraction reaches three of the six, and each one was reproduced on 7.2.0 through Relay's extractor: [GHSA-q6rc-4jr6-xr5p](https://github.com/py-pdf/pypdf/security/advisories/GHSA-q6rc-4jr6-xr5p) (an earlier split of the same CMap), [GHSA-rvrg-hgq3-7xhv](https://github.com/py-pdf/pypdf/security/advisories/GHSA-rvrg-hgq3-7xhv) (decoded page contents are kept) and [GHSA-rv89-cpj4-746j](https://github.com/py-pdf/pypdf/security/advisories/GHSA-rv89-cpj4-746j) (ASCII85 filter). `backend/tests/test_pdf_extract.py` has one memory test for each. This is a major version, but its runtime requirements did not change and Relay uses only `PdfReader` and `extract_text`.

No exception was added. **The dependency set is not clean.** The npm audit still reports 5 moderate findings (`fast-uri`, `terser`, and `satori` through `@vercel/og` and `vinext`). `pypdf` 7.4.2 also still keeps each decoded `/ToUnicode` CMap until the end of the document, and Relay reaches this code: a 72 KB test PDF with 48 pages used 53 MB, and the memory increases with each page. The upstream fix ([PR 4676](https://github.com/py-pdf/pypdf/pull/4676), merged 2026-12-19) is in no release, and no advisory was found for it on 2026-12-23.

The ingestion path has a 300-second limit for each document but no memory limit: the CPU and address-space limits in `backend/app/pdf_extract.py` apply only when that file runs as a program, and ingestion runs `backend.app.vector_extract`. This is open defect DEF-11 in [`defects.md`](defects.md).

`pypdf` 7.x extracts text with different whitespace: on the two PDFs in `evals/real/` it no longer splits words (`Y ou` is now `You`), and every other character is the same. An existing index keeps its text until it is rebuilt. The grounding gate was not run again with the new text. Evidence: `evals/results/audit-pypdf-es-toolkit-2026-12-23/`.

CI upgrades pip, installs the application and pip-audit 2.10.1 into a fresh environment, then runs `python -m scripts.pip_audit_gate` (since 2026-12-11; before that, `python -m pip_audit`), described below. A local virtualenv can hold packages the project does not declare - for example an unrelated `kubernetes` install pulling in `oauthlib` - so audit the declared set with `pip-audit -r backend/requirements.txt` when the environment is not fresh. Frontend CI runs `node scripts/audit-gate.mjs`, described below, including build dependencies. Audits run on push/PR/manual dispatch and weekly Monday at 09:23 UTC. Registry failures also fail CI.

### Accepted residual vulnerability

`frontend/scripts/audit-gate.mjs` fails on every high or critical npm advisory except those listed in `frontend/audit-exceptions.json`. An exception passes only if the advisory and package match, the advisory's vulnerable range is the reviewed one, every installed dependency path to the package matches a reviewed path with the reviewed versions, no compatible patched release of the package is published, and the expiry date has not passed. The gate fails closed: any input it cannot trust fails, and absent data is never read as "nothing blocking".

- **Commands.** `npm audit` counts as completed only when it exits 0 with no findings or 1 with findings. `npm ls` and `npm view` must exit 0. A command that is killed by a signal, cannot start, or prints something other than JSON fails the gate.
- **Report.** The report and its `vulnerabilities` must be objects. Metadata must give integer counts for info, low, moderate, high, critical and total. Every finding must name itself, carry a known severity and a non-empty `via`. Each `via` is either a reference to another finding in the report or a complete advisory record (package, GHSA URL, severity, range), and duplicate records must agree. A finding's severity must be at least that of its own advisory records and no higher than the most severe entry in its `via` (a parent can sit below a referenced finding, since npm rates it only by the advisories that reach it). Every high or critical finding must lie on an accepted path, however its `via` is represented. The counts must reconcile with the findings, per severity and in total. An audit-service error fails.
- **Installed tree.** `npm ls` must report no errors or problems, and no node on the tree may be missing, invalid or extraneous, or lack a valid version.
- **Registry.** The published version list must be non-empty, all valid semver, and include the installed version. Prereleases never count as a patch.

The evaluator (`audit-gate-core.mjs`) is tested directly, and the CLI is tested end to end against a fake `npm` that returns controlled output and exit codes. A pass with an exception prints **accepted residual vulnerability - not a clean audit**. Exceptions are never extended automatically; renewal is a new review.

**No exception is in force (since 2026-12-04).** GitHub withdrew [GHSA-vfj7-8cjw-p6xm](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm) on 2026-10-23 as "not a practically exploitable vulnerability", so `npm audit` no longer reports it, and the exception below was removed instead of renewed. If the advisory is published again, the gate fails closed (`tests/audit-gate-cli.test.ts`). The gate tests keep the exception as a fixture (`tests/fixtures/audit-exceptions-braces.json`). Evidence: `evals/results/audit-braces-2026-12-04/`.

The removed exception, as reviewed on 2026-10-05, until **2026-12-04**: [GHSA-vfj7-8cjw-p6xm](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm), stack-exhaustion denial of service in `braces` 3.0.3, through `vinext@1.0.0-beta.9 > vite-plugin-commonjs@0.10.4 > vite-plugin-dynamic-import@1.6.0 > fast-glob@3.3.3 > micromatch@4.0.8 > braces@3.0.3`. No patched `braces` release exists, and npm's only proposed fix downgrades `vinext` to 0.0.15. `vinext`'s CLI imports the plugin with its config loader, so the code is loaded in development, build and the production process; it is used only by development, build and configuration transformation of glob patterns from this repository's source, and no request data or user input reaches it. The gate fails as soon as a compatible patched `braces` is published, the path changes, or the date passes.

### Accepted residual vulnerability (Python)

`scripts/pip_audit_gate.py` is the Python counterpart of the npm gate. It runs `python -m pip_audit --format json --aliases` once, with no `--ignore-vuln` flag, and decides from the full report against `backend/audit-exceptions.json`. Each entry has exactly five keys: `id` (one full PYSEC or GHSA id), `package`, `reason`, `reviewed` and `expires` (YYYY-MM-DD). The gate fails closed:

- **Findings.** A finding fails unless an entry names exactly its id and package. An entry holds through its `expires` day, never after. A listed finding that now has a published fix fails. An entry that matches no finding fails as stale, so it cannot silently accept the same advisory if it comes back.
- **File.** The file fails as malformed on anything other than the documented shape: a repeated JSON member (for example two `expires`), an unknown key, an id that is not one full PYSEC or GHSA id (no wildcard, prefix or empty id: no blanket ignore), a non-canonical package name, an empty reason, an invalid date, `reviewed` after `expires` or after today, or a duplicate id.
- **Command.** pip-audit must print a JSON report of the documented shape and exit 0 with no finding or 1 with findings. A repeated JSON member fails the report. A skipped record must be exactly a name and a nonempty `skip_reason`; any other record with `skip_reason` fails, so it cannot hide its `vulns`. A network failure prints no report and fails the gate. Skipped dependencies are listed in the output.

The gate is tested with fake pip-audit results and an injected date (`backend/tests/test_pip_audit_gate.py`; no network, no real clock). A pass with an exception prints **accepted residual vulnerability - not a clean audit**. Exceptions are never extended automatically; renewal is a new review.

**In force: no exception** (`backend/audit-exceptions.json` has an empty list since 2026-12-20).

**Closed 2026-12-20: four orjson advisories** (accepted 2026-12-11 until 2026-12-25, user decision 2026-12-11; removed by user decision A, 2026-12-20). pip-audit reported four advisories in `orjson` 3.12.0:

| Advisory | Aliases | OSV summary | Function | Affected (OSV) |
|---|---|---|---|---|
| [PYSEC-2026-4403](https://osv.dev/vulnerability/PYSEC-2026-4403) | CVE-2026-111182, GHSA-8w9h-qcf8-jg86 | Hash collisions can substitute one JSON object key for another | `loads` | 2.0.10 – 3.13.0 |
| [PYSEC-2026-4404](https://osv.dev/vulnerability/PYSEC-2026-4404) | CVE-2026-111186, GHSA-gxwc-9pfr-x84p | Heap buffer overflow when serializing strings followed by numbers | `dumps` | 3.12.0, 3.13.0 |
| [PYSEC-2026-4405](https://osv.dev/vulnerability/PYSEC-2026-4405) | CVE-2026-111189, GHSA-xx49-6mph-j9xm | Use-after-free when decoding a released memoryview | `loads` | 3.5.0 – 3.13.0 |
| [PYSEC-2026-4406](https://osv.dev/vulnerability/PYSEC-2026-4406) | CVE-2026-120506, GHSA-x24x-6cph-g679 | Heap buffer overflow when closing nested arrays | `dumps` | 3.8.4 – 3.8.9, 3.10.6 – 3.13.0 |

Why the exception was needed (2026-12-11): OSV listed `last_affected` 3.13.0 for all four, 3.13.0 was the latest orjson on PyPI, and `langsmith` and `langgraph-sdk` required `orjson`. The [Trail of Bits post of 2026-12-10](https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/) named three ways out: the standard library `json`, `jiter`, or the patched fork `meteorjson`.

How it was closed (2026-12-20, read from PyPI and OSV that day):

- No fixed orjson exists. PyPI's latest is still 3.13.0 (2026-10-07). OSV changed the four records on 2026-12-14; all four still list 3.12.0 and 3.13.0 as affected, and none names a fixed release.
- `langsmith` 0.16.11 and `langgraph-sdk` 0.4.16 (both 2026-12-10) are the lowest releases that replace `orjson` with `meteorjson>=3.13.0`. Both import the module by its own name (`from meteorjson import ...`, `import meteorjson as orjson`); `meteorjson` 3.13.0 installs only the `meteorjson` module, so no `orjson` module is installed.
- `backend/requirements.txt`: `langgraph-sdk` 0.4.6 → 0.4.16, `langsmith` 0.12.2 → 0.16.11, `orjson==3.12.0` removed, `meteorjson==3.13.0` added. The other pins accept these: `langgraph` 1.2.11 needs `langgraph-sdk>=0.4.2,<0.5.0`; `langchain-core` 1.6.2 needs `langsmith>=0.3.45,<1.0.0`.
- With the new set, the real pip-audit reports no finding. The four entries then failed as stale, as designed, and were deleted. Three tests in `backend/tests/test_pip_audit_gate.py` guard the removal (review R2, 2026-12-20): no requirement in `backend/requirements.txt` names `orjson` with any specifier (parsed as requirement syntax); the `langsmith` and `langgraph-sdk` pins are at least 0.16.11 and 0.4.16, since older releases pull `orjson` back in; and the environment that runs the tests has no `orjson` distribution and no importable `orjson` module. In CI that environment is a fresh install of `backend/requirements-dev.txt`; a local `.venv` that still holds `orjson` fails the last test until it is reinstalled.

**Residual risk: `meteorjson`.** It is a new fork (first and only release 3.13.0, 2026-12-09; PyPI classifier "Development Status :: 3 - Alpha"). OSV has no record for it. That is no evidence of safety for an 11-day-old package. Relay still never imports a JSON library of this kind itself; `langgraph_sdk` and `langsmith` load `meteorjson` in every backend process (import check: after `import langgraph.graph`, `meteorjson`, `langgraph_sdk` and `langsmith` are in `sys.modules`, and `orjson` is not). The tracing reading of 2026-12-11 is unchanged: `langsmith` serializes trace data only when `LANGSMITH_TRACING[_V2]` / `LANGCHAIN_TRACING[_V2]` is `true` in the environment. The weekly scheduled audit picks up any new `meteorjson` advisory. Evidence: `evals/results/orjson-review-2026-12-20/` (and `evals/results/orjson-exception-2026-12-11/` for the original exception).

## Verification

[Saved audit summary](security-audit-2026-09-19.json): pip-audit reports zero vulnerable packages among 129 installed packages; npm audit reports zero advisories at all severities. `pip check` reports no broken requirements. Audits describe known advisories at the time of execution, not a guarantee of vulnerability absence.

Frontend: 24 tests, typecheck, lint and production build pass. Backend: **288 tests pass**, with four upstream deprecation warnings. The isolated knowledge-service smoke passes ingestion, four search modes, real Retrieve → Agent → Response execution, rebuild/source retention, removal/revocation, and internal service authentication. `git diff --check` passes.

Authentication concurrency and recovery were exercised against real SQLite storage, including concurrent first registration, single-token redemption, cross-IP account lockout, per-IP spraying, restart persistence, and before/after-success attempt ordering. PostgreSQL-specific row/advisory locking is implemented but has **not** been live-tested in this environment. No hosted CI run, production deployment, commit or push was performed. The existing running local stack was not restarted; restart it to load these runtime changes.

The real service smoke requires installed Ollama `embeddinggemma:latest` and `llama3.1:latest` (optional `SMOKE_OLLAMA_MODEL` override). Its obsolete prose-only demo fixture could not satisfy the existing grounded contract; it now uses the same real llama3.1 model as the generation suite. The initial failure and corrected rerun are recorded rather than attributed to dependency incompatibility.

```bash
.venv/bin/python -m pytest backend/tests -q
.venv/bin/python -m scripts.check_knowledge_services
.venv/bin/python -m scripts.pip_audit_gate
cd frontend
cd frontend && node scripts/audit-gate.mjs
npm test
npm run typecheck
npm run lint
npm run build
```
