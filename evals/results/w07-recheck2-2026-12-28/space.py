"""Isolate memory retained for projected fields from temporary JSON input buffers."""
from damage import *
import tracemalloc,gc
from backend.app.storage import RunRecord
from sqlalchemy.orm import Session
for field in ('message','output'):
    with setup('sqlite') as s,Session(s.engine) as db:
        for i in range(101):
            db.add(RunRecord(id=str(i),tenant_id='local',created_at='t',status='success',name='x',data={field:'x'*64000}))
        db.commit()
        s.runs_page()
        for limit in (1,10,100):
            gc.collect()
            tracemalloc.start()
            result=s.runs_page(limit=limit)
            current,peak=tracemalloc.get_traced_memory()
            tracemalloc.stop()
            print(field,limit,'items',len(result['items']),'retained',current,'peak',peak,'bytes')
