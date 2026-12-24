"""Per-test outcomes of the parent and the new tree at each seed, from the JUnit files.

    python compare_seeds.py <directory with base-N.xml and new-N.xml> <output directory>

Writes per-test-outcomes.tsv (one row for each test; for each seed the parent and the new outcome)
and summary.json. Exit 1 when a test has an outcome other than passed or xfailed (equal failures on
both trees are not a pass), when an outcome differs between the trees or between the seeds, when a
test is lost, or when the added tests are not exactly the five new cases, both passed.
"""
import collections, json, sys
import xml.etree.ElementTree as ET
from pathlib import Path

T = 'backend.tests.test_pdf_extract::'
NEW = {f'{T}test_oversized_character_map_is_refused_before_it_is_split[{c}]' for c in ('bfchar', 'bfrange', 'bfchar-delimited')} | {
    f'{T}test_decoded_page_content_is_not_kept_after_its_page', f'{T}test_ascii85_page_content_is_decoded_in_bounded_memory'}


def outcomes(path):
    """{test id: outcome}; a repeated id gets the suffix #2, #3, ... so that no case is hidden."""
    found, seen = {}, collections.Counter()
    for case in ET.parse(path).iter('testcase'):
        state = 'passed'
        for child in case:
            if child.tag == 'failure': state = 'failed'
            elif child.tag == 'error': state = 'error'
            elif child.tag == 'skipped': state = 'xfailed' if child.get('type') == 'pytest.xfail' else 'skipped'
        name = f"{case.get('classname')}::{case.get('name')}"
        seen[name] += 1
        found[name if seen[name] == 1 else f'{name}#{seen[name]}'] = state
    return found


suite, out = map(Path, sys.argv[1:3])
out.mkdir(parents=True, exist_ok=True)
runs = {(tree, seed): outcomes(suite / f'{tree}-{seed}.xml') for seed in range(5) for tree in ('base', 'new')}
summary, ok = {}, True
for seed in range(5):
    a, b = runs['base', seed], runs['new', seed]
    changed = {k: [a[k], b[k]] for k in sorted(a.keys() & b.keys()) if a[k] != b[k]}
    added, removed = {k: b[k] for k in sorted(b.keys() - a.keys())}, sorted(a.keys() - b.keys())
    bad = {t: sorted(k for k, v in d.items() if v not in ('passed', 'xfailed')) for t, d in (('parent', a), ('new', b))}
    ok &= not bad['parent'] and not bad['new'] and not changed and not removed and set(added) == NEW and set(added.values()) == {'passed'}
    summary[f'seed {seed}'] = {
        'parent': {'tests': len(a), **collections.Counter(a.values())}, 'new': {'tests': len(b), **collections.Counter(b.values())},
        'same outcome': len(a.keys() & b.keys()) - len(changed), 'neither passed nor xfailed': bad, 'changed': changed, 'removed': removed, 'added': added}
unstable = sorted(k for k in runs['new', 0] if len({runs['new', s].get(k) for s in range(5)}) > 1)
summary['tests that differ between seeds (new tree)'] = unstable
summary['result'] = 'pass' if ok and not unstable else 'FAIL'
(out / 'summary.json').write_text(json.dumps(summary, indent=1) + '\n')
names = sorted(set().union(*runs.values()))
rows = ['\t'.join(['test', *(f'seed{s} {t}' for s in range(5) for t in ('parent', 'new'))])]
rows += ['\t'.join([json.dumps(n)[1:-1], *(runs[t, s].get(n, '-') for s in range(5) for t in ('base', 'new'))]) for n in names]
(out / 'per-test-outcomes.tsv').write_text('\n'.join(rows) + '\n')
print(json.dumps(summary, indent=1))
sys.exit(0 if summary['result'] == 'pass' else 1)
