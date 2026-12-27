"""Claim times at 16 workers, before and after the fix: python summarize.py <directory with */claims.json> <output.json>

before = 3da8a33 (blob ids in the output), after = the fix; each with skip_locked (the PostgreSQL default) and cas.
Milliseconds over all claims of the three passes, with the lowest and highest pass. Every pass is in the output.
"""
import json, statistics, sys
from pathlib import Path

def percentile(values, n): return round(statistics.quantiles(values, n=100, method='inclusive')[n - 1] * 1000, 1)

reports = sorted((json.loads(p.read_text()) for p in Path(sys.argv[1]).glob('*/claims.json')), key=lambda r: r['started_at'])
out = {'before': '3da8a33557676b935a0afac973fa0010f3e558f3', 'postgres': reports[0]['postgres'], 'started_at': reports[0]['started_at'],
       'completed_at': reports[-1]['completed_at'], 'git_blobs': {r['side'].split('-')[0]: r['git_blobs'] for r in reports}, 'sides': {}, 'passes_in_order': []}
sides = {}
for report in reports:
    cell, = report['cells']
    sides.setdefault(report['side'], []).append(cell)
    out['passes_in_order'].append({'side': report['side'], 'pass': report['repeat'], **{k: v for k, v in cell.items() if k != 'seconds'}})
print('| Strategy | Side | p50 | p95 | p99 | Lost UPDATEs for each claim | Runs/min, median (range) |\n|---|---|---|---|---|---|---|')
for side in ('before-skip', 'after-skip', 'before-cas', 'after-cas'):
    cells = sides[side]; merged = [v for c in cells for v in c['seconds']]; speeds = [c['runs_per_min'] for c in cells]
    row = {'passes': len(cells), 'claims': len(merged), 'flags': sorted({f for c in cells for f in c['flags']}), 'reclaims': sum(c['reclaims'] for c in cells)}
    for n in (50, 95, 99):
        each = [percentile(c['seconds'], n) for c in cells]
        row[f'p{n}_ms'] = {'all': percentile(merged, n), 'min': min(each), 'max': max(each)}
    row |= {'lost_updates_per_claim': round(sum(c['lost_updates'] for c in cells) / len(merged), 2), 'runs_per_min': {'median': statistics.median(speeds), 'min': min(speeds), 'max': max(speeds)}}
    out['sides'][side] = row
    when, strategy = side.split('-')
    spans = ' | '.join(f"{row[f'p{n}_ms']['all']} ({row[f'p{n}_ms']['min']}–{row[f'p{n}_ms']['max']})" for n in (50, 95, 99))
    print(f"| `{ {'skip': 'skip_locked', 'cas': 'cas'}[strategy] }` | {when} | {spans} | {row['lost_updates_per_claim']} | {row['runs_per_min']['median']:,} ({min(speeds):,}–{max(speeds):,}) |".replace('` ', '`').replace(' `', '`').replace('|`', '| `').replace('`|', '` |'))
print('flags:', sorted({f for r in out['sides'].values() for f in r['flags']}), 're-claims:', sum(r['reclaims'] for r in out['sides'].values()), 'claims:', sum(r['claims'] for r in out['sides'].values()))
Path(sys.argv[2]).write_text(json.dumps(out, indent=1) + '\n')
