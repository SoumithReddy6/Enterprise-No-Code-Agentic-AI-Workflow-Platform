"""Review saved mutation evidence and current comparison instructions, using the archive."""
from pathlib import Path
import json
import re
import subprocess

OUT = Path(__file__).resolve().parent
HEAD = Path(json.loads((OUT / 'locations.json').read_text())['scratch']) / 'head'

if __name__ == '__main__':
    base = HEAD / 'evals/results/w05-loop50-2026-12-14/recheck-fixes-2026-12-20/mutants'
    summary = json.loads((base / 'summary.json').read_text())
    assert set(summary) == {f'M{i:02d}' for i in range(24)}
    assert summary['M00']['control_passes'] and summary['M00']['failed'] == []
    for mid, row in summary.items():
        oracle = (base / 'results' / mid / 'oracle.txt').read_text()
        result = json.loads((base / 'results' / mid / 'result.json').read_text())
        assert row['ran'] == result['ran'] == 29
        assert set(row['planned']) == set(row['planned_hit']) == set(result['planned_hit'])
        assert row['failed'] == result['failed']
        if mid == 'M00':
            assert '29 passed' in oracle
        else:
            assert row['killed'] and row['planned']
            for test in row['planned']:
                assert 'FAILED ' + test in oracle, (mid, test)
    console = (base / 'console.txt').read_text()
    assert '23 of 23 mutants killed; M00 control passes' in console and re.search(r'^exit 0\s*$',console,re.M)
    (OUT/'saved-mutant-verification.json').write_text(json.dumps({'entries':len(summary),'actual_mutants_killed':23,'M00_passes':True,'tests_per_oracle':29,'all_planned_failures_present':True,'saved_driver_exit':0,'fresh_scope':'only new M23 planned test, not full serial oracle batch'},indent=2))
    # Search current docs broadly; historical review files and old measurement evidence
    # are separate from current planning guidance and December 17 report files.
    pattern = r'(?i)load.baseline|load.harness|2026-12-17|relative.{0,12}baseline|before.number|repeatability.{0,30}tolerance|same.session|first.matrix|fixed.baseline'
    cmd = ['rg','-n','--glob','*.md','--glob','!**/reviews/**',pattern,'README.md','docs','evals/results/load-baseline-2026-12-17','evals/results/w05-loop50-2026-12-14']
    result = subprocess.run(cmd,cwd=HEAD,capture_output=True,text=True,timeout=30)
    assert result.returncode == 0
    (OUT/'current-doc-search.txt').write_text(result.stdout)
    candidates = [('docs/tasks/README.md',14),('docs/gap-audit.md',330),('docs/gap-audit.md',331),('docs/gap-audit.md',337),('docs/gap-audit.md',338),('docs/gap-audit.md',929),('docs/gap-audit.md',930),('docs/gap-audit.md',980),('docs/gap-audit.md',1016),('docs/resume-evidence.md',199),('docs/resume-evidence.md',200)]
    rows = [{'file':name,'line':n,'text':(HEAD / name).read_text().splitlines()[n-1]} for name,n in candidates]
    (OUT/'planning-excerpts.json').write_text(json.dumps(rows,indent=2))
    # Explicitly test the old R4 phrase at every previously affected active location.
    paths = ['scripts/load/report.py','docs/specs/load-baseline-harness.md','evals/results/load-baseline-2026-12-17/README.md']
    paths.extend('evals/results/load-baseline-2026-12-17/'+s+'summary.md' for s in ['', 'rerun-host-sleep/', 'idle-rollbacks/'])
    checks = []
    for name in paths:
        content = (HEAD / name).read_text()
        assert not re.search(r'relative(?:\*\*)? baseline for later changes',content)
        assert 'same cells in the same session' in content
        checks.append({'file':name,'old_phrase_absent':True,'same_session_rule_present':True})
    (OUT/'original-r4-locations.json').write_text(json.dumps(checks,indent=2))
    print('Saved mutant proof: 23/23, M00 passes. Original R4 wording fixed in all six locations.')
