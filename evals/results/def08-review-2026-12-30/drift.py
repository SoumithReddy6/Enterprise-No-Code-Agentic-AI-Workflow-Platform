"""Add model-only changes in the submitted driver's disposable copies. Run from scratch."""

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

base = Path.cwd()
driver = Path(os.environ["E"]) / "mutants/mutants.py"
root = base / "drift"
root.mkdir()
sys.argv = [str(driver), str(base / "head"), str(root), sys.executable]
d = runpy.run_path(str(driver))
path = "backend/app/request_contracts.py"
old = 'bounded_json(self.model_dump(), 20000, "Field rule")'
saved = json.loads((driver.parent / "summary.json").read_text())["rows"]
for name, limit in [("M00", 20000), ("rule-down", 19999), ("rule-up", 20001)]:
    if limit != 20000:
        d["MUTANTS"][name] = ([(path, old, old.replace("20000", str(limit)))], [])
    tree = d["prepare"](name)
    run = d["pytest"](tree, "--tb=line", "--show-capture=no", "--junitxml=junit.xml")
    cases = d["cases"](tree / "junit.xml")
    assert len(cases) == saved["M00"]["cases"] == 131
    assert set(cases.values()) <= {"passed", "failed"}
    print(
        name,
        "exit",
        run.returncode,
        run.stdout.strip().splitlines()[-1],
        "failed",
        [k for k, v in cases.items() if v == "failed"],
    )
    src = """
from backend.tests.test_workflow_save_limits import enum_rule
from backend.app.request_contracts import FieldRule
from backend.app.setting_limits import limit_errors
from backend.app.models import Node
for n in (19999,20000,20001):
    obj=enum_rule(n)
    try:
        FieldRule.model_validate(obj)
        ok=True
    except ValueError:
        ok=False
    node=Node(id='n',type='verify_extraction',config={'field_rules':[obj]})
    messages=list(limit_errors(node))
    print('bytes',n,'model rule accepts',ok,'save rule accepts',not any('field_rules.0.' in m for m in messages),'combined refused',any('n: field_rules,' in m for m in messages))
"""
    result = subprocess.run(
        [sys.executable, "-c", src], cwd=tree, capture_output=True, text=True, check=True
    )
    print(result.stdout.strip())
