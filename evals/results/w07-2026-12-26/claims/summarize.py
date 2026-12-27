"""Tables for the claim cells: python summarize.py <directory with <side>-<pass>/claims.json> [output.json]

For each side and worker count: the percentiles over all claims of the three passes together, and the
lowest and highest value of the three passes. The first claim of each worker process is included.
"""
import json
import statistics
import sys
from pathlib import Path

SIDES = ('before', 'cas', 'skip')


def percentile(values, n):
    return round(statistics.quantiles(values, n=100, method='inclusive')[n - 1] * 1000, 1)


def main():
    root = Path(sys.argv[1])
    reports = [json.loads(path.read_text()) for path in sorted(root.glob('*/claims.json'))]
    cells = {}
    for report in reports:
        for cell in report['cells']:
            cells.setdefault((cell['workers'], report['side']), []).append(cell)
    rows = []
    for workers in sorted({key[0] for key in cells}):
        for side in SIDES:
            passes = cells[workers, side]
            merged = [value for cell in passes for value in cell['seconds']]
            row = {'workers': workers, 'side': side, 'passes': len(passes), 'claims': len(merged),
                   'flags': sorted({flag for cell in passes for flag in cell['flags']}), 'reclaims': sum(cell['reclaims'] for cell in passes)}
            for n in (50, 95, 99):
                each = [percentile(cell['seconds'], n) for cell in passes]
                row[f'p{n}_ms'] = {'all': percentile(merged, n), 'min': min(each), 'max': max(each)}
            row['lost_updates_per_claim'] = round(sum(cell['lost_updates'] for cell in passes) / len(merged), 2)
            speeds = [cell['runs_per_min'] for cell in passes]
            row['runs_per_min'] = {'median': statistics.median(speeds), 'min': min(speeds), 'max': max(speeds)}
            rows.append(row)
    idle = [{'side': report['side'], **{key: cell[key] for key in ('workers', 'seconds', 'commits_per_second_per_worker', 'rollbacks_per_second_per_worker')}}
            for report in reports for cell in report['idle']]
    blobs = {report['side']: report['git_blobs'] for report in reports}
    print('| Workers | Side | p50 ms | p95 ms | p99 ms | Lost UPDATEs for each claim | Runs/min, median (min-max) |')
    print('|---|---|---|---|---|---|---|')
    for row in rows:
        spans = ' | '.join(f"{row[f'p{n}_ms']['all']} ({row[f'p{n}_ms']['min']}-{row[f'p{n}_ms']['max']})" for n in (50, 95, 99))
        speed = row['runs_per_min']
        print(f"| {row['workers']} | {row['side']} | {spans} | {row['lost_updates_per_claim']} | {speed['median']} ({speed['min']}-{speed['max']}) |")
    print()
    for cell in idle:
        print(cell)
    print('flags:', sorted({flag for row in rows for flag in row['flags']}), 're-claims:', sum(row['reclaims'] for row in rows),
          'claims:', sum(row['claims'] for row in rows))
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps({'git_blobs': blobs, 'postgres': reports[0]['postgres'],
                                                 'started_at': min(r['started_at'] for r in reports), 'completed_at': max(r['completed_at'] for r in reports),
                                                 'cells': rows, 'idle': idle}, indent=1) + '\n')


if __name__ == '__main__':
    main()
