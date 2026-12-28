"""Mutants of the third W07 review fix. Usage: python mutants.py SRC WORK PYTHON [check | ids...]

It uses the drivers of W07 and of the first two review fixes (../../review-fix-2/mutants/mutants.py) with the
same rules: one exact replacement in a fresh copy, committed in its own throwaway repository; a row is valid
only when the full node IDs in JUnit equal the collected IDs and no case is skipped or errored; a control must
pass; every planned test must fail, in each database and form that is named; the rows run one at a time.

The T rows are new; T00-* are the controls. The S and R rows are the earlier mutants in the functions that this
fix changed (`saved_object`, `_listed`, `_set_run_values`, `Worker._execute`). A row in MOVED has a new text for
the same fault, or a new planned test. RETIRED names each earlier row whose code is gone and the row that has its
place. The other earlier rows did not run again: `check` proves that their mutation point still occurs once.
"""
import importlib.util
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve()
spec = importlib.util.spec_from_file_location('review_fix_2_mutants', HERE.parents[2] / 'review-fix-2' / 'mutants' / 'mutants.py')
second = importlib.util.module_from_spec(spec)
spec.loader.exec_module(second)
w07 = second.w07
STORAGE, WORKER = second.STORAGE, second.WORKER
CLAIM, SUPERVISION, HISTORY = second.CLAIM, second.SUPERVISION, (second.HISTORY,)
RULES, STORES, BOTH, POSTGRES, crossed = second.RULES, second.STORES, second.BOTH, second.POSTGRES, second.crossed
METRICS = 'backend/tests/test_operator_metrics.py'

SOURCE = 'test_a_truncation_source_that_relay_does_not_know_does_not_keep_a_run_open'
BIG = 'test_the_list_and_the_page_agree_on_an_integer_that_python_refuses'
DATA_ERROR = 'test_the_list_does_not_hide_a_data_error_of_the_database'
FINISH = 'test_the_list_shows_one_version_of_a_run_that_finishes_now'
ESCAPED_NUL = 'test_a_json_string_with_an_escaped_nul_does_not_fail_the_list'
PAUSE = 'test_a_failed_approval_pause_says_if_the_lease_was_lost'
PATHS = ('sweep', 'limit', 'cancel', 'request_cancel')
UNKNOWN = crossed(SOURCE, STORES, *(f'{path}-{form}' for path in PATHS for form in ('nul', 'half-a-surrogate-pair', 'unknown')))
ALL_BIG = crossed(BIG, STORES, 'data', 'accounting')
ROUTES = ('/api/runs', '/api/runs/page')
SECOND_READ = crossed(FINISH, STORES, *(f'before-the-second-read-{route}' for route in ROUTES))
LIST_QUERY = crossed(FINISH, POSTGRES, *(f'after-the-list-query-{route}' for route in ROUTES))


def pause(*leases): return w07.supervision(PAUSE, *(f'{kind}-{lease}' for kind in BOTH for lease in leases))


GUARD = '        if not isinstance(source, str) or source not in {"", *TRUNCATION_SOURCES}:\n'
NO_VALUES = GUARD + '            return\n'
READ = 'json.loads(raw if isinstance(raw, str) else raw.decode())'
DAMAGE = '    except (ValueError, RecursionError):\n        return None\n    return value'
USABLE = 'usable = document is not None and (spend in (None, b"null", "null") or saved_object(spend) is not None)'
LOOP = '        for row in map(dict, s.execute(page, execution_options={"yield_per": 1 if on_sqlite else 10}).mappings()):\n'
AGAIN_READ = 'listed_fields({"error": DAMAGED_RUN} if damage else run.data)'
WRITTEN = '                if not written:\n                    lease_lost(id)\n        except'

MUTANTS = {
    'T00-claim': (CLAIM, None, None, None, []),
    # R13: the source.
    'T01': (CLAIM, STORAGE, GUARD, '        if not isinstance(source, str):\n', UNKNOWN),
    'T02': (CLAIM, STORAGE, GUARD, '        if not isinstance(source, str) or len(source) > 40:\n', UNKNOWN),
    'T03': (CLAIM, STORAGE, GUARD, GUARD.replace('{"", *TRUNCATION_SOURCES}', '{"", "confirmed"}'), crossed(SOURCE, STORES, *(f'{path}-known' for path in PATHS))),
    'T04': (CLAIM, STORAGE, NO_VALUES, GUARD + '            values["truncation_source"] = ""\n', UNKNOWN),
    'T05': (CLAIM, STORAGE, GUARD, GUARD.replace('not isinstance(source, str) or ', ''), crossed(second.TABLE, STORES, 'sweep', 'limit', 'cancel')),
    # R14: one reader. T08 is the fault of S23 in the present code.
    'T06': (CLAIM, STORAGE, DAMAGE, DAMAGE.replace('ValueError', 'json.JSONDecodeError, UnicodeDecodeError'), ALL_BIG),
    'T07': (CLAIM, STORAGE, 'kind: Any = LargeBinary if on_sqlite else Text', 'kind: Any = Text',
            crossed(second.ACCOUNTING, ['sqlite'], 'not-utf8') + crossed(second.AGREE, ['sqlite'], 'not-utf8-in-another-field')),
    'T08': (CLAIM, STORAGE, '{"usable": usable}', '{"usable": True}', ALL_BIG),
    'T09': (CLAIM, STORAGE, '(None, b"null", "null")', '(None, b"null")', RULES(ESCAPED_NUL, *POSTGRES)),
    # R15: a second way after a DataError.
    'T10': (CLAIM, STORAGE, LOOP, '        from sqlalchemy.exc import DataError\n\n        try:\n            found = s.execute(page).mappings().all()\n        except DataError:\n'
            '            s.rollback()\n            found = s.execute(page).mappings().all()\n        for row in map(dict, found):\n', RULES(DATA_ERROR, 'postgres-skip_locked')),
    # R16: the status and the document from two statements, at the first and at the second read.
    'T11': (CLAIM, STORAGE, LOOP, '        old = {row["id"]: row["status"] for row in s.execute(page).mappings()}\n' + LOOP + '            row["status"] = old[row["id"]]\n', LIST_QUERY),
    'T12': (CLAIM, STORAGE, 'row.update(fields | {"status": run.status})', 'row.update(fields)', SECOND_READ),
    'T00-claim-end': (CLAIM, None, None, None, []),
    # A run that was not truncated has the source "". It must keep its values.
    'T00-metrics': ((METRICS,), None, None, None, []),
    'T13': ((METRICS,), STORAGE, GUARD, GUARD.replace('{"", *TRUNCATION_SOURCES}', 'TRUNCATION_SOURCES'), [f'{METRICS}::test_operator_metrics_permissions_and_known_aggregates']),
    # R17: the result of finish_run after a failed pause.
    'T00-pause': (SUPERVISION, None, None, None, []),
    'T14': (SUPERVISION, WORKER, WRITTEN, '        except', pause('lost')),
    'T15': (SUPERVISION, WORKER, WRITTEN, WRITTEN.replace('if not written', 'if written'), pause('lost', 'held')),
    'T16': (SUPERVISION, WORKER, WRITTEN, WRITTEN.replace('if not written', 'if True'), pause('held')),
    'T17': (SUPERVISION, WORKER, '                journal(event="approval.pause_failure", run_id=id, error_type=type(pause_error).__name__)\n', '', pause('lost', 'held')),
    'T00-pause-end': (SUPERVISION, None, None, None, []),
}

rows = second.w07.MUTANTS
MOVED = {
    'S02': (*rows['S02'][:2], GUARD, '        if False:\n', rows['S02'][4]),
    'S15': (*rows['S15'][:2], READ, 'json.loads(raw if isinstance(raw, str) else raw.decode().split("\\0")[0].replace(",}", "}"))', rows['S15'][4]),
    'S16': (*rows['S16'][:2], READ, READ.replace('decode()', 'decode(errors="replace")'), rows['S16'][4]),
    'S18': (*rows['S18'][:2], USABLE, 'usable = document is not None', rows['S18'][4]),
    'S19': (*rows['S19'][:2], USABLE, 'usable = document is not None and spend is not None and saved_object(spend) is not None', rows['S19'][4]),
    # Python reads the earlier documents at the first read now. The second read is only for the others.
    'S24': (*rows['S24'][:2], AGAIN_READ, 'listed_fields({"error": DAMAGED_RUN})', SECOND_READ),
    'S25': (*rows['S25'][:2], READ, READ[:-1] + ', parse_constant=lambda name: 1 / 0)', rows['S25'][4]),
}
# S20 to S22 changed the PostgreSQL projection, and S03 the length rule.
RETIRED = {'S03': 'T01', 'S20': 'T06', 'S21': 'T10', 'S22': 'T10', 'S23': 'T08'}
AGAIN = ['S01', 'S02', 'S04', 'S15', 'S16', 'S17', 'S18', 'S19', 'S24', 'S25', 'S28', 'S29', 'S30', 'S31', 'S32', 'S39', 'R18', 'R35', 'R36', 'R37']
EARLIER = {mid: MOVED.get(mid, row) for mid, row in rows.items() if mid not in RETIRED and row[1]}
w07.MUTANTS = {**MUTANTS, **EARLIER}
# T09 survived the full run (summary.json): it adds a second read and does not change the answer
# (../probes/null_accounting.txt). To see it again, run it alone: mutants.py ... T09.
RUN = [*(mid for mid in MUTANTS if mid != 'T09'), *AGAIN]

if __name__ == '__main__':
    if not os.environ.get('RELAY_TEST_POSTGRES_URL'): raise SystemExit('RELAY_TEST_POSTGRES_URL is not set')
    w07.WORK.mkdir(parents=True, exist_ok=True)
    collected = w07.pytest(w07.prepare('collect'), sorted({file for files, *_ in w07.MUTANTS.values() for file in files}), '--collect-only')
    expected = {line for line in collected.stdout.splitlines() if '::' in line}
    if collected.returncode or not expected: raise SystemExit('collection failed or selected no test')
    unknown = {id for _, *_, planned in w07.MUTANTS.values() for id in planned} - expected
    if unknown: raise SystemExit(f'planned tests do not exist: {sorted(unknown)}')
    unplanned = [mid for mid, (_, path, _, _, planned) in w07.MUTANTS.items() if path and not planned]
    if unplanned: raise SystemExit(f'a mutant without a planned test would count as a control: {unplanned}')
    for mid, (_, path, old, _, _) in w07.MUTANTS.items():
        if path and (w07.SRC / path).read_text().count(old) != 1: raise SystemExit(f'{mid}: the mutation point does not occur once')
    ids = sys.argv[4:] or RUN
    if ids == ['check']:
        raise SystemExit(print(f'{len(expected)} cases; {len(RUN)} rows to run; every point and every planned test exists, also for the {len(EARLIER) - len(AGAIN)} earlier rows that do not run again'))
    done = {mid: w07.run(mid, expected) for mid in ids}
    invalid = [mid for mid, row in done.items() if row['verdict'] == 'INVALID']
    (w07.WORK / 'summary.json').write_text(json.dumps({'collected': len(expected), 'invalid': invalid, 'rows': done}, indent=1) + '\n')
    sys.exit(1 if invalid else 0)
