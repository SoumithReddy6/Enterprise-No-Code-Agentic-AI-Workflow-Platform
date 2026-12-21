import concurrent.futures as cf
import json
import re
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from packaging.requirements import Requirement
from packaging.version import Version

def get(url, data=None):
    req = Request(url, data=None if data is None else json.dumps(data).encode(),
                  headers={'User-Agent':'Relay-review (read-only public metadata)', 'Content-Type':'application/json'} if data is not None else {'User-Agent':'Relay-review (read-only public metadata)'})
    with urlopen(req, timeout=12) as response:
        return response.read()

def pypi(name, version=None):
    return json.loads(get(f'https://pypi.org/pypi/{name}/'+(f'{version}/' if version else '')+'json'))

def compact(info):
    return {k:info.get(k) for k in ['name','version','requires_dist','author','author_email','maintainer','maintainer_email','home_page','project_urls','classifiers','license_expression','requires_python']}

result = {}
for name, old, new in [('langsmith','0.12.2','0.16.11'), ('langgraph-sdk','0.4.6','0.4.16')]:
    listing=pypi(name)
    versions=sorted((v for v,files in listing['releases'].items()
                     if files and Version(old)<=Version(v)<=Version(new)),key=Version)
    def metadata(v):
        data=pypi(name,v)
        reqs=[r for r in (data['info']['requires_dist'] or []) if Requirement(r).name.lower() in ('orjson','meteorjson','meteorjson-orjson')]
        return {'version':v,'pre':Version(v).is_prerelease,'all_yanked':all(x['yanked'] for x in data['urls']),
                'json_deps':reqs,'publish_time':min(x['upload_time_iso_8601'] for x in data['urls'])}
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        rows=list(pool.map(metadata,versions))
    result[name]={'rows':rows,'first_stable_with_meteorjson':next((r for r in rows if not r['pre'] and not r['all_yanked'] and any(Requirement(x).name=='meteorjson' for x in r['json_deps']) and not any(Requirement(x).name=='orjson' for x in r['json_deps'])),None),
                  'target':compact(pypi(name,new)['info'])}
    print(name,'checked',len(rows),'release versions:',result[name]['first_stable_with_meteorjson'],flush=True)
for name,version in [('orjson',None),('meteorjson','3.13.0'),('langgraph','1.2.11'),('langchain-core','1.6.2')]:
    d=pypi(name,version)
    result[name]={'info':compact(d['info']),
                  'release_names':list(d.get('releases',{})),
                  'files':[{k:f.get(k) for k in ('filename','upload_time_iso_8601','yanked','digests')} for f in d['urls']]}
    if name=='meteorjson':
        page=get('https://pypi.org/project/meteorjson/3.13.0/').decode()
        # PyPI displays verified account names under Maintainers.
        matches=list(re.finditer(r'Maintainers|Verified details|Trusted Publishing',page,re.I))
        result[name]['project_page_excerpts']=[page[max(0,m.start()-150):m.end()+2200] for m in matches[:6]]
        wheel=next((f['filename'] for f in d['urls'] if 'cp314' in f['filename'] and 'macosx' in f['filename'] and 'arm64' in f['filename']),d['urls'][0]['filename'])
        url=f'https://pypi.org/integrity/{name}/{version}/{wheel}/provenance'
        try:
            result[name]['provenance']=json.loads(get(url))
        except HTTPError as ex:
            result[name]['provenance']={'http_status':ex.code,'url':url}
        print('meteorjson metadata:',result[name]['info'],flush=True)
for n in range(4403,4407):
    id=f'PYSEC-2026-{n}'
    d=json.loads(get(f'https://api.osv.dev/v1/vulns/{id}'))
    result[id]=d
    print(id,'modified',d['modified'],'ranges',[(a['package'],a.get('ranges')) for a in d['affected']],flush=True)
result['meteorjson_osv_query']=json.loads(get('https://api.osv.dev/v1/query',{'package':{'name':'meteorjson','ecosystem':'PyPI'},'version':'3.13.0'}))
Path('pypi-osv-metadata.json').write_text(json.dumps(result,indent=2)+'\n')
print('Meteorjson OSV query:',result['meteorjson_osv_query'])
