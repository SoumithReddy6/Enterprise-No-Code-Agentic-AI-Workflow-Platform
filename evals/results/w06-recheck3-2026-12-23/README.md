# W06 third re-check probes — 2026-12-23

Reviewed `4cf4cae..ece2411`. All tests ran serially in scratch archives. The database was PostgreSQL 17.11 on loopback port 55433. I verified its removal by container ID. See [database.txt](database.txt).

## Results

- [Scope](scope.txt) records the changes outside the results folder and the two tree IDs for each unchanged directory.
- [Driver log](replay.txt) and [driver results](replay.json) cover only M00 and M23. [Audit](audit.txt) checks both fresh JUnit reports, the submitted red cases, mutation summaries, seed logs, earlier report hashes and enforcement records. It also compares the test file with the parent after removing the two insertions.
- [Additional schedulers](schedulers.txt) shows a second clean control and two wrong timeout calculations. Both stores rejected both errors at the 1.8 s assertion. Values for failing cases come from JUnit, rounded to six decimal places. A pass means the requested wait met the test's approximate comparison. The probe does not measure a real 1.8 s sleep.
- [Collection and skips](counts.txt) compares the two sets of backend IDs, runs the README checker and checks the skip reasons with the PostgreSQL URL unset. The last step selects PostgreSQL cases in the three modules that use this fixture.

## Reproduction

1. Make empty scratch directories `base` and `head`. Extract `git archive` of `4cf4cae` and `ece2411` respectively, excluding `evals/results`. Also extract `evals/results/w06-2026-12-21` from the latter commit into `head`. Copy this probe folder to `out` in the scratch root.
2. Use the backend environment. Set `PY` to its absolute Python executable. Set `DATA_DIR` to a new scratch directory and `PYTHONDONTWRITEBYTECODE=1`. Unset `DATABASE_URL` and `RELAY_LEASE_SECONDS`. Use only a fresh throwaway PostgreSQL on 55433 as in AGENTS.md. Set both PostgreSQL URL variables to that instance.
3. From the scratch root run each command in order. The driver and the extra probe use separate disposable Git repositories. A zero exit requires the expected failures for each mutant.

```bash
"$PY" head/evals/results/w06-2026-12-21/mutants/mutants.py "$PWD/head" "$PWD/mut" "$PY" M00 M23
"$PY" out/audit.py
"$PY" out/schedulers.py
```

4. Stop and remove only the throwaway instance, including on error. Run `"$PY" out/counts.py` from the same scratch root. It unsets the database URLs in its own process.

Only the two named driver rows and the extra scheduler probes have fresh test outcomes here. The other mutation results, full suite totals and gate outcomes are checks of saved records. Raw scratch XML stays out of the evidence because it includes local paths.
