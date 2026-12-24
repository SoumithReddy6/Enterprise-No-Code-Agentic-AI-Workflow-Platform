"""Run in scratch with independently installed ci-base and ci-head environments."""
from pathlib import Path
import subprocess,json
root=Path.cwd()
for tree in ['base','head']:
    py=root/('ci-'+tree)/'bin/python'
    print(tree,flush=True)
    for folder,cmd in [(tree,[py,'-m','pip','check']), (tree,[py,'-m','scripts.pip_audit_gate']), (tree+'/frontend',['node','scripts/audit-gate.mjs'])]:
        r=subprocess.run(cmd,cwd=folder,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=80)
        print(*cmd[1:], 'exit',r.returncode,flush=True)
        print(r.stdout.strip(),flush=True)
        assert r.returncode==int(tree=='base' and cmd[-1]!='check')
    r=subprocess.run(['npm','audit','--json'],cwd=tree+'/frontend',capture_output=True,text=True,timeout=45)
    assert r.returncode==1
    report=json.loads(r.stdout)
    print(report['metadata']['vulnerabilities'])
    print(sorted(report['vulnerabilities']))
    print('moderates',sorted(k for k,v in report['vulnerabilities'].items() if v['severity']=='moderate'))
