"""pip-audit gate mutants for the review fixes R1 and R2 (docs/reviews/orjson-exception-review-2026-12-11.md).
Same harness as ../mutants/mutants.py. Each mutant is one exact text replacement in scripts/pip_audit_gate.py,
applied to a fresh scratch copy of a throwaway repository that holds 9a16c95 plus the R1/R2 fix.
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
S = T + 'test_record_with_an_invalid_skip_reason_is_malformed'
N = T + 'test_name_only_skipped_record_needs_a_nonempty_text_reason'
MUTANTS = {
    'M00': (None, None, []),
    # R1: plain json.loads for the exceptions file.
    'M15': ("        doc = _loads(text)\n    except RepeatedMember as error:\n        return [], [str(error)]",
            "        doc = json.loads(text)\n    except RepeatedMember as error:\n        return [], [str(error)]",
            [T + 'test_repeated_expires_member_makes_the_file_malformed']),
    # R1: plain json.loads for the pip-audit report.
    'M16': ("        doc = _loads(text)\n    except RepeatedMember as error:\n        return [], [], [f'report has a {error}']",
            "        doc = json.loads(text)\n    except RepeatedMember as error:\n        return [], [], [f'report has a {error}']",
            [T + 'test_repeated_fix_versions_member_makes_the_report_malformed']),
    # R1: the hook keeps the last repeated member, as plain json does.
    'M17': ("        if key in doc:\n            raise RepeatedMember(f'repeated member {key!r}')\n", '',
            [T + 'test_repeated_expires_member_makes_the_file_malformed',
             T + 'test_repeated_fix_versions_member_makes_the_report_malformed']),
    # R2: no validation of a skipped record (the reviewed behavior).
    'M18': ("            if set(dep) != {'name', 'skip_reason'} or not _is_text(dep['skip_reason']):", '            if False:',
            [S + '[None]', S + '[]', T + 'test_skip_reason_beside_version_and_vulns_is_malformed']),
    # R2: check the keys only, not the reason.
    'M19': ("            if set(dep) != {'name', 'skip_reason'} or not _is_text(dep['skip_reason']):",
            "            if set(dep) != {'name', 'skip_reason'}:",
            [N + '[None]', N + '[]', N + '[ ]', N + '[5]']),
    # R2: check the reason only, not the keys.
    'M20': ("            if set(dep) != {'name', 'skip_reason'} or not _is_text(dep['skip_reason']):",
            "            if not _is_text(dep['skip_reason']):",
            [T + 'test_skip_reason_beside_version_and_vulns_is_malformed']),
    # R2: reject every skipped record, real ones included.
    'M21': ("            if set(dep) != {'name', 'skip_reason'} or not _is_text(dep['skip_reason']):", '            if True:',
            [T + 'test_valid_skipped_record_beside_an_accepted_finding_still_passes',
             T + 'test_skipped_dependency_is_reported_not_hidden']),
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
