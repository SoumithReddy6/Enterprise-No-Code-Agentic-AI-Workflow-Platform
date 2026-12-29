"""Mutants of the DEF-06 review fix (R1 with DEF-18, and R2). Usage: python mutants.py SRC WORK PYTHON [ids...]

The rules are the rules of ../../mutants/mutants.py: SRC is a clean copy of the change; each mutant is
one exact text replacement in a fresh copy with its own throwaway repository; a row is valid only when
the cases that ran are the collected cases, with no skip and no error; a control must exit 0; a mutant
must exit 1 and each planned test must fail. A surviving mutant is INVALID here, never a kill. The rows
run one at a time. RELAY_TEST_POSTGRES_URL must name a throwaway PostgreSQL.
"""
import json, os, pathlib, shutil, subprocess, sys
import xml.etree.ElementTree as ET

SRC, WORK, PY = (pathlib.Path(a) for a in sys.argv[1:4])
FRAMES, MEMORY = (f'backend/tests/test_agent_{n}.py' for n in ('frame_restore', 'memory_commit'))
TESTS = [FRAMES, MEMORY]
AGENT, POLICY, ACCOUNTING = (f'backend/app/{n}.py' for n in ('agent_runtime', 'execution_policy', 'accounting_state'))


def x(file, name, *values): return [f'{file}::{name}[{db}{value and "-" + value}]' for db in ('sqlite', 'postgres') for value in values or ('',)]


STOPS = ('approval pause', 'settled write')
NEXT = x(FRAMES, 'test_def18_the_next_delegation_does_its_own_task', *(f'{first}-{stop}' for first in ('first succeeds', 'first fails') for stop in STOPS))
LEVELS = x(FRAMES, 'test_def18_three_agent_levels', *(f'of the {who} Agent-{stop}' for who in ('middle', 'first') for stop in STOPS))
ITEMS = x(FRAMES, 'test_def18_a_for_each_item', *STOPS)
EQUAL = 'test_two_equal_answers_of_two_delegations_are_two_entries'
PROGRESS = x(FRAMES, 'test_the_delegation_in_progress_continues_and_sends_nothing_again', *(f'{stop}-{n}' for stop in ('pause in progress', 'settled write') for n in (2, 3)))
RETRIED = 'test_a_caller_that_is_retried_after_a_resume'
OLDER = x(FRAMES, 'test_a_paused_run_of_a_release_before_def06_continues')
REPEAT = [f'{FRAMES}::test_a_repeat_iteration_matches_its_own_child_calls']
KEEPS = 'test_the_callers_frame_keeps_the_entry_of_a_finished_specialist'
ATTACHED = 'test_only_an_attached_agent_can_return_memory_entries'
PLACE = 'test_a_specialist_or_loop_body_memory_agent'

CHECK = '    if frame and not saved_by_this_call(frame, call_prefix, prompt if nested else None):\n'
RULE = 'return frame["invocation"] == step and task in (None, frame["transcript"][0]["task"])'
DROP = '        frame = None  # Its position and its memory entries belong to a call that ended.\n'
KEY = 'if node.type != "agent" and MEMORY_KEY in outputs:'

# id: (file, old, new, planned). M01, M02 and M06 are the three mutants that the coordinator asked for.
MUTANTS = {
    'M00': (None, None, None, []),
    'M01-frame-check-removed': (AGENT, CHECK, '    if False:\n', NEXT + LEVELS + ITEMS + x(FRAMES, EQUAL, '2', '3') + x(FRAMES, RETRIED, 'another task') + REPEAT),
    'M02-frame-never-restored': (AGENT, CHECK, '    if frame:\n', PROGRESS + x(FRAMES, RETRIED, 'the same task') + OLDER + REPEAT + x(MEMORY, KEEPS, 'settled write')),
    'M03-task-not-compared': (AGENT, RULE, 'return frame["invocation"] == step', x(FRAMES, RETRIED, 'another task')),
    'M04-invocation-not-compared': (AGENT, RULE, 'return task in (None, frame["transcript"][0]["task"])', x(FRAMES, EQUAL, '2', '3') + REPEAT),
    'M05-only-the-last-call-of-the-chain-compared': (AGENT, RULE, RULE.replace('frame["invocation"] == step', 'frame["invocation"].split(">")[1:] == step.split(">")[1:]'), x(FRAMES, EQUAL, '3')),
    'M06-every-attached-node-may-return-the-key': (POLICY, KEY, 'if False:', x(MEMORY, ATTACHED, 'loop body-with the key', 'attached tool-with the key')),
    'M07-an-attached-agent-may-not-return-the-key': (POLICY, KEY, 'if MEMORY_KEY in outputs:', x(MEMORY, PLACE, 'loop_body', 'specialist')),
    'M08-repeat-calls-compared-with-the-owner': (AGENT, CHECK, CHECK.replace('call_prefix', 'call_prefix if nested else f"{checkpoint_owner}:"'), REPEAT),
    'M09-entries-of-a-dropped-frame-come-back': (AGENT, DROP, '        remembered.extend(frame.get("memory_entries", []))\n' + DROP, NEXT + LEVELS + ITEMS + x(FRAMES, EQUAL, '2', '3')),
    'M10-settle-frame-without-entries': (AGENT, '"memory_entries": list(remembered),', '"memory_entries": [],', x(MEMORY, KEEPS, 'settled write')),
    'M11-pause-frame-without-entries': (AGENT, '"memory_entries": remembered,', '"memory_entries": [],', x(MEMORY, KEEPS, 'approval pause')),
    'M12-frame-entries-not-restored': (AGENT, 'remembered.extend(frame.get("memory_entries", []))', 'pass', x(MEMORY, KEEPS, 'settled write', 'approval pause')),
    'M13-an-older-run-may-call-the-model': (ACCOUNTING, '    if not durability.trusted:\n', '    if False:\n', x(FRAMES, 'test_a_frame_with_a_counter_invocation_sends_nothing_again', 'tokens left')),
    'M00-end': (None, None, None, []),
}


def prepare(mid):
    path, old, new = MUTANTS[mid][:3] if mid in MUTANTS else (None, None, None)
    root = WORK / mid
    if root.exists(): raise SystemExit(f'{root} exists; use an empty WORK')
    shutil.copytree(SRC, root, ignore=shutil.ignore_patterns('.git', 'results', 'node_modules'))
    if path:
        text = (root / path).read_text()
        if text.count(old) != 1: raise SystemExit(f'{mid}: the mutation point occurs {text.count(old)} times')
        (root / path).write_text(text.replace(old, new))
        subprocess.run([str(PY), '-m', 'py_compile', path], cwd=root, check=True)
    for args in (['init', '-q'], ['add', '-A'], ['-c', 'user.name=m', '-c', 'user.email=m@local', 'commit', '-qm', mid]):
        subprocess.run(['git', *args], cwd=root, check=True)
    return root


def pytest(root, *args):
    return subprocess.run([str(PY), '-m', 'pytest', *TESTS, '-q', '-p', 'no:cacheprovider', *args], cwd=root, capture_output=True, text=True)


def cases(xml):
    found = {}
    for c in ET.parse(xml).getroot().iter('testcase'):
        status = next((s for s, tag in (('error', 'error'), ('failed', 'failure'), ('skipped', 'skipped')) if c.find(tag) is not None), 'passed')
        id = c.get('classname').replace('.', '/') + '.py::' + c.get('name')
        if id in found: raise SystemExit(f'repeated case {id}')
        found[id] = status
    return found


def run(mid, expected):
    planned = MUTANTS[mid][3]
    root = prepare(mid)
    done = pytest(root, '--tb=line', '--show-capture=no', '--junitxml=junit.xml')
    found = cases(root / 'junit.xml') if (root / 'junit.xml').exists() else {}
    failed = sorted(i for i, s in found.items() if s == 'failed')
    problems = []
    if not found or set(found) != expected: problems.append('the cases that ran are not the collected cases')
    if any(s in ('skipped', 'error') for s in found.values()): problems.append('skipped or errored cases')
    if done.returncode != (1 if planned else 0): problems.append(f'pytest exit {done.returncode}')
    if set(planned) - set(failed): problems.append(f'planned tests did not fail: {sorted(set(planned) - set(failed))}')
    reasons = sorted({line[4:].strip()[:200] for line in done.stdout.splitlines() if line.startswith('E   ')})
    row = {'cases': len(found), 'exit': done.returncode, 'planned': planned, 'also_failed': sorted(set(failed) - set(planned)), 'reasons': reasons,
           'verdict': 'INVALID' if problems else ('killed' if planned else 'control passes'), 'problems': problems}
    if problems: (WORK / f'{mid}.txt').write_text(done.stdout + done.stderr)
    print(mid, row['verdict'], f'{len(failed)} failed of {len(found)}', problems, flush=True)
    return row


if __name__ == '__main__':
    if not os.environ.get('RELAY_TEST_POSTGRES_URL'): raise SystemExit('RELAY_TEST_POSTGRES_URL is not set')
    WORK.mkdir(parents=True, exist_ok=True)
    if not (WORK / 'collect').exists(): prepare('collect')
    collected = pytest(WORK / 'collect', '--collect-only')
    expected = {line for line in collected.stdout.splitlines() if '::' in line}
    if collected.returncode or not expected: raise SystemExit('collection failed or selected no test')
    unknown = {id for *_, planned in MUTANTS.values() for id in planned} - expected
    if unknown: raise SystemExit(f'planned tests do not exist: {sorted(unknown)}')
    ids = sys.argv[4:] or list(MUTANTS)
    saved = json.loads((WORK / 'summary.json').read_text())['rows'] if (WORK / 'summary.json').exists() else {}
    done = {mid: run(mid, expected) for mid in ids}  # One row at a time (AGENTS.md: one heavy job at a time).
    rows = {**saved, **done}
    invalid = [m for m, r in rows.items() if r['verdict'] == 'INVALID']
    (WORK / 'summary.json').write_text(json.dumps({'collected': len(expected), 'invalid': invalid, 'rows': rows}, indent=1) + '\n')
    sys.exit(1 if invalid else 0)
