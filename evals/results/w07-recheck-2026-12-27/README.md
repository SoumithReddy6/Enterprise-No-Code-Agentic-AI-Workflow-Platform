# Independent W07 re-check probes — 2026-12-27

See the [review](../../../docs/reviews/W07-recheck-2026-12-27.md) for the full commit IDs, findings and scope. Every script runs from a fresh temporary directory. Keep the original checkout and all live services separate.

## Setup

1. Extract git archives without evals/results into `old` (bacd066), `base` (3efe1a6) and `head` (e2e5810). Extract the submitted `evals/results/w07-2026-12-26` into a separate scratch directory. Copy these probes into `out` in scratch.
2. Create a fresh `red` copy of base. Overlay only the head files `backend/tests/test_claim_rules.py`, `test_worker_supervision.py` and `test_schema_migrations.py` in their original directory.
3. Use a local copy of the development environment at `venv`. Export absolute paths for `ROOT` (scratch), `PY` (venv/bin/python), `DATA_DIR` (an empty scratch folder) and `E` (the extracted review-fix directory). Set `PYTHONDONTWRITEBYTECODE=1`. Leave DATABASE_URL and PYTHONPATH unset. Use no local .env file.
4. Start a disposable PostgreSQL server on loopback 55433. Export RELAY_TEST_POSTGRES_URL and MILESTONE_POSTGRES_URL for that server only. The fixture creates an isolated schema per case. Run one job at a time. Keep raw logs and all database environment values outside the outputs.

## Commands and outputs

Use `"$PY" out/NAME.py` for each named Python probe. The corresponding text file contains stdout. The scripts that send signals target only their own process. No probe needs a live Relay or an external API.

1. Run `bash out/focused.sh`. The parent pytest exit is 1 and HEAD exit is 0. Keep both XML files in scratch. The script selects all additions and 94 old controls. Run `bash out/counts.sh` after it for README checks, collection, skips, the evidence audit and outcomes.tsv.
2. Run `rollback.py` once in a fresh layout. It makes two isolated archive copies with local commits, then symlinks each .venv to the copied interpreter environment. It extracts the Bash command from each guide and runs it in that copy. The second copy changes only begin to connect. Each old and new Store runs in a separate process.
3. Run `verification.py` after rollback.py to fail the final revision read. Run `faults.py` to fail the command at the commit callback, interrupt SQLite reads with the native progress handler, check a non-finite JSON value, and expose the PostgreSQL history error. Its temporary Python startup hook applies only to the two child processes that exercise the rollback fault.
4. Run `damage.py`, `sweep.py`, `health.py`, `locks.py` and `markers.py` separately. The damage matrix's first three columns describe list, paged list and detail. “reason” means the safe error with empty output. “stale” means the list returned the stored output. The final byte comparison is for runs.data. The healthy comparison restores only disposable fixture rows. The sweep starts the real serving loop for up to 2.4 seconds. The markers probe uses a stubbed first send with uncertain outcome and forces lease recovery.
5. Run `stop.py` and `stale.py` as their own foreground processes. Run `parent.py` to repeat the sweep and stale-fence probes with parent imports. The parent script creates a temporary helper at the scratch root. Job counts and concurrent completion order can vary.
6. Run the selected mutation cases with the command below. Each control covers the union of its selected planned IDs. The driver prepares a fresh local repository per variant. An omitted ID list would run the full plan and can exceed five minutes. Obtain approval first.

```bash
"$PY" out/replay.py R01 R03 R04 R05 R09 R17 R18 R23 R27 R29 R30 R40 R31 R34 R35 R38 R39
```

7. Stop and verify removal of only the temporary container. See database.txt. The published outputs omit local paths, service credentials, raw request logs and scratch databases.
