"""Confirm fresh reports and audit supplied evidence. Run from the scratch root."""

from pathlib import Path
from collections import Counter
import ast, hashlib, json, os, re, xml.etree.ElementTree as ET

E = Path(os.environ["E"])


def cases(p):
    ids = {}
    for t in ET.parse(p + ".xml").iter("testcase"):
        k = t.get("classname").replace(".", "/") + ".py::" + t.get("name")
        assert k not in ids and t.find("skipped") is None and t.find("error") is None
        ids[k] = t.find("failure") is not None
    return ids


for p, s in [
    ("red", "red-on-head-6675090"),
    ("prior", "red-on-a4a28e4"),
    ("head", "green-with-the-fix"),
    ("base-extra", "reviewer-probes-on-head-6675090"),
    ("head-extra", "reviewer-probes-with-the-fix"),
]:
    got = cases(p)
    failures = {k.split("::")[-1] for k, v in got.items() if v}
    saved = {
        i.split("::")[-1]
        for i in (E / "tests-first" / (s + ".txt")).read_text().splitlines()
        if i.startswith("FAILED ")
    }
    assert saved == failures, (saved - failures, failures - saved)
    print(p, len(got), "cases", len(failures), "failures match saved test names and parameters")
    for k, n in sorted(Counter(t.split("[")[0] for t in failures).items()):
        print(" ", k, n)
assert (
    cases("head").keys() == cases("red").keys() and cases("head-extra").keys() == cases("base-extra").keys()
)
assert not any(cases("head").values()) and not any(cases("head-extra").values())


def funcs(p):
    return {
        f.name: f
        for f in ast.parse(Path(p).read_text()).body
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


name = "backend/tests/test_agent_memory_commit.py"
old, new = funcs("base/" + name), funcs("head/" + name)
assert all(ast.dump(a) == ast.dump(new[k]) for k, a in old.items())
moved = funcs("prior/backend/tests/defects/test_def06_memory_write.py")
key = next(k for k in moved if k.startswith("test_def06"))
assert [ast.dump(x) for x in moved[key].body[-16:]] == [ast.dump(x) for x in new[key].body[-16:]]
print("Previous memory tests unchanged. Original defect test last 16 statements identical.")


def collection(t):
    return {
        s
        for s in Path(t + ".collect").read_text().splitlines()
        if s.startswith("backend/tests/") and "::" in s
    }


a, b = collection("base"), collection("head")
assert len(a) == 2732 and len(b) == 2783 and a < b
print("Added IDs", dict(Counter(t.split("::")[0] for t in b - a)), "removed", len(a - b))
for p in sorted((E / "suite").glob("seed-*.txt")):
    print(p.name, p.read_text().strip().splitlines()[-1])
rows = (E / "suite/serial-order.txt").read_text().splitlines()
assert sorted(l[:8] for l in rows) == [l[:8] for l in rows]
pairs = [l.split() for l in rows if " steps done" not in l]
for a, b in zip(pairs[::2], pairs[1::2], strict=True):
    assert a[1] == "start" and b[1] == "end" and a[2] == b[2]
    if len(b) > 3:
        assert int(b[-1]) == int(a[2] in ["red-head", "red-base", "seed-3", "reviewer-probes-head"])
print("Serial order:", len(pairs) // 2, "paired steps. Logged return codes as expected.")
assert "probe_timeout" in (E / "suite/seed-3.txt").read_text()
for block in (E / "suite/sandbox-20-at-seed-3.txt").read_text().split("== ")[1:]:
    assert block.count("2 passed, 19 deselected") == 20
    print(
        "Saved healthy sandbox:",
        block.splitlines()[0],
        20,
        "pairs, max recorded",
        max(map(float, re.findall(r"^(\d+\.\d+)s call", block, re.M))),
    )
for p in ("backend/app/sandbox.py", "backend/tests/test_sandbox.py"):
    assert Path("base", p).read_bytes() == Path("head", p).read_bytes()
print("Sandbox runtime and tests byte-identical on base and head")
gate = json.loads((E / "gate/report.json").read_text())
assert not gate["source_files_changed"] and gate["head"] == gate["head_at_start"] and gate["passed"]
assert len(set(t["id"] for t in gate["rows"])) == len(gate["rows"]) == 40 and all(
    t["status"] == "passed" for t in gate["rows"]
)
for p, h in gate["source_sha256"].items():
    assert hashlib.sha256(Path("head", p).read_bytes()).hexdigest() == h, p
print(
    "Gate 40/40 saved passes, all",
    len(gate["source_sha256"]),
    "recorded hashes match HEAD. Scratch ID",
    gate["head"],
)
assert (
    len(
        re.findall(
            r"^(sqlite|postgres) \w+ passed$", (E / "storage/request-enforcement.txt").read_text(), re.M
        )
    )
    == 8
)
print(
    "Request enforcement 8 passes recorded, PostgreSQL check:",
    (E / "storage/check-postgres.txt").read_text().strip(),
)
print(
    "Planned mutant case executions",
    sum(
        int(l.split()[1])
        for l in Path("out/planned.txt").read_text().splitlines()
        if l.startswith("M") and not l.startswith("M00")
    ),
)
for v in ("021517e", "b2a7101", "f3771b3", "prior", "head"):
    frames = json.loads(Path(v + ".json").read_text())
    print(
        v,
        {
            k: (x["invocation"], x["step"], x["transcript"][0]["task"], "memory_entries" in x)
            for k, x in frames.items()
        },
    )
