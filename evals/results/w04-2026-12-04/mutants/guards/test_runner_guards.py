"""Guard tests for the W04 mutant runner (review findings R1 and R2). No database, no lab.

Each test copies the runner (`W04_RUNNER`, default: ../mutants.py) and `first_lab.py` into a
temporary directory, because the runner writes summary.json beside itself. It builds a tiny git
repository that holds the two mutation points, and runs the copied runner's real `__main__` in a
child process in which `subprocess.run` is wrapped: the two oracle children (`first_lab.py` and
`scripts.check_milestone_storage`) are replaced by fakes that write a chosen rows.json or
report.json and return a chosen exit status. Everything else (git archive, the mutation, the
unique-match check, the aggregation, the exit status) is the runner's own code.

Usage: python -m pytest evals/results/w04-2026-12-04/mutants/guards -q
       W04_RUNNER=<a copy of another version> python -m pytest ... (the red run)
"""
import json, os, shutil, subprocess, sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
RUNNER = Path(os.environ.get('W04_RUNNER', HERE.parent / 'mutants.py')).resolve()
FIRST_LAB = HERE.parent / 'first_lab.py'
PG_URL = 'postgresql+psycopg://relay:relay_local@127.0.0.1:55433/relay'
LAB_IDS = [f'S{i:02d}' for i in range(1, 24)]  # 23 rows, S16 among them

# Runs in the child: wrap subprocess.run, then run the copied runner as __main__.
HARNESS = r'''
import json, runpy, subprocess, sys
from pathlib import Path
plan = json.loads(Path(sys.argv[1]).read_text()); runner = sys.argv[2]
real = subprocess.run
def fake(args, *a, **k):
    if isinstance(args, list) and len(args) > 1:
        mid = Path(k.get('cwd', '.')).name.split('-')[1]
        if str(args[1]).endswith('first_lab.py'):
            spec = plan[mid]['lab1']; out = Path(args[2]); out.mkdir(parents=True, exist_ok=True)
            rows = [{'id': i, 'status': 'failed' if i in spec['fail'] else 'passed'} for i in spec['ids']]
            (out / 'rows.json').write_text(json.dumps(rows))
            return subprocess.CompletedProcess(args, spec['exit'], 'fake lab1\n', '')
        if 'scripts.check_milestone_storage' in args:
            spec = plan[mid]['pg']; out = Path(args[args.index('--out') + 1]); out.mkdir(parents=True, exist_ok=True)
            rows = [{'name': 'postgres-repeat-sigkill', 'passed': spec['row_passed']}]
            report = {'rows': rows, 'source_files_changed': spec['changed'], 'passed': spec['report_passed']}
            (out / 'report.json').write_text(json.dumps(report))
            return subprocess.CompletedProcess(args, spec['exit'], 'fake pg\n', '')
    return real(args, *a, **k)
subprocess.run = fake
sys.argv = [runner, *sys.argv[3:]]
runpy.run_path(runner, run_name='__main__')
'''

LAB_PASS = {'ids': LAB_IDS, 'fail': [], 'exit': 0}
PG_PASS = {'row_passed': True, 'changed': [], 'report_passed': True, 'exit': 0}


def run_runner(tmp_path, plan, ids):
    work = tmp_path / 'runner'; work.mkdir()
    shutil.copy(RUNNER, work / 'mutants.py'); shutil.copy(FIRST_LAB, work / 'first_lab.py')
    repo = tmp_path / 'repo'; (repo / 'backend/app').mkdir(parents=True)
    (repo / 'backend/app/worker.py').write_text('if True:\n                            self.store.mark_write(id,owner,marker)\n')
    (repo / 'backend/app/repeat.py').write_text(
        'def f():\n    rows = checked_rows(node_id, completed_indices(ctx.run, node_id), config)\n')
    subprocess.run('git init -q && git add -A && git -c user.name=t -c user.email=t@local commit -qm t',
                   shell=True, cwd=repo, check=True)
    (tmp_path / 'plan.json').write_text(json.dumps(plan))
    (tmp_path / 'harness.py').write_text(HARNESS)
    out = tmp_path / 'out'; out.mkdir()
    r = subprocess.run([sys.executable, str(tmp_path / 'harness.py'), str(tmp_path / 'plan.json'),
                        str(work / 'mutants.py'), str(repo), str(out), *ids],
                       capture_output=True, text=True, timeout=120,
                       env={**os.environ, 'MILESTONE_POSTGRES_URL': PG_URL})
    summary = work / 'summary.json'
    return r, (json.loads(summary.read_text()) if summary.exists() else None)


def test_passing_control_exits_zero(tmp_path):
    r, summary = run_runner(tmp_path, {'M00': {'lab1': LAB_PASS, 'pg': PG_PASS}}, ['M00'])
    assert r.returncode == 0, r.stdout + r.stderr
    assert summary['M00']['control_passes'] is True


def test_surviving_mutant_exits_nonzero_after_the_evidence(tmp_path):  # R1
    r, summary = run_runner(tmp_path, {'M01': {'lab1': LAB_PASS}}, ['M01'])
    assert summary is not None and summary['M01']['killed'] is False, r.stdout + r.stderr
    assert r.returncode != 0, r.stdout + r.stderr
    assert "failed: ['M01']" in r.stderr, r.stderr


def test_failed_control_exits_nonzero_after_the_evidence(tmp_path):  # R1
    r, summary = run_runner(tmp_path, {'M00': {'lab1': {**LAB_PASS, 'fail': ['S16']}, 'pg': PG_PASS}}, ['M00'])
    assert summary is not None and summary['M00']['control_passes'] is False, r.stdout + r.stderr
    assert r.returncode != 0, r.stdout + r.stderr
    assert "failed: ['M00']" in r.stderr, r.stderr


def test_passing_row_with_changed_source_is_refused(tmp_path):  # R2
    pg = {'row_passed': True, 'changed': ['scripts/marker.py'], 'report_passed': False, 'exit': 1}
    r, summary = run_runner(tmp_path, {'M00': {'lab1': LAB_PASS, 'pg': pg}}, ['M00'])
    assert r.returncode != 0, r.stdout + r.stderr
    assert 'sources changed during the check' in r.stderr, r.stderr
    assert not (summary and summary['M00'].get('control_passes')), summary


@pytest.mark.parametrize('oracle', ['lab1', 'pg'])
def test_unexplained_child_failure_is_refused(tmp_path, oracle):  # R2
    plan = {'M00': {'lab1': LAB_PASS, 'pg': PG_PASS}}
    plan['M00'][oracle] = {**plan['M00'][oracle], 'exit': 17}
    r, summary = run_runner(tmp_path, plan, ['M00'])
    assert r.returncode != 0, r.stdout + r.stderr
    assert {'lab1': 'first_lab.py exited 17', 'pg': 'exit 17 and report passed=True disagree'}[oracle] in r.stderr, r.stderr
    assert not (summary and summary['M00'].get('control_passes')), summary


def test_planned_row_failure_with_exit_one_is_a_kill(tmp_path):  # R2 must keep M02
    pg = {'row_passed': False, 'changed': [], 'report_passed': False, 'exit': 1}
    r, summary = run_runner(tmp_path, {'M02': {'pg': pg}}, ['M02'])
    assert r.returncode == 0, r.stdout + r.stderr
    assert summary['M02']['killed'] is True and summary['M02']['failed'] == ['postgres-repeat-sigkill']
