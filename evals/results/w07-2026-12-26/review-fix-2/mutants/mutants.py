"""Mutants of the second W07 review fix. Usage: python mutants.py SRC WORK PYTHON [check | ids...]

It uses the drivers of W07 (../../mutants/mutants.py) and of the first review fix
(../../review-fix/mutants/mutants.py) with the same rules: one exact replacement in a fresh copy, committed
in its own throwaway repository; a row is valid only when the full node IDs in JUnit equal the collected IDs
and no case is skipped or errored; a control must pass; every planned test must fail, in each database and
form that is named; the rows run one at a time.

The S rows are new. The R and M rows are the earlier mutants whose code this fix changed, or whose changed
line is in a function that it changed; a row in MOVED has a new text for the same fault. RETIRED names each
earlier row whose code is gone and the S row that has its place. The other earlier rows did not run again:
`check` proves that their mutation point still occurs once in the present code.
"""
import importlib.util
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve()
spec = importlib.util.spec_from_file_location('review_fix_mutants', HERE.parents[2] / 'review-fix' / 'mutants' / 'mutants.py')
first = importlib.util.module_from_spec(spec)
spec.loader.exec_module(first)
w07 = first.w07
STORAGE, WORKER, APPROVALS, MAIN, GUIDE = w07.STORAGE, w07.WORKER, w07.APPROVALS, first.MAIN, first.GUIDE
CLAIM, GUIDED, SUPERVISION = first.CLAIM, first.GUIDED, first.SUPERVISION
RULES, STORES, BOTH = w07.rules, w07.STORES, w07.BOTH
HISTORY = 'backend/tests/test_run_history.py'
POSTGRES = ('postgres-cas', 'postgres-skip_locked')
ONLY_SQLITE = ('trailing-comma', 'comment', 'unquoted-key', 'text-after-nul', 'not-utf8-in-another-field')

NAN = 'test_a_document_with_nan_is_not_damaged'
NULLS = 'test_the_run_page_shows_null_for_a_number_that_json_does_not_have'
TABLE = 'test_a_wrong_type_in_any_field_does_not_stop_the_queue'
AGREE = 'test_the_list_and_the_page_agree_on_a_damaged_document'
ONE_RULE = 'test_the_list_and_the_page_follow_one_rule'
READABLE = 'test_one_readable_document_does_not_fail_the_list'
ACCOUNTING = 'test_damaged_accounting_gives_the_same_result_as_a_damaged_document'
NOT_DAMAGE = 'test_a_database_error_is_not_damage_also_when_the_document_is_damaged'
PAYLOAD = 'test_an_approval_payload_that_cannot_be_read'
PAGE_ERROR = 'test_a_database_error_in_the_approvals_of_a_page_is_not_damage'
CANCEL_IT = 'test_a_person_can_cancel_a_run_whose_approval_payload_cannot_be_read'
RELEASE = 'test_release_tells_if_it_gave_the_run_back'
LOST = 'test_a_worker_that_lost_its_lease_says_so'
LOST_IN_CLAIM = 'test_a_stop_during_a_claim_that_lost_its_lease_says_so'
BAD_APPROVAL = 'test_one_bad_approval_does_not_stop_the_worker'
SWEEP_ERROR = 'test_an_error_in_the_approval_sweep_is_logged_and_the_claims_continue'
GUIDE_TEST = f'{w07.SCHEMA}::test_the_rollback_command_in_the_operations_guide'
NO_COMMIT = [f'{w07.SCHEMA}::test_the_rollback_command_does_not_confirm_a_failed_commit[{kind}]' for kind in BOTH]
GUIDE_TEXT = [f'{w07.SCHEMA}::test_the_guide_continues_only_after_a_confirmed_rollback']


def crossed(name, stores, *values): return RULES(name, *(f'{store}-{value}' for store in stores for value in values))
def lost(*endings): return w07.supervision(LOST, *(f'{kind}-{ending}' for kind in BOTH for ending in endings))


NOT_UTF8 = '            if not not_utf8(exc):\n                raise\n            damage = "UnicodeDecodeError"\n'
GUARD = '        if not isinstance(source, str) or len(source) > 40:  # The database refuses it.\n'
USABLE = 'usable = document is not None and (spend in (None, b"null") or saved_object(spend) is not None)'
SWEEP = ', options=[defer(ApprovalRecord.payload, raiseload=True)])'
SWEEP_LINE = 'journal(event="approval.sweep_failure", worker_id=self.owner, error_type=type(exc).__name__)'
COMMITTED = 'with engine.connect() as connection:  # A new connection, after the commit.\n    print('

TO_NULL = 'super().render(json.loads(json.dumps(content), parse_constant=lambda name: None))'

MUTANTS = {
    'S00-claim': (CLAIM, None, None, None, []),
    # R7a: the one guard of the operator values.
    'S01': (CLAIM, STORAGE, '        except Exception:\n            return\n        source =', '        except KeyError:\n            return\n        source =',
            crossed(TABLE, STORES, 'sweep')),
    'S02': (CLAIM, STORAGE, GUARD, '        if False:\n', crossed(TABLE, STORES, 'sweep', 'limit', 'cancel')),
    'S03': (CLAIM, STORAGE, GUARD, GUARD.replace(' or len(source) > 40', ''), crossed(TABLE, POSTGRES, 'sweep', 'limit', 'cancel')),
    'S04': (CLAIM, APPROVALS, '    store._set_run_values(run)\n', '    from .operator_metrics import run_values\n\n    for key, value in run_values(run.data).items():\n        setattr(run, key, value)\n',
            crossed(TABLE, STORES, 'sweep')),
    # C3: the payload.
    'S05': (CLAIM, APPROVALS, SWEEP, ')', crossed(PAYLOAD, ['sqlite'], 'not-json', 'not-utf8')),
    'S06': (CLAIM, APPROVALS, '            .options(defer(ApprovalRecord.payload))  # public reads each payload alone.\n', '', crossed(PAYLOAD, ['sqlite'], 'not-json', 'not-utf8') + crossed(CANCEL_IT, ['sqlite'], 'not-json', 'not-utf8')),
    'S07': (CLAIM, APPROVALS, '        if isinstance(exc, SQLAlchemyError) and not not_utf8(exc):\n            raise\n', '', RULES(PAGE_ERROR)),
    'S08': (CLAIM, APPROVALS, 'if isinstance(exc, SQLAlchemyError) and not not_utf8(exc):', 'if isinstance(exc, SQLAlchemyError):', crossed(PAYLOAD, ['sqlite'], 'not-utf8')),
    'S09': (CLAIM, APPROVALS, 'except (SQLAlchemyError, ValueError, TypeError, RecursionError) as exc:', 'except (SQLAlchemyError, TypeError, RecursionError) as exc:', crossed(PAYLOAD, ['sqlite'], 'not-json', 'nan')),
    'S10': (CLAIM, APPROVALS, 'payload, payload_json = None, ""  #', 'payload, payload_json = None, "null"  #', crossed(PAYLOAD, ['sqlite'], 'not-json', 'not-utf8', 'nan')),
    # R8, R10: what a database error means.
    'S11': (CLAIM, STORAGE, NOT_UTF8, '            raise\n', RULES(first.CLAIMED, 'sqlite-not-utf8') + crossed(ACCOUNTING, ['sqlite'], 'not-utf8')),
    'S12': (CLAIM, STORAGE, NOT_UTF8, '            damage = "UnicodeDecodeError"\n', crossed(NOT_DAMAGE, ['sqlite'], 'not-json', 'not-utf8') + RULES(first.DATABASE)),
    'S13': (CLAIM, STORAGE, '.startswith("Could not decode to UTF-8")', '.startswith("Could not decode to UTF-8 column \'runs_data\'")', crossed(ACCOUNTING, ['sqlite'], 'not-utf8')),
    'S14': (CLAIM, STORAGE, NOT_UTF8, '            raw = s.scalar(select(sql_cast(RunRecord.data, LargeBinary)).where(RunRecord.id == id))\n            try:\n                (raw or b"").decode()\n'
            '            except UnicodeDecodeError as error:\n                damage = type(error).__name__\n            else:\n                raise\n',
            crossed(NOT_DAMAGE, ['sqlite'], 'not-utf8') + crossed(ACCOUNTING, ['sqlite'], 'not-utf8')),
    # R9: the run list.
    'S15': (CLAIM, STORAGE, '        value = json.loads(raw.decode())\n', '        value = json.loads(raw.decode().split("\\0")[0].replace(",}", "}"))\n', crossed(AGREE, ['sqlite'], 'trailing-comma', 'text-after-nul')),
    'S16': (CLAIM, STORAGE, 'json.loads(raw.decode())', 'json.loads(raw.decode(errors="replace"))', crossed(AGREE, ['sqlite'], 'not-utf8-in-another-field') + crossed(ACCOUNTING, ['sqlite'], 'not-utf8')),
    'S17': (CLAIM, STORAGE, '    except (ValueError, RecursionError):\n        return None\n    return value', '    except RecursionError:\n        return None\n    return value', crossed(AGREE, ['sqlite'], *ONLY_SQLITE)),
    'S18': (CLAIM, STORAGE, USABLE, 'usable = document is not None', crossed(ACCOUNTING, ['sqlite'], 'not-json', 'not-utf8') + crossed(ONE_RULE, ['sqlite'], 'accounting')),
    'S00-history': ((HISTORY,), None, None, None, []),
    'S19': ((HISTORY,), STORAGE, USABLE, 'usable = document is not None and spend is not None and saved_object(spend) is not None', [f'{HISTORY}::test_indexed_pagination_3000_runs_is_bounded_and_stable']),
    'S20': (CLAIM, STORAGE, 'columns = [case((is_object, value)).label(key)', 'columns = [value.label(key)', RULES('test_a_json_string_with_an_escaped_nul_does_not_fail_the_list', *POSTGRES)),
    'S21': (CLAIM, STORAGE, '            except DataError:  # It', '            except ZeroDivisionError:  # It', crossed(READABLE, POSTGRES, 'nul-in-the-output', 'nul-in-the-message', 'half-a-surrogate-pair', 'truncated-is-text')),
    'S22': (CLAIM, STORAGE, '                s.rollback()\n                rows = [{', '                rows = [{', crossed(READABLE, POSTGRES, 'nul-in-the-output', 'nul-in-the-message', 'half-a-surrogate-pair', 'truncated-is-text')),
    'S23': (CLAIM, STORAGE, 'rows = [{**row, "usable": False} for row', 'rows = [{**row, "usable": True, **listed_fields({})} for row', crossed(READABLE, POSTGRES, 'nul-in-the-output', 'nul-in-the-message', 'half-a-surrogate-pair', 'truncated-is-text')),
    'S24': (CLAIM, STORAGE, 'listed_fields({"error": DAMAGED_RUN} if damage else run.data)', 'listed_fields({"error": DAMAGED_RUN})', crossed(READABLE, POSTGRES, 'nul-in-the-output', 'nul-in-the-message', 'half-a-surrogate-pair', 'truncated-is-text')),
    'S25': (CLAIM, STORAGE, 'json.loads(raw.decode())', 'json.loads(raw.decode(), parse_constant=lambda name: 1 / 0)', RULES(NAN, 'sqlite')),
    # R11: the result of the release.
    'S26': (CLAIM, STORAGE, '            if not self._fence(s, id, owner):\n                return False\n            job = s.get(JobRecord, id)\n            row = s.get(RunRecord, id)\n            assert job is not None and',
            '            if not self._fence(s, id, owner):\n                return True\n            job = s.get(JobRecord, id)\n            row = s.get(RunRecord, id)\n            assert job is not None and', RULES(RELEASE)),
    'S27': (CLAIM, STORAGE, '            if not self._fence(s, id, owner):\n                return False\n            job = s.get(JobRecord, id)\n            row = s.get(RunRecord, id)\n            assert job is not None and',
            '            self._fence(s, id, owner)\n            job = s.get(JobRecord, id)\n            row = s.get(RunRecord, id)\n            assert job is not None and', RULES(RELEASE)),
    'S00-claim-end': (CLAIM, None, None, None, []),
    # The worker.
    'S00-stop': (SUPERVISION, None, None, None, []),
    'S28': (SUPERVISION, WORKER, '            if not written:\n                lease_lost(id)\n                return\n', '', lost('stop', 'cancel')),
    'S29': (SUPERVISION, WORKER, 'written = self.store.release(id, owner)', 'written = self.store.release(id, owner) or True', lost('stop')),
    'S30': (SUPERVISION, WORKER, 'written = self.store.finish_run(id, owner, "cancelled")', 'written = self.store.finish_run(id, owner, "cancelled") or True', lost('cancel')),
    'S31': (SUPERVISION, WORKER, 'if not self.store.finish_run(id, owner, "success", **output):', 'if not self.store.finish_run(id, owner, "success", **output) and False:', lost('success')),
    'S32': (SUPERVISION, WORKER, 'if not self.store.finish_run(id, owner, "failed", error=error):', 'if not self.store.finish_run(id, owner, "failed", error=error) and False:', lost('failed')),
    'S33': (SUPERVISION, WORKER, '                        lease_lost(job["id"])\n', '                        pass\n', w07.supervision(LOST_IN_CLAIM)),
    'S34': (SUPERVISION, WORKER, '    journal(event="job.lease_lost", run_id=id)', '    journal(event="run.finish", run_id=id, status="released")', lost('stop', 'cancel', 'success', 'failed') + w07.supervision(LOST_IN_CLAIM)),
    'S35': (SUPERVISION, WORKER, SWEEP_LINE, 'raise', w07.supervision(SWEEP_ERROR)),
    'S36': (SUPERVISION, WORKER, SWEEP_LINE, 'pass', w07.supervision(SWEEP_ERROR)),
    'S37': (SUPERVISION, WORKER, SWEEP_LINE, SWEEP_LINE + '\n                            continue', w07.supervision(SWEEP_ERROR)),
    # The same three faults through the real loop.
    'S38': (SUPERVISION, APPROVALS, SWEEP, ')', w07.supervision(BAD_APPROVAL, 'sqlite-payload-not-json', 'sqlite-payload-not-utf8')),
    'S39': (SUPERVISION, STORAGE, '        except Exception:\n            return\n        source =', '        except KeyError:\n            return\n        source =', w07.supervision(BAD_APPROVAL, 'sqlite-metrics', 'postgres-metrics')),
    'S40': (SUPERVISION, STORAGE, '.startswith("Could not decode to UTF-8")', '.startswith("Could not decode to UTF-8 column \'runs_data\'")', w07.supervision(BAD_APPROVAL, 'sqlite-accounting-not-utf8')),
    'S00-stop-end': (SUPERVISION, None, None, None, []),
    # R6 and R12: the rollback command and its step. S42 is the first form of R30. It survived the first fix, and it
    # survives this one (../probes/begin_or_connect.txt), so it runs alone, after the others: mutants.py ... S42.
    'S00-guide': (GUIDED, None, None, None, []),
    'S41': (GUIDED, GUIDE, COMMITTED, '    print(', NO_COMMIT),
    'S42': (GUIDED, GUIDE, 'with engine.begin() as connection:\n    command', 'with engine.connect() as connection:\n    command', NO_COMMIT),
    'S43': (GUIDED, GUIDE, '4. Continue only if the exit code is 0 **and** the command prints', '4. Make sure that the command prints', GUIDE_TEXT),
    'S44': (GUIDED, GUIDE, 'restore the backup and do\n   not start the old build.', 'restore the backup.', GUIDE_TEXT),
    'S00-guide-end': (GUIDED, None, None, None, []),
    # The HTTP run page shows null for NaN and Infinity (the open part of R9). These rows and S25
    # ran later, on the final files (summary-page.json).
    'S00-page': (CLAIM, None, None, None, []),
    'S45': (CLAIM, MAIN, '@app.get("/api/runs/{id}", response_class=RunPage)', '@app.get("/api/runs/{id}")', RULES(NULLS) + RULES(NAN, 'sqlite')),
    'S46': (CLAIM, MAIN, '        except ValueError:\n            return super()', '        except TypeError:\n            return super()', RULES(NULLS) + RULES(NAN, 'sqlite')),
    'S47': (CLAIM, MAIN, TO_NULL, 'json.dumps(content).encode()', RULES(NULLS) + RULES(NAN, 'sqlite')),
    'S48': (CLAIM, MAIN, TO_NULL, TO_NULL.replace('name: None', 'name: name'), RULES(NULLS) + RULES(NAN, 'sqlite')),
    'S49': (CLAIM, MAIN, TO_NULL, TO_NULL.replace('name: None', 'name: None if name == "NaN" else name'), RULES(NULLS)),
    'S50': (CLAIM, MAIN, TO_NULL, TO_NULL.replace('parse_constant', 'parse_int=float, parse_constant'), RULES(NULLS)),
    'S00-page-end': (CLAIM, None, None, None, []),
}

# An earlier row with a new text for the same fault.
MOVED = {
    'R31': (SUPERVISION, WORKER, 'if not await asyncio.to_thread(self.store.release, job["id"], owner):', 'if not await asyncio.sleep(0, True):', first.MUTANTS['R31'][4]),
}
# The code of these rows is gone. The row on the right has the same fault in the present code.
RETIRED = {'R04': 'S11', 'R05': 'S12', 'R06': 'S12', 'R17': 'S17', 'R19': 'S24', 'M41': 'S01', 'M45': 'R31'}
# The functions that this fix changed: _load_run, _listed, expire_pending, _execute, _claim and serve, and the guide.
AGAIN = ['R02', 'R03', 'R07', 'R08', 'R09', 'R18', 'R20', 'R27', 'R28', 'R29', 'R30', 'R40', 'R31', 'R32', 'R33', 'R34', 'R35', 'R36', 'R37', 'R38', 'R39', 'M42', 'M43', 'M44']
EARLIER = {mid: MOVED.get(mid, row) for mid, row in {**first.MUTANTS, **first.EARLIER}.items() if mid not in RETIRED and row[1]}
w07.MUTANTS = {**MUTANTS, **EARLIER}
RUN = [*(mid for mid in MUTANTS if mid != 'S42'), *AGAIN]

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
    rows = {mid: w07.run(mid, expected) for mid in ids}
    invalid = [mid for mid, row in rows.items() if row['verdict'] == 'INVALID']
    (w07.WORK / 'summary.json').write_text(json.dumps({'collected': len(expected), 'invalid': invalid, 'rows': rows}, indent=1) + '\n')
    sys.exit(1 if invalid else 0)
