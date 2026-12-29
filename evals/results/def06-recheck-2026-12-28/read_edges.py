"""Keep test identities, outputs and assertions without machine-specific logs."""

import xml.etree.ElementTree as ET
import sys

for stem in sys.argv[1:]:
    report = ET.parse(stem + "-edges.xml")
    cases = list(report.iter("testcase"))
    print(stem, "cases", len(cases), "failed", sum(c.find("failure") is not None for c in cases))
    for case in cases:
        assert case.find("error") is None and case.find("skipped") is None
        print(case.get("name"), "failed" if case.find("failure") is not None else "passed")
        for line in (case.findtext("system-out") or "").splitlines():
            if line.startswith("RESULT "):
                print(line)
