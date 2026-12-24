"""Run from a clean scratch repository using PYTHONPATH=. One real SQLite cell, local fixtures."""
import json, os, sqlite3, sys, tempfile, time
from pathlib import Path
from sqlalchemy.engine import make_url
from scripts.load import run

os.environ['RELAY_LEASE_SECONDS']='6'
original = run.Stack.start_workers
def observe(self,count):
    processes=original(self,count)
    assert self.env['RELAY_LEASE_SECONDS']=='6'
    path=Path(make_url(self.env['DATABASE_URL']).database)
    assert path.parent==self.directory
    end=time.monotonic()+15
    samples=[]
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        while time.monotonic()<end:
            row=db.execute("select lease_until,lease_until-unixepoch('now','subsec') from execution_jobs where status='running'").fetchone()
            if row and (not samples or row[0]!=samples[-1][0]):
                samples.append(row)
                if row[0]-samples[0][0]>1:
                    break
            time.sleep(.025)
    print('worker env lease seconds',self.env['RELAY_LEASE_SECONDS'])
    print('observed remaining seconds on first read',round(samples[0][1],3))
    print('lease timestamp deltas from first observation', [round(t-samples[0][0],3) for t,_ in samples])
    return processes
run.Stack.start_workers=observe
with tempfile.TemporaryDirectory() as out:
    sys.argv=['run.py','--db','sqlite','--workers','1','--workflow','w3','--runs','1',
              '--latency-ms','3500','--repeats','1','--idle-seconds','0','--out',out,'--timeout','20']
    run.main()
    report=json.loads((Path(out)/'results.json').read_text())
    print('reported lease and heartbeat (seconds)',*[report['relay_settings'][k] for k in ('lease_seconds','heartbeat_seconds')])
    print('statuses',report['cells'][0].get('statuses'))
