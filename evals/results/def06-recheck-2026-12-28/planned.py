"""Replay every declared kill plus all cases on both controls in fresh, committed scratch trees."""

from pathlib import Path
import json, os, runpy, subprocess, sys, time
import xml.etree.ElementTree as ET

start = time.monotonic()
driver = Path(os.environ["E"]) / "mutants/mutants.py"
work = Path("planned").resolve()
work.mkdir()
sys.argv = [str(driver), str(Path("head").resolve()), str(work), sys.executable]
d = runpy.run_path(str(driver))
saved = json.loads((driver.parent / "summary.json").read_text())
assert saved["collected"] == 87 and not saved["invalid"] and set(saved["rows"]) == set(d["MUTANTS"])


def results(report):
    found = {}
    for t in ET.parse(report).iter("testcase"):
        key = t.get("classname").replace(".", "/") + ".py::" + t.get("name")
        assert key not in found and t.find("skipped") is None and t.find("error") is None
        found[key] = t.find("failure") is not None
    return found


allcases = results("head.xml")
assert len(allcases) == 87 and not any(allcases.values())
for mid, (file, old, new, ids) in d["MUTANTS"].items():
    exp = saved["rows"][mid]
    assert set(ids) == set(exp["planned"]) and set(ids) <= allcases.keys() and not exp["problems"]
    assert exp["exit"] == int(bool(ids)) and exp["cases"] == 87
    assert not (set(ids) & set(exp["also_failed"])) and set(exp["also_failed"]) <= allcases.keys()
    root = d["prepare"](mid)
    changes = [
        str(p.relative_to("head"))
        for p in Path("head/backend").rglob("*.py")
        if p.read_bytes() != (root / p.relative_to("head")).read_bytes()
    ]
    assert changes == ([file] if ids else [])
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        *(ids or d["TESTS"]),
        "-q",
        "--tb=line",
        "-p",
        "no:cacheprovider",
        "--junitxml=row.xml",
    ]
    run = subprocess.run(
        cmd, cwd=root, capture_output=True, timeout=max(1, 275 - (time.monotonic() - start))
    )
    found = results(root / "row.xml")
    failed = {i for i, v in found.items() if v}
    print(
        mid,
        len(found),
        "cases",
        len(failed),
        "failed",
        "exit",
        run.returncode,
        "source delta",
        changes,
        flush=True,
    )
    assert run.returncode == int(bool(ids)) and found.keys() == set(ids or allcases) and failed == set(ids)
print("All planned kills reproduced. Both 87-case controls passed.")
