import importlib.metadata as md
import importlib.util
import sys
from pathlib import Path
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

assert sys.prefix!=sys.base_prefix
root=Path.cwd()/'head'
names={}
for file in sorted((root/'backend').glob('requirements*.txt')):
    for text in file.read_text().splitlines():
        text=text.strip()
        if not text or text.startswith(('#','-r ')): continue
        req=Requirement(text)
        version=md.version(req.name)
        assert version in req.specifier,(file,text,version)
        names[canonicalize_name(req.name)]=version
print('All declared exact requirements match installed versions:',len(names))
for d in sorted(md.distributions(),key=lambda d:d.metadata['Name'].lower()):
    for raw in d.requires or []:
        r=Requirement(raw)
        if canonicalize_name(r.name) in ('orjson','meteorjson','meteorjson-orjson','langsmith','langgraph-sdk'):
            active=r.marker is None or r.marker.evaluate({'extra':''})
            print(d.metadata['Name'],d.version,'->',raw,'active:',active)
            if active:
                assert md.version(r.name) in r.specifier
for module in ('orjson','meteorjson'):
    print(module,'find_spec:',importlib.util.find_spec(module) is not None)
import langgraph.graph
print('After import langgraph.graph:',{n:n in sys.modules for n in ('orjson','meteorjson','langsmith','langgraph_sdk')})
assert importlib.util.find_spec('orjson') is None and 'orjson' not in sys.modules
assert all(n in sys.modules for n in ('meteorjson','langsmith','langgraph_sdk'))
print('meteorjson module-only top level:',sorted(set(str(p).split('/')[0] for p in md.files('meteorjson') or [])))
