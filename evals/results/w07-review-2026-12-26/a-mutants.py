"""Replay the submitted dependency tests on temporary copies. Snapshot each variant locally."""
import os,sys
from pathlib import Path
import pypdf
assert pypdf.__version__=='7.4.2'
a=Path(os.environ['A'])
source=(a/'tools/mutants.py').read_text()
needle="    env = {**os.environ,"
assert source.count(needle)==1
insert="""    for args in (['init', '-q'], ['add', '-A'], ['-c','user.name=review','-c','user.email=review@local','commit','-qm',name]):
        subprocess.run(['git',*args],cwd=target,check=True)
"""
sys.argv=['mutants.py',Path('base').resolve(),Path(pypdf.__file__).parents[1],Path('pdf_mutants').resolve()]
exec(compile(source.replace(needle,insert+needle),'mutants.py','exec'))
