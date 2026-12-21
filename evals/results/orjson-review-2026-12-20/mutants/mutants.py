"""Mutants for the orjson removal (2026-12-20). Run in a throwaway repo: git archive of the base plus the changed files.
Oracle: backend/tests/test_pip_audit_gate.py via JUnit XML. M00 is a no-change control; the run fails when no test ran
and when a planned test is missing from the results."""
import json, pathlib, shutil, subprocess, sys, xml.etree.ElementTree as ET
SRC, WORK, PY = map(pathlib.Path, sys.argv[1:4])
OLD_ENTRIES = json.loads(pathlib.Path(sys.argv[4]).read_text())['exceptions']
T = 'backend/tests/test_pip_audit_gate.py::'
def readd_orjson(root):
    p = root / 'backend/requirements.txt'; p.write_text(p.read_text().replace('meteorjson==3.13.0\n', 'meteorjson==3.13.0\norjson==3.12.0\n'))
def restore_entries(root):
    p = root / 'backend/audit-exceptions.json'; d = json.loads(p.read_text()); d['exceptions'] = OLD_ENTRIES; p.write_text(json.dumps(d, indent=2))
def old_sdk_pins(root):
    p = root / 'backend/requirements.txt'; t = p.read_text().replace('langgraph-sdk==0.4.16', 'langgraph-sdk==0.4.6').replace('langsmith==0.16.11\nmeteorjson==3.13.0', 'langsmith==0.12.2\norjson==3.12.0'); p.write_text(t)
def comment_out_orjson(root):  # control for the comment rule: a commented orjson line must not fail
    p = root / 'backend/requirements.txt'; p.write_text(p.read_text() + '# orjson==3.12.0 (removed 2026-12-20)\n')
MUTANTS = [('M00', None, []), ('M01', readd_orjson, ['test_backend_requirements_do_not_pin_orjson']),
           ('M02', restore_entries, ['test_live_exceptions_file_holds_no_exception']),
           ('M03', old_sdk_pins, ['test_backend_requirements_do_not_pin_orjson']),
           ('M04', comment_out_orjson, [])]
out = {}
for mid, fn, planned in MUTANTS:
    root = WORK / mid
    if root.exists(): shutil.rmtree(root)
    shutil.copytree(SRC, root)
    subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
    if fn: fn(root)
    subprocess.run(['git', 'add', '-A'], cwd=root, check=True)
    subprocess.run(['git', '-c', 'user.email=m@x', '-c', 'user.name=m', 'commit', '-qm', mid], cwd=root, check=True)
    xml = root / 'junit.xml'
    subprocess.run([str(PY), '-m', 'pytest', 'backend/tests/test_pip_audit_gate.py', '-q', f'--junitxml={xml}'], cwd=root, capture_output=True)
    cases = ET.parse(xml).getroot().iter('testcase')
    res = {c.get('name'): ('failed' if c.find('failure') is not None or c.find('error') is not None else 'passed') for c in cases}
    if not res: sys.exit(f'{mid}: no test ran')
    missing = [p for p in planned if p not in res]
    if missing: sys.exit(f'{mid}: planned tests missing {missing}')
    failed = sorted(k for k, v in res.items() if v == 'failed')
    killed_by_planned = all(res[p] == 'failed' for p in planned)
    out[mid] = {'ran': len(res), 'failed': failed, 'planned': planned,
                'verdict': ('passes' if not failed else 'FAILS') if not planned else ('killed' if killed_by_planned else 'SURVIVED')}
    print(mid, out[mid])
(WORK / 'summary.json').write_text(json.dumps(out, indent=2))
bad = [m for m, r in out.items() if (not r['planned'] and r['failed']) or (r['planned'] and r['verdict'] != 'killed')]
sys.exit(f'bad: {bad}' if bad else 0)
