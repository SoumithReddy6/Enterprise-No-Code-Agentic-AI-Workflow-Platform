"""Total the serial runs and save them as evidence."""
import json, os, re, sys, xml.etree.ElementTree as ET
S, E, repo = sys.argv[1], sys.argv[2], os.getcwd()
def clean(t):
    for a, b in ((S, '<scratch>'), (repo, '<repo>'), (os.path.expanduser('~'), '<home>')): t = t.replace(a, b)
    return re.sub(r'(\.\./)+[^\n]*?Agentic AI', '<repo>', re.sub(r'(\.\./)+<repo>', '<repo>', t)).replace('../<home>', '<home>')
def read(x):
    out = {}
    for c in ET.parse(x).getroot().iter('testcase'):
        k = c.get('classname') + '::' + c.get('name'); sk = c.find('skipped'); assert k not in out, k
        out[k] = 'failed' if c.find('failure') is not None or c.find('error') is not None else 'xfailed' if sk is not None and 'xfail' in (sk.get('type') or '') else 'skipped' if sk is not None else 'passed'
    return out
count = lambda r: {s: list(r.values()).count(s) for s in ('passed', 'xfailed', 'skipped', 'failed')}
base = read(f'{S}/suite/seed0.xml'); lines = [f'seed 0: {len(base)} cases, {count(base)}']
for n in ('seed-1', 'seed-2', 'seed-3', 'seed-4', 'seed-0-no-postgres'):
    got = read(f'{S}/serial/{n}.xml'); diff = [k for k in base.keys() | got.keys() if base.get(k) != got.get(k)]
    lines.append(f'{n}: {len(got)} cases, {count(got)}; cases added or removed: {len(base.keys() ^ got.keys())}; other outcome than seed 0: {len(diff)}' + (f', all of them skipped [postgres] cases: {all(got[k] == "skipped" and "postgres" in k for k in diff)}' if diff else ''))
    open(f'{E}/suite/{n}.txt', 'w').write(clean(open(f'{S}/serial/{n}.txt').read()))
open(f'{E}/suite/compare.txt', 'w').write('\n'.join(lines) + '\n'); print('\n'.join(lines))
open(f'{E}/suite/serial-order.txt', 'w').write(open(f'{S}/serial/order.txt').read())
for n in ('request-enforcement', 'check-postgres'): open(f'{E}/storage/{n}.txt', 'w').write(clean(''.join(l for l in open(f'{S}/serial/{n}.txt') if not l.startswith('{'))))
rows = [l for x in 'ab' for l in open(f'{S}/serial/checks-{x}.txt') if l.startswith('{"name"')]
open(f'{E}/storage/checks.txt', 'w').write(''.join(rows)); print(len(rows), 'checks,', sum(json.loads(l)['passed'] for l in rows), 'passed')
for x in 'ab': r = json.load(open(f'{S}/serial/checks-{x}/report.json')); print(x, r['passed'], r['source_files_changed'])
