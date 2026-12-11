"""W01 mutants of scripts/check_format_is_behavior_free.py.

Each mutant is one exact text replacement, applied to a fresh scratch copy (git archive of the
commit under test, committed in a throwaway repository). M00 changes nothing and must pass. The
oracle is backend/tests/test_check_format_is_behavior_free.py with every result recorded. The
run stops when the oracle selects no test, a planned test did not run, or a mutation point does
not occur exactly once. Exit status 1 when the control fails or a mutant survives.

Results go to <out dir>, never beside this file.

    python mutants.py <git repo> <commit> <out dir> [ids...]
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = 'scripts/check_format_is_behavior_free.py'
TESTS = 'backend/tests/test_check_format_is_behavior_free.py'
T = 'test_check_format_is_behavior_free.py::'
MUTANTS = {
    'M00': (None, None, []),
    'M01': ('        elif old != new:', '        elif False:',
            [T + 'test_a_changed_constant_is_a_difference', T + 'test_cli_exits_1_and_names_the_file_on_a_difference']),
    'M02': ("            result.differences.append(f'{name}: only in the first commit')", '            pass',
            [T + 'test_added_and_deleted_python_files_are_differences']),
    'M03': ("            result.differences.append(f'{name}: only in the second commit')", '            pass',
            [T + 'test_added_and_deleted_python_files_are_differences']),
    'M04': ("if n and not n.endswith('.py')", 'if False',
            [T + 'test_a_changed_file_that_is_not_python_is_a_difference']),
    'M05': ('    except SyntaxError:\n        return None', "    except SyntaxError:\n        return ''",
            [T + 'test_a_file_that_does_not_parse_is_a_difference']),
    'M06': ('    return 1 if result.differences else 0', '    return 0',
            [T + 'test_cli_exits_1_and_names_the_file_on_a_difference']),
    'M07': ('    if not result.compared:', '    if False:',
            [T + 'test_cli_refuses_a_range_with_no_python_file']),
    'M08': ('ast.dump(ast.parse(text, filename=name))', 'ast.dump(ast.parse(text, filename=name), include_attributes=True)',
            [T + 'test_a_reformat_and_a_comment_change_are_no_difference',
             T + 'test_cli_prints_zero_differences_and_exits_0_on_a_reformat']),
}


def run(mid, repo, commit, root):
    old, new, planned = MUTANTS[mid]
    copy = Path(tempfile.mkdtemp(prefix=f'w01-{mid}-', dir=root))
    subprocess.run(f'git -C "{repo}" archive {commit} | tar -x -C "{copy}"', shell=True, check=True)
    if old is not None:
        text = (copy / SCRIPT).read_text()
        if text.count(old) != 1:
            raise SystemExit(f'{mid}: the mutation point occurs {text.count(old)} times')
        (copy / SCRIPT).write_text(text.replace(old, new))
    subprocess.run('git init -q && git add -A && git -c user.name=m -c user.email=m@local commit -qm m',
                   shell=True, cwd=copy, check=True)
    r = subprocess.run([sys.executable, '-m', 'pytest', TESTS, '-q', '-rA', '-p', 'no:cacheprovider'],
                       cwd=copy, capture_output=True, text=True, timeout=600)
    (root / f'{mid}.txt').write_text(r.stdout + r.stderr)
    results = {m.group(2).split('/')[-1]: m.group(1).lower()
               for m in re.finditer(r'^(PASSED|FAILED|ERROR) (\S+)', r.stdout, re.M)}
    if not results:
        raise SystemExit(f'{mid}: the oracle selected no test')
    for p in planned:
        if p not in results:
            raise SystemExit(f'{mid}: the planned test {p} did not run')
    failed = sorted(k for k, v in results.items() if v != 'passed')
    ok = (not failed) if mid == 'M00' else bool(failed)
    shutil.rmtree(copy)  # A path this run created with mkdtemp.
    row = {'id': mid, 'ran': len(results), 'failed': failed,
           'planned': planned, 'planned_hit': [p for p in planned if results[p] != 'passed'],
           'control_passes' if mid == 'M00' else 'killed': ok}
    print(mid, 'control passes' if mid == 'M00' and ok else ('killed' if ok else 'SURVIVED/CONTROL FAILED'), failed, flush=True)
    return row


if __name__ == '__main__':
    repo, commit, root = Path(sys.argv[1]).resolve(), sys.argv[2], Path(sys.argv[3]).resolve()
    root.mkdir(parents=True, exist_ok=True)
    rows = [run(m, repo, commit, root) for m in (sys.argv[4:] or list(MUTANTS))]
    (root / 'summary.json').write_text(json.dumps({'commit': commit, 'rows': rows}, indent=1) + '\n')
    bad = [r['id'] for r in rows if not r.get('control_passes', r.get('killed'))
           or (r['id'] != 'M00' and set(r['planned']) - set(r['planned_hit']))]
    print('bad:', bad)
    sys.exit(1 if bad else 0)
