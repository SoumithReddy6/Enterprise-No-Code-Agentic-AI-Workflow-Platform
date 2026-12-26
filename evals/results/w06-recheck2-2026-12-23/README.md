# W06 second re-check probes

I used Python 3.14.6, pytest 9.1.1, SQLite and the cached PostgreSQL 17 Alpine image. All jobs ran one at a time. A lock test uses multiple connections within the test. I used no external service and did not put the machine to sleep.

## Reproduction

1. Use a new scratch directory with `head/` from `git archive 4cf4cae`, `base/` from `git archive 74e0177` and `pre/` from `git archive d119f8e`. The last archive is solely for the requested comparison with pre-W06 behavior. I omitted `evals/results` except the W06 evidence, first review and first re-check folders in HEAD. Place the probes in `out/`. Set `ROOT` to the absolute scratch root, `PY` to the isolated Python, `PYTHONDONTWRITEBYTECODE=1` and `DATA_DIR` to a separate scratch directory. Unset `DATABASE_URL` and `RELAY_LEASE_SECONDS`.
2. Use only a disposable PostgreSQL instance on loopback port 55433. Set both `RELAY_TEST_POSTGRES_URL` and `MILESTONE_POSTGRES_URL` explicitly to that server. The database fixture creates a unique schema per case and drops it on exit.
3. Run `bash out/red_green.sh` in the scratch root. It overlays the three changed test files on the parent and uses the submitted selection on both archives. See `red-green.txt`.
4. In the same root run `"$PY" head/evals/results/w06-2026-12-21/mutants/mutants.py "$ROOT/head" "$ROOT/mut" "$PY" M00 M20 M22`. This is the submitted driver with its original serial execution and scratch commits. See `replay.txt`. Run `"$PY" ../out/audit.py` in `head/` to check the saved records, hashes and load summary. These are offline checks of the submitted gates.
5. Run `bash out/followup.sh` from the scratch root. It lists the exact commands for the ID comparison, README counts, boundary cases, interval mutation, lock matrix, delay comparison and prior regression probes. The full logs stayed in scratch. The text files here contain the measured values, IDs and abbreviated diagnostics.
6. After stopping the disposable server, run `PYTHONPATH=. "$PY" evals/results/w06-recheck-2026-12-21/leak.py` in the unmutated `mut/M00/` copy. It tests the real invalid-setting path with port 55433 reserved for the probe. See `leak.txt`.

## Reading the output

- `details.txt` compares full JUnit IDs with the submitted parent and mutation results. The fresh control establishes the ID set for each mutant.
- `boundaries.txt` uses the real database and supplies just the two elapsed-clock values to storage. The duration is measured against the explicit 5 s override. The real SQL clock is unchanged. No-match short-circuits after commit.
- `locks.py` uses separate SQLite readers or writers and PostgreSQL updating or lock-only blockers. The PostgreSQL `defer` variant uses a temporary deferred constraint trigger and a transaction advisory lock to block the physical commit. The trace counts client statements and commits from the heartbeat thread only. Clock values are seconds. Positive time left means a live deadline.
- The final three cases per archive freeze only the storage module’s monotonic clock. The database clock advances normally. This models a paused elapsed clock, not a measured operating-system sleep. Pre-W06 used the opposite boolean convention for ownership. There, True means renewed. In HEAD, False means held without a cancellation request.
- `interval_mutation.py` compares dedicated control and mutant repositories. Both include the independent deterministic test. The submitted six cases run separately from the new probe. A hybrid schedule catches up when already overdue but otherwise waits the entire interval after the heartbeat.
- `probe_delayed.py` uses a five-second lease on both revisions. A delay before the second call reaches storage leaves the row available for takeover. An independent in-process receiver models an already accepted request. It sends nothing on the network.
