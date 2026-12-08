"""Run only the first lab of the scenario gate (S01-S24 with variants, M01 and the parallel
rows) from the current directory's code. Usage: python first_lab.py <out dir>.
Writes rows.json (every row's result)."""
import json, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from scripts.check_production_scenarios import Lab, scenarios  # noqa: E402
from scripts.scenarios.parallel_branches import parallel_scenarios  # noqa: E402

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); rows = []
with tempfile.TemporaryDirectory(prefix='relay-w04-mutant-') as temp:
    lab = Lab(temp, out)
    try:
        lab.boot()
        for id, phase, name, fn in [*scenarios(lab), *parallel_scenarios(lab)]:
            stamp = time.monotonic()
            try: fn(); row = {'id': id, 'status': 'passed'}
            except Exception as exc: row = {'id': id, 'status': 'failed', 'error': f'{type(exc).__name__}: {exc}'[:600]}
            row['seconds'] = round(time.monotonic() - stamp, 1); rows.append(row); print(id, row['status'], flush=True)
    except Exception as exc:
        rows.append({'id': 'LAB', 'status': 'failed', 'error': repr(exc)[:600]})
    finally:
        lab.close()
(out / 'rows.json').write_text(json.dumps(rows, indent=1) + '\n')
