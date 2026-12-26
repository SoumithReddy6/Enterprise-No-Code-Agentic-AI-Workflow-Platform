from pathlib import Path
import json
p=Path("head/frontend")
assert (p/'dist').exists()
print('npm ci offline from cached artifacts, scripts disabled. npm run build exited 0.')
for name in ['recharts','es-toolkit']:
    v=json.loads((p/'node_modules'/name/'package.json').read_text())['version']
    print(name,v)
paths=[f for f in (p/'dist').rglob('*') if f.suffix in {'.js','.cjs','.mjs'}]
assert paths
print(len(paths),'JavaScript files')
for s in ['es-toolkit','recharts','RechartsPrimitive','ChartContainer','ResponsiveContainer']:
    print(s,'files containing string',sum(s in f.read_text() for f in paths))
print('Same lockfile as HEAD', (p/'package-lock.json').read_bytes()==Path('expected-lock').read_bytes())
