"""Per-test outcomes of the second fix at each seed against the saved outcomes of e2e5810.

    python compare_seeds.py <directory with new-N.xml> <review-fix per-test-outcomes.tsv> <output directory>

e2e5810 has the saved runs of the first fix (../../review-fix/suite/per-test-outcomes.tsv); its suite was not
run again. Writes per-test-outcomes.tsv and summary.json. Exit 1 when an outcome is not passed or xfailed, when
it differs from e2e5810 or between seeds, when a test is missing, or when an added test did not pass or is
not in one of the three changed test files.
"""
import collections, csv, json, sys
import xml.etree.ElementTree as ET
from pathlib import Path

FILES = {f'backend.tests.test_{name}' for name in ('claim_rules', 'worker_supervision', 'schema_migrations')}


def outcomes(path):
    """{test id: outcome}; a repeated id gets the suffix #2, #3, ... so that no case is hidden."""
    found, seen = {}, collections.Counter()
    for case in ET.parse(path).iter('testcase'):
        state = 'passed'
        for child in case:
            if child.tag == 'failure': state = 'failed'
            elif child.tag == 'error': state = 'error'
            elif child.tag == 'skipped': state = 'xfailed' if child.get('type') == 'pytest.xfail' else 'skipped'
        name = json.dumps(f"{case.get('classname')}::{case.get('name')}")[1:-1]
        seen[name] += 1
        found[name if seen[name] == 1 else f'{name}#{seen[name]}'] = state
    return found


suite, saved, out = map(Path, sys.argv[1:4])
out.mkdir(parents=True, exist_ok=True)
rows = list(csv.DictReader(saved.open(), delimiter='\t', quoting=csv.QUOTE_NONE))
summary, ok, runs = {}, True, {}
for seed in range(5):
    a = {row['test']: row[f'seed{seed}'] for row in rows if row[f'seed{seed}'] != '-'}
    b = runs[seed] = outcomes(suite / f'new-{seed}.xml')
    changed = {k: [a[k], b[k]] for k in sorted(a.keys() & b.keys()) if a[k] != b[k]}
    added, removed = {k: b[k] for k in sorted(b.keys() - a.keys())}, sorted(a.keys() - b.keys())
    bad = sorted(k for k, v in b.items() if v not in ('passed', 'xfailed'))
    ok &= bool(a) and not bad and not changed and not removed and set(added.values()) == {'passed'} and {k.split('::')[0] for k in added} <= FILES
    summary[f'seed {seed}'] = {'e2e5810': {'tests': len(a), **collections.Counter(a.values())}, 'fix': {'tests': len(b), **collections.Counter(b.values())},
                               'same outcome': len(a.keys() & b.keys()) - len(changed), 'neither passed nor xfailed': bad, 'changed': changed, 'removed': removed,
                               'added': len(added), 'added by file': dict(collections.Counter(k.split('::')[0] for k in added))}
unstable = sorted(k for k in runs[0] if len({runs[s].get(k) for s in range(5)}) > 1)
summary['tests that differ between seeds'] = unstable
summary['result'] = 'pass' if ok and not unstable else 'FAIL'
(out / 'summary.json').write_text(json.dumps(summary, indent=1) + '\n')
names = sorted(set().union(*runs.values()))
(out / 'per-test-outcomes.tsv').write_text('\n'.join(['\t'.join(['test', *(f'seed{s}' for s in range(5))]), *('\t'.join([n, *(runs[s].get(n, '-') for s in range(5))]) for n in names)]) + '\n')
print(json.dumps(summary, indent=1))
sys.exit(0 if summary['result'] == 'pass' else 1)
