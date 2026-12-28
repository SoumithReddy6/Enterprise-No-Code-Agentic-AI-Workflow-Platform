# Dependency audit: pypdf 6.21.4 → 7.4.2, es-toolkit 1.52.0 → 1.53.1 (2026-12-23)

Parent: `464704a`. No card. CI run `51397546856` on PR #20 failed in the jobs `backend` and
`frontend`, at the two audit gates. (`native-macos` was cancelled in the same run; it is not part
of this change.) User approval: network access to PyPI, npm and the advisory pages, the download of
the fixed packages, and runs longer than 5 minutes.

**Decision (user, 2026-12-23): pypdf 7.4.2, not 7.2.0.** 7.2.0 is the lowest release that fixes the
advisory of the failed gate. The pypdf project published six more advisories after it. 7.4.2 is the
lowest release that fixes every pypdf advisory known on 2026-12-23. The 7.2.0 measurements stay in
this folder as the reason.

## The advisories of the failed gates (`lookups.json`, read 2026-12-23)

| | CVE-2026-150312 / GHSA-vxwm-8m4v-3m2w | GHSA-mc5p-3gj7-h877 / CVE-2026-144776 |
|---|---|---|
| Package | `pypdf` < 7.2.0 | `es-toolkit` >= 1.26.0, < 1.53.1 |
| Severity | High in the GitHub database (CVSS 3.1 AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:H); medium in the pypdf project | High (CVSS 3.1 AV:N/AC:H/PR:N/UI:N/S:U/C:H/I:H/A:H) |
| Affected code | `pypdf/_cmap.py`, `parse_bfchar` and `parse_bfrange`: a `/ToUnicode` CMap line is split into tokens before the size limit is checked | `es-toolkit/compat`, `template`: `options.variable`, the keys of `options.imports` and `options.sourceURL` go into `new Function` source |
| Effect | Large memory use | Code execution |
| Lowest fixed release | 7.2.0, on PyPI since 2026-11-26 | 1.53.1, on npm since 2026-10-30, not deprecated |
| Can Relay reach it? | **Yes.** An uploaded PDF goes to `backend.app.vector_extract`, then `pdf_extract.extract`, then `page.extract_text()`, which reads the CMaps | **No.** Only `recharts` 3.8.0 uses `es-toolkit`. It imports 11 functions and not `template`. `components/ui/chart.tsx` is the only file that imports `recharts`, no file imports it, and no JavaScript file of the build contains either package |

`product-path.txt`: with the command that ingestion runs, a 13,922-byte PDF (CMap 9 MB) raised the
peak memory of the extractor process from 41 MB to 283 MB on 6.21.4. On 7.4.2 the peak is 86 MB.
Every version refuses the file with the same error.

## Why 7.4.2: the six pypdf advisories after 7.2.0

All six are "medium" in the pypdf project. OSV and PyPI did not list them for 7.2.0 on 2026-12-23,
so the gate also passes on 7.2.0. The last column is the peak of the traced memory through
`pdf_extract.extract`, as a multiple of the decoded data (`memory-probes.txt`).

| Advisory | Fixed in | Reached by text extraction? | 7.2.0 → 7.4.2 |
|---|---|---|---|
| GHSA-q6rc-4jr6-xr5p (CMaps, an earlier split of `<…>` tokens) | 7.3.1 | Yes, reproduced | 28.1 → 2.4 |
| GHSA-rvrg-hgq3-7xhv (decoded streams are kept) | 7.4.1 | Yes, reproduced with the content of 24 pages | 1.07 → 0.12 |
| GHSA-rv89-cpj4-746j (ASCII85 filter) | 7.4.2 | Yes, reproduced with a page content stream | 36.1 → 5.8 |
| GHSA-qhwx-25gm-r8w7 (named destinations) | 7.3.1 | Not expected: Relay does not read them | Not measured |
| GHSA-cqgj-xrgp-fjxw, GHSA-897p-rv66-3vvf (writer) | 7.3.1, 7.4.0 | Not expected: Relay does not write PDFs | Not measured |

7.4.2 is on PyPI since 2026-12-19, not yanked, and it is the latest release. Its requirements are
equal to those of 7.2.0, extras included. No advisory names it in OSV, in PyPI, in the 71 pypdf
entries of the GitHub database or in the 92 advisories of the pypdf project. Two old project
advisories have an open range in the raw data; both were read, and the open range is for the old
package `PyPDF2` (`lookups.json`).

## Change

| File | Change |
|---|---|
| `backend/requirements.txt` | `pypdf==7.4.2`. `pip freeze` differs in this one line (`pip-freeze.diff`) |
| `frontend/package-lock.json` | The `es-toolkit` entry only: version, URL, integrity (`lockfile.diff`); 1 of 368 entries. `recharts` 3.8.0 accepts it (`^1.39.3`). npm wrote the entry, and `npm install --package-lock-only` then leaves the file unchanged |
| `backend/tests/test_pdf_extract.py` | New: 5 cases |
| `README.md` | 2,331 backend tests (was 2,326); 2,325 passed (was 2,320); DEF-11 in the table of open defects |
| `docs/defects.md` | New open defect DEF-11, not fixed here: document extraction has no memory limit |
| `docs/security-hardening.md`, `docs/gap-audit.md` §11 | This audit |

No application code, no exception, no override, no `npm audit fix`, no `recharts` change.

## Red first

- `red-gates-464704a.txt`: both gates fail on the parent, each on the advisory of the CI run.
- `red-test-464704a.txt`: all five cases fail on 6.21.4.
- `red-test-7.2.0.txt`: the two CVE-2026-150312 cases pass on 7.2.0, and the three new cases fail.

| Case | Advisory | Limit | 6.21.4 | 7.2.0 | 7.4.2 |
|---|---|---|---|---|---|
| `bfchar` | CVE-2026-150312 | 10 × the CMap | 21.3 | 4.0 | 4.0 |
| `bfrange` | CVE-2026-150312 | 10 × the CMap | 17.5 | 5.7 | 5.7 |
| `bfchar-delimited` | GHSA-q6rc-4jr6-xr5p | 10 × the CMap | 28.1 | 28.1 | 2.4 |
| page content of 24 pages | GHSA-rvrg-hgq3-7xhv | 0.4 × all page contents | 1.09 | 1.07 | 0.12 |
| ASCII85 page content | GHSA-rv89-cpj4-746j | 15 × the content | 36.1 | 36.1 | 5.8 |

The values on Python 3.12 are the same to 0.01, except 1.08 for the page content on 7.2.0
(`memory-probes.txt`). The test files are 3 KB to 33 KB. The largest traced peak is 112 MB, on a
pypdf with the fault, so the tests are safe on the old versions. The five cases take about 3 s on
7.4.2. Each case also checks the result: the CMap cases first prove that a valid CMap changes the
text, and the other two compare the extracted text.

## Mutants (`mutants.json`, scratch copies of the 7.4.2 package)

| Id | Mutant | Result |
|---|---|---|
| M00 | No change (control) | All five cases pass |
| M01 | `parse_bfchar`: count after the split, as in 6.21.4 | Killed by `bfchar` only (21.2 times) |
| M02 | `parse_bfrange`: split without a limit | Killed by `bfrange` only (17.5 times) |
| M03 | `prepare_cm`: no check before its split, as in 7.2.0 | Killed by `bfchar-delimited` only (28.1 times) |
| M04 | A page content stream keeps its decoded data, as in 7.2.0 | Killed by the page content case only (1.09 times) |
| M05 | ASCII85 is decoded in one step, as in 7.2.0 | Killed by the ASCII85 case only (36.1 times) |

## pypdf 7.x: what changes for Relay

This is a major version step. I read the release notes of 7.0.0 to 7.4.2. The breaking changes do
not affect Relay: Python 3.9 is dropped, `cryptography` < 43 is dropped (Relay pins 50.0.1), and old
deprecations are removed (Relay uses `PdfReader`, `is_encrypted`, `pages` and `extract_text`). The
notes from 7.3.0 to 7.4.2 name no breaking change. The runtime requirements are the same.

**On these three PDFs, text extraction changes in whitespace only, and all of it in the step to
7.2.0** (`extraction.txt`). The release notes do not name this change. On these three PDFs 7.2.0 and
7.4.2 give identical text.

| Input | 6.21.4 → 7.4.2 | 7.2.0 → 7.4.2 |
|---|---|---|
| The PDF of the existing test | Identical | Identical |
| `evals/real/` IRS Publication 463, 62 pages | 58 pages differ; 296,645 → 295,535 characters | Identical |
| `evals/real/` NIST SP 800-63B-4, 129 pages | 29 pages differ; 289,616 → 289,569 characters | Identical |

On both real documents the text without whitespace is identical on every page. Most edits remove a
wrong space: `Y ou` → `You`, `T able` → `Table`, `first -year` → `first-year`.

**On other PDFs, characters can change too, also between 7.2.0 and 7.4.2** (review finding R2). The
reviewer made a font whose encoding has a slash at code 44 and a comma at code 150, with a
`/ToUnicode` CMap for code 44 only. 6.21.4 and 7.2.0 read `1/234` and `5/678`. 7.4.2 reads `1,234` and
`5,678`, which is correct for this font. The other six files of the reviewer are identical on the
three versions
([probe](../audit-pypdf-es-toolkit-review-2026-12-23/replay/text.py),
[output](../audit-pypdf-es-toolkit-review-2026-12-23/replay/text.txt)).

Consequences:

- A knowledge base that is built or rebuilt after this change can get different chunks: other
  whitespace, and possibly other characters, numbers included. An existing index does not change until
  it is rebuilt.
- **The grounding gate was not run again.** The 53 questions of README §4 use these two PDFs, and
  the published result was measured with an older pypdf.

## Gates (scratch environments, one job at a time)

| Gate | Result |
|---|---|
| `python -m scripts.pip_audit_gate` (`gates.txt`) | Passed, no known vulnerabilities in the database that it reads |
| `pip check`, `ruff format --check`, `ruff check`, `mypy`, `check_readme_claims` (`gates.txt`) | Pass |
| Backend suite, `PYTHONHASHSEED` 0–4, PostgreSQL on 55433 (`suite/`) | New tree: 2,325 passed, 6 xfailed at each seed. Parent: 2,320 passed, 6 xfailed at each seed |
| Per-test comparison at each seed (`suite/per-test-outcomes.tsv`, `suite/summary.json`) | 2,326 of 2,326 shared tests have the same outcome; no test is lost; the 5 added tests pass; no outcome differs between seeds |
| Deployed gate on 7.4.2, `--all` (`gate/report.json`) | 40 of 40 rows passed. Four rows repeat frontend checks: **unit tests, typecheck, lint and build** |
| Standalone frontend run (`gates.txt`, `frontend.txt`): `node scripts/audit-gate.mjs`, `npm ci`, `npm test`, `typecheck`, `lint`, `build`, `test:browser` | Pass: no high or critical advisories, **5 moderate remain**; 132 unit tests, 68 browser tests. This run was earlier on the same day, before the change to 7.4.2, with this exact `package-lock.json`; no frontend file changed after it |
| Frontend checks that ran **only** in that earlier run | The npm audit gate, `npm ci` and **the 68 browser tests**. The deployed gate has no row for them |

The parent runs are from the first part of the same session (6.21.4). The same backend gates also
passed on 7.2.0 before the decision; those runs are not part of this folder.

**A first set of 10 suite runs was discarded** (before the decision). 35 tests of
`test_request_admission_eval.py` failed on both trees at every seed, because the scratch trees were
not git repositories and these tests call `git rev-parse HEAD`. The first comparison script reported
"same" for them. The trees were then committed in throwaway repositories, and the script now rejects
every outcome other than passed and xfailed. All parent runs here are from after this correction.

The new tree is `git archive 464704a` plus the changed files, committed in a throwaway repository
(`ee7641c`, the commit in `gate/report.json`). After the runs, only documents and this folder
changed. In `gate/report.json` the path of the Python program is replaced by `<scratch>/…`.

## Residual risk

1. **pypdf 7.4.2 still keeps some decoded streams, and Relay reaches one of them.** Two security
   commits are on the pypdf main branch but in no release: PR 4676 (object streams, `/ToUnicode`
   CMaps, Type1 fonts; merged 2026-12-19) and PR 4678 (embedded files, XFA; merged 2026-12-22). I
   found no advisory for them. I measured the CMap part through
   `pdf_extract.extract` (`memory-probes.txt`): with a 1 MB CMap on each page the peak on 7.4.2 is
   16, 29 and 53 MB for 12, 24 and 48 pages, within 1 MB of 6.21.4 and 7.2.0. The 48-page file has
   72 KB. The page contents no longer increase the peak: 3.1 to 3.4 MB. A new advisory and a 7.4.3 or later are probable.
2. **The extractor has no memory limit on the ingestion path** (`product-path.txt`), so nothing in
   Relay stops item 1. It is recorded as DEF-11 in `docs/defects.md` and is not fixed here.
3. **npm: 5 moderate findings remain** (`npm-audit-remaining.json`), the same as on the parent:
   `fast-uri`, `terser`, `satori`, `@vercel/og` and `vinext`.

## Not claimed

- That the dependency set is clean, or that 7.4.2 has no memory fault. See "Residual risk".
- That the three advisories that Relay does not reach were tested. They were only read.
- That only whitespace changes on PDFs other than the three above. The reviewer's file shows that
  characters can change.
- That the results of the grounding gate or the retrieval evaluations hold with the new text.
- The full suite on Python 3.12: the local runs use 3.14.6. Only the memory ratios were measured on
  3.12. CI runs the suite on 3.12 after the push.
- `request_enforcement` on PostgreSQL: not run, because no write, storage or approval code changed.
- That the user's own `.venv` and `frontend/node_modules` are updated. They are not.

## Review and follow-up

Codex approved this commit with three findings that did not block it
([review](../../../docs/reviews/audit-pypdf-es-toolkit-review-2026-12-23.md)). `review-fix/` closes them
(2026-12-26). R1: the tests now measure the memory in a new process; the limits did not change. R2
and R3: the wording above. The measurements of this page are those of the reviewed commit.

## Repeat

`tools/` holds the scripts. They take the source tree and the scratch directory as arguments. JUnit
files and logs stay local.
