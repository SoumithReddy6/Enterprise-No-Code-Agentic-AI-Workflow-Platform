# A6.1 Part 3 independent implementation review — 2026-12-04

Scope: `b1c2bb5..24e659c23193746342d3a267186f095fa62927c3`.
Review: `docs/reviews/a61-part3-review-2026-12-04.md`.

## Isolation

The reviewer read AGENTS.md first. All test and mutation execution uses temporary `git archive` copies. `scratch-path.txt` records their root. The reviewer does not change source checkout tracked files or git state. Unrelated W04 evidence changed during the session; it was left untouched and is listed in `checkout-isolation.json`. Only this output directory and the requested review file are written in the checkout. The archive is committed in a throwaway repository for the gate. Its commit identity differs from the source commit; product hashes, rather than the scratch commit name, establish provenance.

The user approved local loopback HTTP and then a full `--all` run lasting up to eight minutes. No external service, download, API key, user's Relay process, `.data/`, or PostgreSQL container is used. Frontend dependencies are an independent APFS copy of the already installed `frontend/node_modules`, with no install or download. Gate SQLite databases are temporary. The full gate removes inherited test PostgreSQL URLs.

## Results measured by this reviewer

| Check | Result | Output |
|---|---|---|
| New V-A tests at head | 13 passed | `head-va.txt` |
| Same V-A tests over parent code | 9 failed, 4 passed, with the stated missing approval-rule assertions | `parent-va.txt` |
| Existing Repeat, editor contract, gate tests | 86 passed | `focused-tests.txt` |
| Approval matrix | 34 cases passed: four graph shapes with six approval representations, plus five write adapters with approval false/true | `validation-matrix.py`, `validation-matrix.json` |
| Full deployed gate without repository stages | 35/35, 135.2 s, no changed source hashes | `gate/report.json`, `gate-console-local.txt` |
| Repeat lab M00 | All seven rows passed | `lab-probes/M00/` |
| Repeat lab on parent, with new scenario module only | Six controls passed; only S26b failed at missing validation refusal | `lab-probes/PARENT/` |
| G1–G10 deployed mutations | Every planned scenario failed at its intended behavior | `lab-summary-M00.json`, `lab-probes/G*/` |
| G10–G14 validation mutations | All planned V-A tests failed; M00 passes all 13 | `va-mutants.json`, `G*-va.txt`, `M00-va.txt` |
| G15 cycle mutation | Exact V-A13 function passes at head; fails with `validation did not finish` after 10.012 s on the mutant | `g15-direct.py`, `g15-direct-*.txt` |
| Full `--all` 40-row gate | 40/40 passed, 270.0 s report duration, zero source hash mismatches; seed 0 backend 2,154 passed/3 PostgreSQL skips; frontend unit/typecheck/lint/build passed | `gate-all/`, `gate-all-audit.json` |

`run-lab-probes.py` recreates fresh committed throwaway copies and runs labs sequentially. It requires every selected row to exist. M00 must pass; every selected mutant oracle must fail; the parent must fail only S26b. Run it with the repository's virtualenv available, from the source checkout, after the approvals required by AGENTS.md. It modifies no source checkout code.

The G15 full-file pytest attempt reached a 45 s external timeout, and a selected-test attempt reached 30 s. These are not counted as successful pytest kills. The direct child invocation calls the unchanged planned V-A13 function, records its actual assertion failure at 10 s, and exits explicitly to avoid leaving the infinite daemon thread running. This limitation is retained in `va-mutants.json` and `G15-va13.txt`.

The first gate attempt was denied local socket binding by the sandbox. Its traceback is retained in `gate-console.txt`. The approved local run used the required sandbox escalation and passed.

## Saved implementation evidence audited

`saved-evidence-audit.json`: each of the three original reports contains 35 passing rows, no changed source files, and zero source SHA-256 mismatches against the archived reviewed commit. Their measured durations are 134.744, 134.302 and 134.110 seconds. Their isolation commit is `921cedc35585a8b7b0ecb578e4020a9cb0ebb0c3`.

`saved-mutant-oracles.json`: all 19 planned individual oracle checks match the saved mutant results. G7 fails on overwritten saved row 0; G8 fails on a claim before captured lease expiry; G9 fails on absence of the cached Repeat event. This is stronger than relying on call counts.

`scenario-assertion-audit.json`: maps each of the seven rows to its design assertions. `docs-counts.json` records the README's stale table count (27 rather than 34). The historical evidence contains 35-row default gate reports, not a 40-row `--all` report. The latter adds backend, frontend unit, typecheck, lint and build stages.

The fresh full gate uses currently installed Python dependencies and an independent copy of installed frontend dependencies, without a fresh install. The fresh backend run uses seed 0 and skips PostgreSQL.

Saved backend logs report 2,157 passed with PostgreSQL for each of five seeds. Saved frontend logs report 128 unit tests and 68 browser tests, plus successful typecheck/lint/build. These are inspected historical results. The full gate independently reruns the SQLite backend at seed 0 and frontend unit/typecheck/lint/build; it does not independently repeat PostgreSQL, all five seeds or browser tests.

## Not claimed

No fresh PostgreSQL run, five-seed campaign, browser run, live model assessment, external integration, or hosted CI verification. The review is limited to the requested commit range. The gate measures loop control and delivery with scripted models, not checker judgment quality. It does not prove fixes for later Agent replay defects or close W04's other CI requirements.
