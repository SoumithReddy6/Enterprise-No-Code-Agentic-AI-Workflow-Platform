"""Hold each side's first job update for deterministic claim/cancel and claim/resume overlap."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import tempfile,threading,sys,os
from urllib.parse import urlparse
from sqlalchemy import event
from cryptography.fernet import Fernet
sys.path.insert(0,str(Path('head').resolve()))
from backend.tests.test_claim_rules import Store,sample,job,database,killed
assert urlparse(os.environ['RELAY_TEST_POSTGRES_URL']).port==55433
for kind,strategy in [('sqlite','cas'),('postgres','cas'),('postgres','skip_locked')]:
 with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url,ThreadPoolExecutor(2) as pool:
    s=Store(url,Fernet.generate_key());s.claim_strategy=strategy
    for action in ['resume','cancel','claim']:
        i=s.create_run(sample(),'test')['id']
        if action=='resume':
            killed(s,i,4)
            assert s.claim_next('fifth') and s.finish_run(i,'fifth','failed')
        started,go=threading.Event(),threading.Event()
        def block(conn,cursor,stmt,*args):
            if stmt.startswith('UPDATE execution_jobs') and not started.is_set():
                started.set()
                assert go.wait(8)
        event.listen(s.engine,'after_cursor_execute',block)
        first=pool.submit({'resume':s.resume_run,'cancel':s.request_cancel,'claim':s.claim_next}[action],'A' if action=='claim' else i)
        assert started.wait(4)
        try:
            if action=='claim':
                waiting=threading.Event()
                def before(conn,cursor,stmt,*args):
                    if stmt.startswith('UPDATE execution_jobs'):waiting.set()
                event.listen(s.engine,'before_cursor_execute',before)
                second=pool.submit(s.request_cancel,i)
                assert waiting.wait(3)
                go.set()
                assert first.result()['id']==i and second.result()=='running'
                assert s.heartbeat(i,'A') is True and s.finish_run(i,'A','success')
            else:
                second=pool.submit(s.claim_next,'B')
                if action=='resume' or strategy=='skip_locked':
                    assert second.result(timeout=3) is None
                else:
                    try:second.result(timeout=.15)
                    except TimeoutError:pass
                go.set()
                first.result()
                assert second.result() is None
                if action=='resume':
                    assert s.claim_next('C')['id']==i and job(s,i)['attempts']==1
                    assert s.finish_run(i,'C','success')
            row=job(s,i)
            assert row['status']==('success' if action=='resume' else 'cancelled')
            print(kind,strategy,action,'first:',row['status'],'attempts',row['attempts'])
        finally:
            go.set()
            event.remove(s.engine,'after_cursor_execute',block)
    s.engine.dispose()
