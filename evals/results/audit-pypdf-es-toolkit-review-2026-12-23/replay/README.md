# Dependency audit review probes — 2026-12-23

One commit, `464704a..b64bd8a`. All runtime probes used temporary archives. No test used the user's active virtual environment or installed frontend tree. Jobs ran serially.

## Results

- [Advisory checks](advisories.txt) and [wheel hashes](wheels.txt) come from the approved registries and advisory databases. The GitHub project lists matter because OSV did not return the six later pypdf advisories for 7.2.0. The project list for es-toolkit also has two additional matches for 1.52.0. None of these lists returned a match for either new pin.
- [Fresh gates](gates.txt) show the old failures and new passes. [Environment sensitivity](environment.txt) is a separate check of a copy of the existing Python packages. The older transitive and extra packages explain why an audit of that environment can still fail after replacing pypdf.
- [Dependency and saved evidence comparison](evidence.txt) checks the lock, freeze, Recharts imports, gate rows, source hashes, five pairs of seed results and full test IDs. [Frontend](frontend.txt) records a separate offline build. String searches in minified output are corroborating evidence. The import graph is the primary check.
- [macOS fresh](mac-fresh.txt), [macOS copied environment](mac.txt) and [Linux](linux.txt) show each memory assertion for each version. [Ratios](ratios.txt) are for 7.4.2. [Mutants](variants.txt) compares the replay to the submitted JSON.
- [macOS stress](stress-mac.txt), [Linux stress](stress-linux.txt) and [controlled thread](scheduler.txt) isolate the tracing problem. The thread holds an unrelated allocation only while the test measures. No PDF or dependency changes between the three thread runs.
- [Submitted PDFs](documents.txt) and [seven new fixtures](text.txt) cover text extraction. [Ingestion and resource limits](product.txt) uses the bounded probes supplied with the commit. The process RSS values and Python allocation peaks measure different things.
- [Current defects directory](defects.txt) records the focused pytest summary. DEF-11 has no test.

## Reproduction in scratch

1. Extract `git archive` for the two revisions to `base` and `head` without `evals/results`. Add the HEAD archive of `evals/results/audit-pypdf-es-toolkit-2026-12-23` under `head`. Copy these scripts into `out`. Use an empty scratch data directory, no service URLs and no user credentials.
2. Create `ci-base` and `ci-head` from the corresponding backend development requirements, pip 26.2.1 and pip-audit 2.10.1. I installed from cached wheels with pip's offline resolver. Save each environment's pip freeze as `base.freeze` or `head.freeze`. Run the Python scripts from the scratch root with the fresh HEAD interpreter. Network permission is needed for `wheels.py`, `advisories.py` and `gates.py`. The first script extracts hash-checked wheels into version directories. The npm gate reads the lockfile and the empty exceptions list.
3. Copy only the new test file into the parent archive. Run `cases.py`, `variants.py`, `stress.py` and `scheduler.py`. The variant script inserts a Git commit in each disposable mutant directory before the submitted driver's checks. Its child pytest processes must exit 1 for the five mutations. The stress script deliberately reports failed controls under pre-existing tracing.
4. Linux used the cached Python 3.12 Alpine ARM64 image with no network. Mount the scratch archives, version folders and scripts read-only. Supply pure Python pytest, pytest-cov, coverage and their dependencies on PYTHONPATH. Set bytecode writes off. For `stress.py` add the unpacked 7.4.2 directory and set COVERAGE_CORE to pytrace. The macOS run uses the installed coverage extension. These runs do not reproduce the entire hosted Ubuntu environment.
5. Run `documents.py` and `text.py`. The latter builds each PDF once and reads the same bytes under all three versions. For the ingestion results run the submitted `tools/product_path.py` with the parent and HEAD interpreters, each with the HEAD archive as argument. Run `tools/limits.py` with the HEAD archive on PYTHONPATH, the columns PDF and a scratch JSON destination. Run `tools/probe_growth.py` with the HEAD archive.
6. For `evidence.py`, provide the installed Recharts 3.8.0 package as `recharts` in the scratch root. I used a read-only source copy for inspection. For `bundle.py`, save the original HEAD lockfile as `expected-lock` and run `npm ci --offline --ignore-scripts --no-audit` then `npm run build` in the scratch frontend with a private npm cache. No browser run is needed.

I checked the saved TSV, summaries and run tails. The original suite JUnit and browser logs were unavailable. Hosted CI and the grounding result on the new extractor remain unverified.
