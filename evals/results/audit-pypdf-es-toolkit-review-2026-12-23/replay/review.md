# Dependency audit review — 2026-12-23

Reviewed commits: `464704a75ae07518f1efbf4515e16ca074bb38c3..b64bd8a26358b05fd3bd8b9ae613148f7731b7ee` (one local commit).

No card. Scope covers the two failed audit gates on PR #20, run `51397546856`, and the user's decision to select pypdf 7.4.2. [Submitted evidence](../../audit-pypdf-es-toolkit-2026-12-23/README.md) · [Reviewer probes](./README.md).

Reviewer: Codex (ChatGPT app, local repository). Coordinator: Claude Code.

## Review (as received)

**Verdict: approve. Yes, this branch can be pushed.** Both gates failed for the stated reasons on the parent and passed on HEAD in fresh scratch environments. Five moderate npm findings remain. I found one test isolation issue and two documentation clarifications. None requires holding the security updates.

### Findings

| Id | Severity | File and line | Finding |
|---|---|---|---|
| R1 | P2 | `backend/tests/test_pdf_extract.py:50–56` | The memory helper counts unrelated allocations and stops any tracing that was active before the test. |
| R2 | P3 | `evals/results/audit-pypdf-es-toolkit-2026-12-23/README.md:99–100,158` | The whitespace-only conclusion applies to the three named inputs. A different PDF changed numeric punctuation between 7.2.0 and 7.4.2. |
| R3 | P3 | `docs/gap-audit.md:1053`, evidence README lines 124–125 | The statement about frontend checks being run only earlier needs to distinguish the standalone run from the checks repeated by the deployed gate. |

#### R1 — Memory measurement

**Steps.** In a scratch HEAD archive run `PYTHONTRACEMALLOC=1 python -m pytest backend/tests/test_pdf_extract.py -q` with 7.4.2. Run [scheduler.py](./scheduler.py) for the controlled interleaving.

**Expected.** The same extractor should pass regardless of earlier allocations. The helper should preserve an existing tracing session.

**Actual.** The first case measured 25.0× on [Linux 3.12](./stress-linux.txt) and 40.8× on [macOS 3.14](./stress-mac.txt), above 10×. The helper stopped tracing. An [unrelated 8 MB allocation](./scheduler.txt) during the page-content test produced 0.46× against a 0.4× limit. Controls immediately before and after passed.

**Reproduced.** Yes. These are deliberate interference cases. The CI workflow does not start tracemalloc. Both platforms passed normal execution, branch coverage and reverse order with the debug allocator. I would keep the limits. For isolation, measure in a dedicated child with tracing initially off and report the peak and extraction result back to pytest. Resetting the peak alone still counts existing live allocations.

#### R2 — Text compatibility

**Steps.** Run [text.py](./text.py). The encoding fixture assigns slash to code 44 and comma to code 150. Its partial ToUnicode map covers code 44.

**Expected.** A general whitespace-only change would preserve punctuation. **Actual.** Both older versions extracted `1/234` and `5/678`. Version 7.4.2 extracted `1,234` and `5,678`, consistent with the font encoding. The older reader remapped the comma through the entry for code 44. Columns, rotation, ligatures, multilingual text, mixed right-to-left text and kerning matched across versions. See the [outputs](./text.txt).

**Reproduced.** Yes. This is a compatibility caveat. The evidence already limits the claim in its final section. Put “on these three PDFs” directly in the bold conclusion. Rebuilding another index can change extracted values. The new result in this example is more accurate.

#### R3 — Frontend evidence

**Steps.** Compare the changelog with [the saved deployed report](../../audit-pypdf-es-toolkit-2026-12-23/gate/report.json) lines 681–745. **Expected.** Identify which checks ran again after 7.4.2. **Actual.** The report records zero exits for frontend unit tests, typecheck, lint and build. The separate 132-unit and 68-browser totals come from the earlier standalone run. The deployed gate has no browser row.

**Reproduced.** Yes. Qualify “not run again” as the standalone sequence. Keep the earlier browser attribution.

### What I ran

| Check | Result |
|---|---|
| [Both gates and pip check](./gates.txt) | Parent rejected both advisories. HEAD passed both gates. Both fresh Python environments passed pip check. The same five moderate npm findings remained. |
| Five PDF cases on Linux Alpine ARM64 Python 3.12.14 and macOS ARM64 Python 3.14.6 | [Linux](./linux.txt) and [macOS](./mac-fresh.txt) each produced 5 failures on 6.21.4, 3 on 7.2.0 and 5 passes on 7.4.2. Only the intended memory assertions failed. |
| [Mutants](./variants.txt) | M00 passed. M01–M05 each failed only the intended case. All six rows matched the saved JSON. |
| Extraction, frontend and counts | Rechecked the three submitted PDFs, seven custom fixtures, the ingestion command and resource limits, stream retention, offline frontend build, collection, README checker and defect tests. |
| Not run | Per request, no five-seed suites, deployed gate or browser rerun. No grounding rerun or live PR check. Linux used Alpine with pure Python coverage, not the hosted Ubuntu image. |

### Claims checked against the evidence

- **Advisories.** The [pypdf advisory](https://github.com/advisories/GHSA-vxwm-8m4v-3m2w) covers versions below 7.2.0. The [es-toolkit advisory](https://github.com/advisories/GHSA-mc5p-3gj7-h877) covers 1.26.0 through versions below 1.53.1. Both are high in GitHub's database. The [project list](https://github.com/py-pdf/pypdf/security/advisories) includes six more affecting 7.2.0. The [ASCII85 fix](https://github.com/py-pdf/pypdf/security/advisories/GHSA-rv89-cpj4-746j) requires 7.4.2. The user's pin is the lowest release covering all six. [Registry and advisory checks](./advisories.txt) found no listed match for either new pin as of this review. That does not rule out unreported defects.
- **Reachability and scope.** The upload path invokes `vector_extract`, which calls `pdf_extract.extract` and reads page CMaps. The reader path does not use the PDF writer or request named destinations. Only Recharts 3.8.0 depends on es-toolkit. Its range `^1.39.3` accepts 1.53.1. Both module formats import the same 11 helpers and omit `template`. No importer of the chart component surfaced. The [offline build](./frontend.txt) agrees. The only lock change among 368 entries was es-toolkit's version, URL and integrity. Only pypdf changed in the requirements and paired freezes. No override or exception was added. Application code, scripts, I1–I8 and existing tests are unchanged.
- **Limits.** [Fresh 7.4.2 ratios](./ratios.txt) were 4.02, 5.68, 2.42, 0.12 and 5.81 against limits of 10, 10, 10, 0.4 and 15. The two plain CMap cases passed on 7.2.0. The delimited CMap, retained contents and ASCII85 cases still failed. Small changes in the older page-content ratio did not affect the verdict.
- **DEF-11 stays open.** The guard in `pdf_extract.py` does not run on import. [Both resource limits were unlimited](./product.txt). The 300 s timeout and 16 MiB serialized output check do not cap peak memory. For 12, 24 and 48 pages with separate CMaps, peaks reached 16.3, 28.7 and 52.8 MB. The 13,922-byte input produced the same refusal, with peak RSS of 326 MB before and 133 MB after, against 94 MB controls. The saved 283 and 86 MB are run-specific. No fix or test for DEF-11 is claimed.
- **Saved results.** [All 2,331 IDs matched](./evidence.txt). The TSV and summaries agree on 2,320 shared passes, six shared expected failures and five added passes at each seed. All 40 saved gate rows passed, including 34 numbered scenarios. All 72 recorded source hashes match. They do not identify the installed wheels or lockfile. The saved frontend totals are 132 and 68. The [current defect directory](./defects.txt) gives six expected failures. The nine in the introduction of `docs/defects.md` belong to the original hunt.
- **Text evidence.** [All nine saved text hashes match](./documents.txt). The existing fixture stayed identical. IRS changed on 58 of 62 pages and NIST on 29 of 129, solely in whitespace. Both 7.x versions agreed on these three inputs. No new grounding score follows from this.
- **Environment matters.** A [separate scratch copy of the existing Python environment](./environment.txt) still failed the audit with 61 findings in five other packages. The fresh environments omit three and resolve newer filelock and msgpack. This is separate from the two pin changes. The submitted docs disclose residual risk and the five moderate npm findings.

## Recorded after the review

<!-- The coordinator fills this part. -->

| Id | Reproduced by the coordinator | Action |
|---|---|---|

Hosted CI on this commit: unverified (not pushed).
