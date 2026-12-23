"""Run in a disposable directory with head/ from git archive. Requires a fresh run directory."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
from urllib.parse import urlparse
from xml.etree import ElementTree as ET

target = "backend/tests/test_worker_supervision.py::test_the_wait_after_a_heartbeat_is_only_the_rest_of_the_interval"
expected = {f"{target}[{db}]" for db in ("sqlite", "postgres")}
worker = Path("backend/app/worker.py")
old = "timeout=max(0.0, due - time.monotonic())"
m23 = "timeout=0.0 if time.monotonic() >= due else due - beat_started"


def check(root, code, count, value):
    found = set()
    failed = set()
    for c in ET.parse(root / "junit.xml").iter("testcase"):
        node = c.get("classname").replace(".", "/") + ".py::" + c.get("name")
        assert node not in found and c.find("error") is None and c.find("skipped") is None, node
        found.add(node)
        failure = c.find("failure")
        if failure is not None:
            failed.add(node)
            msg = failure.get("message")
            assert "the next heartbeat is due 2.2 s" in msg, node
            actual = float(re.search(r"Obtained:\s*([0-9.]+)", msg).group(1))
            assert abs(actual - value) < 1e-6, actual
            print(node, "FAIL requested", round(actual, 6), "expected 1.8")
        elif node in expected:
            print(node, "PASS requested approx 1.8")
    assert len(found) == count and expected <= found
    assert failed == (expected if value else set()) and code == int(bool(value))
    print(root.name, "pytest exit", code, "passed", count - len(failed), "failed", len(failed), "skips/errors 0")
    return found


if __name__ == "__main__":
    pg = urlparse(os.environ["RELAY_TEST_POSTGRES_URL"])
    assert (pg.hostname, pg.port) == ("127.0.0.1", 55433)
    for label, new, value in [
        ("M00", old, None),
        ("double", "timeout=max(0.0, due - time.monotonic() - (time.monotonic() - beat_started))", 1.4),
        ("round", "timeout=max(0.0, round(due - time.monotonic()))", 2.0),
    ]:
        root = Path("extra", label)
        shutil.copytree("head", root)
        code = (root / worker).read_text()
        assert code.count(old) == 1
        (root / worker).write_text(code.replace(old, new))
        for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=probe", "-c", "user.email=probe@local", "commit", "-qm", label]):
            subprocess.run(["git", *args], cwd=root, check=True)
        result = subprocess.run([sys.executable, "-m", "pytest", target, "-q", "-p", "no:cacheprovider",
                                 "--junitxml=junit.xml", "--tb=short"], cwd=root, capture_output=True)
        print(label, new)
        check(root, result.returncode, 2, value)
