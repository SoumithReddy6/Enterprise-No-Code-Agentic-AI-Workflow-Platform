"""Check that each recorded untyped_calls_exclude entry is required by the final core."""
import json
from pathlib import Path
import subprocess
import tomllib

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
SCRATCH = Path(json.loads((OUT / 'locations.json').read_text())['scratch'])
HEAD = SCRATCH / 'head'
PYTHON = str(ROOT / '.venv/bin/python')
if __name__ == '__main__':
    original = (HEAD / 'pyproject.toml').read_text()
    modules = tomllib.loads(original)['tool']['mypy']['untyped_calls_exclude']
    rows = []
    for module in modules:
        config = SCRATCH / 'exclude-probe.toml'
        needle = '    "' + module + '",\n'
        assert original.count(needle) == 1
        config.write_text(original.replace(needle, ''))
        result = subprocess.run([PYTHON, '-m', 'mypy', '--config-file', str(config), '--cache-dir', str(SCRATCH / 'exclude-mypy-cache')], cwd=HEAD, capture_output=True, text=True, timeout=60)
        name = module.removeprefix('backend.app.')
        (OUT / ('exclude-' + name + '.txt')).write_text(result.stdout + result.stderr + '\nexit=' + str(result.returncode) + '\n')
        row = {'module': module, 'exit_without_exclusion': result.returncode, 'contains_no_untyped_call': '[no-untyped-call]' in result.stdout}
        rows.append(row)
        print(row, flush=True)
    (OUT / 'exclude-summary.json').write_text(json.dumps(rows, indent=2))
    assert all(row['exit_without_exclusion'] == 1 and row['contains_no_untyped_call'] for row in rows)
