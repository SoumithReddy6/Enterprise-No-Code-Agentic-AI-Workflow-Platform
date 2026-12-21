"""Document-only check of the six annotated/replaced planning references."""
from pathlib import Path
import json
import re
import subprocess

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
SCRATCH = Path(json.loads((OUT / 'locations.json').read_text())['scratch'])
PARENT, HEAD = SCRATCH/'parent', SCRATCH/'head'

if __name__ == '__main__':
    rows = []
    # Four audit entries preserve the old measurement/acceptance text in place.
    audit_path = 'docs/gap-audit.md'
    a = (PARENT/audit_path).read_text().splitlines()
    b = (HEAD/audit_path).read_text().splitlines()
    for label, start, end in [('W05 design',330,331), ('W05 acceptance',337,338), ('W06 measurement',369,370), ('P1 traceability',980,980)]:
        old = '\n'.join(a[start-1:end])
        new = '\n'.join(b[start-1:end])
        assert '2026-12-20' in new and 'superseded by decision A' in new and 'same session' in new
        if label == 'P1 traceability':
            reconstructed = re.sub(r' \(note, 2026-12-20: superseded by decision A, spec §6 note: no fixed baseline; before and after are measured with the harness in the same session\)', '', new)
        else:
            reconstructed = re.sub(r' \*Note, 2026-12-20: superseded by decision A \(spec §6 note\): no fixed baseline; before and after are measured with the harness in the same session\.\*', '', new)
        assert reconstructed == old, label
        rows.append({'location':label,'file':audit_path,'line':start,'decision_A':True,'original_text_preserved':True,'parent':old,'head':new})
    path = 'docs/resume-evidence.md'
    old = (PARENT/path).read_text();new = (HEAD/path).read_text()
    old_title = 'Draft bullet (use only with the after-numbers of W06 and W07 beside it):'
    assert old_title in old
    new_title = next(x for x in new.split('\n\n') if x.startswith('Draft bullet (use only with the after-numbers'))
    assert 'superseded by\ndecision A' in new_title and 'same cells in the same session' in new_title
    assert new_title.replace('; note, 2026-12-20: superseded by\ndecision A, spec §6 note: no fixed baseline, so the 2,455 below is not a "before"; use only a before-and-after\npair measured with the harness on the same cells in the same session', '') == old_title
    assert new.replace(new_title,old_title,1) == old
    rows.append({'location':'November draft bullet','file':path,'line':156,'decision_A':True,'original_text_preserved':True,'parent':old_title,'head':new_title})
    path = 'docs/tasks/README.md'
    old=(PARENT/path).read_text();new=(HEAD/path).read_text()
    prior='- The load baseline (W05) comes before every performance change, so that each one has a "before".'
    revised='- The load baseline (W05) comes before every performance change. Each change measures its own\n  before and after on the same cells in the same session with the W05 harness (user decision A,\n  2026-12-20).'
    assert old.replace(prior,revised,1)==new and prior in old
    rows.append({'location':'Handoff order rule','file':path,'line':14,'decision_A':True,'original_text_preserved':False,'original_prerequisite_preserved':True,'replacement':'obsolete causal clause replaced by paired-measurement rule','parent':prior,'head':revised})
    (OUT/'six-locations.json').write_text(json.dumps(rows,indent=2))
    # Entire committed markdown tree, outside docs/reviews (historical review files and
    # their saved result copies are kept as records, so classify hits in context).
    patterns = r'(?i)load[- ]baseline|load harness|2026-12-17|first.matrix|fixed.baseline|before.number|after.numbers|has a .before.|baseline.{0,40}(later|control|before|after)|repeatability|from W05|same session|without a baseline'
    result = subprocess.run(['rg','-n','--glob','*.md','--glob','!**/docs/reviews/**',patterns,'.'],cwd=HEAD,capture_output=True,text=True,timeout=25)
    assert result.returncode==0
    (OUT/'repo-doc-search.txt').write_text(result.stdout)
    current=subprocess.run(['rg','-n','--glob','*.md','--glob','!**/reviews/**',patterns,'docs','README.md','evals/results/load-baseline-2026-12-17','evals/results/w05-loop50-2026-12-14'],cwd=HEAD,capture_output=True,text=True,timeout=25)
    assert current.returncode==0
    (OUT/'current-doc-search.txt').write_text(current.stdout)
    # Ensure this doc-only change preserves saved matrix and summary evidence.
    paths=['evals/results/load-baseline-2026-12-17/'+prefix+file for prefix in ['', 'rerun-host-sleep/', 'idle-rollbacks/'] for file in ['results.json','summary.md']]
    for p in paths:assert (PARENT/p).read_bytes()==(HEAD/p).read_bytes(),p
    (OUT/'scope.json').write_text(json.dumps({'six_checked':len(rows),'all_six_state_decision_A':all(r['decision_A'] for r in rows),'five_annotations_preserve_original':sum(r['original_text_preserved'] for r in rows)==5,'sixth_prerequisite_retained_and_obsolete_clause_replaced':True,'saved_matrix_files_unchanged':paths},indent=2))
    print('Six decision A locations verified, five annotated originals preserved, handoff prerequisite retained. Six matrix artifacts byte-equivalent.')
