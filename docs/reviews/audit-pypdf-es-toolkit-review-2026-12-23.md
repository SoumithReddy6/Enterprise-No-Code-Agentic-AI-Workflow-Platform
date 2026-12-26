# Audit pypdf and es-toolkit review — 2026-12-23

Reviewed commits: `464704a..b64bd8a26358b05fd3bd8b9ae613148f7731b7ee` (one local commit).
No card. Scope is PR #20 run 51397546856, both audit failures and the decision to pin 7.4.2.
[Submitted evidence](../../evals/results/audit-pypdf-es-toolkit-2026-12-23/README.md) · [Independent probes](../../evals/results/audit-pypdf-es-toolkit-review-2026-12-23/README.md).
Reviewer: Codex (ChatGPT app, local repository). Coordinator: Claude Code.

## Review (as received)

**Verdict: approve.** The user can push this commit. R1 affects opt-in tracing outside
the configured gates. Track it separately. No production code, existing test, exception
or invariant changed. The dependency changes address both gate failures.

### Findings

| Id | Severity | File:line | Finding |
|---|---|---|---|
| R1 | P2, nonblocking for this push | `backend/tests/test_pdf_extract.py:51-56` | An active tracemalloc session contaminates the first measurement. The helper then stops the caller's tracer. |

**R1 — Reproduced.** In a HEAD archive with the pinned development dependencies on
macOS Python 3.14.6, run `PYTHONTRACEMALLOC=1 python -m pytest backend/tests/test_pdf_extract.py -q --tb=line -p no:cacheprovider`.
Expect five passes and a peak for the extraction alone. Actual result in
[trace.txt](../../evals/results/audit-pypdf-es-toolkit-review-2026-12-23/trace.txt)
was 1 failed and 4 passed. The first bfchar case measured 32.4× against a 10× limit.
Ordinary measurement gave 4.02×. Starting an active tracer preserves earlier allocations
and its high-water mark. The unconditional stop clears tracing for later cases.
Use a fresh measurement process when tracing is already active. Keep the thresholds.
CI does not enable startup tracing. Its branch coverage option passed locally.
No scheduler or version failure reproduced in the ordinary runs.

### What I ran

| Check | Result |
|---|---|
| Python audit, isolated CI requirements on macOS 3.14.6 | Parent exit 1 only for CVE-2026-150312. HEAD exit 0. Both pip checks passed. An initial existing-environment audit found 61 unrelated findings in five packages. See the probe README for the environment difference. |
| npm audit gate, archived lockfiles | Parent exit 1 for GHSA-mc5p-3gj7-h877. HEAD exit 0. Five moderate findings remain in fast-uri, terser, satori, @vercel/og and vinext. |
| Five new tests, macOS 3.14.6 and Linux Alpine 3.12.14 | Each platform gave 5 failures on 6.21.4, 3 failures on 7.2.0 and 5 passes on 7.4.2. All failures were the planned memory assertions. Only delimited bfchar, retained page content and ASCII85 remained red on 7.2.0. |
| CPU throttling and coverage | Linux at 0.7 CPU passed on HEAD. At 0.5 CPU the ratios were 4.01, 5.68, 2.42, 0.12 and 5.81 against 10, 10, 10, 0.4 and 15. macOS ratios agreed within 0.01. Five passed with branch coverage on macOS. Linux ran isolated cases without project conftest. |
| Mutants | Reran M00–M05 in scratch. Control passed. Each mutation failed only its named case on the expected assertion. |
| Extraction | Compared all three versions on the submitted fixtures and six new PDFs. Checked resource limits inside vector extraction. |
| Not rerun | Per request, no five-seed suite, deployed gate or browser tests. No PostgreSQL, frontend build, grounding rerun or hosted CI. Linux Alpine is a local check, not a hosted runner. |

### Claims checked against the evidence

1. [pypdf](https://github.com/advisories/GHSA-vxwm-8m4v-3m2w) affects versions below 7.2.0.
   Ingestion reaches CMap parsing through vector_extract and page.extract_text.
   The [six subsequent project advisories](https://github.com/py-pdf/pypdf/security/advisories)
   require fixes through [7.4.2](https://github.com/py-pdf/pypdf/security/advisories/GHSA-rv89-cpj4-746j).
   Three affect the tested reader paths. The remaining writer and named-destination paths
   are outside normal extraction. [es-toolkit](https://github.com/advisories/GHSA-mc5p-3gj7-h877)
   affects 1.26.0 through versions below 1.53.1. Recharts imports 11 helpers, none
   of them template. Only the unused chart component imports Recharts. No applicable
   published advisory found for either new pin in the sources checked on December 23.
2. The only requirements and freeze delta is pypdf. Only one of 368 lock entries
   changed, with version, resolved URL and integrity for es-toolkit. npm integrity
   matches. Recharts 3.8.0 accepts 1.53.1 under ^1.39.3. No override.
3. Parent red runs and exact mutant kills checked independently. No evidence that
   normal scheduling moves these peaks across the thresholds. See R1 for tracing.
4. The existing unit PDF was identical. IRS changed on 58/62 pages and NIST on
   29/129. Removing whitespace left every page identical. 7.2.0 and 7.4.2 were
   identical. Ligatures, columns, rotation, Greek/CJK, Hebrew and mixed scripts
   matched exactly on all three releases. This result covers the sampled documents.
   Whitespace can still change chunks after reindexing. Grounding scores remain historical.
5. DEF-11 is correctly open. Ingestion runs vector_extract and imports pdf_extract,
   bypassing its main-only resource limits. Both CPU and address-space limits were
   infinite during the probe. The 300-second timeout and output checks do not cap
   parser memory. The retained CMap risk remains. No claim of a DEF-11 fix.
6. Recomputed all five TSV comparisons against summary.json. Each has 2,326
   unchanged outcomes and five new passes, totaling 2,325 passes and six expected
   failures. All ten suite log summaries show exit 0. The deployed report has 40
   unique passing rows, including 34 scenarios. All 72 reported source hashes
   match HEAD. Its scratch commit differs and those hashes do not prove the installed
   dependency versions. Saved frontend output records 132 unit and 68 browser passes.
   The docs disclose the earlier frontend run and remaining findings. No overall
   clean-audit claim. The only diff-check warning is a trailing blank line in the
   saved frontend transcript at line 17.

## Recorded after the review

<!-- The coordinator fills this part. -->

| Id | Reproduced by the coordinator | Action |
|---|---|---|
| R1 | Yes. With `PYTHONTRACEMALLOC=1` the first case measured 32.9 times the CMap against 10 (1 failed, 4 passed); a normal run gave 5 passed. The controlled thread gave 0.46 against 0.4, with passing controls. The helper also stops tracing that was active before it. No `tracemalloc` setting was found in CI or the scripts | Open, not blocking. Fix in a separate small commit before W07: measure in a fresh child process and keep the limits |
| R2 (replay) | Yes. The encoding fixture gives `1/234` on 7.2.0 and `1,234` on 7.4.2; the other six fixtures are identical on both | Open, text only. Same small commit: write "on these three PDFs" in the conclusion and record this case |
| R3 (replay) | Yes. The saved gate report has passing rows for the frontend unit tests, typecheck and lint; the evidence README itself says that the gate rows include them | Open, text only. Same small commit: name the standalone run and the rows that the gate repeated |

Decision: approved for the push of `b64bd8a`. R1-R3 do not change the two dependency pins.

Hosted CI on the final commit: pending push.

## Independent replay of the same commit — 2026-12-23

**Verdict: approve. The branch can be pushed.** This replay supplements the original review above. The [full review](../../evals/results/audit-pypdf-es-toolkit-review-2026-12-23/replay/review.md) and [new probes](../../evals/results/audit-pypdf-es-toolkit-review-2026-12-23/replay/README.md) preserve the original evidence separately.

- **R1 remains nonblocking.** Both platforms passed the five cases with branch coverage and in reverse order. Startup tracing caused a false failure on both. I also reproduced a scheduling effect. An unrelated thread holding 8 MB during the 24-page measurement raised the ratio to 0.46 against 0.4. Controls before and after passed. The configured CI jobs do not enable startup tracing.
- **R2, P3.** Qualify the whitespace conclusion at the point of the claim in the evidence README, lines 99–100. The three named PDFs matched the saved results. A new partial character map fixture changed `1/234` on 6.21.4 and 7.2.0 to `1,234` on 7.4.2. The latter agrees with the font encoding. This matters for rebuilt indexes.
- **R3, P3.** In `docs/gap-audit.md:1053` and the evidence README, lines 124–125, distinguish the earlier standalone frontend sequence from the unit, typecheck, lint and build rows repeated by the deployed gate. The 68-browser result comes from the earlier run.

I reproduced both gate failures on the parent and both passes in fresh HEAD environments. Five moderate npm findings remain. The separate existing-environment copy still had 61 unrelated findings. I verified all 2,331 collected IDs against the saved outcomes and built the frontend offline. DEF-11 remains open. I did not repeat the five seeds, deployed gate or browser tests. Hosted CI remains unverified.
