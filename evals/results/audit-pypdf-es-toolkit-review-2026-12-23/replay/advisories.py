import urllib.request as http, json
from pathlib import Path
from packaging.specifiers import SpecifierSet
from packaging.version import Version

def get(url,body=None):
    req=http.Request(url, data=json.dumps(body).encode() if body else None, headers={'User-Agent':'Relay-review','Content-Type':'application/json'})
    with http.urlopen(req,timeout=15) as response:
        value=json.load(response)
        assert 'rel="next"' not in response.headers.get('link','')
        return value

info = get("https://registry.npmjs.org/es-toolkit")
fixed=info['versions']['1.53.1']
lock=json.load(open('head/frontend/package-lock.json'))['packages']['node_modules/es-toolkit']
assert fixed['dist']['integrity']==lock['integrity'] and fixed['dist']['tarball']==lock['resolved']
print('npm',fixed['version'],info['time']['1.53.1'],'deprecated',fixed.get('deprecated'),'tarball and integrity match')
print('PyPI latest',get('https://pypi.org/pypi/pypdf/json')['info']['version'])
packages=[('pypdf','PyPI','6.21.4'),('pypdf','PyPI','7.2.0'),('pypdf','PyPI','7.4.2'),('es-toolkit','npm','1.52.0'),('es-toolkit','npm','1.53.1')]
for pkg,eco,v in packages:
    try:
        data=get('https://api.osv.dev/v1/query',{'package':{'name':pkg,'ecosystem':eco},'version':v})
        assert not data.get('next_page_token') and 'error' not in data
        print('OSV',pkg,v,[r['id'] for r in data.get('vulns',[])])
    except Exception as error: print('OSV',pkg,v,error)
for pkg,eco,project,versions in [('pypdf','pip','py-pdf/pypdf',['6.21.4','7.2.0','7.4.2']),('es-toolkit','npm','toss/es-toolkit',['1.52.0','1.53.1'])]:
    for kind,url in [('global',f'https://api.github.com/advisories?ecosystem={eco}&affects={pkg}&per_page=100'),('project',f'https://api.github.com/repos/{project}/security-advisories?per_page=100')]:
        try:
            rows=get(url)
            Path(pkg+kind+'.json').write_text(json.dumps(rows))
            print(url,len(rows),'entries')
            hits={v:set() for v in versions}
            for r in rows:
                if r.get('withdrawn_at'): continue
                id=r['ghsa_id']
                for x in r['vulnerabilities']:
                    name=x['package']['name']
                    interval=x['vulnerable_version_range']
                    fix=x.get('patched_versions') or x.get('first_patched_version')
                    if id in ('GHSA-vxwm-8m4v-3m2w','GHSA-mc5p-3gj7-h877','GHSA-4vvm-4w3v-6mr8','GHSA-hm9v-vj3r-r55m') or r['published_at'][:10]>'2026-11-26':
                        print(id,r['cve_id'],r['severity'],r['published_at'][:10],name,interval,fix)
                    if name.lower()!=pkg: continue
                    try:
                        s=SpecifierSet(interval)
                        for v in versions:
                            if Version(v) in s: hits[v].add(id)
                    except Exception: print('MANUAL',id,name,interval,fix)
            for v,ids in hits.items(): print(kind,pkg,v,sorted(ids))
        except Exception as error: print('ERROR',url,error)
