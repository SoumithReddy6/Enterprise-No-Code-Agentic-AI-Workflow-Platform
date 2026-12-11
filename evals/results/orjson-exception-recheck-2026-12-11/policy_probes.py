"""Probe the archived gate with synthetic adversarial JSON; no network."""
import importlib.util
import json
from pathlib import Path
import sys

OUT = Path(__file__).resolve().parent
HEAD = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(json.loads((OUT / 'locations.json').read_text())['scratch']) / 'head'
sys.path.insert(0, str(HEAD))
from scripts import pip_audit_gate as gate

if __name__ == '__main__':
    policy = (HEAD / 'backend/audit-exceptions.json').read_text()
    ids = [f'PYSEC-2026-{i}' for i in range(4403, 4407)]
    baseline = {'dependencies': [{'name': 'orjson', 'version': '3.12.0', 'vulns': [{'id': i, 'fix_versions': [], 'aliases': []} for i in ids]}], 'fixes': []}
    rows = []
    def check(name, doc, exceptions=policy, today='2026-12-11', status=1):
        text = doc if isinstance(doc, str) else json.dumps(doc)
        result = gate.evaluate(text, status, exceptions, today)
        row = {'case': name, 'ok': result.ok, 'failures': result.failures, 'accepted': [a['id'] for a in result.accepted], 'skipped': result.skipped}
        rows.append(row)
        (OUT / (name + '-report.json')).write_text(text)
        (OUT / (name + '-exceptions.json')).write_text(exceptions)
        print(json.dumps(row), flush=True)
    check('control-four', baseline)
    check('no-report', '')
    check('expired-control', baseline, today='2026-12-26')
    check('expiry-day-control', baseline, today='2026-12-25')
    duplicate = policy.replace('"expires": "2026-12-25"', '"expires": "2026-12-25", "expires": "2099-12-25"')
    check('duplicate-expiry', baseline, duplicate, today='2026-12-26')
    doc = json.loads(json.dumps(baseline))
    doc['dependencies'].append({'name': 'unreviewed-package', 'version': '1.0.0', 'vulns': [{'id': 'GHSA-aaaa-bbbb-cccc', 'fix_versions': ['1.0.1']}], 'skip_reason': None})
    check('skip-hides-unlisted', doc)
    text = json.dumps(baseline).replace('"fix_versions": []', '"fix_versions": ["3.14.0"], "fix_versions": []')
    check('duplicate-fix', text)
    doc = json.loads(json.dumps(baseline))
    doc['dependencies'].append({'name':'orjson','version':'3.12.0','vulns':[{'id':ids[0],'fix_versions':['3.14.0']}]})
    check('separate-fixed-control', doc)
    check('unlisted-control', {'dependencies': baseline['dependencies'] + [{'name': 'unreviewed-package', 'version': '1.0.0', 'vulns': [{'id': 'GHSA-aaaa-bbbb-cccc', 'fix_versions': []}]}]})
    (OUT / 'policy-probes.json').write_text(json.dumps(rows, indent=2))
