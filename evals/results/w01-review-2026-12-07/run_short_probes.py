"""Independent W01 reviewer probes. Writes only reviewer outputs and archived scratch copies."""
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
SCRATCH = Path(json.loads((OUT / 'locations.json').read_text())['scratch'])
HEAD = SCRATCH / 'head'
PYTHON = str(ROOT / '.venv/bin/python')
ENV = {**os.environ, 'GIT_CONFIG_COUNT': '1', 'GIT_CONFIG_KEY_0': 'commit.gpgsign', 'GIT_CONFIG_VALUE_0': 'false'}


def run(name, command, cwd=HEAD, expected=0, timeout=120):
    result = subprocess.run(command, cwd=cwd, env=ENV, capture_output=True, text=True, timeout=timeout)
    (OUT / (name + '.txt')).write_text(repr(command) + '\n' + result.stdout + result.stderr + '\nEXIT: ' + str(result.returncode) + '\n')
    print(name, result.returncode, flush=True)
    assert result.returncode == expected, name
    return result


def archive(revision, name):
    target = SCRATCH / name
    target.mkdir(exist_ok=True)
    data = subprocess.check_output(['git', 'archive', revision], cwd=ROOT)
    subprocess.run(['tar', '-x', '-C', str(target)], input=data, check=True)
    return target


if __name__ == '__main__':
    # Run the unchanged new test against the parent, where the script is absent.
    parent = SCRATCH / 'parent'
    test = 'backend/tests/test_check_format_is_behavior_free.py'
    shutil.copyfile(HEAD / test, parent / test)
    result = run('red-parent-ast-tests', [PYTHON, '-m', 'pytest', test, '-q'], cwd=parent, expected=2)
    assert 'ImportError' in result.stdout and 'check_format_is_behavior_free' in result.stdout

    config = archive('be35d7f', 'config')
    fmt = archive('93ea379', 'formatted')
    result = run('red-format', [PYTHON, '-m', 'ruff', 'format', '--check', 'backend/app'], cwd=config, expected=1)
    assert '60 files would be reformatted' in result.stdout + result.stderr
    result = run('red-lint', [PYTHON, '-m', 'ruff', 'check', 'backend/app'], cwd=fmt, expected=1)
    assert '137' in result.stdout
    result = run('red-mypy', [PYTHON, '-m', 'mypy'], cwd=fmt, expected=1)
    assert 'Found 430 errors' in result.stdout

    run('mutant-run', [PYTHON, str(HEAD / 'evals/results/w01-2026-12-07/mutants/mutants.py'), str(ROOT), 'be35d7f', str(OUT / 'mutants')], timeout=240)
    run('schema-controls', [PYTHON, str(HEAD / 'evals/results/w01-2026-12-07/ddl/controls.py'), str(HEAD), str(OUT / 'schema-head.json'), str(SCRATCH)], timeout=60)

    # Fresh module imports catch import-order cycles, without touching the app's data.
    for name in ['storage', 'approvals', 'execution_policy', 'compiler', 'registry', 'worker', 'agent_runtime', 'request_safety', 'schema']:
        run('import-' + name, [PYTHON, '-c', 'import backend.app.' + name])
    run('alias-identities', [PYTHON, '-c', 'import asyncio, datetime; assert asyncio.TimeoutError is TimeoutError; assert datetime.UTC is datetime.timezone.utc; print("both runtime aliases are identical")'])
