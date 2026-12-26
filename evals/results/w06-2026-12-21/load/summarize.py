"""Combine the alternating passes. Usage: python summarize.py [load dir]. Writes summary.json beside the passes."""
import json, pathlib, statistics, sys

here = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).parent
read = lambda name: json.loads((here / name / 'results.json').read_text())
out = {'drain': [], 'heartbeat': {}}
for workflow in ('w3', 'w20'):
    for workers in (4, 16):
        for side in ('before', 'after'):
            cells = [c for n in (1, 2, 3) for c in read(f'{side}-{n}')['cells'] if (c['workflow'], c['workers']) == (workflow, workers)]
            assert len(cells) == 3 and all(c['completed'] == c['runs'] and not c['flags'] and not c['reclaims'] for c in cells)
            column = lambda key: [c[key] for c in cells]
            out['drain'].append({'workflow': workflow, 'workers': workers, 'side': side, 'runs_per_min': column('runs_per_min'),
                                 'median_runs_per_min': statistics.median(column('runs_per_min')),
                                 'median_commits_per_run': statistics.median(column('commits_per_run')),
                                 'median_rollbacks_per_run': statistics.median(column('rollbacks_per_run'))})
for side in ('before', 'after'):
    cell = read(f'{side}-beat')['cells'][0]
    assert cell['completed'] == cell['runs'] and not cell['flags'] and not cell['reclaims']
    beats = [s['calls'] for s in cell['statements'] if s['query'].startswith('UPDATE execution_jobs SET lease_until=')]
    assert len(beats) == 1  # Only the heartbeat sets lease_until and nothing else; each call is one commit.
    active = cell['claim_to_finish']['p50']
    out['heartbeat'][side] = {'runs': cell['runs'], 'active_seconds_p50': active, 'heartbeats': beats[0],
                              'commits_per_second_per_active_run': round(beats[0] / cell['runs'] / active, 3),
                              'commits_per_run': cell['commits_per_run'], 'rollbacks_per_run': cell['rollbacks_per_run']}
(here / 'summary.json').write_text(json.dumps(out, indent=1) + '\n')
print(json.dumps(out['heartbeat'], indent=1))
