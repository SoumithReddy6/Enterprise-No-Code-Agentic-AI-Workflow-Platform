import requests,json
from packaging.specifiers import SpecifierSet
def get(url):
 r=requests.get(url,timeout=18); r.raise_for_status();return r.json()
for pkg,eco,v,old in [('pypdf','pip','7.4.2','6.21.4'),('es-toolkit','npm','1.53.1','1.52.0')]:
 for ver in [old,v]:
  try:
   r=requests.post('https://api.osv.dev/v1/query',json={'package':{'name':pkg,'ecosystem':'PyPI' if eco=='pip' else 'npm'},'version':ver},timeout=15);r.raise_for_status();print('OSV',pkg,ver,[a['id'] for a in r.json().get('vulns',[])])
  except Exception as e:print(str(e)[:130])
 for url in [f'https://api.github.com/advisories?ecosystem={eco}&affects={pkg}&per_page=100',f'https://api.github.com/repos/{"py-pdf/pypdf" if eco=="pip" else "toss/es-toolkit"}/security-advisories?per_page=100']:
  try:
   data=get(url); print(url,len(data))
   for a in data:
    for x in a['vulnerabilities']:
     if x['package']['name'].lower()!=pkg:continue
     s=x['vulnerable_version_range'] or '';f=x['patched_versions'] if 'patched_versions' in x else x.get('first_patched_version')
     try:
      if not any(SpecifierSet(s).contains(i) for i in [old,v]+(['7.2.0'] if eco=='pip' else [])): continue
     except Exception:pass
     print(a['ghsa_id'],a.get('cve_id'),a['severity'],s,f,a.get('withdrawn_at'))
  except Exception as e:print(str(e)[:130])
j=get('https://pypi.org/pypi/pypdf/7.4.2/json');print('PyPI',j['vulnerabilities'],j['urls'][0]['yanked'],j['info']['requires_dist']==get('https://pypi.org/pypi/pypdf/7.2.0/json')['info']['requires_dist'])
j=get('https://registry.npmjs.org/es-toolkit/1.53.1');print('npm integrity matches',j['dist']['integrity']==json.load(open('tree/frontend/package-lock.json'))['packages']['node_modules/es-toolkit']['integrity'],'deprecated',j.get('deprecated'))
