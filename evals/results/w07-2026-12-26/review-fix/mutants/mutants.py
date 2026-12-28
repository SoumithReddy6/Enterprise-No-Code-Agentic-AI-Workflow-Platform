"""Mutants of the W07 review fix. Usage: python mutants.py SRC WORK PYTHON [ids...]

It uses the W07 driver (../../mutants/mutants.py) with the same rules: one exact replacement in a
fresh copy, committed in its own throwaway repository; a row is valid only when the full node IDs in
JUnit equal the collected IDs and no case is skipped or errored; a control must pass; every planned
test must fail, in each database and form that is named; the rows run one at a time.

The R rows are new. The M rows are the W07 mutants again, because this fix changes the claim and the
worker. R31 has the place of M45: the text that M45 changed is gone.
"""
import importlib.util
import json
import os
import pathlib
import sys

spec = importlib.util.spec_from_file_location('w07_mutants', pathlib.Path(__file__).resolve().parents[2] / 'mutants' / 'mutants.py')
w07 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w07)
STORAGE, WORKER, APPROVALS, MAIN, GUIDE = w07.STORAGE, w07.WORKER, w07.APPROVALS, 'backend/app/main.py', 'docs/operations.md'
CLAIM, GUIDED, SUPERVISION = (w07.RULES,), (w07.SCHEMA,), (w07.SUPER,)
JSON_FORMS, SQLITE_FORMS = ('list', 'null', 'string'), ('not-json', 'not-utf8')
ALL = [f'{store}-{form}' for store in w07.STORES for form in JSON_FORMS + (SQLITE_FORMS if store == 'sqlite' else ())]
VALID_JSON = [f'{store}-{form}' for store in w07.STORES for form in JSON_FORMS]


def damaged(name, cases=ALL, *more): return w07.rules(name, *('-'.join((case, *more)) for case in cases))
def stopped(name): return [f'{w07.SUPER}::{name}']


CLAIMED = 'test_a_damaged_run_is_closed_and_the_run_behind_it_is_claimed'
FIRST = 'test_a_damaged_run_is_closed_before_every_other_decision'
PAGE = 'test_the_run_list_the_page_the_cancel_and_the_resume_of_a_damaged_run'
HELD = 'test_a_cancel_of_a_damaged_run_that_a_worker_holds'
SWEEP = 'test_an_expired_approval_of_a_damaged_run_does_not_stop_the_sweep'
DECISION = 'test_a_decision_on_a_damaged_run_is_refused'
USED = 'test_an_approved_action_of_a_damaged_run_is_never_used'
DATABASE = 'test_a_database_error_while_the_run_is_read_is_not_damage'
IN_CLAIM = w07.supervision('test_a_failed_release_during_a_claim_is_reported_once')
IN_FLIGHT = w07.supervision('test_a_failed_release_of_a_run_in_flight_is_reported_once', *(f'{kind}-{fails}' for kind in w07.BOTH for fails in ('release', 'cancel_requested')))
CLOSE = '        job.owner = ""\n        job.lease_until = 0\n        self._event(s, row, {"kind": "run", "status": status, "reason": "unreadable"})'
NOT_SQLITE = '            if self.engine.dialect.name != "sqlite":\n                raise\n            # SQLite re'

MUTANTS = {
    'R00-claim': (CLAIM, None, None, None, []),
    # The place of the check, and what counts as damage.
    'R01': (CLAIM, STORAGE, 'if row is not None and damage:', 'if row is not None and damage and not taken.cancel_requested and taken.attempts <= self.max_claim_attempts:',
            damaged(FIRST, ALL, 'cancelled-cancelled') + damaged(FIRST, ALL, 'over the limit-failed')),
    'R02': (CLAIM, STORAGE, 'if row is None or isinstance(row.data, dict):', 'if True:', damaged(CLAIMED, VALID_JSON) + damaged(PAGE, VALID_JSON)),
    'R03': (CLAIM, STORAGE, 'except (ValueError, TypeError, RecursionError) as exc:', 'except (TypeError, RecursionError) as exc:', damaged(CLAIMED, ['sqlite-not-json'])),
    'R04': (CLAIM, STORAGE, '(raw or b"").decode()', 'str(raw)', damaged(CLAIMED, ['sqlite-not-utf8'])),
    'R05': (CLAIM, STORAGE, '            else:\n                raise\n        except (ValueError', '            else:\n                damage = "OperationalError"\n        except (ValueError', w07.rules(DATABASE, 'sqlite')),
    'R06': (CLAIM, STORAGE, NOT_SQLITE + 'ports', NOT_SQLITE.replace('!= "sqlite"', '== "no"') + 'ports', w07.rules(DATABASE, 'postgres-cas', 'postgres-skip_locked')),
    'R07': (CLAIM, STORAGE, 'except (ValueError, TypeError, RecursionError) as exc:', 'except Exception as exc:', w07.rules('test_a_lack_of_memory_while_the_run_is_read_is_not_damage')),
    'R08': (CLAIM, STORAGE, 'except (ValueError, TypeError, RecursionError) as exc:', 'except (ValueError, TypeError) as exc:', w07.rules('test_a_document_that_is_nested_too_deep_is_damage')),
    'R09': (CLAIM, STORAGE, ', defer(RunRecord.accounting, raiseload=True))', ',)', w07.rules('test_a_damaged_accounting_column_does_not_stop_the_queue', 'sqlite')),
    # What the close writes.
    'R10': (CLAIM, STORAGE, '"cancelled" if taken.cancel_requested else "failed")\n', '"failed")\n', damaged(FIRST, ALL, 'cancelled-cancelled') + damaged(HELD)),
    'R11': (CLAIM, STORAGE, '"cancelled" if taken.cancel_requested else "failed")\n                        closed = True', '"cancelled" if taken.cancel_requested else "failed")\n                        closed = False',
            w07.rules('test_more_damaged_runs_than_one_pick_do_not_hide_a_run')),
    'R12': (CLAIM, STORAGE, CLOSE, CLOSE + '\n        row.data = {"status": status}', damaged(CLAIMED) + damaged(PAGE)),
    'R13': (CLAIM, STORAGE, CLOSE, CLOSE.split('\n', 2)[2], damaged(FIRST, ALL, 'its worker died-failed')),
    'R14': (CLAIM, STORAGE, '        self._cancel_approvals(s, row.id)\n        row.status = job.status', '        row.status = job.status', damaged(USED) + damaged(DECISION)),
    'R15': (CLAIM, STORAGE, 'journal(event="job.unreadable", **trace, status=status, error_type=damage)', 'pass', damaged(CLAIMED)),
    'R16': (CLAIM, STORAGE, 'row.data.get("workflow", {}) if event.get("usage") else {}', 'row.data.get("workflow", {})', damaged(CLAIMED)),
    # The list, the page, the cancel, the resume and the approval.
    'R17': (CLAIM, STORAGE, NOT_SQLITE + 'fuses', '            raise\n            # SQLite refuses', damaged(PAGE, ['sqlite-not-json'])),
    'R18': (CLAIM, STORAGE, 'if not row.pop("usable"):', 'if not row.pop("usable") and False:', damaged(PAGE)),
    'R19': (CLAIM, STORAGE, '{"error": DAMAGED_RUN} if damage else run.data', '{"error": DAMAGED_RUN}', w07.rules('test_the_run_list_does_not_hide_a_database_error', 'sqlite')),
    'R20': (CLAIM, STORAGE, 'self._damaged_document(row) if damage else self._document(s, row)', 'self._document(s, row)', damaged(PAGE)),
    'R21': (CLAIM, STORAGE, '                if damage:\n                    self._close_damaged(s, row, damage, "cancelled")\n                    return "cancelled"\n', '', damaged(PAGE) + damaged(DECISION)),
    'R22': (CLAIM, STORAGE, '                return row.status\n            job.cancel_requested', '                return str(row.data["status"])\n            job.cancel_requested', damaged(PAGE)),
    'R23': (CLAIM, STORAGE, 'status = row.status  #', 'status = str(row.data["status"])  #', damaged(HELD)),
    'R24': (CLAIM, STORAGE, '            if damage:\n                raise ValueError(DAMAGED_RUN)\n', '', damaged(PAGE)),
    'R25': (CLAIM, MAIN, 'if not previous["workflow"]["nodes"]:', 'if False:', damaged(PAGE)),
    'R26': (CLAIM, APPROVALS, '        if damage:\n            raise ValueError(DAMAGED_RUN)\n', '', damaged(DECISION)),
    'R27': (CLAIM, APPROVALS, 'if damage:  # One damaged', 'if False:  # One damaged', damaged(SWEEP)),
    'R28': (CLAIM, APPROVALS, '                    row.status = "expired"\n                    store._close', '                    store._close', damaged(SWEEP)),
    'R00-claim-end': (CLAIM, None, None, None, []),
    # The rollback command of the guide.
    'R00-guide': (GUIDED, None, None, None, []),
    'R29': (GUIDED, GUIDE, 'command.downgrade(schema._config(connection), "0007_action_result_digest")', 'command.downgrade(schema._config(connection), "0006_usage_status")',
            [f'{w07.SCHEMA}::test_the_rollback_command_in_the_operations_guide[{kind}]' for kind in w07.BOTH]),
    # R30 was first begin() to connect(). It survived: after a rollback that succeeds, the result is the same
    # (../probes/connect_or_begin.txt), but not when the last read of the revision fails (re-check R12). R30 and
    # R40 are now other mutants: they read another database than the API. The PostgreSQL case gives DATABASE_URL,
    # and the SQLite case gives only DATA_DIR.
    'R30': (GUIDED, GUIDE, 'os.environ.get("DATABASE_URL", f"sqlite', 'os.environ.get("RELAY_DATABASE", f"sqlite',
            [f'{w07.SCHEMA}::test_the_rollback_command_in_the_operations_guide[postgres]']),
    'R40': (GUIDED, GUIDE, "{os.environ.get('DATA_DIR', '.data')}", '.data', [f'{w07.SCHEMA}::test_the_rollback_command_in_the_operations_guide[sqlite]']),
    # The stop.
    'R00-stop': (SUPERVISION, None, None, None, []),
    'R31': (SUPERVISION, WORKER, '                    await asyncio.to_thread(self.store.release, job["id"], owner)\n', '                    pass\n',
            w07.supervision('test_a_stop_during_a_claim_releases_the_claimed_run') + IN_CLAIM),
    'R32': (SUPERVISION, WORKER, '                    release_failed(job["id"], exc)\n', '                    str(exc)\n', IN_CLAIM),
    'R33': (SUPERVISION, WORKER, '                    release_failed(job["id"], exc)\n', '                    release_failed(job["id"], exc)\n                    raise\n', IN_CLAIM),
    'R34': (SUPERVISION, WORKER, '                journal(event="worker.poll_failure", worker_id=self.owner, error_type=type(exc).__name__)\n                job = None', '                job = None',
            w07.supervision('test_a_stop_reports_a_claim_that_failed')),
    'R35': (SUPERVISION, WORKER, '                release_failed(id, exc)\n                return\n', '                return\n', IN_FLIGHT),
    'R36': (SUPERVISION, WORKER, '                release_failed(id, exc)\n                return\n', '                release_failed(id, exc)\n                cancelled = False\n', IN_FLIGHT),
    'R37': (SUPERVISION, WORKER, '                release_failed(id, exc)\n                return\n', '                release_failed(id, exc)\n                raise\n', IN_FLIGHT),
    'R38': (SUPERVISION, WORKER, 'if isinstance(result, Exception):', 'if False:', stopped('test_a_stop_reports_the_error_of_an_execution')),
    'R39': (SUPERVISION, WORKER, 'journal(event="run.release_failure", run_id=id, error_type=type(exc).__name__)', 'journal(event="run.release_failure", run_id=id)', IN_CLAIM + IN_FLIGHT),
    'R00-stop-end': (SUPERVISION, None, None, None, []),
}
EARLIER = {mid: row for mid, row in w07.MUTANTS.items() if mid != 'M45'}
w07.MUTANTS = {**MUTANTS, **EARLIER}

if __name__ == '__main__':
    if not os.environ.get('RELAY_TEST_POSTGRES_URL'): raise SystemExit('RELAY_TEST_POSTGRES_URL is not set')
    w07.WORK.mkdir(parents=True, exist_ok=True)
    collected = w07.pytest(w07.prepare('collect'), sorted({file for files, *_ in w07.MUTANTS.values() for file in files}), '--collect-only')
    expected = {line for line in collected.stdout.splitlines() if '::' in line}
    if collected.returncode or not expected: raise SystemExit('collection failed or selected no test')
    unknown = {id for _, *_, planned in w07.MUTANTS.values() for id in planned} - expected
    if unknown: raise SystemExit(f'planned tests do not exist: {sorted(unknown)}')
    for mid, (_, path, old, _, _) in w07.MUTANTS.items():
        if path and (w07.SRC / path).read_text().count(old) != 1: raise SystemExit(f'{mid}: the mutation point does not occur once')
    ids = sys.argv[4:] or list(w07.MUTANTS)
    if ids == ['check']: raise SystemExit(print(len(expected), 'cases,', len(w07.MUTANTS), 'rows: every point and every planned test exists'))
    rows = {mid: w07.run(mid, expected) for mid in ids}
    invalid = [mid for mid, row in rows.items() if row['verdict'] == 'INVALID']
    (w07.WORK / 'summary.json').write_text(json.dumps({'collected': len(expected), 'invalid': invalid, 'rows': rows}, indent=1) + '\n')
    sys.exit(1 if invalid else 0)
