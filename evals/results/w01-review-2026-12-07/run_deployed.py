"""Run the approved localhost gate; sandbox socket permission required."""
import json
import os
from pathlib import Path
import subprocess
import time

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
HEAD = Path(json.loads((OUT / 'locations.json').read_text())['scratch']) / 'head'
if __name__ == '__main__':
    started = time.monotonic()
    command = [str(ROOT / '.venv/bin/python'), '-u', '-m', 'scripts.check_production_scenarios', '--all', '--out', str(OUT / 'deployed')]
    with (OUT / 'deployed-approved-console.txt').open('w') as log:
        log.write(repr(command) + '\n'); log.flush()
        result = subprocess.run(command, cwd=HEAD, env={**os.environ, 'DATA_DIR': str(HEAD / 'review-deployed-data')}, stdout=log, stderr=subprocess.STDOUT, timeout=900)
    row = {'gate': 'deployed-all-approved', 'exit': result.returncode, 'seconds': time.monotonic() - started}
    (OUT / 'deployed-approved-summary.json').write_text(json.dumps(row, indent=2))
    print(row, flush=True)
    raise SystemExit(result.returncode)
