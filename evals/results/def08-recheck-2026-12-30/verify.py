"""Independent checks on the archived evidence and fresh results. Run in the scratch root."""

import hashlib
import json
import os
import re
import runpy
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

e = Path(os.environ["E"])
mode = sys.argv[1] if len(sys.argv) > 1 else "initial"


def collected(tree):
    txt = Path(f"collect-{tree}.log").read_text()
    ids = [line for line in txt.splitlines() if line.startswith("backend/tests/") and "::" in line]
    assert len(set(ids)) == len(ids)
    return set(ids)


def junit(file):
    cases = list(ET.parse(file).iter("testcase"))
    ids = {c.get("classname").replace(".", "/") + ".py::" + c.get("name"): c for c in cases}
    assert len(ids) == len(cases) > 0
    assert all(c.find("skipped") is None and c.find("error") is None for c in cases)
    return set(ids), {name for name, c in ids.items() if c.find("failure") is not None}


old = collected("base")
new = collected("head")
assert old < new and len(old) == 2913 and len(new) == 2934
print("Collected", len(old), "to", len(new), "new", len(new - old), "lost", len(old - new))
print("PostgreSQL parameter IDs", sum(bool(re.search(r"\[.*postgres.*\]", i)) for i in new))
expected = {s for s in new if s.startswith("backend/tests/test_workflow_save_limits.py::")}
red, failed = junit("red.xml")
green, remaining = junit("head.xml")
saved_failed = {
    s[7:]
    for s in (e / "tests-first/parent-red.txt").read_text().splitlines()
    if s.startswith("FAILED ")
}
assert (
    red == green == expected
    and len(red) == 152
    and not remaining
    and failed == saved_failed
    and failed <= new - old
)
print(
    "Red failures", len(failed), "all match saved IDs. Passes", len(red - failed), "green", len(green)
)
for name, n in sorted(Counter(s.split("::")[-1].split("[")[0] for s in failed).items()):
    print(n, name)
print("New passing cases on parent", sorted(new - old - failed))
for path in sorted((e / "suite").glob("seed-*.txt")):
    text = path.read_text()
    progress = "".join(re.findall(r"^([.xsEF]+)\s*\[\s*\d+%\]", text, re.MULTILINE))
    assert Counter(progress) == {".": 2933, "x": 1}
    print(path.name, text.strip().splitlines()[-1])
for stage in ["gate", "request-enforcement"]:
    report = json.loads((e / stage / "report.json").read_text())
    rows = report["rows"]
    assert report["passed"] and not report["source_files_changed"]
    assert all(row["status"] == "passed" and row["details"].get("exit_code", 0) == 0 for row in rows)
    assert len({r.get("id", r["name"]) for r in rows}) == len(rows)
    assert all(
        hashlib.sha256((Path("clean") / p).read_bytes()).hexdigest() == digest
        for p, digest in report["source_sha256"].items()
    )
    print(stage, len(rows), "passed. Matching SHA256 records", len(report["source_sha256"]))
    if stage == "gate":
        print("S rows", sum(r["id"].startswith("S") for r in rows))
        print("backend stage", next(r["details"]["exit_code"] for r in rows if r["id"] == "backend"))
for a, b in [("bodies", "bodies"), ("compare_models", "comparison"), ("settings", "settings")]:
    assert (
        Path("out", a + ".txt").read_bytes() == (e / "reviewer-probes" / (b + "-fix.txt")).read_bytes()
    )
    print(a, "matches reviewer-probes")


def load(folder):
    driver = folder / "mutants/mutants.py"
    sys.argv = [str(driver), "clean", "unused", sys.executable]
    return runpy.run_path(str(driver))["MUTANTS"]


original = load(e.parent)
plan = load(e)
assert set(original) < set(plan)
changes = []
for mid, (edits, tests) in original.items():
    assert plan[mid][1] == tests
    if edits != plan[mid][0]:
        changes.append(mid[:3])
print("All old planned IDs unchanged. Changed mutations", changes)
assert len(changes) == 10
submitted = json.loads((e / "mutants/summary.json").read_text())
assert (
    not submitted["invalid"] and submitted["collected"] == 152 and list(plan) == list(submitted["rows"])
)
print(
    "Saved rows", len(plan), "old mutants", len(original) - 2, "new mutants", len(plan) - len(original)
)
if mode != "initial":
    replay = json.loads((Path(mode) / "summary.json").read_text())
    if mode == "replay":
        assert replay == submitted
        replay = replay["rows"]
    assert list(replay) == list(plan)
totals = Counter()
for mid, row in submitted["rows"].items():
    edits, tests = plan[mid]
    bad = set(tests)
    extra = set(row["also_failed"])
    control = mid in ("M00", "M00-end")
    assert control == (not edits) == (not tests)
    assert row["planned"] == tests and not bad & extra and bad | extra <= expected
    assert row["cases"] == 152 and row["exit"] == int(not control) and not row["problems"]
    assert row["verdict"] == ("control passes" if control else "killed")
    if mode != "initial":
        seen, fail = junit(Path(mode) / mid / "junit.xml")
        assert seen == (expected if mode == "replay" or control else bad)
        assert fail == (bad | extra if mode == "replay" else bad)
        assert replay[mid]["exit"] == row["exit"] and replay[mid]["verdict"] == row["verdict"]
        totals.update(ran=len(seen), planned=len(bad), failed=len(fail))
if mode != "initial":
    print("Mode", mode, "all rows matched expected IDs and exits, no skips or errors", dict(totals))

old_results = json.loads((e.parent / "mutants/summary.json").read_text())["rows"]
for name, before in old_results.items():
    after = submitted["rows"][name]
    changes_on_old = (set(after["also_failed"]) ^ set(before["also_failed"])) & old
    if name[:3] in changes:
        print(name, "old extra-failure delta", len(changes_on_old))
    elif changes_on_old:
        print(name, "unmarked extra-failure delta", len(changes_on_old))
print("Rows where the field rule comparison fails per saved summary")
for mid, row in submitted["rows"].items():
    for group in ("planned", "also_failed"):
        if any(s.endswith("::test_one_field_rule_is_measured_like_its_model") for s in row[group]):
            print(mid, group)
