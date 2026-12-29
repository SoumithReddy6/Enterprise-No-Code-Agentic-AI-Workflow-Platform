"""Each case of this run at seed 0 against the saved outcomes of the third W07 fix (30a592a).

    python compare.py <junit xml of this run> <review-fix-3>/suite/per-test-outcomes.tsv
"""
import collections, csv, json, sys
import xml.etree.ElementTree as ET

new, seen = {}, collections.Counter()
for case in ET.parse(sys.argv[1]).iter("testcase"):
    state = "passed"
    for child in case:
        if child.tag in ("failure", "error"): state = child.tag
        elif child.tag == "skipped": state = "xfailed" if child.get("type") == "pytest.xfail" else "skipped"
    name = json.dumps(f"{case.get('classname')}::{case.get('name')}")[1:-1]
    seen[name] += 1
    new[name if seen[name] == 1 else f"{name}#{seen[name]}"] = state
with open(sys.argv[2]) as file:
    old = {r["test"]: r["seed0"] for r in csv.DictReader(file, delimiter="\t", quoting=csv.QUOTE_NONE)}
same = [k for k in old.keys() & new.keys() if old[k] == new[k]]
print("30a592a, saved:", len(old), dict(collections.Counter(old.values())))
print("this change   :", len(new), dict(collections.Counter(new.values())))
print("same outcome:", len(same), "| added:", len(new.keys() - old.keys()), "| removed:", len(old.keys() - new.keys()))
ok = len(same) == len(old) == len(new) > 0
print("result:", "pass" if ok else "FAIL")
sys.exit(not ok)
