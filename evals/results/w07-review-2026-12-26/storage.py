"""Invoke only the three W07 scenarios. Call the functions directly in each isolated archive."""
from pathlib import Path
import os,sys,tempfile
from urllib.parse import urlparse
assert urlparse(os.environ['MILESTONE_POSTGRES_URL']).port==55433
sys.path.insert(0,os.getcwd())
from scripts import check_milestone_storage as checks
for name in sys.argv[1:]:
    with tempfile.TemporaryDirectory() as tmp:
        try:answer=getattr(checks,name)(Path(tmp))
        except AssertionError as err:
            print(Path.cwd().name,name,'assertion',str(err)[:100],flush=True)
        else:print(Path.cwd().name,name,'passed',answer,flush=True)
