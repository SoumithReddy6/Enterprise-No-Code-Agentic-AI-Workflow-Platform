"""Same two documented programs as rollback.py. Fail the revision read after downgrade."""
from damage import *
import re
from sqlalchemy import create_engine,inspect
from sqlalchemy.exc import OperationalError
from unittest.mock import patch
from backend.app import schema
for kind in ['sqlite','postgres']:
 for label in ['guide','connect']:
    guide=Path('rollback-'+label+'/docs/operations.md').read_text()
    block,=[b for b in re.findall(r'```bash\n(.*?)```',guide,re.S) if 'downgrade' in b]
    program=block.split('\n',1)[1].rsplit('\nEOF',1)[0]
    assert "with engine.connect() as connection:  # A new connection, after the commit." in program
    with tempfile.TemporaryDirectory() as tmp,database(kind,Path(tmp)) as url:
        s=Store(url,Fernet.generate_key());s.create_run(sample(),'one');s.engine.dispose()
        with patch.dict(os.environ,DATABASE_URL=url),patch.object(schema,'current_revision',side_effect=OperationalError('revision read',{},RuntimeError())) as f:
            try:exec(program,{})
            except OperationalError:assert f.call_count==1
            else:raise AssertionError()
        e=create_engine(url)
        with e.connect() as c:
            print(kind,label,'after failed verification:',schema.current_revision(c),'attempts',any(x['name']=='attempts' for x in inspect(c).get_columns('execution_jobs')),'scheduler_tenants',inspect(c).has_table('scheduler_tenants'),'jobs',c.scalar(text('select count(*) from execution_jobs')))
        e.dispose()
