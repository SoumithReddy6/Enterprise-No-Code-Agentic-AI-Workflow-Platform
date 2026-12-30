"""Verify the fresh scratch runs and compare the submitted results. Use --replay after mutations."""

import ast
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

e = Path(os.environ["E"])


def ids(t):
    return {
        s
        for s in Path(f"collect-{t}.log").read_text().splitlines()
        if s.startswith("backend/tests/") and "::" in s
    }


def xml(p):
    nodes = list(ET.parse(p).iter("testcase"))
    assert nodes and not any(c.find("skipped") is not None or c.find("error") is not None for c in nodes)
    cases = {
        c.get("classname").replace(".", "/") + ".py::" + c.get("name"): c.find("failure") for c in nodes
    }
    assert len(cases) == len(nodes)
    return set(cases), {i: f for i, f in cases.items() if f is not None}


def workflow_test(path):
    test = next(
        x
        for x in ast.parse(Path(path).read_text()).body
        if isinstance(x, ast.FunctionDef) and x.name.startswith("test_def08")
    )
    return [ast.dump(x) for x in test.body]


assert workflow_test("base/backend/tests/defects/test_def08_workflow_save_size.py") == workflow_test(
    "head/backend/tests/test_workflow_save_limits.py"
)
base, head = ids("base"), ids("head")
expected, green = xml("head.xml")
assert (
    len(head) == 2913
    and len(base) == 2783
    and head - base == expected
    and len(base - head) == 1
    and "test_def08" in next(iter(base - head))
)
print(
    "Collection",
    len(base),
    "to",
    len(head),
    "removed one strict xfail and added",
    len(expected),
    "cases. Moved test body AST identical.",
)
print("PostgreSQL parameter IDs", sum(bool(re.search(r"\[.*postgres.*\]", i)) for i in head))
assert not green
cases, red = xml("red.xml")
assert cases == expected
previous = {
    s.removeprefix("FAILED ")
    for s in (e / "tests-first/parent-red.txt").read_text().splitlines()
    if s.startswith("FAILED ")
}
assert previous == set(red)
print(
    "Fresh red failures identical to saved IDs",
    len(red),
    "passing controls",
    len(cases) - len(red),
    "fresh green",
    len(expected),
)
counts = Counter(k.split("::")[1].split("[")[0] for k in red)
for name, n in sorted(counts.items()):
    print(n, name)
print("500 responses", [k.split("[")[-1] for k, v in red.items() if "500 in (201, 422)" in str(v.text)])
for f in sorted((e / "suite").glob("seed-*.txt")):
    txt = f.read_text()
    progress = "".join(re.findall(r"^([.xsEF]+)\s*\[\s*\d+%\]", txt, flags=re.MULTILINE))
    print(f.name, dict(Counter(progress)), txt.strip().splitlines()[-1])
    assert progress.count("x") == 1 and len(progress) == 2913
    assert progress.count("s") == (273 if "no-postgres" in f.name else 0)
report = json.loads((e / "gate/report.json").read_text())
rows = report["rows"]
assert report["passed"] and not report["source_files_changed"] and report["head"] == report["head_at_start"]
assert len({r["id"] for r in rows}) == len(rows) == 40 and all(r["status"] == "passed" for r in rows)
for p, h in report["source_sha256"].items():
    assert hashlib.sha256((Path("head") / p).read_bytes()).hexdigest() == h, p
print(
    "Saved gate",
    len(rows),
    "passed, S rows",
    sum(r["id"].startswith("S") for r in rows),
    "matching SHA-256 records",
    len(report["source_sha256"]),
)
assert Path("examples.log").read_bytes() == (e / "limits/full-validation-of-the-examples.txt").read_bytes()
inv = Path("inventory.log").read_text().splitlines()
assert list(dict.fromkeys(inv)) == (e / "limits/no-declared-limit.txt").read_text().splitlines()
print(
    "Examples identical. Unbounded fields identical after dropping",
    len(inv) - len(set(inv)),
    "duplicate numeric rows.",
)
submitted = json.loads((e / "mutants/summary.json").read_text())
assert submitted["collected"] == 131 and not submitted["invalid"] and len(submitted["rows"]) == 50
print("Submitted rows", len(submitted["rows"]))
for mid, row in submitted["rows"].items():
    control = mid in ("M00", "M00-end")
    planned = set(row["planned"])
    extra = set(row["also_failed"])
    assert not row["problems"] and row["cases"] == 131 and row["exit"] == int(not control)
    assert (not planned) == control and not extra & planned and planned | extra <= expected
    assert row["verdict"] == ("control passes" if control else "killed")
    if "--replay" in sys.argv:
        ran, bad = xml(Path("replay") / mid / "junit.xml")
        assert ran == expected and set(bad) == planned | extra
        print(mid, "ran", len(ran), "planned failures", len(planned), "extra", len(extra), "all match")
if "--replay" in sys.argv:
    assert submitted == json.loads(Path("replay/summary.json").read_text())
    print("Complete replay summary matches saved JSON, including exits and all failure sets.")
