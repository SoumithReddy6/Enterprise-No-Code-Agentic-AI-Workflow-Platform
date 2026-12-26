"""Check effective settings. Replace the PostgreSQL launcher with a lifecycle recorder."""
import os, sys, tempfile
from unittest.mock import patch
from scripts.load import run

for raw,n in ((None,30),('  ',30),('5',5),(' 6 ',6),('11',11),('600',600)):
    if raw is None:
        os.environ.pop('RELAY_LEASE_SECONDS',None)
    else:
        os.environ['RELAY_LEASE_SECONDS']=raw
    r=run.relay_settings()
    assert r['lease_seconds']==n and r['heartbeat_seconds']==n/3
    print(repr(raw), 'lease',n,'nominal interval',r['heartbeat_seconds'])
class Recorder:
    version='stub'
    def __init__(self):
        calls.append('start')
    def close(self):
        calls.append('close')
for raw in ['4','601','5.5','bad']:
    calls=[]
    with tempfile.TemporaryDirectory() as d, patch.object(run,'PostgresServer',Recorder), patch.object(sys,'argv',['run.py','--out',d,'--db','postgres']):
        os.environ['RELAY_LEASE_SECONDS']=raw
        try:
            run.main()
        except ValueError as error:
            assert 'RELAY_LEASE_SECONDS' in str(error)
            print(repr(raw),'invalid lease, lifecycle',calls)
        else:
            raise AssertionError('invalid input accepted')
