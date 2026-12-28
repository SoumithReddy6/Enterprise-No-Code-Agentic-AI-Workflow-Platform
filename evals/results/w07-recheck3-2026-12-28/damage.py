"""Extra forms. Local database, actual API, no embedded worker or external services."""
import sys,os,json,tempfile,contextlib
from pathlib import Path
from urllib.parse import urlparse
from cryptography.fernet import Fernet
from sqlalchemy import text
sys.path.insert(0,str(Path(os.environ.get('PROBE_TREE','head')).resolve()))
from backend.tests.test_claim_rules import database,Store,job,stored,sample,api,waits_for_approval,approvals,approval_status
from backend.app.storage import DAMAGED_RUN
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
common={'number':b'4','true':b'true','false':b'false','empty':b'""','array':b'[{"write_nodes":["send"]}]','null':b'null','escaped-null':b'"a\\u0000"'}
sqlite={'utf8':b'{"output":"\xff"}','unlisted':b'{"message":"\xff"}','invalid':b'{"write_nodes":["send"]','comma':b'{"output":"stale",}','trailing':b'{"output":"stale"}\x00bad','comment':b'{/*x*/"output":"stale"}','account-utf8':b'{"a":"\xff"}','account-invalid':b'{','json5':b"{output:'stale'}"}
@contextlib.contextmanager
def setup(kind):
    with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
        s=Store(url,Fernet.generate_key())
        try:yield s
        finally:s.engine.dispose()
def spoil(s,i,name,raw):
    with s.engine.begin() as c:
        field='accounting' if name.startswith('account-') else 'data'
        if s.engine.dialect.name=='sqlite':c.execute(text(f'update runs set {field}=cast(:v as text) where id=:i'),dict(v=raw,i=i))
        else:c.execute(text('update runs set data=cast(:v as json) where id=:i'),dict(v=raw.decode(),i=i))
def call(fn):
    try:return fn()
    except Exception as exc:return type(exc).__name__
def listed(c,url,i):
    r=c.get(url)
    if r.status_code!=200:return r.status_code
    if url.endswith('page'):rows=r.json()['items']
    elif url.endswith('runs'):rows=r.json()
    else:rows=[r.json()]
    row=next(x for x in rows if x['id']==i)
    return 'reason' if row['error']==DAMAGED_RUN and row['output']=='' else ('stale' if row['output'] else 'no-reason')
if __name__=='__main__':
 for kind in ('sqlite','postgres'):
    for name,raw in (common | (sqlite if kind=='sqlite' else {})).items():
        with setup(kind) as s,api(s) as c:
            broken,a=waits_for_approval(s)
            exp,b=waits_for_approval(s)
            first=s.create_run(sample(),'queued')['id']; second=s.create_run(sample(),'healthy')['id']
            ids=[broken,exp,first]
            for i in ids:spoil(s,i,name,raw)
            before=[stored(s,i,col) for i in ids for col in ("data","accounting")]
            with s.engine.begin() as conn:conn.execute(text('update run_approvals set expires_at=0 where run_id=:i'),{'i':exp})
            url='/api/runs/'+broken
            results=[listed(c,u,broken) for u in ['/api/runs','/api/runs/page',url]]
            for action in ['approve','reject','cancel','resume']:
                kw={'json':{'approval_id':a['id'],'digest':a['digest']}} if action in ('approve','reject') else {}
                results.append(c.post(url+'/'+action,**kw).status_code)
            sweep=call(lambda:approvals.expire_pending(s))
            claimed=call(lambda:s.claim_next('w'))
            print(kind,name,'list/paged/detail,approve/reject/cancel/resume',*results,'sweep',sweep or approval_status(s,b),'claim',('healthy' if isinstance(claimed,dict) and claimed['id']==second else str(claimed)[:22]),'same bytes',before==[stored(s,i,col) for i in ids for col in ("data","accounting")])
