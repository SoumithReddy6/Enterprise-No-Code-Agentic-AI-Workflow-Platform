"""Run the load baseline: a closed-queue drain for each (database, workers, workflow, latency) cell.

Example (the card's matrix; more than 20 minutes):
  .venv/bin/python -m scripts.load.run --db sqlite,postgres --workers 1,4,16 --workflow w3,w20,loop50 \
      --latency-ms 0,200 --repeats 3 --out evals/results/load-baseline-<date>

Runs for each cell default to the workflow's own count (200 for w3 and w20, 40 for loop50).
32 workers run only on PostgreSQL. After the cells, one idle cell for each (database, workers).

PostgreSQL runs in a throwaway container that this script starts and removes. It never uses
another database. Spec: docs/specs/load-baseline-harness.md.
"""
import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, text

from backend.app.storage import claim_strategy, integer_setting, lease_setting
from backend.app.worker import FIRST_IDLE_SECONDS, MAX_IDLE_SECONDS

from .fixtures import ModelStub, Receiver, self_test
from .measure import DONE, Reader, cell_flags, idle_rates, per_run, seconds, summarize
from .stack import MARKER, ROOT, RUN_BUDGET, Stack, free_port
from .workflows import MODEL, WORKFLOWS

SLOTS = integer_setting('RELAY_WORKER_SLOTS', 4, 1, 64)  # As backend/app/worker.py reads it.
POSTGRES_ARGS = ['-c', 'max_connections=500', '-c', 'shared_preload_libraries=pg_stat_statements']


class PostgresServer:
    """A throwaway PostgreSQL container; one new database for each cell."""
    def __init__(self):
        self.port = free_port()
        self.name = f'relay-load-pg-{os.getpid()}'
        subprocess.run(['docker', 'run', '-d', '--rm', '--name', self.name, '-e', 'POSTGRES_PASSWORD=load',
                        '-p', f'127.0.0.1:{self.port}:5432', 'postgres:17-alpine', *POSTGRES_ARGS],
                       check=True, capture_output=True)
        self.admin = f'postgresql+psycopg://postgres:load@127.0.0.1:{self.port}/postgres'
        deadline = time.monotonic() + 60
        while True:
            try:
                with create_engine(self.admin).connect() as connection:
                    self.version = connection.execute(text('SHOW server_version')).scalar()
                break
            except Exception:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.5)
        self.count = 0

    def new_database(self):
        self.count += 1
        name = f'relay_load_{self.count:03d}'
        engine = create_engine(self.admin, isolation_level='AUTOCOMMIT')
        with engine.connect() as connection:
            connection.execute(text(f'CREATE DATABASE {name}'))
        engine.dispose()
        url = f'postgresql+psycopg://postgres:load@127.0.0.1:{self.port}/{name}'
        engine = create_engine(url, isolation_level='AUTOCOMMIT')
        with engine.connect() as connection:
            connection.execute(text('CREATE EXTENSION IF NOT EXISTS pg_stat_statements'))
        engine.dispose()
        return url

    def close(self):
        subprocess.run(['docker', 'rm', '-f', self.name], capture_output=True)


def command_line(argv):
    """The command as a reader types it from the repository root: no local path is recorded."""
    return ' '.join(['.venv/bin/python -m scripts.load.run', *argv[1:]])


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def sqlite_bytes(directory):
    """The SQLite database file and its journal files, in bytes."""
    return sum(path.stat().st_size for path in Path(directory).glob('relay.db*') if path.is_file())


def database_url(database, postgres, directory):
    return postgres.new_database() if database == 'postgres' else f'sqlite:///{directory}/relay.db'


def run_cell(database, postgres, workers, workflow_name, latency_ms, runs, repeat, out, timeout):
    spec = WORKFLOWS[workflow_name]
    label = f'{database}-w{workers:02d}-{workflow_name}-{latency_ms}ms-r{repeat}'
    stub, receiver = ModelStub(latency_ms), Receiver(latency_ms)
    timed_out = False
    with tempfile.TemporaryDirectory(prefix='relay-load-') as directory:
        (Path(directory) / MARKER).touch()
        url = database_url(database, postgres, directory)
        stack = Stack(directory, url, stub.url, receiver.port, Path(out) / 'logs' / label)
        reader = None
        try:
            stack.start_api(MODEL)
            started = time.monotonic()
            stack.submit(spec.build(stack.connections), runs)
            submit_seconds = time.monotonic() - started
            reader = Reader(url)
            stub.reset()
            receiver.reset()
            reader.reset_statements()
            size_before = sqlite_bytes(directory) if database == 'sqlite' else None
            before = reader.counters()
            workers_started_at = datetime.now(timezone.utc).isoformat()
            wall_start, monotonic_start = time.time(), time.monotonic()
            stack.start_workers(workers)
            deadline = time.monotonic() + timeout
            while True:
                statuses = reader.statuses()
                if sum(count for status, count in statuses.items() if status in DONE) >= runs:
                    break
                if time.monotonic() > deadline:
                    timed_out = True
                    break
                time.sleep(1)
            time.sleep(2)  # PostgreSQL publishes its statistics with a short delay.
            clock_gap = round((time.time() - wall_start) - (time.monotonic() - monotonic_start), 2)
            after = reader.counters()
            statements = reader.statements()
            model_calls, item_requests = stub.calls, receiver.items
            result = summarize(reader.timings(), latency_ms / 1000, spec.model_calls)
            size_after = sqlite_bytes(directory) if database == 'sqlite' else None
        finally:
            stack.close()
            if reader:
                reader.close()
            stub.close()
            receiver.close()
        log_counts = stack.worker_log_counts()
    completed = result['completed']
    flags = cell_flags(runs=runs, statuses=result['statuses'], reclaims=result['reclaims'],
                       double_successes=result['double_successes'], timed_out=timed_out,
                       model_calls=model_calls, model_calls_per_run=spec.model_calls,
                       item_requests=item_requests, item_requests_per_run=spec.item_requests,
                       lock_lines=log_counts['database is locked'], poll_failures=log_counts['poll_failure'],
                       clock_gap_seconds=clock_gap)
    first_claim = result.pop('first_claim_at')
    startup = seconds(first_claim, workers_started_at) if first_claim else None
    cell = {'database': database, 'workers': workers, 'slots': SLOTS, 'workflow': workflow_name, 'latency_ms': latency_ms,
            'runs': runs, 'repeat': repeat, 'submit_seconds': round(submit_seconds, 2),
            'worker_start_to_first_claim_seconds': round(startup, 2) if startup is not None else None,
            **result, 'model_calls': model_calls, 'item_requests': item_requests,
            'commits_per_run': per_run(before, after, completed, 'commits'),
            'rollbacks_per_run': per_run(before, after, completed, 'rollbacks'),
            'rows_inserted_per_run': per_run(before, after, completed, 'inserted'),
            'rows_updated_per_run': per_run(before, after, completed, 'updated'),
            'sqlite_bytes': {'before': size_before, 'after': size_after} if database == 'sqlite' else None,
            'statements': statements, 'worker_log_lines': log_counts, 'clock_gap_seconds': clock_gap,
            'harness_queries': reader.queries if reader else None, 'flags': flags}
    print(f"{label}: {cell['runs_per_min']} runs/min, drain {cell['drain_seconds']} s, "
          f"commits/run {cell['commits_per_run']}, reclaims {cell['reclaims']}, flags {flags}", flush=True)
    return cell


def idle_cell(database, postgres, workers, idle_seconds, out):
    """W workers and an empty queue for idle_seconds: database commits for each second and worker."""
    label = f'{database}-w{workers:02d}-idle'
    stub, receiver = ModelStub(0), Receiver(0)
    with tempfile.TemporaryDirectory(prefix='relay-load-') as directory:
        (Path(directory) / MARKER).touch()
        url = database_url(database, postgres, directory)
        stack = Stack(directory, url, stub.url, receiver.port, Path(out) / 'logs' / label)
        reader = None
        try:
            stack.start_api(MODEL)
            stack.start_workers(workers)
            reader = Reader(url)
            time.sleep(5)  # Let every worker reach its idle loop.
            before = reader.counters()
            time.sleep(idle_seconds)
            after = reader.counters()
        finally:
            stack.close()
            if reader:
                reader.close()
            stub.close()
            receiver.close()
    rates = idle_rates(before, after, idle_seconds, workers)
    cell = {'database': database, 'workers': workers, 'seconds': idle_seconds, **rates,
            'harness_queries': reader.queries if reader else None}
    print(f'{label}: {rates}', flush=True)
    return cell


def matrix(databases, workers, workflows, latencies, repeats):
    """The cells in run order. 32 workers run only on PostgreSQL (spec section 2.4, step 5)."""
    return [{'database': d, 'workflow': f, 'latency_ms': l, 'workers': w, 'repeat': r}
            for d in databases for f in workflows for l in latencies for w in workers
            if not (w == 32 and d != 'postgres') for r in range(1, repeats + 1)]


def relay_settings():
    """The settings in effect in the workers: they inherit this process's environment (stack.py)."""
    lease = lease_setting()
    return {'slots_per_worker': SLOTS, 'lease_seconds': lease,
            'heartbeat_seconds': max(0.2, lease / 3),  # backend/app/worker.py, before the ±10% jitter
            'idle_poll_seconds': [FIRST_IDLE_SECONDS, MAX_IDLE_SECONDS],  # Doubles while the queue is empty.
            'claim_strategy': {'sqlite': claim_strategy('sqlite'), 'postgres': claim_strategy('postgresql')},
            'run_timeout_seconds': 120, 'AGENT_RUN_BUDGET': RUN_BUDGET}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db', default='sqlite')
    parser.add_argument('--workers', default='1,4,16')
    parser.add_argument('--workflow', default='w3,w20,loop50')
    parser.add_argument('--latency-ms', default='0')
    parser.add_argument('--runs', type=int, default=None, help="runs for each cell; default: the workflow's own count")
    parser.add_argument('--idle-seconds', type=int, default=30, help='0 skips the idle cells')
    parser.add_argument('--idle-only', action='store_true', help='run only the idle cells')
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--timeout', type=int, default=600)
    parser.add_argument('--out', required=True)
    parser.add_argument('--allow-dirty', action='store_true')
    args = parser.parse_args()
    dirty = bool(git('status', '--porcelain', '--', 'backend/app'))
    if dirty and not args.allow_dirty:
        raise SystemExit('backend/app has uncommitted changes; a baseline must name one commit.')
    settings = relay_settings()  # Before the container starts: an invalid RELAY_LEASE_SECONDS stops here.
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    databases = args.db.split(',')
    postgres = PostgresServer() if 'postgres' in databases else None
    import sqlite3
    memory = None
    try:
        memory = round(int(subprocess.run(['sysctl', '-n', 'hw.memsize'], capture_output=True, text=True).stdout) / 2**30)
    except (ValueError, OSError):
        pass
    report = {'commit': git('rev-parse', 'HEAD'), 'source_commit': git('log', '-1', '--format=%H', '--', 'backend/app'),
              'dirty': dirty, 'started_at': datetime.now(timezone.utc).isoformat(), 'command': command_line(sys.argv),
              'machine': {'platform': platform.platform(), 'processor': platform.processor(), 'cpu_count': os.cpu_count(),
                          'memory_gb': memory, 'python': platform.python_version()},
              'database': {'sqlite': sqlite3.sqlite_version, 'postgres': postgres.version if postgres else None,
                           'postgres_settings': {'container': 'postgres:17-alpine in Docker on this machine; image defaults except',
                                                 'args': POSTGRES_ARGS}},
              'relay_settings': settings,
              'mode': 'closed-queue drain: all runs are queued before the workers start', 'cells': [], 'idle': []}
    stub = ModelStub(0)
    try:
        report['stub_self_test'] = self_test(stub)
    finally:
        stub.close()
    workers_list = [int(v) for v in args.workers.split(',')]
    try:
        for plan in matrix(databases, workers_list, [] if args.idle_only else args.workflow.split(','),
                           [int(v) for v in args.latency_ms.split(',')], args.repeats):
            runs = args.runs or WORKFLOWS[plan['workflow']].runs
            try:
                cell = run_cell(plan['database'], postgres, plan['workers'], plan['workflow'], plan['latency_ms'],
                                runs, plan['repeat'], out, args.timeout)
            except Exception as exc:  # One failed cell must not lose the others.
                cell = {**plan, 'runs': runs, 'flags': ['harness_error'], 'error': f'{type(exc).__name__}: {exc}'[:300]}
                print(cell, flush=True)
            if dirty:
                cell['flags'].append('dirty')
            report['cells'].append(cell)
            (out / 'results.json').write_text(json.dumps(report, indent=2))
        if args.idle_seconds:
            for database in databases:
                for workers in workers_list:
                    if workers == 32 and database != 'postgres':
                        continue
                    try:
                        report['idle'].append(idle_cell(database, postgres, workers, args.idle_seconds, out))
                    except Exception as exc:
                        report['idle'].append({'database': database, 'workers': workers, 'seconds': args.idle_seconds,
                                               'commits_per_second_per_worker': None, 'error': f'{type(exc).__name__}: {exc}'[:300]})
                    (out / 'results.json').write_text(json.dumps(report, indent=2))
    finally:
        if postgres:
            postgres.close()
    report['completed_at'] = datetime.now(timezone.utc).isoformat()
    (out / 'results.json').write_text(json.dumps(report, indent=2))
    from .report import write_summary
    write_summary(out)


if __name__ == '__main__':
    main()
