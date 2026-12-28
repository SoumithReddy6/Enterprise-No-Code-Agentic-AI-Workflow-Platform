"""Test strings that pass both guard conditions but cannot go into the operator column."""
from damage import *
from sqlalchemy.orm import Session
from backend.app.storage import RunRecord
for kind in ('sqlite','postgres'):
    for mode in ('sweep','cancel','limit'):
        for strategy in (('cas',) if kind=='sqlite' else ('cas','skip_locked')):
            with setup(kind) as s:
                s.claim_strategy=strategy
                if mode=='sweep':
                    i,a=waits_for_approval(s)
                    j,b=waits_for_approval(s)
                else:i=s.create_run(sample(),'first')['id']
                good=s.create_run(sample(),'hello',tenant_id='other')['id']
                source='a\0b' if kind=='postgres' else 'a\ud800b'
                with Session(s.engine) as t:
                    r=t.get(RunRecord,i)
                    r.data={**r.data,'truncated':True,'truncation_source':source}
                    if mode=='sweep':t.execute(text('update run_approvals set expires_at=0'))
                    if mode=='limit':t.execute(text('update execution_jobs set attempts=:n where run_id=:i'),dict(i=i,n=s.max_claim_attempts))
                    if mode=='cancel':t.execute(text('update execution_jobs set cancel_requested=:yes where run_id=:i'),dict(i=i,yes=True))
                    t.commit()
                assert s.run(i)['truncation_source']==source
                def step():
                    if mode=='sweep':approvals.expire_pending(s);return 'swept'
                    r=s.claim_next('probe')
                    return 'healthy' if r and r['id']==good else 'other'
                results=[]
                for _ in range(2):
                    try:results.append(step())
                    except Exception as exc:results.append(type(exc).__name__+' '+ascii(str(getattr(exc,'orig',exc)).splitlines()[0])[:105])
                print(kind,strategy,mode,results,'other tenant',job(s,good)['status'],'second approval',approval_status(s,b) if mode=='sweep' else '-')
                with Session(s.engine) as t:
                    r=t.get(RunRecord,i)
                    r.data={**r.data,'truncation_source':'confirmed'}
                    t.commit()
                print('control changing only source',step(),'second approval',approval_status(s,b) if mode=='sweep' else '-')
