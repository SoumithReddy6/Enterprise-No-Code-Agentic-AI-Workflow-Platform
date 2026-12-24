# Independent dependency review probes — 2026-12-23

Range `464704a..b64bd8a26358b05fd3bd8b9ae613148f7731b7ee`. Run only in scratch.
No full suite, deployed scenarios or browser reruns. Outputs omit machine paths.
Use a scratch root D containing archives named parent and tree, a fresh env, and
three pip target directories named 6.21.4, 7.2.0 and 7.4.2. Include evals/real
and the implementation evidence E (`evals/results/audit-pypdf-es-toolkit-2026-12-23`)
in tree. Copy the new test into parent. Set DATA_DIR to scratch. Disable bytecode.
Commit the scratch source in a disposable repository before the mutant run.

1. Install pip 26.2.1, backend/requirements-dev.txt and pip-audit 2.10.1 in env.
   I used cached wheels offline for the fresh environment. I downloaded the three
   approved pypdf wheels into separate targets. With each corresponding pin installed
   in env, run `python -m pip check` and `python -m scripts.pip_audit_gate` at each
   root. Compare freezes. See *-pip.txt and freeze.diff. backend.txt is the first
   fresh HEAD run. A preliminary audit using the existing interpreter found 61
   advisories across aiohttp, filelock, msgpack, multidict and opentelemetry-api.
   The fresh environment resolves filelock 4.7.0 and msgpack 1.2.4 and omits
   the other three. The existing environment was left unchanged.
2. Run `node scripts/audit-gate.mjs` in both frontend archives with an isolated
   npm cache. No exceptions require installed trees. See *-npm.txt and the HEAD
   summary from npm audit --json. Run advisories.py from D with network approval.
   It prints matching ranges including old versions and withdrawal dates. Sources
   include [GitHub](https://github.com/advisories), [OSV](https://osv.dev/),
   [PyPI](https://pypi.org/project/pypdf/7.4.2/) and [npm](https://www.npmjs.com/package/es-toolkit/v/1.53.1).
   reach.txt lists unique Recharts ES imports from the installed 3.8.0, matching
   tracked source files and a supplementary string scan of existing dist JS.
   That scan alone cannot prove which code a minifier included.
3. Export D and P (Python 3.14 with test dependencies) and run tests.sh. For
   Linux use the existing python:3.12-alpine image offline, read-only scratch
   mount, 768 MiB and 0.7 CPU. Supply the target and pytest 9.1.1 pure Python
   modules on PYTHONPATH. Run `python -m pytest -c /dev/null --noconftest -p no:cacheprovider backend/tests/test_pdf_extract.py -q --tb=line`
   in tree for each version. linux.txt retains assertion reasons, counts and exits.
   Run E/tools/ratios.py against tree at 0.5 CPU on Linux and normally on macOS.
   Run E/tools/mutants.py with tree, the 7.4.2 directory and an empty scratch
   destination. mutants.json matches the submitted output byte for byte.
4. From tree export E and run run.sh. extraction.txt retains per-document
   summaries and coverage and tracing results. trace.txt isolates the false failure.
   From D use PYTHONPATH with the version target then tree. Run custom.py make
   on 7.4.2 once and custom.py without arguments on both older versions.
   All read the same files. The extra line keeps text above Relay's OCR threshold.
   These are synthetic text and ToUnicode tests, not a visual rendering assessment.
   Run E/tools/limits.py with tree on PYTHONPATH and columns.pdf as input.
5. Run check.py from D to check the TSV, JSON, deployed hashes and lock entries.
   This checks saved results, without reconstructing unavailable raw JUnit logs.
