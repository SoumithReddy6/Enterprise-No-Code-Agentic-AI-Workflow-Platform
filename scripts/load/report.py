"""results.json -> summary.md. A missing number prints as "unmeasured", never as zero."""
import json
import statistics
import sys
from pathlib import Path


def show(value, digits=1):
    return 'unmeasured' if value is None else f'{value:,.{digits}f}' if isinstance(value, float) else f'{value:,}'


def stub_line(test):
    if not test:
        return 'unmeasured'
    return f"{show(test['calls_per_second'])} calls/s ({test['calls']} calls in {show(test['seconds'], 2)} s)"


def write_summary(out):
    out = Path(out)
    report = json.loads((out / 'results.json').read_text())
    groups = {}
    for cell in report['cells']:
        groups.setdefault((cell['workflow'], cell['database'], cell['latency_ms'], cell['workers']), []).append(cell)
    machine = report['machine']
    lines = [
        '# Load baseline', '',
        '**This is recorded first-matrix evidence on one laptop, not a control for a later change. Compare a change '
        'only with before and after measured on the same cells in the same session (user decision A, 2026-12-20). '
        'It is not a capacity claim.** One laptop ran the API, the workers, the model stub and (for PostgreSQL) the database container.', '',
        f"- Commit: `{report['commit']}` (last change to `backend/app`: `{report['source_commit']}`); dirty: {report['dirty']}",
        f"- Machine: {machine['platform']}, {machine['cpu_count']} CPUs, {show(machine['memory_gb'])} GB; Python {machine['python']}",
        f"- SQLite {report['database']['sqlite']}; PostgreSQL {report['database']['postgres'] or 'not run'} "
        f"({report['database']['postgres_settings']['container']} {' '.join(report['database']['postgres_settings'].get('args', ['max_connections=500']))})",
        f"- Relay settings (in effect in the workers): {report['relay_settings']}",
        f"- Mode: {report['mode']}",
        f"- Command: `{report['command']}`",
        f"- Model stub self-test (one client, one connection): {stub_line(report.get('stub_self_test'))}", '',
        'Columns: runs/min is the median of the repeats, with the minimum and maximum. Drain time runs from the first '
        'claim to the last finish. Claim-to-finish is for one run. Commits and updated rows are database-wide deltas '
        'divided by completed runs (PostgreSQL only); they include heartbeats, idle polls and the harness\'s one status '
        'query a second.', '']
    for workflow in sorted({key[0] for key in groups}):
        lines += [f'## Workflow `{workflow}`', '',
                  '| Database | Latency ms | Workers × slots | Runs | Runs/min (min–max) | Drain s | Claim-to-finish p50 / p95 s | Commits/run | Rows updated/run | Re-claims | Flags |',
                  '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|']
        for key in sorted(k for k in groups if k[0] == workflow):
            slept = [c for c in groups[key] if 'host_sleep' in c.get('flags', [])]
            cells = [c for c in groups[key] if c not in slept]  # A repeat that spans a sleep is not a measurement.
            good = [c for c in cells if c.get('runs_per_min') is not None]
            flags = sorted({flag for c in cells for flag in c.get('flags', [])})
            if slept:
                flags.append(f"host_sleep: {len(slept)} repeat{'s' if len(slept) > 1 else ''} left out")
            if not good:
                lines.append(f"| {key[1]} | {key[2]} | {key[3]} × 4 | {groups[key][0]['runs']} | unmeasured | unmeasured | unmeasured | unmeasured | unmeasured | unmeasured | {', '.join(flags)} |")
                continue
            rates = [c['runs_per_min'] for c in good]
            median = statistics.median(rates)
            if median and (max(rates) - min(rates)) / median > 0.15:
                flags.append('noisy')
            middle = sorted(good, key=lambda c: c['runs_per_min'])[len(good) // 2]
            exec_time = middle.get('claim_to_finish') or {}
            lines.append(
                f"| {key[1]} | {key[2]} | {key[3]} × 4 | {middle['runs']} | {show(median)} ({show(min(rates))}–{show(max(rates))}) | "
                f"{show(middle['drain_seconds'], 2)} | {show(exec_time.get('p50'), 3)} / {show(exec_time.get('p95'), 3)} | "
                f"{show(middle['commits_per_run'])} | {show(middle['rows_updated_per_run'])} | {sum(c['reclaims'] for c in good)} | {', '.join(flags) or '—'} |")
        lines.append('')
    idle = report.get('idle') or []
    if idle:
        lines += ['## Idle load', '', 'Workers with an empty queue, for each second and worker (PostgreSQL only). An empty claim poll '
                  'ends its transaction without a commit, so PostgreSQL counts it as a rollback: the rollback rate is the polling load.', '',
                  '| Database | Workers | Seconds | Commits/s/worker | Rollbacks/s/worker |', '|---|---:|---:|---:|---:|']
        lines += [f"| {c['database']} | {c['workers']} | {c['seconds']} | {show(c.get('commits_per_second_per_worker'))} | "
                  f"{show(c.get('rollbacks_per_second_per_worker'))} |" for c in idle]
        lines.append('')
    lines += ['## Limits of each number', '',
              '- Runs/min: drain of a full queue; worker start-up to the first claim is reported for each cell, not included in the drain.',
              '- Queue wait: dominated by the drain order in this mode; reported, not a latency claim.',
              '- Claim-to-finish: includes the stub latency. Percentiles are nearest-rank; with 200 runs p99 is the 198th value.',
              '- Commits and rows for each run: database-wide, so they include heartbeats, idle polls and the harness\'s own '
              'status query (at most one a second; its count is `harness_queries` in results.json).',
              '- A flag `degraded` means a run did not end `success` or a worker logged a lock error or a poll failure; '
              '`model_call_mismatch`, `item_request_mismatch` and `double_success` are the correctness checks of the spec, section 2.6. '
              '`host_sleep` means the wall clock ran more than 5 s ahead of the monotonic clock during the cell: the machine slept, '
              'and the cell is not a measurement.', '']
    lines += ['## What this does not show', '',
              '- Latency below saturation (open-loop arrival): unmeasured.',
              '- Claim latency as its own number: unmeasured (no claim timestamp column exists; queue wait in a drain is the drain order).',
              '- Behavior on several hosts, with a real model, with approvals or the event stream: unmeasured.',
              '- SQL statement counts on SQLite: unmeasured.',
              '- Throughput with tuned PostgreSQL settings or a database on its own host: unmeasured.', '']
    (out / 'summary.md').write_text('\n'.join(lines))


if __name__ == '__main__':
    write_summary(sys.argv[1])
