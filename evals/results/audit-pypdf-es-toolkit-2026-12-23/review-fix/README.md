# Review fix: dependency audit, findings R1–R3 (2026-12-26)

Parent: `ac197f0`. Review: [`docs/reviews/audit-pypdf-es-toolkit-review-2026-12-23.md`](../../../../docs/reviews/audit-pypdf-es-toolkit-review-2026-12-23.md)
(verdict: approve; the three findings did not block). Tests and documents only: no change in
`backend/app`, `scripts`, the dependencies, the review files or the reviewer's evidence.

| Finding | Change |
|---|---|
| R1 | `backend/tests/test_pdf_extract.py`: `measured_extract` runs `extract()` in a new Python process and returns the peak and the pages or the error, with its cause. The child does not inherit `PYTHONTRACEMALLOC`, refuses to measure if tracing is on at its start, and has a timeout of 60 s. The five limits did not change. One new case, `test_measurement_is_independent_of_the_test_process` |
| R2 | [`../README.md`](../README.md) and `docs/gap-audit.md` §11: the whitespace conclusion is for the three compared PDFs; the reviewer's file, where 7.4.2 correctly reads `1,234`, is recorded |
| R3 | The same two files: the frontend checks that the deployed gate repeated on 7.4.2 (unit tests, typecheck, lint, build), and those that ran only in the earlier standalone run (browser tests, npm audit gate, `npm ci`) |

## R1, red first (`red-ac197f0.txt`, `interference.txt`)

| On `ac197f0`, pypdf 7.4.2 | Old helper | New helper |
|---|---|---|
| `PYTHONTRACEMALLOC=1` | 1 failed (`bfchar`, 32.4 times the CMap against 10), 4 passed | 6 passed |
| Tracing not set | 5 passed | 6 passed |
| Another thread allocates 8 MB during the measurement | The page content case fails: 0.46 against 0.4 | All five cases pass; each peak differs by less than 1 KB from the run without the allocation |
| Tracing of the caller | Stopped by the helper | Stays active |

The probe also shows that no child had `PYTHONTRACEMALLOC` in its environment, that each child had the
timeout of 60 s, and that a timeout (shortened to 0.05 s) raises `TimeoutExpired`.

## The cases on the old pypdf versions (`versions.txt`, `ratios.txt`)

5 failures on 6.21.4, 3 on 7.2.0 and none on 7.4.2, with and without `PYTHONTRACEMALLOC=1`. The new
case passes on all three, as planned: it is about the measurement and not about pypdf.

| Case | Limit (unchanged) | 6.21.4 | 7.2.0 | 7.4.2 | 7.4.2, Python 3.12 |
|---|---|---|---|---|---|
| `bfchar` | 10 × the CMap | 21.26 | 4.11 | 4.12 | 4.08 |
| `bfrange` | 10 × the CMap | 17.47 | 5.78 | 5.78 | 5.75 |
| `bfchar-delimited` | 10 × the CMap | 28.09 | 28.14 | 2.48 | 2.46 |
| page content of 24 pages | 0.4 × all page contents | 1.09 | 1.09 | 0.14 | 0.13 |
| ASCII85 page content | 15 × the content | 36.11 | 36.22 | 5.94 | 5.90 |

The new case allows 8 MB, the size of the foreign allocation. Its one small page needs 0.4 MB on 7.4.2
and 1.8 MB on Python 3.12.

On 7.4.2 the ratios are 0.02 to 0.13 higher than in the audit. The cause is the new process: pypdf 7.x
imports `pypdf.filters` and its codecs at the first extraction, and this adds 0.25 MB (one small page:
0.38 MB for the first extraction, 0.13 MB for the second in the same process). The docstring now says
0.14 for the page content. On
Python 3.12 (`python312.txt`) all six cases pass with and without tracing.

## Mutants (`mutants.json`)

M00–M05 are the mutants of the audit. T01–T03 change the helper.

| Id | Mutant | Result |
|---|---|---|
| M00 | No change (control) | All six cases pass |
| M01 | `parse_bfchar`: count after the split | Killed by `bfchar` only (21.3 times) |
| M02 | `parse_bfrange`: split without a limit | Killed by `bfrange` only (17.6 times) |
| M03 | `prepare_cm`: no check before its split | Killed by `bfchar-delimited` only (28.1 times) |
| M04 | A page content stream keeps its decoded data | Killed by the page content case only (1.10 times) |
| M05 | ASCII85 is decoded in one step | Killed by the ASCII85 case only (36.2 times) |
| T01 | The child inherits `PYTHONTRACEMALLOC` | Killed by the new case only: tracing is on at the start of the child |
| T02 | The old helper: measures in the test process, stops the tracing | Killed by the new case only: the tracing of the caller is off |
| T03 | Measures in the test process, keeps the tracing | Killed by the new case only: the 8 MB are in the peak |

M01–M05 also prove that the child process uses the same pypdf as the test process.

## R2

I ran the reviewer's `replay/text.py` without a change, on the three pypdf versions. The output is
byte-identical to the saved `replay/text.txt`: `1/234` on 6.21.4 and 7.2.0, `1,234` on 7.4.2, and the
other six files identical.

## Gates (one job at a time)

| Gate | Result |
|---|---|
| Backend suite, `PYTHONHASHSEED` 0–4, PostgreSQL on 55433 (`suite/runs.txt`) | 2,326 passed, 6 xfailed at each seed |
| Per-test comparison at each seed (`suite/summary.json`) | 2,331 of 2,331 shared tests have the same outcome; the one added test passes; no test is lost; no outcome differs between seeds. The parent files are the saved runs of the audit: `backend/` and `scripts/` of that tree are identical to `ac197f0` |
| Tests that read documents, after the document edits (no PostgreSQL) | 334 passed, 21 skipped |
| `python -m scripts.check_readme_claims` | Pass: 2,332 backend tests (was 2,331) |

The tested tree is `git archive ac197f0` plus the test file and `README.md`, committed in a throwaway
repository. After the runs, only documents and this folder changed.

## Not claimed

- That the deployed gate, the frontend checks, ruff, mypy or the audit gates were run for this commit.
  No runtime file, dependency or frontend file changed, and ruff and mypy read only `backend/app`.
- The full suite on Python 3.12: only the six cases ran there. CI runs the suite on 3.12.
- That DEF-11 is fixed. It stays open: document extraction in the product still has no memory limit. The
  timeout here is only in the test.
- That the coverage number of CI stays the same. The measured extractions now run in a child process, and
  CI measures only the test process. The coverage has no threshold.
- That the audit is clean. The five moderate npm findings were not touched.

## Repeat

`tools/` has the scripts; they take the source tree and the scratch paths as arguments. JUnit files and
logs stay local.
