"""Unreadable and nonfinite approval payloads. Check both decisions before expiry."""
from damage import *
for kind in ('sqlite','postgres'):
    forms={'overflow':b'{"v":1e999}','large-int':b'{"v":'+b'8'*5000+b'}'}
    if kind=='sqlite':forms.update(malformed=b'[',utf8=b'{"v":"\xff"}',nan=b'{"v":NaN}')
    for name,raw in forms.items():
        with setup(kind) as s,api(s) as client:
            i,a=waits_for_approval(s)
            j,b=waits_for_approval(s)
            with s.engine.begin() as c:
                cast='text' if kind=='sqlite' else 'json'
                c.execute(text(f'update run_approvals set payload=cast(:v as {cast}) where id=:i'),dict(i=a['id'],v=raw if kind=='sqlite' else raw.decode()))
            path='/api/runs/'+i
            page=client.get(path)
            empty=page.status_code==200 and page.json()['approvals'][0]['payload_json']==''
            decisions=[client.post(path+'/'+action,json={'approval_id':a['id'],'digest':a['digest']}).status_code for action in ('approve','reject')]
            assert min(decisions)>=400 and approval_status(s,a)=='pending'
            with s.engine.begin() as c:c.execute(text('update run_approvals set expires_at=0'))
            approvals.expire_pending(s)
            print(kind,name,'page',page.status_code,'empty',empty,'decision codes',decisions,'swept',approval_status(s,a),approval_status(s,b),'same bytes',stored(s,a['id'],'payload','run_approvals')==raw)
