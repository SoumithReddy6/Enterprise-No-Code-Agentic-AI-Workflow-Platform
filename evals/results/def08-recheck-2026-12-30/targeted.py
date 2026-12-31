"""Use the real mutation/pytest routines in committed scratch copies, with explicit node IDs."""

import json
import os
import runpy
import sys
import time
from pathlib import Path

started = time.monotonic()
root = Path.cwd()
driver = Path(os.environ["E"]) / "mutants/mutants.py"
work = root / "selected"
work.mkdir()
sys.argv = [str(driver), str(root / "clean"), str(work), sys.executable]
d = runpy.run_path(str(driver))
test = d["TESTS"][0]
collected = d["pytest"](d["prepare"]("collect"), "--collect-only")
expected = {s for s in collected.stdout.splitlines() if s.startswith(test + "::")}
assert collected.returncode == 0 and len(expected) == 152
rows = {}
for mid, (_, planned) in d["MUTANTS"].items():
    if time.monotonic() - started > 255:
        print("time limit reached")
        break
    control = mid in ("M00", "M00-end")
    assert bool(planned) != control and set(planned) <= expected
    d["TESTS"][:] = planned or [test]
    row = d["run"](mid, set(planned) or expected)
    assert not row["problems"] and not row["also_failed"]
    rows[mid] = row
    (work / "summary.json").write_text(json.dumps(rows, indent=1))
print("completed", len(rows), "rows in", round(time.monotonic() - started, 2), "seconds")
