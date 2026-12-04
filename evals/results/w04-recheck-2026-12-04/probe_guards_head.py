"""Probe the committed W04 runner only through a copy in a scratch directory.

Usage: <venv python> probe_guards.py <scratch root> <output directory>
No API, provider, Docker or network calls. The oracle child processes are test doubles.
"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch


def main():
    scratch, output = map(Path, sys.argv[1:])
    output.mkdir(parents=True, exist_ok=True)
    runner = scratch / 'runner/mutants.py'
    spec = importlib.util.spec_from_file_location('w04_runner', runner)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    results = []

    def expect_refusal(name, action):
        try:
            action()
        except SystemExit as exc:
            results.append({'probe': name, 'refused': True, 'message': str(exc)})
        else:
            results.append({'probe': name, 'refused': False})

    # Small repositories make the archive/unique-match probes independent of the laptop.
    tiny = scratch / 'tiny-repository'
    tiny.mkdir(exist_ok=True)
    subprocess.run(['git', 'init', '-q'], cwd=tiny, check=True)
    for mid in ('M01', 'M02'):
        target = tiny / module.MUTANTS[mid][0]
        target.parent.mkdir(parents=True, exist_ok=True)
        old = module.MUTANTS[mid][1]
        for count in (0, 2):
            target.write_text(old * count)
            subprocess.run(['git', 'add', '-A'], cwd=tiny, check=True)
            subprocess.run(['git', '-c', 'user.name=review', '-c', 'user.email=review@local',
                            'commit', '--allow-empty', '-qm', f'{mid} matches {count}'], cwd=tiny, check=True)
            root = scratch / f'unique-{mid}-{count}'
            root.mkdir()
            expect_refusal(f'{mid}_mutation_matches_{count}', lambda root=root, mid=mid: module.run(mid, tiny, root))

    good_lab = json.loads((scratch / 'head/evals/results/w04-2026-12-04/mutants/results/M00/lab1/rows.json').read_text())
    good_pg = json.loads((scratch / 'head/evals/results/w04-2026-12-04/mutants/results/M00/pg/report.json').read_text())

    def lab_probe(name, rows, code=0):
        out = scratch / name
        (out / 'lab1').mkdir(parents=True)
        def child(*args, **kwargs):
            (out / 'lab1/rows.json').write_text(json.dumps(rows))
            return subprocess.CompletedProcess(args, code, '', '')
        with patch.object(module.subprocess, 'run', side_effect=child):
            return module.lab1(scratch / 'head', out)

    def pg_probe(name, report, code=0):
        out = scratch / name
        (out / 'pg').mkdir(parents=True)
        def child(*args, **kwargs):
            (out / 'pg/report.json').write_text(json.dumps(report))
            return subprocess.CompletedProcess(args, code, '', '')
        with patch.dict(os.environ, {'MILESTONE_POSTGRES_URL': 'postgresql://test@127.0.0.1:55433/relay'}):
            with patch.object(module.subprocess, 'run', side_effect=child):
                return module.pg(scratch / 'head', out)

    expect_refusal('lab_no_rows', lambda: lab_probe('lab-empty', []))
    expect_refusal('lab_missing_S16', lambda: lab_probe('lab-missing', [r for r in good_lab if r['id'] != 'S16']))
    expect_refusal('pg_no_rows', lambda: pg_probe('pg-empty', {**good_pg, 'rows': []}))
    expect_refusal('pg_wrong_row', lambda: pg_probe('pg-wrong', {**good_pg, 'rows': [{'name': 'sqlite-repeat-sigkill', 'passed': True}]}))

    expect_refusal('lab_child_nonzero_with_passed_rows', lambda: lab_probe('lab-nonzero', good_lab, 17))
    bad_pg = {**good_pg, 'passed': False, 'source_files_changed': ['backend/app/repeat.py']}
    expect_refusal('pg_integrity_failure', lambda: pg_probe('pg-integrity-failed', bad_pg, 1))
    expect_refusal('lab_infrastructure_row', lambda: lab_probe('lab-infra', good_lab + [{'id':'LAB','status':'failed'}]))
    expect_refusal('pg_unexplained_child_failure', lambda: pg_probe('pg-child-17', good_pg, 17))
    expect_refusal('pg_report_disagrees_with_rows', lambda: pg_probe('pg-disagrees', {**good_pg,'passed':False}, 1))
    rows, errors = pg_probe('pg-planned-failure', {**good_pg, 'passed':False, 'rows':[{'name':'postgres-repeat-sigkill','passed':False,'error':'planned failure'}]}, 1)
    assert rows == {'postgres-repeat-sigkill':'failed'}
    results.append({'probe':'planned_pg_failure_remains_a_kill','rows':rows,'errors':errors})

    # Exercise the actual __main__ result handling, retaining original archive/mutation code.
    # Only replace the expensive oracle functions, in a generated scratch script.
    source = runner.read_text()
    marker = "if __name__ == '__main__':"
    assert source.count(marker) == 1
    cases = {
        'surviving-mutant': ('M01', "\ndef lab1(copy, out): return ({'S16': 'passed'}, {})\n"),
        'failed-control': ('M00', "\ndef lab1(copy, out): return ({'S16': 'failed'}, {'S16': 'injected control failure'})\ndef pg(copy, out): return ({'postgres-repeat-sigkill': 'passed'}, {})\n"),
        'missing-planned-row': ('M01', "\ndef lab1(copy, out): return ({'S01': 'passed'}, {})\n"),
    }
    worker = tiny / module.WORKER
    worker.write_text(module.MUTANTS['M01'][1])
    subprocess.run(['git', 'add', '-A'], cwd=tiny, check=True)
    subprocess.run(['git', '-c', 'user.name=review', '-c', 'user.email=review@local',
                    'commit', '-qm', 'one mutation match'], cwd=tiny, check=True)
    for name, (mid, shim) in cases.items():
        folder = scratch / name
        folder.mkdir()
        script = folder / 'mutants.py'
        script.write_text(source.replace(marker, shim + '\n' + marker))
        completed = subprocess.run([sys.executable, str(script), str(tiny), str(folder), mid],
                                   cwd=scratch, capture_output=True, text=True, timeout=20)
        summary = json.loads((folder / 'summary.json').read_text()) if (folder / 'summary.json').exists() else None
        item = {'probe': name, 'exit_code': completed.returncode, 'stdout': completed.stdout,
                'stderr': completed.stderr, 'summary': summary}
        results.append(item)

    (output / 'guard-results.json').write_text(json.dumps(results, indent=2) + '\n')
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
