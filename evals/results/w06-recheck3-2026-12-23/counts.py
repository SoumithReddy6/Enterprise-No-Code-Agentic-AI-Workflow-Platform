"""Collect IDs and check the optional PostgreSQL cases without a database URL."""
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from schedulers import expected

for key in ("RELAY_TEST_POSTGRES_URL", "MILESTONE_POSTGRES_URL", "DATABASE_URL"):
    os.environ.pop(key, None)


def run(folder, *args):
    return subprocess.run([sys.executable, "-m", *args], cwd=folder, check=True, capture_output=True, text=True).stdout


def collect(folder):
    result = run(folder, "pytest", "backend/tests", "-q", "--collect-only", "-p", "no:cacheprovider")
    ids = [i for i in result.splitlines() if i.startswith("backend/") and "::" in i]
    assert len(set(ids)) == len(ids) and f"{len(ids)} tests collected" in result
    print(folder, len(ids), "unique IDs")
    return set(ids)


a, b = collect("base"), collect("head")
assert not a - b and b - a == expected and len(b) == 2326
print("only additions", *sorted(b-a), sep="\n")
print(run("head", "scripts.check_readme_claims").strip())
files = [f"backend/tests/test_{module}.py" for module in ("lease_clock","worker_supervision","parallel_accounting")]
run("head", "pytest", *files, "-k", "postgres", "-q", "-p", "no:cacheprovider", "--junitxml=../skips.xml")
rows = list(ET.parse("skips.xml").iter("testcase"))
pg = set()
for c in rows:
    node = c.get("classname").replace(".", "/") + ".py::" + c.get("name")
    assert c.find("skipped") is not None and "RELAY_TEST_POSTGRES_URL is not set" in c.find("skipped").get("message")
    pg.add(node)
assert len(rows) == len(pg) == 21 and pg <= b
print("without PostgreSQL URL", len(pg), "skipped", len(pg-a), "new")
print(*sorted(pg), sep="\n")
