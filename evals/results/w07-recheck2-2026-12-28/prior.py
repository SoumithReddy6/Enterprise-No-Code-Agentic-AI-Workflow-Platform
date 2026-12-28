"""Recreate prior R30 distinction with only the verification read made to fail."""
from damage import *
from unittest.mock import patch
from backend.app import schema
from sqlalchemy.exc import OperationalError
from sqlalchemy import create_engine,inspect
import re
guide=Path('base/docs/operations.md').read_text()
block,=[b for b in re.findall(r'```bash\n(.*?)```',guide,re.S) if 'downgrade' in b]
program=block.split('\n',1)[1].rsplit('\nEOF',1)[0]
for kind in ['sqlite','postgres']:
 for variant in ['begin','connect']:
    code=program.replace("create_engine(url).begin()",f"create_engine(url).{variant}()")
    assert (code==program)==(variant=='begin')
    with setup(kind) as s:
        s.create_run(sample(),'one')
        with patch.dict(os.environ,DATABASE_URL=s.engine.url.render_as_string(hide_password=False)),patch.object(schema,'current_revision',side_effect=OperationalError('revision read',{},RuntimeError())) as f:
            try:exec(code,{})
            except OperationalError:assert f.call_count==1
            else:raise AssertionError()
        with s.engine.connect() as c:
            print('9f58467',kind,variant,'verification failure',schema.current_revision(c),'attempts',any(x['name']=='attempts' for x in inspect(c).get_columns('execution_jobs')),'scheduler',inspect(c).has_table('scheduler_tenants'))
