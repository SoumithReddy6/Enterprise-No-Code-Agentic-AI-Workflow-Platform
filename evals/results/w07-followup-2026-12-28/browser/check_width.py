"""Item 3: the real test with the old and the new width rule, at three moments of the zoom, and CSS mutants.

    python check_width.py <scratch copy with the old test>/frontend <scratch copy with the new test>/frontend

Each row runs the one test "fifteen cases with long labels" in a scratch copy, one row at a time, and puts the file
back. A row counts only when exactly one test ran. A failure counts only when the "> 100" rule is the reason.
"""
import json, os, pathlib, re, subprocess, sys

OLD, NEW = (pathlib.Path(a).resolve() for a in sys.argv[1:3])
SPEC, CSS = "tests/browser/switch.spec.ts", "app/globals.css"
MEASURE = "  const measure = await card.evaluate((el) => {"
SIZE = "await page.setViewportSize({ width: 1440, height: 1000 });"
WAIT = (SPEC, MEASURE, "  await page.waitForTimeout(600);\n" + MEASURE)
SMALL = (SPEC, SIZE, SIZE.replace("1000", "900"))
LABEL = "  position: static;\n  max-width: 100%;\n"
# Another system font can be a little narrower. 9.4px in place of 10px stands for such a font.
FONT = (CSS, "  white-space: nowrap;\n  font-size: 10px;\n}\n\n/* A Repeat", "  white-space: nowrap;\n  font-size: 9.4px;\n}\n\n/* A Repeat")
def narrow(value): return (CSS, LABEL, LABEL.replace("100%", value))
ROWS = [  # name, copy, changes, expected result
    ("old rule, test as it is", OLD, [], "pass"),
    ("old rule, after the zoom", OLD, [WAIT], "pass"),
    ("old rule, after the zoom, window 900 high", OLD, [WAIT, SMALL], "fail"),
    ("old rule, after the zoom, text 6% narrower", OLD, [WAIT, FONT], "fail"),
    ("M00 new rule, no change", NEW, [], "pass"),
    ("new rule, after the zoom", NEW, [WAIT], "pass"),
    ("new rule, after the zoom, window 900 high", NEW, [WAIT, SMALL], "pass"),
    ("new rule, after the zoom, text 6% narrower", NEW, [WAIT, FONT], "pass"),
    ("M01 CSS: labels at most 60px", NEW, [narrow("60px")], "fail"),
    ("M02 CSS: labels at most 100px", NEW, [narrow("100px")], "fail"),
    ("M03 CSS: labels at most 40% of the row", NEW, [narrow("40%")], "fail"),
]
bad = 0
for name, front, changes, expected in ROWS:
    saved = {f: (front / f).read_text() for f in (SPEC, CSS)}
    texts = dict(saved)
    for file, before, after in changes:
        assert texts[file].count(before) == 1, (name, file, texts[file].count(before))
        texts[file] = texts[file].replace(before, after)
    try:
        for f, t in texts.items():
            if t != saved[f]:
                (front / f).write_text(t)
        run = subprocess.run(["npx", "--no-install", "playwright", "test", "switch.spec.ts", "-g", "fifteen cases with long labels",
                              "--reporter=json"], cwd=front, capture_output=True, text=True, env=os.environ | {"FORCE_COLOR": "0"})
    finally:
        for f, t in saved.items():
            if (front / f).read_text() != t:
                (front / f).write_text(t)
    report = json.loads(run.stdout[run.stdout.index("{\n"):])
    stats = report["stats"]
    ran = stats["expected"] + stats["unexpected"]
    results = [r for s in report["suites"] for spec in s["specs"] for t in spec["tests"] for r in t["results"]]
    errors = [e["message"] for r in results for e in r["errors"]]
    got, why = ("pass" if stats["unexpected"] == 0 else "fail"), ""
    if errors:
        rule = re.search(r"expect\(label\.(?:w|layoutWidth)\)\.toBeGreaterThan\(100\)", json.dumps(results))
        value = re.search(r"Received:\s+([\d.]+)", re.sub(r"\x1b\[[\d;]*m", "", errors[0]))
        why = f"width rule, received {value[1]}" if rule and value and len(errors) == 1 else "OTHER REASON: " + errors[0][:200]
    ok = ran == 1 and stats["skipped"] == 0 and got == expected and "OTHER" not in why
    bad += not ok
    print(f"{'ok ' if ok else 'BAD'} | {name:42} | tests {ran} | expected {expected} | got {got} | {why}", flush=True)
print("result:", "FAIL" if bad else "pass")
sys.exit(bool(bad))
