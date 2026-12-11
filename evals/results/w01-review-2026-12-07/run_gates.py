"""Sequential local reviewer gates; user approved runs over five minutes."""
import json
import os
from pathlib import Path
import subprocess
import time

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
HEAD = Path(json.loads((OUT / 'locations.json').read_text())['scratch']) / 'head'
PYTHON = str(ROOT / '.venv/bin/python')
if __name__ == '__main__':
    results = []
    for seed in (1, 2, 3, 4):
        name = 'backend-seed' + str(seed)
        started = time.monotonic()
        command = [PYTHON, '-m', 'pytest', 'backend/tests', '-q']
        with (OUT / (name + '.txt')).open('w') as log:
            log.write(repr(command) + '\n'); log.flush()
            result = subprocess.run(command, cwd=HEAD, env={**os.environ, 'PYTHONHASHSEED': str(seed), 'DATA_DIR': str(HEAD / ('review-data-seed' + str(seed)))}, stdout=log, stderr=subprocess.STDOUT, timeout=600)
        row = {'gate': name, 'exit': result.returncode, 'seconds': time.monotonic() - started}
        results.append(row); (OUT / 'gate-summary.json').write_text(json.dumps(results, indent=2))
        print(row, flush=True)
        if result.returncode: raise SystemExit(result.returncode)
    started = time.monotonic()
    command = [PYTHON, '-u', '-m', 'scripts.check_production_scenarios', '--all', '--out', str(OUT / 'deployed')]
    with (OUT / 'deployed-console.txt').open('w') as log:
        log.write(repr(command) + '\n'); log.flush()
        result = subprocess.run(command, cwd=HEAD, env={**os.environ, 'DATA_DIR': str(HEAD / 'review-deployed-data')}, stdout=log, stderr=subprocess.STDOUT, timeout=900)
    row = {'gate': 'deployed-all', 'exit': result.returncode, 'seconds': time.monotonic() - started}
    results.append(row); (OUT / 'gate-summary.json').write_text(json.dumps(results, indent=2))
    print(row, flush=True)
    raise SystemExit(result.returncode)
