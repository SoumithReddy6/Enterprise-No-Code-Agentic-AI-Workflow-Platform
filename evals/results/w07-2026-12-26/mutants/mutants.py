"""W07 mutants. Usage: python mutants.py SRC WORK PYTHON [ids...]

SRC is a clean copy of the change (git archive form, without evals/results); WORK is an empty
scratch directory. Each mutant is one exact text replacement in a fresh copy, committed in its own
throwaway repository. RELAY_TEST_POSTGRES_URL must name a throwaway PostgreSQL: a skipped case
makes a row invalid.

A row runs the whole test file (or files) that holds its planned tests. It is valid only when the
full node IDs in JUnit equal the IDs collected from the unmutated copy (so a run with no tests
cannot count), and no case is skipped or errored. A control must exit 0. A mutant must exit 1 and
every planned test must fail, in each database and strategy that is named. Other failures are
recorded, not hidden. Any violation makes the driver exit non-zero.

The rows run one at a time (AGENTS.md: one heavy job at a time). Each group has a control at its
start and at its end.
"""
import json, os, pathlib, shutil, subprocess, sys
import xml.etree.ElementTree as ET

SRC, WORK, PY = (pathlib.Path(a) for a in sys.argv[1:4])
RULES, SCHEMA, AUTH, CLOCK, SUPER = (f'backend/tests/test_{n}.py' for n in ('claim_rules', 'schema_migrations', 'auth', 'lease_clock', 'worker_supervision'))
STORAGE, WORKER, APPROVALS = (f'backend/app/{n}.py' for n in ('storage', 'worker', 'approvals'))
REVISION = 'backend/migrations/versions/0008_job_attempts.py'
CLAIM, LEASE, SUPERVISION = (RULES, SCHEMA, AUTH), (CLOCK,), (SUPER,)
STORES, BOTH = ('sqlite', 'postgres-cas', 'postgres-skip_locked'), ('sqlite', 'postgres')
BEAT = '                    JobRecord.owner == owner,\n                    JobRecord.status == "running",\n                    JobRecord.lease_until > self.now_sql,\n                )\n                .values(lease_until'


def rules(name, *cases): return [f'{RULES}::{name}[{case}]' for case in cases or STORES]
def clock(name, *cases): return [f'{CLOCK}::{name}[{case}]' for case in cases or BOTH]
def supervision(name, *cases): return [f'{SUPER}::{name}[{case}]' for case in cases or BOTH]
def crossed(name, *values): return rules(name, *(f'{store}-{value}' for store in STORES for value in values))


ATTEMPTS = rules('test_attempts_increase_once_for_each_claim')
LIMIT = rules('test_a_run_over_the_attempt_limit_is_failed_in_the_claim_and_not_returned')
UNSETTLED = rules('test_a_poison_run_with_an_unsettled_write_stays_unresumable')
RESET = rules('test_resume_and_approval_reset_attempts')
CANCELLED = rules('test_a_cancelled_running_job_is_finished_as_cancelled_by_the_claim')
ORPHAN = rules('test_an_orphan_job_is_failed_and_the_next_run_is_claimed')
MANY = rules('test_more_dead_jobs_than_one_pick_do_not_hide_a_run')
TENANT = rules('test_a_job_carries_the_tenant_of_its_run')
UNREADABLE = 'test_a_run_document_that_cannot_be_read_is_failed_and_the_next_run_is_claimed'
WARNS = 'test_an_unreadable_run_with_a_write_marker_warns_about_the_write'
HEARTBEAT = clock('test_heartbeat_returns_none_false_true')
STOPPED_CLOCK = 'test_a_row_wait_is_lost_when_the_monotonic_clock_stops'
SLOW_COMMIT = clock('test_a_commit_that_is_slower_than_the_lease_is_lost')

# id: (tests, file, old, new, planned). M02-M07 and M10 have the numbers of spec section 6.5. M24 and
# M25 are the two lease checks of the heartbeat. The rest are added for this card.
MUTANTS = {
    'M00-claim': (CLAIM, None, None, None, []),
    'M05': (CLAIM, STORAGE, 'attempts=JobRecord.attempts + 1,', 'attempts=JobRecord.attempts,', ATTEMPTS + LIMIT),
    'M06': (CLAIM, STORAGE, 'taken.attempts > self.max_claim_attempts', 'taken.attempts >= self.max_claim_attempts', LIMIT),
    'M07': (CLAIM, STORAGE, 'if row is None or taken.cancel_requested or ', 'if row is None or ', CANCELLED),
    'M10': (CLAIM, STORAGE, 'with_for_update(skip_locked=True)', 'with_for_update()',
            rules('test_skip_locked_does_not_wait_on_a_locked_candidate', 'postgres-skip_locked')),
    'M26': (CLAIM, STORAGE, 'if row is None or taken.cancel_requested or ', 'if taken.cancel_requested or ', ORPHAN + MANY),
    'M27': (CLAIM, STORAGE, '            if self._unsettled_write(s, row):\n                error', '            if False:\n                error',
            UNSETTLED + crossed(WARNS, '5-max_attempts')),
    'M28': (CLAIM, STORAGE, '            job.attempts = 0  # A person asked for a new start.\n', '', RESET),
    'M29': (CLAIM, APPROVALS, '            job.attempts = 0  # A person asked for a new start.\n', '', RESET),
    'M30': (CLAIM, STORAGE, 's.add(JobRecord(run_id=data["id"], status="queued", tenant_id=tenant_id))', 's.add(JobRecord(run_id=data["id"], status="queued"))', TENANT),
    'M31': (CLAIM, STORAGE, 'JobRecord(run_id=row.id, status="queued", tenant_id=row.tenant_id)', 'JobRecord(run_id=row.id, status="queued")', TENANT),
    'M32': (CLAIM, STORAGE, 'cancelled=taken.cancel_requested)\n                        closed = True', 'cancelled=taken.cancel_requested)\n                        closed = False', MANY),
    'M33': (CLAIM, STORAGE, '                    except SQLAlchemyError:\n                        raise  #', '                    except Exception:\n                        raise  #',
            crossed(UNREADABLE, 'loop_progress', 'checkpoints')),
    'M34': (CLAIM, STORAGE, '                    except SQLAlchemyError:\n                        raise  # The database failed, not this run. The lease gives the run back.\n', '',
            rules('test_a_database_error_after_the_claim_does_not_fail_the_run')),
    'M35': (CLAIM, REVISION, "    op.execute('UPDATE execution_jobs", "    str('UPDATE execution_jobs", [f'{SCHEMA}::test_0008_gives_every_job_its_tenant_and_no_attempts']),
    'M36': (CLAIM, STORAGE, 'ApprovalRecord.status.in_(("pending", "approved")))', 'ApprovalRecord.status.in_(("pending",)))',
            rules('test_a_cancel_closes_the_approval_that_no_worker_used')),
    'M37': (CLAIM, STORAGE, '"RELAY_MAX_CLAIM_ATTEMPTS", 5, 1, 100)', '"RELAY_MAX_CLAIM_ATTEMPTS", 5, 0, 101)', rules('test_the_attempt_limit_setting')),
    'M38': (CLAIM, STORAGE, '        elif cancelled:\n', '        elif cancelled and starts < self.max_claim_attempts:\n', rules('test_a_cancel_is_stronger_than_the_attempt_limit')),
    'M39': (CLAIM, STORAGE, '{"reason": "max_attempts"}, error=error)', '{"reason": "max_attempts"}, error=error, write_nodes=[])',
            UNSETTLED + crossed(WARNS, '5-max_attempts')),
    'M40': (CLAIM, STORAGE, 'return value if dialect_name == "postgresql" else "cas"', 'return value', rules('test_claim_strategy_setting', 'sqlite')),
    'M41': (CLAIM, STORAGE, 'except (AttributeError, TypeError):\n            values', 'except KeyError:\n            values', crossed(UNREADABLE, 'checkpoints')),
    'M49': (CLAIM, STORAGE, '        job.owner = ""\n        job.lease_until = 0\n        s.commit()\n        if row is None:', '        s.commit()\n        if row is None:', LIMIT + CANCELLED + ORPHAN),
    'M50': (CLAIM, STORAGE, '{"reason": "max_attempts"}, error=error)', 'None, error=error)', LIMIT),
    'M51': (CLAIM, STORAGE, 'advice = UNSETTLED_WRITE if self._unsettled_write(s, row) else "Start a new run."', 'advice = "Start a new run."', crossed(WARNS, '0-could not be read')),
    'M52': (CLAIM, 'backend/app/auth.py', '                        JobRecord,  # Before the runs: a worker also locks the job first.\n', '', [f'{AUTH}::test_setup_moves_the_job_of_a_local_run_with_the_run']),
    'M00-claim-end': (CLAIM, None, None, None, []),
    'M00-lease': (LEASE, None, None, None, []),
    'M02': (LEASE, STORAGE, 'JobRecord.lease_until < self.now_sql', 'JobRecord.lease_until < time.time()',
            clock('test_a_live_lease_is_not_taken_when_the_python_clock_is_one_hour_ahead')),
    'M03': (LEASE, STORAGE, BEAT, BEAT.replace('                    JobRecord.owner == owner,\n', ''), HEARTBEAT),
    'M04': (LEASE, STORAGE, 'return bool(renewed.cancel_requested)', 'return False', HEARTBEAT),
    'M13': (LEASE, STORAGE, BEAT, BEAT.replace('                    JobRecord.lease_until > self.now_sql,\n', ''),
            clock('test_heartbeat_extends_a_live_lease_and_never_an_expired_one')),
    'M24': (LEASE, STORAGE, 'renewed is None or not renewed.live or ', 'renewed is None or ',
            clock(STOPPED_CLOCK, 'update-rollback-postgres', 'select-commit-postgres')),
    'M25': (LEASE, STORAGE, 'not renewed.live or time.monotonic() - started >= lease:', 'not renewed.live:', SLOW_COMMIT),
    'M00-lease-end': (LEASE, None, None, None, []),
    'M00-supervision': (SUPERVISION, None, None, None, []),
    'M42': (SUPERVISION, WORKER, 'min(2 * idle, MAX_IDLE_SECONDS)', 'idle', [f'{SUPER}::test_idle_worker_backs_off_to_two_seconds']),
    'M43': (SUPERVISION, WORKER, '                        idle = FIRST_IDLE_SECONDS\n                        job[', '                        job[', [f'{SUPER}::test_a_claimed_run_resets_the_idle_backoff']),
    'M44': (SUPERVISION, WORKER, '        await serve_until_stopped(worker)\n', '        await worker.serve()\n', supervision('test_sigterm_releases_runs_in_flight', 'SIGTERM-sqlite', 'SIGTERM-postgres')),
    'M45': (SUPERVISION, WORKER, '                if job := await claim:\n                    await asyncio.to_thread(self.store.release, job["id"], owner)\n', '                await claim\n',
            supervision('test_a_stop_during_a_claim_releases_the_claimed_run')),
    'M46': (SUPERVISION, WORKER, 'if not serving.cancelling():', 'if True:', [f'{SUPER}::test_a_second_signal_does_not_interrupt_the_release']),
    'M47': (SUPERVISION, WORKER, '"RELAY_WORKER_SLOTS", 4, 1, 64)', '"RELAY_WORKER_SLOTS", 4, 0, 65)', supervision('test_worker_slots_setting')),
    'M48': (SUPERVISION, WORKER, 'MAX_IDLE_SECONDS = 0.1, 2.0', 'MAX_IDLE_SECONDS = 0.1, 30.0', [f'{SUPER}::test_idle_worker_backs_off_to_two_seconds']),
    'M00-supervision-end': (SUPERVISION, None, None, None, []),
}


def prepare(mid):
    path, old, new = MUTANTS[mid][1:4] if mid in MUTANTS else (None, None, None)
    root = WORK / mid
    shutil.copytree(SRC, root, ignore=shutil.ignore_patterns('.git'))
    if path:
        text = (root / path).read_text()
        if text.count(old) != 1: raise SystemExit(f'{mid}: the mutation point occurs {text.count(old)} times')
        (root / path).write_text(text.replace(old, new))
    for args in (['init', '-q'], ['add', '-A'], ['-c', 'user.name=m', '-c', 'user.email=m@local', 'commit', '-qm', mid]):
        subprocess.run(['git', *args], cwd=root, check=True)
    return root


def pytest(root, tests, *args):
    return subprocess.run([str(PY), '-m', 'pytest', *tests, '-q', '-p', 'no:cacheprovider', *args], cwd=root, capture_output=True, text=True)


def cases(xml):
    found = {}
    for c in ET.parse(xml).getroot().iter('testcase'):
        status = next((s for s, tag in (('error', 'error'), ('failed', 'failure'), ('skipped', 'skipped')) if c.find(tag) is not None), 'passed')
        id = c.get('classname').replace('.', '/') + '.py::' + c.get('name')
        if id in found: raise SystemExit(f'repeated case {id}')
        found[id] = status
    return found


def run(mid, expected):
    tests, *_, planned = MUTANTS[mid]
    root = prepare(mid)
    done = pytest(root, tests, '--tb=line', '--show-capture=no', '--junitxml=junit.xml')
    found = cases(root / 'junit.xml') if (root / 'junit.xml').exists() else {}
    failed = sorted(i for i, s in found.items() if s == 'failed')
    problems = []
    if not found or set(found) != {id for id in expected if id.split('::')[0] in tests}: problems.append('the cases that ran are not the collected cases')
    if any(s in ('skipped', 'error') for s in found.values()): problems.append('skipped or errored cases')
    if done.returncode != (1 if planned else 0): problems.append(f'pytest exit {done.returncode}')
    if set(planned) - set(failed): problems.append(f'planned tests did not fail: {sorted(set(planned) - set(failed))}')
    row = {'cases': len(found), 'exit': done.returncode, 'planned': planned, 'also_failed': sorted(set(failed) - set(planned)),
           'verdict': 'INVALID' if problems else ('killed' if planned else 'control passes'), 'problems': problems}
    if problems: (WORK / f'{mid}.txt').write_text(done.stdout + done.stderr)
    print(mid, row['verdict'], f"{len(failed)} failed of {len(found)}", problems, flush=True)
    return row


if __name__ == '__main__':
    if not os.environ.get('RELAY_TEST_POSTGRES_URL'): raise SystemExit('RELAY_TEST_POSTGRES_URL is not set')
    WORK.mkdir(parents=True, exist_ok=True)
    collected = pytest(prepare('collect'), (*CLAIM, *LEASE, *SUPERVISION), '--collect-only')
    expected = {line for line in collected.stdout.splitlines() if '::' in line}
    if collected.returncode or not expected: raise SystemExit('collection failed or selected no test')
    unknown = {id for _, *_, planned in MUTANTS.values() for id in planned} - expected
    if unknown: raise SystemExit(f'planned tests do not exist: {sorted(unknown)}')
    ids = sys.argv[4:] or list(MUTANTS)
    rows = {mid: run(mid, expected) for mid in ids}
    invalid = [m for m, r in rows.items() if r['verdict'] == 'INVALID']
    (WORK / 'summary.json').write_text(json.dumps({'collected': len(expected), 'invalid': invalid, 'rows': rows}, indent=1) + '\n')
    sys.exit(1 if invalid else 0)
