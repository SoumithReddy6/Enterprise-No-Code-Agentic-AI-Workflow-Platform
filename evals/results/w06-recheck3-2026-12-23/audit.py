"""Compare archived trees, serial evidence, focused replay and newly collected IDs."""
import hashlib
import json
import re
import runpy
import sys
from pathlib import Path

from schedulers import check, expected, worker, old, m23

head, base = Path("head"), Path("base")
evidence = head / "evals/results/w06-2026-12-21"
saved = evidence / "recheck2-fix"


def read(path):
    return json.loads(path.read_text())


def hashes(folder):
    return {p.relative_to(folder): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file()}


for folder in ["backend/app", "scripts"]:
    a, b = hashes(base / folder), hashes(head / folder)
    assert a and a == b
    print(folder, len(a), "file hashes identical")
test = Path("backend/tests/test_worker_supervision.py")
text = (head / test).read_bytes()
start = text.index(b"@pytest.mark.asyncio\nasync def test_the_wait_after_a_heartbeat")
end = text.index(b"@pytest.mark.asyncio", start + 1)
assert (text[:start] + text[end:]).replace(b"from types import SimpleNamespace\n", b"") == (base / test).read_bytes()
print("Removing the import and the R9 case reproduces the parent test file byte for byte.")

for name, count in [("gate", 40), ("postgres", 9)]:
    r = read(evidence / "recheck-fix" / name / "report.json")
    assert r["passed"] and not r["source_files_changed"] and r["head"] == r["head_at_start"]
    assert len(r["rows"]) == count and len({x["name"] for x in r["rows"]}) == count
    assert all(x["status"] == "passed" if name == "gate" else x["passed"] for x in r["rows"])
    assert all(hashlib.sha256((head / k).read_bytes()).hexdigest() == v for k,v in r["source_sha256"].items())
    print(name, "saved snapshot", r["head"], count, "passes,", len(r["source_sha256"]), "source hashes match HEAD")
    if name == "postgres":
        refusals = next(x for x in r["rows"] if x["name"] == "postgres-stale-lease")["details"]["refused_operations"]
        assert len(refusals) == 5 and all(refusals.values())
        print("stale lease", refusals)
lines = (evidence / "recheck-fix/postgres/enforcement.txt").read_text().splitlines()
for db in ["sqlite", "postgres"]:
    for op in ["pause", "confirmation", "settlement", "uncertain"]:
        assert lines.count(f"{db} {op} passed") == 1
    print(db, "saved enforcement 4/4")

order = (saved / "serial-order.txt").read_text().splitlines()
steps = ["mutants", *[f"seed{i}" for i in range(5)], "ruff-format", "ruff-check", "mypy", "readme-claims"]
assert len(order) == 2 * len(steps) + 1 and order[-1].startswith("all steps done ")
assert [line.split()[-1] for line in order] == sorted(line.split()[-1] for line in order)
for j, name in enumerate(steps):
    assert order[2*j].startswith(name + " start ") and order[2*j+1].startswith(name + " exit 0 ")
print("Saved serial order and exits OK", *steps)
for n in range(5):
    log = (saved / f"suite/seed{n}.txt").read_text()
    assert "2320 passed, 6 xfailed" in log
    marks = "".join(re.findall(r"^([x.]+) +\[", log, flags=re.M))
    assert marks == "x"*6 + "."*2320
    print("saved seed", n, log.splitlines()[-1])
print("No saved suite XML to compare the five full ID sets.")

summ = read(saved / "mutants.json")
actual = read(Path("mut/summary.json"))
assert actual["collected"] == summ["collected"] == 37 and not actual["invalid"] and not summ["invalid"]
assert set(actual["rows"]) == {"M00","M23"}
for name, row in actual["rows"].items():
    assert row == summ["rows"][name]
    root = Path("mut", name)
    source = (head / worker).read_text()
    assert source.count(old) == 1
    assert (root / worker).read_text() == (source if name == "M00" else source.replace(old, m23))
    assert (root / test).read_bytes() == text
    ids = check(root, row["exit"], 37, 2.2 if name == "M23" else None)
    if name == "M00":
        baseline = ids
    else:
        assert ids == baseline
print("Both fresh rows match submitted summary and have the same 37 distinct IDs.")
red = (saved / "red-m23.txt").read_text().split("## ")[1:]
assert len(red) == 3
for section, nodes, status in zip(red, [ids - expected, expected, expected], ["PASSED","FAILED","PASSED"]):
    items = re.findall(r"^(backend/\S+) (PASSED|FAILED|ERROR|SKIPPED) ", section, flags=re.M)
    assert len(items) == len(nodes) and set(items) == {(n, status) for n in nodes}
    print("saved red", section.splitlines()[0], len(nodes), status)

sys.argv = ["mutants.py", "head", "unused", sys.executable]
plan = runpy.run_path(str(evidence / "mutants/mutants.py"))["MUTANTS"]
assert list(plan) == list(summ["rows"]) and len(plan) == 20
controls, extra = [], []
for name, row in summ["rows"].items():
    targets = plan[name][3]
    assert targets == row["planned"] and row["cases"] == 37 and not row["problems"]
    failures = targets + row["also_failed"]
    assert set(failures) <= ids and len(set(failures)) == len(failures)
    assert row["exit"] == int(bool(targets))
    if targets:
        assert row["verdict"] == "killed"
    else:
        assert not failures and row["verdict"] == "control passes"
        controls.append(name)
    if expected.intersection(row["also_failed"]):
        assert expected <= set(row["also_failed"])
        extra.append(name)
    line = f"{name} {row['verdict']} {len(failures)} failed of 37 []"
    assert line in (saved / "mutants.txt").read_text().splitlines()
assert controls == ["M00", "M00b", "M00c"] and extra == ["M14", "M15", "M21", "M22"]
print("saved rows agree with plan and text: 17 killed, controls", *controls, "additional R9 failures", *extra)
