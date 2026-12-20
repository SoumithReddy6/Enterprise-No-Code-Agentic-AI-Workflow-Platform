"""Offline check of the fixed mutant driver (W05 review R2): fake oracles, no real cells.

Runs the driver's __main__ block with a fake run() and reports, for each case, the peak number of
oracles at once, the exit code and the printed verdict. Usage: python driver_probe.py <scratch dir>
"""
import ast, contextlib, importlib.util, io, json, sys, threading, types
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / 'mutants' / 'mutants.py'
spec = importlib.util.spec_from_file_location('driver', SOURCE); module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
main = ast.parse(SOURCE.read_text()).body[-1]; assert isinstance(main, ast.If)
code = compile(ast.Module(body=[main], type_ignores=[]), str(SOURCE), 'exec')
scratch = Path(sys.argv[1]); rows = []
for case in ['all-good', 'failed-control', 'missed-planned-kill']:
    lock, active, peak = threading.Lock(), [0], [0]
    def oracle(mid, repo, root):
        with lock: active[0] += 1; peak[0] = max(peak[0], active[0])
        with lock: active[0] -= 1
        bad_control = case == 'failed-control' and mid == 'M00'
        survivor = case == 'missed-planned-kill' and mid == 'M01'
        planned = [] if mid == 'M00' else ['planned_test']
        return {'id': mid, 'killed': not (bad_control or survivor), 'planned': planned,
                'planned_hit': [] if survivor else planned, 'failed': ['x'] if bad_control else ([] if survivor else planned), 'ran': 31}
    dest = scratch / case; dest.mkdir(parents=True, exist_ok=True)
    ns = dict(vars(module)); ns.update(__name__='__main__', run=oracle,
        sys=types.SimpleNamespace(argv=['mutants.py', str(scratch), str(dest), 'M00', 'M01', 'M02'], exit=sys.exit))
    out, code_seen = io.StringIO(), 0
    with contextlib.redirect_stdout(out):
        try: exec(code, ns)
        except SystemExit as e: code_seen = e.code
    rows.append({'case': case, 'peak_parallel_oracles': peak[0], 'exit_code': code_seen, 'printed': out.getvalue().strip()})
assert [r['exit_code'] for r in rows] == [0, 1, 1] and all(r['peak_parallel_oracles'] == 1 for r in rows), rows
print(json.dumps(rows, indent=1))
