"""Check the two archived trees, saved evidence and the reviewer's JUnit reports."""

import ast
from collections import Counter
from pathlib import Path
import hashlib
import os
import json
import re
import xml.etree.ElementTree as ET

E, W = map(lambda key: Path(os.environ[key]), ("E", "W"))
H = Path("head")


def syntax(p):
    return ast.parse(Path(p).read_text())


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def result(p):
    print(p.name, p.read_text().strip().splitlines()[-1])


def tests(p):
    rows = {}
    for t in ET.parse(p).iter("testcase"):
        name = t.get("classname").replace(".", "/") + ".py::" + t.get("name")
        assert name not in rows and t.find("error") is None and t.find("skipped") is None
        f = t.find("failure")
        rows[name] = f.get("message", "").splitlines()[0] if f is not None else ""
    return rows


s = "backend/app/storage.py"
assert ast.dump(syntax("prior/" + s)) == ast.dump(syntax("base/" + s))
print("W07 storage AST identical")
for path in ["backend/suite-0.txt", "backend/compare.txt", "frontend/browser.txt", "backend/static.txt"]:
    result(W / path)
assert (W / "browser/ten_times.txt").read_text().count("exit 0 | 16 passed") == 10
assert "ℹ pass 132" in (W / "frontend/unit.txt").read_text()
print("Switch 10 x 16 and frontend unit 132 in saved logs")
old, new = [
    next(t for t in syntax(p).body if getattr(t, "name", "").startswith("test_def06_"))
    for p in [
        "base/backend/tests/defects/test_def06_memory_write.py",
        "head/backend/tests/test_agent_memory_commit.py",
    ]
]
assert old.name == new.name
assert ast.dump(old) != ast.dump(new)
assert [ast.dump(t) for t in old.body[7:]] == [ast.dump(t) for t in new.body[3:]]
print(
    "Moved test: old statements",
    len(old.body),
    "new",
    len(new.body),
    "identical after setup",
    len(new.body) - 3,
)
assert not any("memory_write" in p.read_text() for p in (H / "backend/app").rglob("*.py"))
print("No memory_write in backend/app")
gate = json.loads((E / "gate/report.json").read_text())
changed = [k for k, v in gate["source_sha256"].items() if digest(H / k) != v]
print(
    "Gate files",
    len(gate["source_sha256"]),
    "hash mismatches",
    changed,
    "changed in run",
    gate["source_files_changed"],
)
assert (
    len({r["id"] for r in gate["rows"]}) == 40
    and gate["passed"]
    and all(r["status"] == "passed" for r in gate["rows"])
)
print("Gate 40 unique passes, saved scratch hash", gate["head"])
for p in sorted((E / "suite").glob("seed*.txt")):
    result(p)
steps = (E / "suite/serial-order.txt").read_text().splitlines()[:-1]
for start, end in zip(steps[::2], steps[1::2], strict=True):
    assert start.split()[2] == end.split()[2] and end.endswith(
        "exit " + ("1" if start.endswith(" red") else "0")
    )
assert [r[:8] for r in steps] == sorted(r[:8] for r in steps)
print("Serial log", len(steps) // 2, "paired steps, monotone, expected exit codes")
checks = [json.loads(r) for r in (E / "storage/checks.txt").read_text().splitlines() if r.startswith("{")]
assert len({r["name"] for r in checks if r["passed"]}) == len(checks) == 12
assert (
    len(
        re.findall(
            r"^(sqlite|postgres) \w+ passed$", (E / "storage/request-enforcement.txt").read_text(), re.M
        )
    )
    == 8
)
print("Saved storage 12/12, request enforcement 8/8")
red = tests("red.xml")
green = tests("head.xml")
expected = {
    l.split("FAILED ")[1]
    for l in (E / "tests-first/red-on-parent-a4a28e4.txt").read_text().splitlines()
    if l.startswith("FAILED ")
}
assert red.keys() == green.keys() and len(green) == 36 and not any(green.values())
failed = {i for i, msg in red.items() if msg}
assert failed == expected and len(failed) == 26, (failed - expected, expected - failed)
print("Parent red matches saved failure IDs. HEAD same IDs, no failures.")
for i, msg in red.items():
    print(i.split("::")[-1], msg or "pass")
if Path("variants/summary.json").exists():
    actual, original = [
        json.loads(p.read_text()) for p in [Path("variants/summary.json"), E / "mutants/summary.json"]
    ]
    assert (
        not actual["invalid"]
        and actual["rows"].keys() == original["rows"].keys()
        and len(actual["rows"]) == 25
    )
    for mid, row in actual["rows"].items():
        path = Path("variants") / mid
        cases = tests(path / "junit.xml")
        assert cases.keys() == green.keys()
        failed = {i for i, msg in cases.items() if msg}
        assert set(row["planned"]) <= failed and bool(failed) == bool(row["planned"])
        assert row["exit"] == int(bool(failed)) and not row["problems"]
        base = original["rows"][mid]
        assert set(row["planned"]) == set(base["planned"])
        differences = [
            str(p.relative_to(H))
            for p in (H / "backend").rglob("*.py")
            if digest(p) != digest(path / p.relative_to(H))
        ]
        assert len(differences) == int(bool(failed))
        print(
            mid,
            "altered",
            differences,
            "planned kills",
            len(row["planned"]),
            "other failures",
            len(row["also_failed"]),
            "same failures as saved",
            failed == set(base["planned"] + base["also_failed"]),
        )
    Path("out/ids.json").write_text(
        json.dumps(
            {
                k: {c: v[c] for c in ["exit", "planned", "also_failed", "cases", "verdict"]}
                for k, v in actual["rows"].items()
            },
            indent=2,
        )
        + "\n"
    )
