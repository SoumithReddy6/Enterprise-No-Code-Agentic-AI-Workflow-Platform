"""Replay the submitted M22 and the same disclosure with the new local names."""

import json
import os
import runpy
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

driver = Path(os.environ["E"]) / "mutants/mutants.py"
work = Path.cwd() / "message"
work.mkdir()
sys.argv = [str(driver), str(Path.cwd() / "clean"), str(work), sys.executable]
d = runpy.run_path(str(driver))
mid = "M22-the-value-in-the-message"
edits, planned = d["MUTANTS"][mid]
path, old, new = edits[0]
fixed = new.replace(
    "text[:30]", "(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))[:30]"
)
assert fixed != new
d["MUTANTS"]["M22-corrected"] = ([(path, old, fixed)], planned)
expected = {
    line
    for line in Path("collect-head.log").read_text().splitlines()
    if line.startswith(d["TESTS"][0] + "::")
}
assert len(expected) == 152
src = """
from backend.app.setting_limits import limit_errors
from backend.app.models import Node
for x in ['SYNTHETIC_MARKER'+'x'*20001,['SYNTHETIC_MARKER'+'x'*20001]]:
    try:
        msg=list(limit_errors(Node(id='n',type='agent',config={'system':x})))
        print(type(x).__name__, 'returned',len(msg),'marker in message',any('SYNTHETIC_MARKER' in s for s in msg))
    except NameError as err:
        print(type(x).__name__,type(err).__name__,str(err))
"""
for variant in ("M00", mid, "M22-corrected"):
    row = d["run"](variant, expected)
    assert not row["problems"]
    tree = work / variant
    result = subprocess.run(
        [sys.executable, "-c", src], cwd=tree, text=True, capture_output=True, check=True
    )
    print(result.stdout.strip())
    cases = list(ET.parse(tree / "junit.xml").iter("testcase"))
    case = next(c for c in cases if c.get("name") == planned[0].split("::")[1])
    problem = case.find("failure")
    print("message test", "pass" if problem is None else problem.get("message").splitlines()[0][:90])
    print(
        "failed before checking the message",
        problem is not None and "500 == 422" in problem.get("message"),
    )
    if variant == mid:
        saved = json.loads((driver.parent / "summary.json").read_text())["rows"][mid]
        print("same failed IDs as submitted", row == saved)
