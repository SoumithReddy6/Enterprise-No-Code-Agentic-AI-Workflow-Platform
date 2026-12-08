"""W04 mutants: the two oracles that the new CI wiring runs must fail on the two card mutants.

Each mutant is one exact text replacement in product code, applied to a fresh `git archive`
of the repository's HEAD in a scratch directory, committed in a throwaway repository (the
oracles read `git rev-parse HEAD`). M00 changes nothing and must pass every oracle.
An oracle that runs no row, or that does not run the planned row, stops the run.
A child exit that the rows do not explain stops the run too (review R2): `first_lab.py` exits 0
whenever it wrote rows.json, and a `LAB` row is an infrastructure failure, not a kill. The
storage checker exits 0 only when every row passed and no source changed, so a changed source,
a report `passed` that disagrees with the rows, or an exit that disagrees with the report is
refused. A planned row failure (M02: the row fails, `passed: false`, exit 1) is a kill.
The command exits 1, after the evidence is written, when a requested M00 fails or a planned
mutant survives (review R1).

Oracle `lab1`: the first lab of the deployed gate (`first_lab.py`), every row recorded. It holds
S16, which the `production-scenarios.yml` job now runs on each push and pull request.
Oracle `pg`: `scripts.check_milestone_storage --checks postgres-repeat-sigkill`, the check
that the `postgres-conformance` job now runs. It needs MILESTONE_POSTGRES_URL (throwaway 55433).

Usage: python mutants.py <git repo> <out dir> [ids...]   (runs one mutant at a time)
"""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKER, REPEAT = 'backend/app/worker.py', 'backend/app/repeat.py'
MUTANTS = {
    'M00': (None, None, None, ['lab1', 'pg'], []),
    # Card mutant 1: skip mark_write (the card cites worker.py:203; it is line 216 at 4c16448).
    'M01': (WORKER, '                            self.store.mark_write(id,owner,marker)\n',
            '                            pass  # W04 mutant: no write intent\n', ['lab1'], ['S16']),
    # Card mutant 2: resume ignores saved Repeat rows (the A6.1 Part 3 mutant G7).
    'M02': (REPEAT, '    rows = checked_rows(node_id, completed_indices(ctx.run, node_id), config)',
            '    rows = []', ['pg'], ['postgres-repeat-sigkill']),
}


def lab1(copy, out):
    r = subprocess.run([sys.executable, str(HERE / 'first_lab.py'), str(out / 'lab1')], cwd=copy,
                       capture_output=True, text=True, timeout=900)
    (out / 'lab1.txt').write_text(r.stdout + r.stderr)
    if r.returncode != 0:
        raise SystemExit(f'{out.name}: first_lab.py exited {r.returncode}; see lab1.txt')
    rows = json.loads((out / 'lab1/rows.json').read_text())
    if any(x['id'] == 'LAB' for x in rows):
        raise SystemExit(f'{out.name}: the lab1 infrastructure failed: {[x for x in rows if x["id"] == "LAB"]}')
    if len(rows) < 20 or 'S16' not in {x['id'] for x in rows}:
        raise SystemExit(f'{out.name}: the lab1 oracle ran {[x["id"] for x in rows]}')
    return {x['id']: x['status'] for x in rows}, {x['id']: x.get('error') for x in rows if x['status'] != 'passed'}


def pg(copy, out):
    if not os.environ.get('MILESTONE_POSTGRES_URL', '').endswith('@127.0.0.1:55433/relay'):
        raise SystemExit('MILESTONE_POSTGRES_URL must name the throwaway database on 55433')
    r = subprocess.run([sys.executable, '-u', '-m', 'scripts.check_milestone_storage', '--out', str(out / 'pg'),
                        '--checks', 'postgres-repeat-sigkill'], cwd=copy, capture_output=True, text=True, timeout=600)
    (out / 'pg.txt').write_text(r.stdout + r.stderr)
    path = out / 'pg/report.json'
    if not path.exists():
        raise SystemExit(f'{out.name}: the storage checker exited {r.returncode} with no report; see pg.txt')
    report = json.loads(path.read_text()); rows = report['rows']
    if report.get('source_files_changed'):
        raise SystemExit(f'{out.name}: sources changed during the check: {report["source_files_changed"]}')
    rows_passed = all(x['passed'] for x in rows)
    if report.get('passed') is not rows_passed or r.returncode != (0 if rows_passed else 1):
        raise SystemExit(f'{out.name}: exit {r.returncode} and report passed={report.get("passed")} '
                         f'disagree with the rows (all passed: {rows_passed}); see pg.txt')
    if [x['name'] for x in rows] != ['postgres-repeat-sigkill']:
        raise SystemExit(f'{out.name}: the pg oracle ran {[x["name"] for x in rows]}')
    return ({x['name']: 'passed' if x['passed'] else 'failed' for x in rows},
            {x['name']: x.get('error') for x in rows if not x['passed']})


def run(mid, repo, root):
    path, old, new, oracles, planned = MUTANTS[mid]
    copy = Path(tempfile.mkdtemp(prefix=f'w04-{mid}-', dir=root)); out = root / 'results' / mid; out.mkdir(parents=True, exist_ok=True)
    subprocess.run(f'git -C "{repo}" archive HEAD | tar -x -C "{copy}"', shell=True, check=True)
    if path:
        text = (copy / path).read_text()
        if text.count(old) != 1: raise SystemExit(f'{mid}: the mutation point occurs {text.count(old)} times')
        (copy / path).write_text(text.replace(old, new))
    subprocess.run('git init -q && git add -A && git -c user.name=m -c user.email=m@local commit -qm m', shell=True, cwd=copy, check=True)
    result = {'id': mid, 'file': path, 'planned': planned, 'results': {}, 'errors': {}}
    for name in oracles:
        rows, errors = {'lab1': lab1, 'pg': pg}[name](copy, out)
        result['results'].update(rows); result['errors'].update(errors)
    for p in planned:
        if p not in result['results']: raise SystemExit(f'{mid}: the planned row {p} did not run')
    result['failed'] = sorted(k for k, v in result['results'].items() if v != 'passed')
    result['killed'] = (not result['failed']) if mid == 'M00' else all(result['results'][p] != 'passed' for p in planned)
    (out / 'result.json').write_text(json.dumps(result, indent=1) + '\n')
    shutil.rmtree(copy)  # A path this run created with mkdtemp.
    print(mid, 'control passes' if mid == 'M00' and result['killed'] else ('killed' if result['killed'] else 'SURVIVED'),
          result['failed'], flush=True)
    return result


if __name__ == '__main__':
    repo, root = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(); ids = sys.argv[3:] or list(MUTANTS)
    results = [run(m, repo, root) for m in ids]  # One at a time: the oracles measure timing.
    (HERE / 'summary.json').write_text(json.dumps({r['id']: {'killed' if r['id'] != 'M00' else 'control_passes': r['killed'],
                                                            'planned': r['planned'], 'failed': r['failed'],
                                                            'errors': r['errors']} for r in results}, indent=1) + '\n')
    bad = [r['id'] for r in results if not r['killed']]  # M00: the control failed; others: survived
    if bad:
        raise SystemExit(f'failed: {bad} (evidence written)')
