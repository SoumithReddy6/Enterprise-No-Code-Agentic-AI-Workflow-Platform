from pathlib import Path
import hashlib, json, urllib.request, zipfile, io
for version in ['6.21.4','7.2.0','7.4.2']:
    url = f'https://pypi.org/pypi/pypdf/{version}/json'
    data = json.load(urllib.request.urlopen(url,timeout=20))
    Path(version+'.json').write_text(json.dumps(data))
    release, = [f for f in data['urls'] if f['filename'].endswith('py3-none-any.whl')]
    wheel = urllib.request.urlopen(release['url'],timeout=25).read()
    checksum = hashlib.sha256(wheel).hexdigest()
    assert checksum == release['digests']['sha256'] and not release['yanked']
    zipfile.ZipFile(io.BytesIO(wheel)).extractall(version)
    print(release['filename'],release['upload_time'],checksum,'PyPI advisories', [v['id'] for v in data['vulnerabilities']])
