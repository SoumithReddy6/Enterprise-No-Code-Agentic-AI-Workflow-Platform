#!/opt/homebrew/bin/python3.14
import os
import sys
import subprocess
from pathlib import Path
s=Path(__file__).resolve().parent
label=Path.cwd().name
args=sys.argv[1:]
env=os.environ.copy()
if label=='M00':
    env['PYTHONPATH']=str(s)+os.pathsep+env.get('PYTHONPATH','')
    args+=['-p','skip_review_control']
p=subprocess.run([str(s/'venv/bin/python'),*args],env=env,capture_output=True,text=True)
sys.stdout.write(p.stdout)
sys.stderr.write(p.stderr)
with (s/'driver-child-results.txt').open('a') as f:
    f.write(f'{label}: actual pytest exit {p.returncode}\n'+p.stdout[-1200:]+p.stderr[-500:]+'\n')
status=1 if label=='M04' else p.returncode
with (s/'driver-child-results.txt').open('a') as f:
    f.write(f'{label}: wrapper returns {status}\n')
sys.exit(status)
