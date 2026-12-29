"""Verify the approved full replay against the submitted plan and the independent unmodified report."""

from pathlib import Path
import json
import os
import runpy
import sys
import xml.etree.ElementTree as ET
from collections import Counter

E = Path(os.environ["E"])
W = Path("full")
driver = E / "mutants/mutants.py"
sys.argv = [str(driver), str(Path("head").resolve()), str(W.resolve()), sys.executable]
plan = runpy.run_path(str(driver))["MUTANTS"]


def read(path):
    rows = {}
    for case in ET.parse(path).iter("testcase"):
        key = case.get("classname").replace(".", "/") + ".py::" + case.get("name")
        assert key not in rows
        assert case.find("error") is None and case.find("skipped") is None
        rows[key] = case.find("failure") is not None
    assert len(rows) == 87
    return rows


clean = read("head.xml")
assert not any(clean.values())
saved = json.loads((E / "mutants/summary.json").read_text())
actual = json.loads((W / "summary.json").read_text())
for doc in (actual, saved):
    assert doc["collected"] == 87 and not doc["invalid"]
    assert set(doc["rows"]) == set(plan) and len(doc["rows"]) == 15
backend = {p.relative_to("head"): p.read_bytes() for p in Path("head/backend").rglob("*.py")}
counts = Counter()
details = {}
for mid, (file, old, new, planned) in plan.items():
    root = W / mid
    arm = bool(planned)
    assert bool(file) == arm
    assert {p.relative_to(root) for p in (root / "backend").rglob("*.py")} == set(backend)
    for p, data in backend.items():
        if str(p) == file:
            assert data.count(old.encode()) == 1
            data = data.replace(old.encode(), new.encode())
        assert (root / p).read_bytes() == data, (mid, p)
    reports = read(root / "junit.xml")
    assert reports.keys() == clean.keys()
    failures = {k for k, v in reports.items() if v}
    assert set(planned) <= failures and bool(failures) == arm
    row = actual["rows"][mid]
    for recorded in (row, saved["rows"][mid]):
        assert set(recorded["planned"]) == set(planned)
        assert recorded["exit"] == int(arm) and not recorded["problems"]
        assert recorded["cases"] == len(clean) and recorded["verdict"] == (
            "killed" if arm else "control passes"
        )
    assert set(row["also_failed"]) == failures - set(planned)
    delta = sorted(set(row["also_failed"]) ^ set(saved["rows"][mid]["also_failed"]))
    counts.update(
        {
            "outcomes": len(reports),
            "kills": int(arm),
            "controls": int(not arm),
            "planned": len(planned),
            "different": len(delta),
        }
    )
    details[mid] = {
        "exit": row["exit"],
        "planned_failures": planned,
        "other_failures": sorted(failures - set(planned)),
        "difference_from_submitted": delta,
    }
    print(
        mid,
        "planned",
        len(planned),
        "actual failures",
        len(failures),
        "different IDs vs submitted",
        len(delta),
    )
print("Totals", dict(counts))
Path("out/full_ids.json").write_text(json.dumps(details, indent=2) + "\n")
