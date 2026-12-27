"""Measure how long Store.claim_next takes, on one source tree (W07).

Run it from the root of the tree to measure; it uses that tree's own load harness and app:

  cd <tree> && python <this file> --side after-cas --strategy cas --workers 4,16,32 --out <dir>

Each cell queues all runs first, then starts the real worker processes. The worker is
scripts/scenarios/lab.py, with one wrapper around claim_next that writes a line for each call:
the seconds, whether a run came back, and the UPDATE statements that lost the race. PostgreSQL
runs in the harness's own throwaway container.
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, os.getcwd())


def worker():
    """The lab worker with a timed claim. Lines are flushed: the harness stops a worker by a signal."""
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    from backend.app.storage import Store
    from scripts.scenarios import lab

    log = open(Path(os.environ['CLAIM_TIMING_DIR']) / f'{os.getpid()}.jsonl', 'w', buffering=1)
    call, real = threading.local(), Store.claim_next

    @event.listens_for(Engine, 'after_cursor_execute')
    def count_lost(_connection, cursor, statement, _parameters, _context, _many):
        if getattr(call, 'on', False) and statement.startswith('UPDATE execution_jobs') and cursor.rowcount == 0:
            call.lost += 1

    def timed(store, *args, **kwargs):
        call.on, call.lost = True, 0
        started = time.perf_counter()
        run = None
        try:
            run = real(store, *args, **kwargs)
            return run
        finally:
            seconds = time.perf_counter() - started
            call.on = False
            log.write(json.dumps({'seconds': seconds, 'run': run is not None, 'lost': call.lost}) + '\n')

    Store.claim_next = timed
    sys.argv = ['lab', *sys.argv[2:]]
    lab.main()


def percentiles(values):
    """p50, p95 and p99 in milliseconds."""
    if len(values) < 100:
        return None
    cuts = statistics.quantiles(values, n=100, method='inclusive')
    return {name: round(cuts[index] * 1000, 2) for name, index in (('p50', 49), ('p95', 94), ('p99', 98))}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--side', required=True)
    parser.add_argument('--strategy', choices=['cas', 'skip_locked'])
    parser.add_argument('--workers', default='4,16,32')
    parser.add_argument('--runs', type=int, default=500)
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--idle-seconds', type=int, default=0)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    if args.strategy:  # The parent does not know the setting, and always uses compare-and-set.
        os.environ['RELAY_CLAIM_STRATEGY'] = args.strategy
    out = Path(args.out).resolve() / f'{args.side}-{args.repeat}'
    out.mkdir(parents=True, exist_ok=True)

    from scripts.load import run as harness
    from scripts.load.fixtures import ModelStub, self_test
    from scripts.load.stack import Stack

    start = Stack._start

    def _start(stack, role):
        if role != 'worker':
            return start(stack, role)
        timings = stack.logs / 'claims'
        timings.mkdir(exist_ok=True)
        handle = open(stack.logs / f'worker-{len(stack.processes)}.log', 'w')
        stack.handles.append(handle)
        process = subprocess.Popen([sys.executable, __file__, '--worker', 'worker', '--port', str(stack.port)], cwd=os.getcwd(),
                                   env={**stack.env, 'CLAIM_TIMING_DIR': str(timings)}, stdout=handle, stderr=subprocess.STDOUT)
        stack.processes.append(process)
        return process

    Stack._start = _start
    stub = ModelStub(0)
    try:
        self_test(stub)
    finally:
        stub.close()
    files = ('backend/app/storage.py', 'backend/app/worker.py', 'backend/app/approvals.py')
    blobs = subprocess.run(['git', 'hash-object', *files], capture_output=True, text=True, check=True).stdout.split()
    postgres = harness.PostgresServer()
    report = {'side': args.side, 'strategy': args.strategy or 'cas (the only one)', 'repeat': args.repeat,
              'git_blobs': dict(zip(files, blobs)), 'postgres': postgres.version, 'started_at': datetime.now(UTC).isoformat(), 'cells': [], 'idle': []}
    try:
        for workers in [int(value) for value in args.workers.split(',')]:
            if args.idle_seconds:
                report['idle'].append(harness.idle_cell('postgres', postgres, workers, args.idle_seconds, out))
                continue
            cell = harness.run_cell('postgres', postgres, workers, 'w3', 0, args.runs, args.repeat, out, 300)
            logs = out / 'logs' / f'postgres-w{workers:02d}-w3-0ms-r{args.repeat}' / 'claims'
            calls = [json.loads(line) for path in sorted(logs.glob('*.jsonl')) for line in path.read_text().splitlines()]
            taken = [call['seconds'] for call in calls if call['run']]
            row = {'workers': workers, 'runs': args.runs, 'claims': len(taken), 'claim_ms': percentiles(taken),
                   'empty_claims': len(calls) - len(taken), 'lost_updates': sum(call['lost'] for call in calls),
                   'lost_updates_per_claim': round(sum(call['lost'] for call in calls) / max(1, len(taken)), 2),
                   'runs_per_min': cell['runs_per_min'], 'drain_seconds': cell['drain_seconds'], 'reclaims': cell['reclaims'],
                   'clock_gap_seconds': cell['clock_gap_seconds'], 'flags': cell['flags'],
                   'seconds': [round(value, 6) for value in sorted(taken)]}
            report['cells'].append(row)
            print(args.side, {key: value for key, value in row.items() if key != 'seconds'}, flush=True)
    finally:
        postgres.close()
        report['completed_at'] = datetime.now(UTC).isoformat()
        (out / 'claims.json').write_text(json.dumps(report) + '\n')


if __name__ == '__main__':
    worker() if sys.argv[1:2] == ['--worker'] else main()
