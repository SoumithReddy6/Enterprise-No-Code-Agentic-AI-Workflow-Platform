"""Summarize the scratch probes without recording machine or connection data."""

from pathlib import Path
import sys
import xml.etree.ElementTree as ET

for stem in sys.argv[1:]:
    print(stem)
    cases = list(ET.parse(stem + "-extra.xml").iter("testcase"))
    seen = set()
    for c in cases:
        assert c.get("name") not in seen and c.find("skipped") is None and c.find("error") is None
        seen.add(c.get("name"))
        print(c.get("name"), "failed" if c.find("failure") is not None else "passed")
        for line in (c.findtext("system-out") or "").splitlines():
            if line.startswith(
                (
                    "page memory_entries",
                    "saved frames",
                    "repeat ",
                    "query ",
                    "lost ack",
                    "transient retry",
                    "resumes ",
                    "rollback and retry",
                    "loop ",
                    "two approvals",
                )
            ):
                print("  ", line)
    print("count", len(cases), "failed", sum(c.find("failure") is not None for c in cases))
