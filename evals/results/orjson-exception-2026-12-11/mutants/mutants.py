"""pip-audit gate mutants. Each mutant is one exact text replacement in scripts/pip_audit_gate.py,
applied to a fresh scratch copy of a throwaway repository that holds 47fad6e plus this change.
M00 changes nothing and must pass every test. The oracle is backend/tests/test_pip_audit_gate.py
(the only test that imports the gate). A run that selects no test stops, and every planned test
must be among the results: a kill is real only when that test ran.

Usage: python mutants.py <git repo of the change> <out dir> [ids...]
"""
import json
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

GATE = 'scripts/pip_audit_gate.py'
T = 'test_pip_audit_gate.py::'
MAL = T + 'test_malformed_exceptions_file_fails'
BAD = T + 'test_untrusted_pip_audit_result_fails'
MUTANTS = {
    'M00': (None, None, []),
    # Ignore the expiry check.
    'M01': ("        if today > exception['expires']:", '        if False:',
            [T + 'test_expired_exception_fails', T + 'test_main_uses_the_injected_date']),
    # Expire one day early.
    'M02': ("        if today > exception['expires']:", "        if today >= exception['expires']:",
            [T + 'test_exception_holds_on_its_expiry_day']),
    # Accept an unlisted id.
    'M03': ("            failures.append(f'Unaccepted advisory {where}.')\n            continue", '            continue',
            [T + 'test_unlisted_finding_fails', T + 'test_finding_with_no_exceptions_at_all_fails']),
    # Ignore all findings.
    'M04': ('    for package, version, vuln in findings:', '    for package, version, vuln in []:',
            [T + 'test_unlisted_finding_fails', T + 'test_finding_with_no_exceptions_at_all_fails']),
    # Match the id only, not the package.
    'M05': ("e['id'] == vuln['id'] and e['package'] == package", "e['id'] == vuln['id']",
            [T + 'test_same_id_in_another_package_is_not_accepted']),
    # Ignore stale entries.
    'M06': ('    for vuln_id in stale:', '    for vuln_id in []:',
            [T + 'test_entry_whose_finding_is_gone_is_stale_and_fails']),
    # Ignore a published fix.
    'M07': ("        if vuln['fix_versions']:", '        if False:',
            [T + 'test_published_fix_fails_and_asks_for_the_upgrade']),
    # Blanket ignore: accept any id text.
    'M08': ("ADVISORY_ID = re.compile(r'^(PYSEC-\\d{4}-\\d+|GHSA-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4})$')",
            "ADVISORY_ID = re.compile(r'.*')",
            [MAL + '[wildcard id]', MAL + '[prefix id]', MAL + '[empty id]']),
    # Trust any pip-audit exit status.
    'M09': ('    if not problems and not ((status == 0 and not findings) or (status == 1 and findings)):',
            '    if False:',
            [BAD + '[exit 0 with a finding]', BAD + '[exit 1 with no finding]', BAD + '[exit 2]']),
    # Do not report a malformed file.
    'M10': ("    failures = [f'Malformed exceptions file: {p}.' for p in file_problems]", '    failures = []',
            [MAL + '[not json]', MAL + '[duplicate id]', MAL + '[bad expiry]']),
    # Allow unknown keys in an entry.
    'M11': ('        if set(item) != FIELDS:', '        if not FIELDS <= set(item):',
            [MAL + '[unknown field]']),
    # Allow a review date in the future.
    'M12': ('        if reviewed and reviewed > today_date:', '        if False:',
            [MAL + '[reviewed in the future]']),
    # Pass an ignore flag to pip-audit.
    'M13': ("'--progress-spinner', 'off']", "'--progress-spinner', 'off', '--ignore-vuln', 'PYSEC-2026-4403']",
            [T + 'test_main_runs_pip_audit_once_without_any_ignore_flag']),
    # Report a skipped dependency as nothing.
    'M14': ("            skipped.append(f'{dep[\"name\"]}: {dep[\"skip_reason\"]}')", '            pass',
            [T + 'test_skipped_dependency_is_reported_not_hidden']),
}


def oracle(copy, out):
    xml = out / 'junit.xml'
    r = subprocess.run([sys.executable, '-m', 'pytest', 'backend/tests/test_pip_audit_gate.py', '-q',
                        '-p', 'no:cacheprovider', f'--junitxml={xml}'],
                       cwd=copy, capture_output=True, text=True, timeout=600)
    (out / 'pytest.txt').write_text(r.stdout + r.stderr)
    results = {}
    if xml.exists():
        for case in ET.parse(xml).getroot().iter('testcase'):
            name = f"{case.get('classname').split('.')[-1]}.py::{case.get('name')}"
            bad = case.find('failure') is not None or case.find('error') is not None
            results[name] = 'failed' if bad else 'passed'
    if not results:
        raise SystemExit(f'{out.name}: the oracle selected no test')
    return results


def run(mid, repo, root):
    old, new, planned = MUTANTS[mid]
    copy = Path(tempfile.mkdtemp(prefix=f'gate-{mid}-', dir=root))
    out = root / 'results' / mid
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(f'git -C "{repo}" archive HEAD | tar -x -C "{copy}"', shell=True, check=True)
    if old is not None:
        text = (copy / GATE).read_text()
        if text.count(old) != 1:
            raise SystemExit(f'{mid}: the mutation point occurs {text.count(old)} times')
        (copy / GATE).write_text(text.replace(old, new))
    results = oracle(copy, out)
    for p in planned:
        if p not in results:
            raise SystemExit(f'{mid}: the planned test {p} did not run')
    failed = sorted(k for k, v in results.items() if v == 'failed')
    planned_hit = [p for p in planned if results[p] == 'failed']
    killed = (not failed) if mid == 'M00' else bool(failed)
    result = {'id': mid, 'planned': planned, 'planned_hit': planned_hit, 'every_planned_killed': planned_hit == planned,
              'failed': failed, 'killed': killed, 'ran': len(results)}
    (out / 'result.json').write_text(json.dumps(result, indent=1) + '\n')
    shutil.rmtree(copy)  # A path this run created with mkdtemp.
    label = 'control passes' if mid == 'M00' and killed else ('killed' if killed else 'SURVIVED')
    print(mid, label, f'ran={len(results)}', f'planned_hit={len(planned_hit)}/{len(planned)}', flush=True)
    return result


if __name__ == '__main__':
    repo, root = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    ids = sys.argv[3:] or list(MUTANTS)
    results = [run(m, repo, root) for m in ids]
    (root / 'summary.json').write_text(json.dumps({r['id']: {
        'control_passes' if r['id'] == 'M00' else 'killed': r['killed'],
        'every_planned_killed': r['every_planned_killed'], 'planned_hit': r['planned_hit'],
        'failed': r['failed'], 'ran': r['ran']} for r in results}, indent=1) + '\n')
