"""DEF-06 mutants. Usage: python mutants.py SRC WORK PYTHON [ids...]

SRC is a clean copy of the change (git archive of the parent plus the changed files); WORK is a
scratch directory. Each mutant is one exact text replacement in a fresh copy, committed in its own
throwaway repository. RELAY_TEST_POSTGRES_URL must name a throwaway PostgreSQL.

A row runs the whole file backend/tests/test_agent_memory_commit.py. It is valid only when the cases
in JUnit equal the cases collected from the unmutated copy (so a run with no tests cannot count), and
no case is skipped or errored. A control must exit 0. A mutant must exit 1 and every planned test must
fail. Other failures are recorded, not hidden. A row that is not valid makes the driver exit non-zero.
A surviving mutant is therefore INVALID here, never a kill. The rows run one at a time.
"""
import json, os, pathlib, shutil, subprocess, sys
import xml.etree.ElementTree as ET

SRC, WORK, PY = (pathlib.Path(a) for a in sys.argv[1:4])
TESTS = 'backend/tests/test_agent_memory_commit.py'
MEMORY, AGENT, COMPILER, LOOP, STORAGE = (f'backend/app/{n}.py' for n in ('agent_memory', 'agent_runtime', 'compiler', 'iteration', 'storage'))
BOTH = ('sqlite', 'postgres')


def t(name, *cases): return [f'{TESTS}::{name}[{case}]' for case in cases or BOTH]
def x(name, *values): return t(name, *(f'{db}-{value}' for db in BOTH for value in values))


ONCE = t('test_def06_one_run_adds_one_memory_entry_when_the_checkpoint_commit_fails_once')
COMMIT = t('test_memory_entry_commits_with_the_agent_checkpoint')
LEASE = t('test_a_worker_without_the_lease_writes_no_memory')
PLACE = 'test_a_specialist_or_loop_body_memory_agent'
FRAME = 'test_the_callers_frame_keeps_the_entry_of_a_finished_specialist'
SEEN = t('test_memory_specialists_of_one_caller_see_the_entries_before_them')
NEVER = 'test_a_restored_agent_adds_no_entry_and_the_reserved_key_is_never_saved'
TWO = 'test_two_runs_that_write_one_key_keep_both_entries'
DEADLOCK = 'test_two_runs_that_write_two_keys_in_the_opposite_order_do_not_deadlock'
FENCE = '            if not self._fence(s, id, owner):\n                return False\n            row = s.get(RunRecord, id)\n            assert row is not None  # the fenced job has its run\n            data = row.data\n            if accounting is not None:\n'
WRITE = '                write_in(s, row.tenant_id, remembered)\n'
INSERT = '''        session.execute(
            insert(AgentMemory)
            .values(tenant_id=tenant, key=key, messages=[])
            .on_conflict_do_nothing(index_elements=["tenant_id", "key"])
        )
'''
OWN = 'from .agent_memory import MemoryService\n{0}for e in remembered: MemoryService(self).write(e["key"], e["input"], e["answer"], "local")\n'

# id: (file, old, new, planned). M01 to M03 are the two mutants of the card (its own commit, before the fence).
MUTANTS = {
    'M00': (None, None, None, []),
    'M01-own-commit-after-the-checkpoint': (STORAGE, WRITE, '                s.commit()\n' + WRITE, COMMIT),
    'M02-own-transaction-before-the-fence': (STORAGE, '        event, remembered = split_entries(event)\n',
        '        event, remembered = split_entries(event)\n        ' + OWN.format('        ') + '        remembered = []\n',
        COMMIT + LEASE),
    'M03-same-transaction-before-the-fence': (STORAGE, FENCE, '            write_in(s, "local", remembered)\n            remembered = []\n' + FENCE, COMMIT),
    'M04-tenant-of-the-run-ignored': (STORAGE, WRITE, WRITE.replace('row.tenant_id', '"local"'), t('test_the_entry_belongs_to_the_workspace_of_the_run')),
    'M05-key-stays-in-the-event': (STORAGE, 'event, remembered = split_entries(event)', '_, remembered = split_entries(event)', x(NEVER, 1, 2)),
    'M06-no-row-lock': (MEMORY, '.with_for_update()', '', t(TWO, 'postgres-existing')),
    'M07-plain-insert': (MEMORY, INSERT, '        if session.get(AgentMemory, (tenant, key)) is None:\n            session.add(AgentMemory(tenant_id=tenant, key=key, messages=[]))\n', t(TWO, 'postgres-new')),
    'M08-keys-not-sorted': (MEMORY, 'sorted({entry["key"] for entry in entries})', 'dict.fromkeys(entry["key"] for entry in entries)', t(DEADLOCK, 'postgres')),
    'M09-global-lock-in-the-fence': (MEMORY, '    for key in sorted(', '    if insert is pg_insert: session.execute(text("SELECT pg_advisory_xact_lock(19482028)"))\n    for key in sorted(', t(COMMIT[0].split('::')[1].split('[')[0], 'postgres')),
    'M10-settle-frame-without-entries': (AGENT, '"memory_entries": list(remembered),', '"memory_entries": [],', x(FRAME, 'settled write')),
    'M11-pause-frame-without-entries': (AGENT, '"memory_entries": remembered,', '"memory_entries": [],', x(FRAME, 'approval pause')),
    'M12-frame-entries-not-restored': (AGENT, 'remembered.extend(frame.get("memory_entries", []))', 'pass', x(FRAME, 'settled write', 'approval pause')),
    'M13-unsaved-entries-not-read': (AGENT, '        if unsaved:\n', '        if False:\n', SEEN),
    'M14-callers-unsaved-entries-dropped': (AGENT, 'unsaved_memory=(*ctx.unsaved_memory, *remembered)', 'unsaved_memory=(*remembered,)', SEEN),
    'M15-own-unsaved-entries-dropped': (AGENT, 'unsaved_memory=(*ctx.unsaved_memory, *remembered)', 'unsaved_memory=ctx.unsaved_memory', SEEN),
    'M16-specialist-entries-dropped': (AGENT, '            remembered.extend(entries)\n', '', x(PLACE, 'specialist') + SEEN),
    'M17-key-stays-in-the-specialist-event': (AGENT, 'output, entries = split_entries(outcome.outputs)', 'output, entries = outcome.outputs, split_entries(outcome.outputs)[1]', x(PLACE, 'specialist')),
    'M18-step-entries-dropped': (COMPILER, '                        event[MEMORY_KEY] = remembered  #', '                        pass  #', ONCE + COMMIT),
    'M19-key-stays-in-the-checkpoint': (COMPILER, 'outputs, remembered = split_entries(outcome.outputs)', 'outputs, remembered = outcome.outputs, split_entries(outcome.outputs)[1]', x(NEVER, 1, 2)),
    'M20-every-node-may-return-the-key': (COMPILER, 'if node.type == "agent" else (TRUNCATION_KEY,)', 'if True else (TRUNCATION_KEY,)', t('test_only_an_agent_can_return_memory_entries')),
    'M21-item-entries-dropped': (LOOP, '**({MEMORY_KEY: remembered} if remembered else {})', '**{}', x(PLACE, 'loop_body')),
    'M22-key-stays-in-the-item-event': (LOOP, 'output, remembered = split_entries(outcome.outputs)', 'output, remembered = outcome.outputs, split_entries(outcome.outputs)[1]', x(PLACE, 'loop_body')),
    'M23-entries-kept-when-the-agent-fails': (AGENT, '        output = await _execute_agent(\n            node_id, input_text, workflow, ctx, emit, depth, budget, checkpoint_owner, held, remembered\n        )\n',
        '        kept = (ctx.run or {}).setdefault("kept", {}).setdefault(node_id, [])\n        remembered.extend(kept)\n        try:\n            output = await _execute_agent(\n                node_id, input_text, workflow, ctx, emit, depth, budget, checkpoint_owner, held, remembered\n            )\n        except ValueError:\n            kept.extend(remembered)\n            raise\n',
        t('test_a_caller_that_fails_and_is_called_again_adds_one_entry')),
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
    return subprocess.run([str(PY), '-m', 'pytest', TESTS, '-q', '-p', 'no:cacheprovider', *args], cwd=root, capture_output=True, text=True)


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
