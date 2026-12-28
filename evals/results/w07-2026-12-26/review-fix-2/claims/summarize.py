"""Claim times at 16 workers with skip_locked, before and after: python summarize.py <directory with */claims.json> <output directory>

before = e2e5810 (blob ids in the output), after = this fix. Milliseconds over all claims of the three passes,
with the lowest and the highest pass. passes.json has every pass with its raw durations in seconds, sorted.
"""
import json, statistics, sys
from pathlib import Path


def percentile(values, n): return round(statistics.quantiles(values, n=100, method='inclusive')[n - 1] * 1000, 1)


reports = sorted((json.loads(p.read_text()) for p in Path(sys.argv[1]).glob('*/claims.json')), key=lambda r: r['started_at'])
out, sides = Path(sys.argv[2]), {}
for report in reports: sides.setdefault(report['side'], []).append(report['cells'][0])
summary = {'before': 'e2e5810628461e2303557d6fdc5c512a92ea9fc9', 'workers': 16, 'strategy': 'skip_locked', 'postgres': reports[0]['postgres'],
           'started_at': reports[0]['started_at'], 'completed_at': reports[-1]['completed_at'], 'order': [f"{r['side']}-{r['repeat']}" for r in reports],
           'git_blobs': {r['side']: r['git_blobs'] for r in reports}, 'sides': {}}
lines = ['| Side | p50 | p95 | p99 | Lost UPDATEs for each claim | Runs/min, median (range) |', '|---|---|---|---|---|---|']
for side in ('before', 'after'):
    cells = sides[side]
    merged, speeds = [v for c in cells for v in c['seconds']], [c['runs_per_min'] for c in cells]
    row = {'passes': len(cells), 'claims': len(merged), 'flags': sorted({f for c in cells for f in c['flags']}), 'reclaims': sum(c['reclaims'] for c in cells)}
    for n in (50, 95, 99):
        each = [percentile(c['seconds'], n) for c in cells]
        row[f'p{n}_ms'] = {'all': percentile(merged, n), 'passes': each}
    row |= {'lost_updates_per_claim': round(sum(c['lost_updates'] for c in cells) / len(merged), 2), 'runs_per_min': speeds}
    summary['sides'][side] = row
    spans = ' | '.join(f"{row[f'p{n}_ms']['all']} ({min(row[f'p{n}_ms']['passes'])}–{max(row[f'p{n}_ms']['passes'])})" for n in (50, 95, 99))
    lines.append(f"| {side} | {spans} | {row['lost_updates_per_claim']} | {statistics.median(speeds):,} ({min(speeds):,}–{max(speeds):,}) |")
(out / 'summary.json').write_text(json.dumps(summary, indent=1) + '\n')
(out / 'passes.json').write_text(json.dumps({f"{r['side']}-{r['repeat']}": r for r in reports}) + '\n')
(out / 'tables.md').write_text('\n'.join(lines) + '\n')
print('\n'.join(lines), summary['sides'], sep='\n')
