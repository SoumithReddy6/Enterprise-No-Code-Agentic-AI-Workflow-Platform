"""Real invalid lease probe, after stopping the first review instance. Only port 55433."""
import subprocess as sp, tempfile, os, sys
from unittest.mock import patch
from scripts.load import run
orig=sp.run
ids=[]
def docker_guard(args,*a,**kw):
    if isinstance(args,list) and args[:2]==['docker','run']:
        assert '127.0.0.1:55433:5432' in args and 'postgres:17-alpine' in args
        proc=orig(args[:2]+['--pull=never']+args[2:],*a,**kw)
        ids.append(proc.stdout.decode().strip())
        return proc
    if isinstance(args,list) and args[:2]==['docker','rm']:
        assert ids and args[-1]==f'relay-load-pg-{os.getpid()}'
        return orig(['docker','stop',ids[0]],capture_output=True)
    return orig(args,*a,**kw)

os.environ['RELAY_LEASE_SECONDS']='4'
try:
    with tempfile.TemporaryDirectory() as d, patch.object(run,'free_port',lambda:55433), patch.object(sp,'run',docker_guard), patch.object(sys,'argv',['run.py','--db','postgres','--out',d]):
        try: run.main()
        except ValueError as e: print('input rejected',e)
        print('containers started',len(ids))
        for cid in ids:
            check=orig(['docker','inspect','--format','{{.State.Running}}',cid],capture_output=True,text=True)
            print('running after main exited',check.stdout.strip()=='true')
finally:
    for cid in ids:
        if orig(['docker','inspect',cid],capture_output=True).returncode==0:
            orig(['docker','stop',cid],check=True,capture_output=True)
            print('reviewer stopped isolated container')
