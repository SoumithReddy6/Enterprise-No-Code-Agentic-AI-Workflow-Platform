"""Read timings and database counters for one cell, and compute statistics."""
import json
import math
from datetime import datetime

from sqlalchemy import create_engine, text

DONE = ('success', 'failed', 'cancelled')
SLEEP_GAP_SECONDS = 5  # Wall time minus monotonic time above this means the host slept (macOS).


def percentile(values, p):
    """Nearest-rank percentile of a list; None for an empty list."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def spread(values):
    return {'p50': percentile(values, 50), 'p95': percentile(values, 95), 'p99': percentile(values, 99)} if values else None


class Reader:
    """The harness's own read connection. It counts its queries so that a reader can subtract them."""
    def __init__(self, database_url):
        self.engine = create_engine(database_url)
        self.postgres = self.engine.dialect.name == 'postgresql'
        self.queries = 0

    def _all(self, sql):
        self.queries += 1
        with self.engine.connect() as connection:
            return connection.execute(text(sql)).all()

    def statuses(self):
        return {status: count for status, count in self._all('SELECT status, count(*) FROM runs GROUP BY status')}

    def counters(self):
        """Database-wide counters, PostgreSQL only; None on SQLite (unmeasured)."""
        if not self.postgres:
            return None
        row = self._all('SELECT xact_commit, xact_rollback, tup_inserted, tup_updated, tup_deleted '
                        'FROM pg_stat_database WHERE datname = current_database()')[0]
        return dict(zip(('commits', 'rollbacks', 'inserted', 'updated', 'deleted'), row))

    def timings(self):
        """For each run: created, first claim, finish, and the number of claims."""
        runs = {}
        for run_id, created, status, data in self._all('SELECT id, created_at, status, data FROM runs'):
            document = data if isinstance(data, dict) else json.loads(data)
            runs[run_id] = {'created': created, 'status': status, 'finished': document.get('finished_at'),
                            'error': document.get('error') or '', 'claims': [], 'successes': 0}
        for run_id, stamp, payload in self._all("SELECT run_id, timestamp, payload FROM run_events WHERE type = 'run' ORDER BY run_id, seq"):
            event = payload if isinstance(payload, dict) else json.loads(payload)
            if run_id not in runs:
                continue
            if event.get('status') == 'running':
                runs[run_id]['claims'].append(stamp)
            elif event.get('status') == 'success':
                runs[run_id]['successes'] += 1
        return runs

    def statements(self, limit=15):
        """pg_stat_statements top statements by calls for this database; None when not loaded."""
        if not self.postgres:
            return None
        try:
            rows = self._all('SELECT calls, rows, round(total_exec_time::numeric, 1), left(query, 160) FROM pg_stat_statements '
                             'WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database()) '
                             f'ORDER BY calls DESC LIMIT {int(limit)}')
        except Exception:
            return None
        return [{'calls': c, 'rows': r, 'total_ms': float(t), 'query': q} for c, r, t, q in rows]

    def reset_statements(self):
        if self.postgres:
            try:
                self._all('SELECT pg_stat_statements_reset()')
            except Exception:
                pass

    def close(self):
        self.engine.dispose()


def seconds(later, earlier):
    return (datetime.fromisoformat(later) - datetime.fromisoformat(earlier)).total_seconds()


def summarize(runs, model_latency_s, model_calls_per_run):
    finished = [r for r in runs.values() if r['status'] in DONE and r['finished'] and r['claims']]
    succeeded = [r for r in finished if r['status'] == 'success']
    first_claim = min((r['claims'][0] for r in finished), default=None)
    last_finish = max((r['finished'] for r in finished), default=None)
    drain = seconds(last_finish, first_claim) if finished else None
    exec_times = [seconds(r['finished'], r['claims'][-1]) for r in succeeded]
    errors = {}
    for r in runs.values():
        if r['status'] != 'success':
            key = (r['error'] or r['status'])[:120]
            errors[key] = errors.get(key, 0) + 1
    return {
        'completed': len(succeeded),
        'drain_seconds': drain,
        'runs_per_min': round(len(succeeded) / drain * 60, 1) if drain else None,
        'queue_wait': spread([seconds(r['claims'][0], r['created']) for r in finished]),
        'claim_to_finish': spread(exec_times),
        'engine_overhead': spread([t - model_latency_s * model_calls_per_run for t in exec_times]) if model_calls_per_run else None,
        'reclaims': sum(max(0, len(r['claims']) - 1) for r in runs.values()),
        'double_successes': sum(r.get('successes', 0) > 1 for r in runs.values()),
        'success_events': sum(r.get('successes', 0) for r in runs.values()),
        'statuses': {s: sum(r['status'] == s for r in runs.values()) for s in sorted({r['status'] for r in runs.values()})},
        'errors': errors,
        'first_claim_at': first_claim,
    }


def per_run(before, after, completed, key):
    """A database-wide counter delta divided by completed runs; None when it could not be read."""
    if not before or not after or not completed or before.get(key) is None or after.get(key) is None:
        return None
    return round((after[key] - before[key]) / completed, 1)


def idle_rates(before, after, seconds, workers):
    """Commits and rollbacks for each second and worker on an empty queue; None when unread."""
    def rate(key):
        if not before or not after or before.get(key) is None or after.get(key) is None:
            return None
        return round((after[key] - before[key]) / seconds / workers, 1)
    return {'commits_per_second_per_worker': rate('commits'), 'rollbacks_per_second_per_worker': rate('rollbacks')}


def cell_flags(runs, statuses, reclaims, double_successes, timed_out, model_calls, model_calls_per_run,
               item_requests, item_requests_per_run, lock_lines, poll_failures, clock_gap_seconds):
    """The correctness checks of spec section 2.6. Model calls are judged only without re-claims.

    A re-claim can repeat a receiver item request but never remove one, so fewer item requests
    than runs x items is always a mismatch; the exact count is required only without re-claims.
    """
    flags = []
    if timed_out:
        flags.append('timeout')
    if statuses.get('success', 0) != runs or lock_lines or poll_failures:
        flags.append('degraded')
    if not timed_out:
        if reclaims == 0 and model_calls != runs * model_calls_per_run:
            flags.append('model_call_mismatch')
        expected_items = runs * item_requests_per_run
        if item_requests < expected_items or (reclaims == 0 and item_requests != expected_items):
            flags.append('item_request_mismatch')
    if double_successes:
        flags.append('double_success')
    if clock_gap_seconds is None or clock_gap_seconds > SLEEP_GAP_SECONDS:
        flags.append('host_sleep')  # Leases and timings span a sleep; the cell is not a measurement.
    return flags
