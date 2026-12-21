"""Mutants for the orjson removal (2026-12-20), with the review R1 and R2 fixes.

Usage: python mutants.py SRC WORK PYTHON OLD_EXCEPTIONS_JSON
  SRC     a `git archive` of the commit under test (plus the changed files)
  WORK    an empty scratch directory; each mutant gets its own throwaway git repository there
  PYTHON  the interpreter that runs pytest (the scratch venv with the new pins, no orjson)
  OLD_EXCEPTIONS_JSON  backend/audit-exceptions.json from the parent (the four orjson entries)

Oracle: backend/tests/test_pip_audit_gate.py, read from JUnit XML and from the pytest exit code.
A run is valid only when (review R1, docs/reviews/orjson-review-2026-12-20-review.md):
  - JUnit holds exactly EXPECTED_CASES cases, none repeated, missing or unexpected: the full case
    IDs must equal the IDs collected from the unmutated tree;
  - no case is skipped or errored, in a control or in a mutant;
  - a control exits 0 with every case passed;
  - a mutant exits 1, and the cases that failed are exactly its planned tests.
Any violation is recorded, and the driver exits non-zero at the end.

Case identity (docs/reviews/orjson-review-2026-12-20-recheck.md): every comparison uses the full
pytest node ID, `path/to/module.py::Class::name[param]`. junit_id() maps a JUnit classname and name to
that form. Before the mutants, the driver runs the unmutated tree once and requires the collected IDs
and the mapped JUnit IDs to be equal; it writes both lists to WORK/case-ids.json.
"""
import json
import pathlib
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

EXPECTED_CASES = 55
TEST_FILE = 'backend/tests/test_pip_audit_gate.py'
TEST_MODULE = TEST_FILE.removesuffix('.py').replace('/', '.')

SRC, WORK, PY, OLD_EXCEPTIONS = (pathlib.Path(a) for a in sys.argv[1:5])
OLD_ENTRIES = json.loads(OLD_EXCEPTIONS.read_text())['exceptions']
REQ = 'backend/requirements.txt'


def case(name):
    """The full node ID of a module-level test in TEST_FILE."""
    return f'{TEST_FILE}::{name}'


def edit(root, path, old, new):
    p = root / path
    text = p.read_text()
    if old not in text:
        raise SystemExit(f'mutation anchor not found in {path}: {old!r}')
    p.write_text(text.replace(old, new, 1))


def readd_orjson_pin(root):            # M01: the exact old direct pin
    edit(root, REQ, 'meteorjson==3.13.0\n', 'meteorjson==3.13.0\norjson==3.12.0\n')


def restore_entries(root):             # M02: the four reviewed entries back in the live file
    p = root / 'backend/audit-exceptions.json'
    doc = json.loads(p.read_text())
    doc['exceptions'] = OLD_ENTRIES
    p.write_text(json.dumps(doc, indent=2))


def commented_orjson(root):            # M04 control: a comment naming orjson is not a requirement
    (root / REQ).write_text((root / REQ).read_text() + '# orjson==3.12.0 (removed 2026-12-20)\n')


def orjson_range(root):                # M05 (R2): a nonexact direct orjson requirement
    (root / REQ).write_text((root / REQ).read_text() + 'orjson>=3.12.0\n')


def old_upstream_pins(root):           # M06 (R2): old langsmith/langgraph-sdk pins only, no orjson line
    edit(root, REQ, 'langsmith==0.16.11\n', 'langsmith==0.12.2\n')
    edit(root, REQ, 'langgraph-sdk==0.4.16\n', 'langgraph-sdk==0.4.6\n')


def fake_orjson_module(root):          # M07 (R2): an importable orjson module, no distribution
    (root / 'orjson.py').write_text('"""mutant M07"""\n')


def fake_orjson_distribution(root):    # M08 (R2): an orjson distribution record, no module
    info = root / 'orjson-3.12.0.dist-info'
    info.mkdir()
    (info / 'METADATA').write_text('Metadata-Version: 2.1\nName: orjson\nVersion: 3.12.0\n')


PIN_TEST = case('test_backend_requirements_do_not_pin_orjson')
LIVE_TEST = case('test_live_exceptions_file_holds_no_exception')
UPSTREAM_TEST = case('test_langsmith_and_langgraph_sdk_pins_are_releases_without_orjson')
ENV_TEST = case('test_installed_environment_has_no_orjson')
# (id, mutation, planned failing tests); an empty plan makes the row a control.
# M03 of 5fb020f (old upstream pins plus the old direct pin) is dropped: its direct pin is M01 and
# its upstream pins alone are M06.
MUTANTS = [
    ('M00', None, []),
    ('M01', readd_orjson_pin, [PIN_TEST]),
    ('M02', restore_entries, [LIVE_TEST]),
    ('M04', commented_orjson, []),
    ('M05', orjson_range, [PIN_TEST]),
    ('M06', old_upstream_pins, [UPSTREAM_TEST]),
    ('M07', fake_orjson_module, [ENV_TEST]),
    ('M08', fake_orjson_distribution, [ENV_TEST]),
]


def junit_id(classname, name):
    """The node ID for a JUnit classname (`pkg.module[.Class...]`) and name (`test[param]`).

    A classname outside TEST_MODULE keeps its raw form, so it can never equal an expected ID.
    """
    if classname == TEST_MODULE:
        return f'{TEST_FILE}::{name}'
    if classname and classname.startswith(TEST_MODULE + '.'):
        classes = classname[len(TEST_MODULE) + 1:].split('.')
        return '::'.join([TEST_FILE, *classes, name])
    return f'unmapped:{classname}::{name}'


def junit_cases(xml_path):
    """[(full node ID, status)] with status one of passed, failed, error, skipped."""
    cases = []
    for element in ET.parse(xml_path).getroot().iter('testcase'):
        name = junit_id(element.get('classname'), element.get('name'))
        if element.find('error') is not None:
            status = 'error'
        elif element.find('failure') is not None:
            status = 'failed'
        elif element.find('skipped') is not None:
            status = 'skipped'
        else:
            status = 'passed'
        cases.append((name, status))
    return cases


def prepare(mid, fn):
    root = WORK / mid
    if root.exists():
        shutil.rmtree(root)
    shutil.copytree(SRC, root)
    subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
    if fn:
        fn(root)
    subprocess.run(['git', 'add', '-A'], cwd=root, check=True)
    subprocess.run(['git', '-c', 'user.email=m@x', '-c', 'user.name=m', 'commit', '-qm', mid], cwd=root, check=True)
    return root


def collect_ids(root):
    """(exit code, full node IDs) from pytest --collect-only."""
    done = subprocess.run([str(PY), '-m', 'pytest', TEST_FILE, '-q', '--collect-only', '-p', 'no:cacheprovider'],
                          cwd=root, capture_output=True, text=True)
    return done.returncode, [line for line in done.stdout.splitlines() if line.startswith(TEST_FILE + '::')]


def unmutated_junit_ids(root):
    """(exit code, full node IDs) mapped from the JUnit report of a normal run."""
    xml = root / 'junit.xml'
    done = subprocess.run([str(PY), '-m', 'pytest', TEST_FILE, '-q', '-p', 'no:cacheprovider', f'--junitxml={xml}'],
                          cwd=root, capture_output=True, text=True)
    return done.returncode, [name for name, _ in junit_cases(xml)] if xml.exists() else []


def run(mid, fn, planned, expected_ids):
    root = prepare(mid, fn)
    xml = root / 'junit.xml'
    done = subprocess.run([str(PY), '-m', 'pytest', TEST_FILE, '-q', '-p', 'no:cacheprovider', f'--junitxml={xml}'],
                          cwd=root, capture_output=True, text=True)
    (WORK / f'{mid}.pytest.txt').write_text(done.stdout + done.stderr)
    problems = []
    cases = junit_cases(xml) if xml.exists() else []
    if not xml.exists():
        problems.append('no JUnit report')
    names = [name for name, _ in cases]
    repeated = sorted({n for n in names if names.count(n) > 1})
    missing = sorted(set(expected_ids) - set(names))
    unexpected = sorted(set(names) - set(expected_ids))
    if not cases:
        problems.append('no test ran')
    if len(cases) != EXPECTED_CASES:
        problems.append(f'{len(cases)} cases, expected exactly {EXPECTED_CASES}')
    if repeated:
        problems.append(f'repeated cases {repeated}')
    if missing:
        problems.append(f'missing cases {missing}')
    if unexpected:
        problems.append(f'unexpected cases {unexpected}')
    by_status = {}
    for name, status in cases:
        by_status.setdefault(status, []).append(name)
    for bad in ('skipped', 'error'):
        if by_status.get(bad):
            problems.append(f'{bad} cases {sorted(by_status[bad])}')
    failed = sorted(by_status.get('failed', []))
    missing_planned = [p for p in planned if p not in names]
    if missing_planned:
        problems.append(f'planned tests not in the results {missing_planned}')
    if planned:
        if done.returncode != 1:
            problems.append(f'pytest exit {done.returncode}, expected 1 for a mutant')
        if failed != sorted(planned):
            problems.append(f'failed {failed}, expected exactly the planned {sorted(planned)}')
    else:
        if done.returncode != 0:
            problems.append(f'pytest exit {done.returncode}, expected 0 for a control')
        if failed:
            problems.append(f'control failed {failed}')
    if planned:
        verdict = 'killed' if not problems else 'INVALID'
    else:
        verdict = 'passes' if not problems else 'INVALID'
    row = {'exit': done.returncode, 'cases': len(cases), 'passed': len(by_status.get('passed', [])),
           'failed': failed, 'skipped': len(by_status.get('skipped', [])), 'error': len(by_status.get('error', [])),
           'planned': planned, 'verdict': verdict, 'problems': problems}
    print(mid, json.dumps(row))
    return row


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    base = prepare('collect', None)
    code, expected_ids = collect_ids(base)
    junit_code, junit_ids = unmutated_junit_ids(base)
    same = sorted(expected_ids) == sorted(junit_ids)
    (WORK / 'case-ids.json').write_text(json.dumps(
        {'equal': same, 'collected': sorted(expected_ids), 'junit': sorted(junit_ids)}, indent=2))
    print(f'case IDs on the unmutated tree: {len(expected_ids)} collected, {len(junit_ids)} in JUnit, equal: {same}')
    out = {'expected_cases': EXPECTED_CASES, 'collected': len(expected_ids), 'junit_ids_equal_collected': same}
    fatal = []
    if code != 0 or len(expected_ids) != EXPECTED_CASES or len(set(expected_ids)) != len(expected_ids):
        fatal.append(f'collection: exit {code}, {len(expected_ids)} IDs ({len(set(expected_ids))} distinct), '
                     f'expected {EXPECTED_CASES}')
    if junit_code != 0 or not same:
        fatal.append(f'unmutated run: exit {junit_code}, JUnit IDs equal to collected IDs: {same}')
    rows = {mid: run(mid, fn, planned, expected_ids) for mid, fn, planned in MUTANTS}
    out['rows'] = rows
    invalid = [mid for mid, row in rows.items() if row['verdict'] == 'INVALID']
    out['fatal'] = fatal
    out['invalid'] = invalid
    (WORK / 'summary.json').write_text(json.dumps(out, indent=2))
    if fatal or invalid:
        print('DRIVER FAILED:', fatal, invalid)
        sys.exit(1)
    kills = sum(1 for row in rows.values() if row['planned'])
    print(f'OK: {kills} of {kills} mutants killed by exactly their planned tests; '
          f'{len(rows) - kills} controls pass; {EXPECTED_CASES} cases in every run')


if __name__ == '__main__':
    main()
