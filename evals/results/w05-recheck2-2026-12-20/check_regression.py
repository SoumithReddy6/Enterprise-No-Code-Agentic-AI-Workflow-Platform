"""Exercise the updated report assertion on parent, head, and new M23 only."""
from pathlib import Path
import importlib.util
import json
import os
import shutil
import subprocess
import sys

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
SCRATCH = Path(json.loads((OUT / 'locations.json').read_text())['scratch'])
HEAD, PARENT = SCRATCH / 'head', SCRATCH / 'parent'
PYTHON = str(ROOT / '.venv/bin/python')
TARGET = 'backend/tests/test_load_harness.py::test_a_missing_counter_is_null_not_zero'
TESTFILE = 'backend/tests/test_load_harness.py'

if __name__ == '__main__':
    shutil.copyfile(HEAD / TESTFILE, PARENT / TESTFILE)
    mutant = SCRATCH / 'm23'
    mutant.mkdir()
    subprocess.run(['tar', '-x', '-C', str(mutant)], input=subprocess.check_output(['git', 'archive', '4c08d92'], cwd=ROOT), check=True)
    source = HEAD / 'evals/results/w05-loop50-2026-12-14/mutants/mutants.py'
    spec = importlib.util.spec_from_file_location('w05_mutants', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    file, old, new, planned = module.MUTANTS['M23']
    assert planned == [TARGET]
    p = mutant / file
    original = p.read_text()
    assert original.count(old) == 1
    p.write_text(original.replace(old, new))
    rows = []
    for label, folder, expected in [('head', HEAD, 0), ('parent', PARENT, 1), ('M23', mutant, 1)]:
        result = subprocess.run([PYTHON, '-m', 'pytest', TARGET, '-q', '-p', 'no:cacheprovider'], cwd=folder, env={**os.environ, 'DATA_DIR': str(folder/'review-data')}, capture_output=True, text=True, timeout=30)
        (OUT / f'{label}-report-test.txt').write_text(result.stdout + result.stderr + f'\nexit={result.returncode}\n')
        assert result.returncode == expected
        assert ('not a control for a later change' in result.stdout) if expected else ('1 passed' in result.stdout)
        rows.append({'variant': label, 'exit': result.returncode, 'expected_exit': expected})
    (OUT/'report-regression.json').write_text(json.dumps(rows, indent=2))
    print(rows)
