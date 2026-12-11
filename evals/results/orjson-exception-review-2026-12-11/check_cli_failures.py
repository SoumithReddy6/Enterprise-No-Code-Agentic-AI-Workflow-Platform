"""Confirm malformed-report acceptance reaches the gate's command exit result (fake audit only)."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys

OUT=Path(__file__).resolve().parent
HEAD=Path(json.loads((OUT/'locations.json').read_text())['scratch'])/'head'
sys.path.insert(0,str(HEAD))
from scripts import pip_audit_gate as gate

if __name__=='__main__':
    rows=[]
    for case,today in [('duplicate-expiry','2026-12-26'),('duplicate-fix','2026-12-11'),('skip-hides-unlisted','2026-12-11')]:
        report=(OUT/(case+'-report.json')).read_text()
        def runner(command,**kwargs):return subprocess.CompletedProcess(command,1,stdout=report,stderr='')
        captured=io.StringIO()
        with contextlib.redirect_stdout(captured):
            status=gate.main(OUT/(case+'-exceptions.json'),today=today,runner=runner)
        rows.append({'case':case,'gate_main_exit':status,'output':captured.getvalue()})
    (OUT/'cli-malformed-results.json').write_text(json.dumps(rows,indent=2))
    print(json.dumps([{k:v for k,v in r.items() if k!='output'} for r in rows],indent=2))
