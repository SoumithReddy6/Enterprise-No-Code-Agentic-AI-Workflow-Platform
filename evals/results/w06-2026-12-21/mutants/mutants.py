"""W06 mutants. Usage: python mutants.py SRC WORK PYTHON [ids...]

SRC is a clean copy of the change (git archive form); WORK is an empty scratch directory. Each
mutant is one exact text replacement in a fresh copy, committed in its own throwaway repository.
RELAY_TEST_POSTGRES_URL must name a throwaway PostgreSQL: a skipped case makes a row invalid.

A row is valid only when the full node IDs in JUnit equal the IDs collected from the unmutated
copy (so a run with no tests cannot count), and no case is skipped or errored. A control must
exit 0. A mutant must exit 1 and every planned test must fail, for both databases where the test
has both. Other failures are recorded, not hidden. Any violation makes the driver exit non-zero.

The rows run one at a time (AGENTS.md: one heavy job at a time). Three controls (M00, M00b, M00c)
are spread over the queue, so a slow machine that breaks a timing test shows there.
"""
import json, os, pathlib, shutil, subprocess, sys
import xml.etree.ElementTree as ET

SRC, WORK, PY = (pathlib.Path(a) for a in sys.argv[1:4])
CLOCK, SUPER = 'backend/tests/test_lease_clock.py', 'backend/tests/test_worker_supervision.py'
STORAGE, WORKER, MAIN, READY = (f'backend/app/{n}.py' for n in ('storage', 'worker', 'main', 'readiness'))
FENCE = '                    JobRecord.lease_until > self.now_sql,\n                )\n                .values(owner=owner)\n'
BEAT_OWNER = '                    JobRecord.owner == owner,\n                    JobRecord.status == "running",\n                    JobRecord.lease_until > self.now_sql,\n                )\n                .values(lease_until'
BOTH = ('sqlite', 'postgres')


def both(path, name): return [f'{path}::{name}[{kind}]' for kind in BOTH]


def interval(*leases): return [f'{SUPER}::test_heartbeat_interval_is_a_third_of_the_lease[{k}-{lease}]' for k in BOTH for lease in leases]
def waits(end): return f'{CLOCK}::test_a_heartbeat_that_waits_for_the_row_longer_than_the_lease_is_lost[{end}-postgres]'
def commit_waits(end): return f'{CLOCK}::test_a_heartbeat_whose_commit_waits_longer_than_the_lease_is_lost[{end}-sqlite]'


HEARTBEAT = both(CLOCK, 'test_heartbeat_returns_none_false_true')
DEF09 = both(SUPER, 'test_a_heartbeat_error_cancels_the_graph_task')
# id: (file, old, new, planned). M01-M04 and M11 are the card's (spec section 6.5); the rest are added,
# M20 and M21 after the review (R1, R3); after the re-check M20 drops the elapsed-time check (R1) and
# M22 schedules the next heartbeat from the end of the last one (R8); after the second re-check M23
# subtracts the time of the heartbeat only when the next one is overdue (R9).
MUTANTS = {
    'M00': (None, None, None, []),
    'M01': (STORAGE, FENCE, FENCE.replace('self.now_sql', 'time.time()'), both(CLOCK, 'test_the_fence_holds_when_the_python_clock_is_one_hour_ahead')),
    'M02': (STORAGE, 'JobRecord.lease_until < self.now_sql', 'JobRecord.lease_until < time.time()',
            both(CLOCK, 'test_a_live_lease_is_not_taken_when_the_python_clock_is_one_hour_ahead')),
    'M03': (STORAGE, BEAT_OWNER, BEAT_OWNER.replace('                    JobRecord.owner == owner,\n', ''), HEARTBEAT),
    'M04': (STORAGE, '            return bool(cancel)\n', '            return False\n', HEARTBEAT),
    'M00b': (None, None, None, []),
    'M11': (WORKER, '            if not task.done():  # DEF-09', '            if False:  # DEF-09', DEF09),
    'M12': (MAIN, 'store.lease_seconds / 3 + 1', '0.5', both(SUPER, 'test_the_cancel_route_waits_for_the_next_heartbeat')),
    'M13': (STORAGE, '                    JobRecord.lease_until > self.now_sql,\n                )\n                .values(lease_until', '                )\n                .values(lease_until',
            both(CLOCK, 'test_heartbeat_extends_a_live_lease_and_never_an_expired_one') + [waits('commit')]),
    'M14': (WORKER, 'interval * random.uniform(0.9, 1.1)', 'interval', interval('30s', '6s')),
    'M15': (WORKER, 'max(0.2, self.store.lease_seconds / 3)', '0.2', interval('30s', '6s')),
    'M16': (STORAGE, 'owner=owner, lease_until=self.now_sql + lease)', 'owner=owner, lease_until=self.now_sql + 30)',
            both(CLOCK, 'test_the_setting_is_the_lease_length_of_the_claim_and_the_heartbeat')),
    'M17': (READY, 'JobRecord.lease_until > store.now_sql', 'JobRecord.lease_until > time.time()',
            [f'{CLOCK}::test_readiness_sees_only_a_live_lease_whatever_the_python_clock_says[{k}-{h}]' for k in BOTH for h in (1, -1)]),
    'M18': (WORKER, 'if state is None or state is True:', 'if state is True:',
            both(SUPER, 'test_a_lost_lease_stops_the_graph_task_and_leaves_the_run_to_its_new_owner')),
    'M19': (STORAGE, 'MIN_LEASE_SECONDS, MAX_LEASE_SECONDS = 5, 600', 'MIN_LEASE_SECONDS, MAX_LEASE_SECONDS = 4, 601', [f'{CLOCK}::test_lease_seconds_setting_bounds']),
    'M20': (STORAGE, 'if cancel is None or time.monotonic() - started >= lease:', 'if cancel is None:',
            [commit_waits('rollback'), commit_waits('commit'), waits('rollback')]),
    'M21': (WORKER, 'max(0.2, self.store.lease_seconds / 3)', '10.0', interval('6s')),
    'M22': (WORKER, 'due = beat_started + interval', 'due = time.monotonic() + interval',
            both(SUPER, 'test_no_other_worker_can_claim_after_a_heartbeat_that_used_most_of_the_lease')),
    'M23': (WORKER, 'timeout=max(0.0, due - time.monotonic())', 'timeout=0.0 if time.monotonic() >= due else due - beat_started',
            both(SUPER, 'test_the_wait_after_a_heartbeat_is_only_the_rest_of_the_interval')),
    'M00c': (None, None, None, []),
}


def prepare(mid):
    path, old, new, _ = MUTANTS.get(mid, MUTANTS['M00'])
    root = WORK / mid
    shutil.copytree(SRC, root)
    if path:
        text = (root / path).read_text()
        if text.count(old) != 1: raise SystemExit(f'{mid}: the mutation point occurs {text.count(old)} times')
        (root / path).write_text(text.replace(old, new))
    for args in (['init', '-q'], ['add', '-A'], ['-c', 'user.name=m', '-c', 'user.email=m@local', 'commit', '-qm', mid]):
        subprocess.run(['git', *args], cwd=root, check=True)
    return root


def pytest(root, *args):
    return subprocess.run([str(PY), '-m', 'pytest', CLOCK, SUPER, '-q', '-p', 'no:cacheprovider', *args], cwd=root, capture_output=True, text=True)


def cases(xml):
    found = {}
    for c in ET.parse(xml).getroot().iter('testcase'):
        status = next((s for s, tag in (('error', 'error'), ('failed', 'failure'), ('skipped', 'skipped')) if c.find(tag) is not None), 'passed')
        id = c.get('classname').replace('.', '/') + '.py::' + c.get('name')
        if id in found: raise SystemExit(f'repeated case {id}')
        found[id] = status
    return found


def run(mid, expected):
    root, planned = prepare(mid), MUTANTS[mid][3]
    done = pytest(root, '--tb=line', '--show-capture=no', '--junitxml=junit.xml')
    found = cases(root / 'junit.xml') if (root / 'junit.xml').exists() else {}
    failed = sorted(i for i, s in found.items() if s == 'failed')
    problems = []
    if not found or set(found) != expected: problems.append('the cases that ran are not the collected cases')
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
    collected = pytest(prepare('collect'), '--collect-only')
    expected = {line for line in collected.stdout.splitlines() if '::' in line}
    if collected.returncode or not expected: raise SystemExit('collection failed or selected no test')
    ids = sys.argv[4:] or list(MUTANTS)
    rows = {mid: run(mid, expected) for mid in ids}
    invalid = [m for m, r in rows.items() if r['verdict'] == 'INVALID']
    (WORK / 'summary.json').write_text(json.dumps({'collected': len(expected), 'invalid': invalid, 'rows': rows}, indent=1) + '\n')
    sys.exit(1 if invalid else 0)
