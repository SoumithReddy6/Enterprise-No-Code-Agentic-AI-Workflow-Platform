"""Compare the outcome of each case between the seed runs. Usage: compare.py RAW OUT (RAW has seed-*.xml and seed-*.txt)."""
import os, pathlib, sys, xml.etree.ElementTree as ET

RAW, OUT = map(pathlib.Path, sys.argv[1:3])


def clean(text):
    for path, name in ((str(RAW.parent), '<scratch>'), (os.getcwd(), '<repo>'), (os.path.expanduser('~'), '<home>')):
        text = text.replace(path, name)
    return text


def read(path):
    found = {}
    for case in ET.parse(path).getroot().iter('testcase'):
        name, skip = f'{case.get("classname")}::{case.get("name")}', case.find('skipped')
        assert name not in found, name
        bad = case.find('failure') is not None or case.find('error') is not None
        found[name] = 'failed' if bad else 'passed' if skip is None else 'xfailed' if 'xfail' in (skip.get('type') or '') else 'skipped'
    return found


base, lines = read(RAW / 'seed-0.xml'), []
for run in ('seed-0', 'seed-1', 'seed-2', 'seed-3', 'seed-4', 'seed-0-no-postgres'):
    got = read(RAW / f'{run}.xml')
    other = [name for name in base.keys() | got.keys() if base.get(name) != got.get(name)]
    counts = ', '.join(f'{list(got.values()).count(s)} {s}' for s in ('passed', 'xfailed', 'skipped', 'failed'))
    note = f'; all of them skipped: {all(got.get(name) == "skipped" for name in other)}' if other else ''
    lines.append(f'{run}: {len(got)} cases: {counts}; other outcome than seed 0: {len(other)}{note}')
    (OUT / f'{run}.txt').write_text(clean((RAW / f'{run}.txt').read_text()))
lines.append('xfailed: ' + ', '.join(sorted(name for name, s in base.items() if s == 'xfailed')))
(OUT / 'order.txt').write_text((RAW / 'order.txt').read_text())
(OUT / 'compare.txt').write_text('\n'.join(lines) + '\n')
print('\n'.join(lines))
