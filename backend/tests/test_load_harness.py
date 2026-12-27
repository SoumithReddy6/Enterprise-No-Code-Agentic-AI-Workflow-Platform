"""The load harness (scripts/load) measures honestly and cannot touch the user's data.

Spec: docs/specs/load-baseline-harness.md, tests H01-H08 (section 6). H08 starts the real API
and one real worker process for ten runs; it must stay under 60 s.
"""
import json
import time

import httpx
import pytest

from backend.app.compiler import validate_workflow
from backend.app.models import Workflow
from backend.app.tool_service import jira_items
from scripts.load import fixtures, measure, report, run, stack, workflows

PLACEHOLDERS = {'jira': 'connection-jira', 'http': 'connection-http'}


def test_the_three_workflows_are_valid():
    assert sorted(workflows.WORKFLOWS) == ['loop50', 'w20', 'w3']
    for name, spec in workflows.WORKFLOWS.items():
        assert validate_workflow(Workflow.model_validate(spec.build(PLACEHOLDERS))) == [], name


def test_w20_has_twenty_nodes_and_one_model_call():
    nodes = workflows.w20(PLACEHOLDERS)['nodes']
    assert len(nodes) == 20
    assert [n['id'] for n in nodes if n['type'] == 'agent'] == ['agent']
    assert workflows.WORKFLOWS['w20'].model_calls == 1


def test_loop50_reads_fifty_items_and_calls_the_receiver_once_for_each():
    flow = workflows.loop50(PLACEHOLDERS)
    by_id = {n['id']: n for n in flow['nodes']}
    assert by_id['list']['type'] == 'tool_jira' and by_id['list']['config']['connection_id'] == 'connection-jira'
    assert by_id['item']['config'] == {'connection_id': 'connection-http', 'method': 'GET', 'path': '/item'}
    assert by_id['each']['config']['max_items'] == 50
    spec = workflows.WORKFLOWS['loop50']
    assert (spec.model_calls, spec.item_requests, spec.runs) == (0, 50, 40)
    assert (workflows.WORKFLOWS['w3'].runs, workflows.WORKFLOWS['w20'].runs) == (200, 200)
    receiver = fixtures.Receiver(0)
    try:
        listing = httpx.get(receiver.url + '/rest/api/3/search/jql', params={'jql': 'load', 'maxResults': 20}, trust_env=False)
        # The real Jira projection reads all 50 rows; nothing is cut.
        items = jira_items(listing.text, 'search', receiver.url)
        assert len(items['items']) == 50 and items['truncated'] is False
        assert httpx.get(receiver.url + '/item', trust_env=False).json() == {}
        assert (receiver.lists, receiver.items) == (1, 1)
    finally:
        receiver.close()


def test_the_model_stub_counts_only_chat_calls():
    stub = fixtures.ModelStub(0)
    try:
        tags = httpx.get(stub.url + '/api/tags', trust_env=False).json()
        assert [m['name'] for m in tags['models']] == [workflows.MODEL]
        assert 'completion' in httpx.post(stub.url + '/api/show', json={'model': workflows.MODEL}, trust_env=False).json()['capabilities']
        assert stub.calls == 0
        answer = httpx.post(stub.url + '/api/chat', json={'model': workflows.MODEL}, trust_env=False).json()
        assert (answer['prompt_eval_count'], answer['eval_count']) == (100, 50)
        assert stub.calls == 1
        assert fixtures.self_test(stub, 20)['calls'] == 20 and stub.calls == 21
    finally:
        stub.close()


def test_percentiles_use_nearest_rank():
    values = list(range(1, 201))
    assert (measure.percentile(values, 50), measure.percentile(values, 95), measure.percentile(values, 99)) == (100, 190, 198)
    assert measure.percentile([], 95) is None


def test_stack_refuses_a_directory_without_the_marker(tmp_path):
    with pytest.raises(RuntimeError, match='isolation marker'):
        stack.check_isolated(tmp_path, f'sqlite:///{tmp_path}/relay.db')


def test_stack_refuses_a_database_not_named_for_load(tmp_path):
    (tmp_path / stack.MARKER).touch()
    with pytest.raises(RuntimeError, match='relay_load_'):
        stack.check_isolated(tmp_path, 'postgresql+psycopg://relay:x@127.0.0.1:55432/relay')
    stack.check_isolated(tmp_path, 'postgresql+psycopg://relay:x@127.0.0.1:55432/relay_load_001')


def test_stack_refuses_a_sqlite_file_outside_the_isolated_directory(tmp_path):
    (tmp_path / stack.MARKER).touch()
    with pytest.raises(RuntimeError, match='inside the isolated'):
        stack.check_isolated(tmp_path, 'sqlite:////tmp/other/relay.db')


def test_the_processes_get_the_receiver_port_and_the_recorded_action_budget(tmp_path):
    (tmp_path / stack.MARKER).touch()
    harness = stack.Stack(tmp_path, f'sqlite:///{tmp_path}/relay.db', 'http://127.0.0.1:9', 4321, tmp_path / 'logs')
    try:
        assert harness.env['AGENT_RUN_BUDGET'] == '200' == str(stack.RUN_BUDGET)
        assert harness.env['SCENARIO_FIXTURE_PORT'] == '4321'
        assert harness.receiver == 'http://scenario-provider.invalid:4321'
    finally:
        harness.close()


def run_row(status='success', claims=1, error='', successes=None):
    stamps = ['2026-11-16T00:00:01+00:00', '2026-11-16T00:00:31+00:00'][:claims]
    return {'created': '2026-11-16T00:00:00+00:00', 'status': status, 'finished': '2026-11-16T00:00:33+00:00',
            'error': error, 'claims': stamps, 'successes': (1 if status == 'success' else 0) if successes is None else successes}


def test_summary_counts_failures_reclaims_and_double_successes():
    result = measure.summarize({'a': run_row(), 'b': run_row('failed', error='boom'), 'c': run_row(claims=2),
                                'd': run_row(successes=2)}, 0, 1)
    assert result['completed'] == 3
    assert result['statuses'] == {'failed': 1, 'success': 3}
    assert result['errors'] == {'boom': 1}
    assert result['reclaims'] == 1
    assert result['double_successes'] == 1
    assert result['drain_seconds'] == 32.0  # First claim to last finish.
    reclaimed = measure.summarize({'c': run_row(claims=2)}, 0, 1)
    assert reclaimed['claim_to_finish']['p50'] == 2.0  # From the last claim of the run.


def clean(**changes):
    facts = {'runs': 10, 'statuses': {'success': 10}, 'reclaims': 0, 'double_successes': 0, 'timed_out': False,
             'model_calls': 10, 'model_calls_per_run': 1, 'item_requests': 0, 'item_requests_per_run': 0,
             'lock_lines': 0, 'poll_failures': 0, 'clock_gap_seconds': 0.0}
    return {**facts, **changes}


def test_a_cell_with_a_failed_run_is_flagged_degraded():
    assert measure.cell_flags(**clean()) == []
    assert measure.cell_flags(**clean(statuses={'success': 9, 'failed': 1})) == ['degraded']


@pytest.mark.parametrize('changes, flag', [
    ({'timed_out': True, 'statuses': {'success': 4, 'queued': 6}, 'model_calls': 4}, 'timeout'),
    ({'model_calls': 11}, 'model_call_mismatch'),
    ({'model_calls': 0, 'model_calls_per_run': 0, 'item_requests': 499, 'item_requests_per_run': 50}, 'item_request_mismatch'),
    ({'double_successes': 1}, 'double_success'),
    ({'lock_lines': 3}, 'degraded'),
    ({'poll_failures': 1}, 'degraded'),
    # The host slept: the wall clock ran on while the monotonic clock stopped (seen on 2026-12-14).
    ({'clock_gap_seconds': 900.0}, 'host_sleep'),
])
def test_each_correctness_breach_sets_its_flag(changes, flag):
    assert flag in measure.cell_flags(**clean(**changes))


def test_a_small_clock_gap_is_not_a_sleep():
    assert measure.cell_flags(**clean(clock_gap_seconds=4.9)) == []
    assert measure.cell_flags(**clean(clock_gap_seconds=5.1)) == ['host_sleep']


def test_call_counts_are_not_compared_when_a_run_was_reclaimed():
    # A re-claimed run may repeat a call; the count is then reported, not judged.
    assert 'model_call_mismatch' not in measure.cell_flags(**clean(reclaims=1, model_calls=11))


def test_missing_item_requests_are_flagged_even_after_a_reclaim():
    # W05 review R1: a re-claim can repeat an item request, never remove one.
    loop = {'runs': 40, 'statuses': {'success': 40}, 'model_calls': 0, 'model_calls_per_run': 0,
            'item_requests_per_run': 50}
    assert 'item_request_mismatch' in measure.cell_flags(**clean(**loop, reclaims=1, item_requests=1999))
    assert 'item_request_mismatch' not in measure.cell_flags(**clean(**loop, reclaims=1, item_requests=2001))
    assert 'item_request_mismatch' in measure.cell_flags(**clean(**loop, reclaims=0, item_requests=2001))
    assert measure.cell_flags(**clean(**loop, reclaims=0, item_requests=2000)) == []


def fake_cell(monkeypatch, tmp_path, runs, wall_gap):
    """run_cell with fake processes and clocks (W05 review R3): only its own wiring is real.

    The stub records one call for each submitted run. After the first wall-clock read, the wall
    clock is wall_gap seconds ahead of the monotonic clock, as after a host sleep.
    """
    state = {}

    class Stub:
        url = 'http://unused.invalid'
        def __init__(self, *args): self.calls = 0; state['stub'] = self
        def reset(self): self.calls = 0
        def close(self): pass

    class Receiver:
        port = 0
        def __init__(self, *args): self.items = 0
        def reset(self): self.items = 0
        def close(self): pass

    class Stack:
        connections = {}
        def __init__(self, *args): pass
        def start_api(self, *args): pass
        def submit(self, workflow, n): state['runs'] = n
        def start_workers(self, n): state['stub'].calls = state['runs']
        def worker_log_counts(self): return {'database is locked': 0, 'poll_failure': 0}
        def close(self): pass

    class Reader:
        queries = 0
        def __init__(self, *args): pass
        def reset_statements(self): pass
        def counters(self): return None
        def statuses(self): return {'success': state['runs']}
        def statements(self): return None
        def timings(self):
            return {str(i): run_row() for i in range(state['runs'])}
        def close(self): pass

    class Clock:
        def __init__(self): self.wall_reads = 0; self.ticks = 0
        def time(self): self.wall_reads += 1; return 1000.0 + (wall_gap if self.wall_reads > 1 else 0)
        def monotonic(self): self.ticks += 1; return self.ticks * 0.001
        def sleep(self, seconds): pass

    for name, value in {'ModelStub': Stub, 'Receiver': Receiver, 'Stack': Stack, 'Reader': Reader,
                        'time': Clock()}.items():
        monkeypatch.setattr(run, name, value)
    return run.run_cell('sqlite', None, 1, 'w3', 0, runs, 1, tmp_path, 10)


def test_the_cell_reports_the_stub_call_count_it_observed(monkeypatch, tmp_path):
    cell = fake_cell(monkeypatch, tmp_path, runs=3, wall_gap=0)
    assert cell['runs'] == 3 and cell['model_calls'] == 3 and cell['flags'] == [], cell


def test_the_cell_measures_the_clock_gap_and_flags_a_sleep(monkeypatch, tmp_path):
    cell = fake_cell(monkeypatch, tmp_path, runs=3, wall_gap=600)
    assert cell['clock_gap_seconds'] > 599 and 'host_sleep' in cell['flags'], cell


def test_a_missing_counter_is_null_not_zero(tmp_path):
    assert measure.per_run(None, None, 10, 'commits') is None
    assert measure.per_run({'commits': 5}, {'commits': 105}, 0, 'commits') is None
    assert measure.per_run({'commits': 5}, {'commits': 105}, 10, 'commits') == 10.0
    cell = {'database': 'sqlite', 'workers': 1, 'workflow': 'w3', 'latency_ms': 0, 'runs': 10, 'repeat': 1,
            'runs_per_min': 100.0, 'drain_seconds': 6.0, 'claim_to_finish': {'p50': 0.1, 'p95': 0.2, 'p99': 0.2},
            'commits_per_run': None, 'rows_updated_per_run': None, 'reclaims': 0, 'flags': []}
    (tmp_path / 'results.json').write_text(json.dumps({
        'commit': 'c', 'source_commit': 's', 'dirty': False, 'command': 'x', 'mode': 'm', 'relay_settings': {},
        'machine': {'platform': 'p', 'cpu_count': 1, 'memory_gb': None, 'python': '3'},
        'database': {'sqlite': '3', 'postgres': None, 'postgres_settings': {'container': 'none'}},
        'stub_self_test': None, 'idle': [{'database': 'sqlite', 'workers': 1, 'seconds': 30, 'commits_per_second_per_worker': None}],
        'cells': [cell]}))
    report.write_summary(tmp_path)
    summary = (tmp_path / 'summary.md').read_text()
    row = next(line for line in summary.splitlines() if line.startswith('| sqlite | 0 |'))
    assert row.count('unmeasured') == 2 and ' 0.0 ' not in row
    idle = next(line for line in summary.splitlines() if line.startswith('| sqlite | 1 | 30'))
    assert 'unmeasured' in idle
    first = summary.split('\n\n')[1]
    assert 'not a capacity claim' in first
    # W05 re-check R4 (user decision A, 2026-12-20): recorded evidence, not a control for a later change.
    assert 'not a control for a later change' in first
    assert 'same cells in the same session' in first and 'decision A' in first
    assert 'baseline for later changes' not in first


def write_report(tmp_path, cells, idle=()):
    (tmp_path / 'results.json').write_text(json.dumps({
        'commit': 'c', 'source_commit': 's', 'dirty': False, 'command': 'x', 'mode': 'm', 'relay_settings': {},
        'machine': {'platform': 'p', 'cpu_count': 1, 'memory_gb': None, 'python': '3'},
        'database': {'sqlite': '3', 'postgres': None, 'postgres_settings': {'container': 'none'}},
        'stub_self_test': None, 'idle': list(idle), 'cells': cells}))
    report.write_summary(tmp_path)
    return (tmp_path / 'summary.md').read_text()


def test_a_repeat_that_spans_a_host_sleep_is_left_out_of_the_median(tmp_path):
    base = {'database': 'sqlite', 'workers': 1, 'workflow': 'loop50', 'latency_ms': 200, 'runs': 40,
            'drain_seconds': 120.0, 'claim_to_finish': {'p50': 12.0, 'p95': 12.5, 'p99': 12.5},
            'commits_per_run': None, 'rows_updated_per_run': None, 'reclaims': 0, 'flags': []}
    cells = [{**base, 'repeat': 1, 'runs_per_min': 20.0}, {**base, 'repeat': 3, 'runs_per_min': 20.5},
             {**base, 'repeat': 2, 'runs_per_min': 3.3, 'reclaims': 4, 'flags': ['host_sleep']}]
    row = next(line for line in write_report(tmp_path, cells).splitlines() if line.startswith('| sqlite | 200 |'))
    assert '20.2 (20.0–20.5)' in row and '3.3' not in row, row
    assert '| 0 |' in row  # The sleep repeat's re-claims are not counted either.
    assert 'host_sleep: 1 repeat left out' in row and 'noisy' not in row, row


def test_idle_rates_count_commits_and_rollbacks_and_stay_null_without_counters(tmp_path):
    before, after = {'commits': 100, 'rollbacks': 1000}, {'commits': 130, 'rollbacks': 1600}
    assert measure.idle_rates(before, after, 30, 2) == {'commits_per_second_per_worker': 0.5,
                                                         'rollbacks_per_second_per_worker': 10.0}
    assert measure.idle_rates(None, None, 30, 2) == {'commits_per_second_per_worker': None,
                                                     'rollbacks_per_second_per_worker': None}
    idle = [{'database': 'postgres', 'workers': 2, 'seconds': 30, 'commits_per_second_per_worker': 0.5,
             'rollbacks_per_second_per_worker': 10.0}]
    summary = write_report(tmp_path, [], idle)
    assert '| postgres | 2 | 30 | 0.5 | 10.0 |' in summary


def test_the_recorded_command_has_no_local_path():
    argv = ['/Users/someone/repo/scripts/load/run.py', '--db', 'sqlite', '--out', 'evals/results/x']
    assert run.command_line(argv) == '.venv/bin/python -m scripts.load.run --db sqlite --out evals/results/x'


@pytest.mark.parametrize('setting, lease, heartbeat', [(None, 30, 10), ('6', 6, 2)])
def test_the_report_records_the_effective_lease_and_heartbeat_interval(monkeypatch, tmp_path, setting, lease, heartbeat):
    """W06 review R2: the workers inherit RELAY_LEASE_SECONDS, so the report must not assume the default."""
    if setting is None:
        monkeypatch.delenv('RELAY_LEASE_SECONDS', raising=False)
    else:
        monkeypatch.setenv('RELAY_LEASE_SECONDS', setting)
    monkeypatch.setattr(run.sys, 'argv', ['run.py', '--workers', '1', '--workflow', 'w3', '--repeats', '1',
                                          '--idle-seconds', '0', '--allow-dirty', '--out', str(tmp_path)])
    worker_settings = []

    def run_cell(*args):  # No process starts; a real Stack shows the environment that a worker would get.
        (tmp_path / stack.MARKER).touch()
        harness = stack.Stack(tmp_path, f'sqlite:///{tmp_path}/relay.db', 'http://127.0.0.1:9', 4321, tmp_path / 'logs')
        worker_settings.append(harness.env.get('RELAY_LEASE_SECONDS'))
        harness.close()
        raise RuntimeError('no cell in this test')
    monkeypatch.setattr(run, 'run_cell', run_cell)
    monkeypatch.setattr(report, 'write_summary', lambda out: None)
    run.main()
    recorded = json.loads((tmp_path / 'results.json').read_text())['relay_settings']
    assert worker_settings == [setting]
    assert (recorded['lease_seconds'], recorded['heartbeat_seconds']) == (lease, heartbeat)


def test_the_report_records_the_claim_strategy_and_the_idle_poll(monkeypatch):
    """W07: the report must name the settings that the workers use, not the ones of W05."""
    monkeypatch.delenv('RELAY_CLAIM_STRATEGY', raising=False)
    recorded = run.relay_settings()
    assert recorded['claim_strategy'] == {'sqlite': 'cas', 'postgres': 'skip_locked'}
    assert recorded['idle_poll_seconds'] == [0.1, 2.0] and recorded['slots_per_worker'] == run.SLOTS
    monkeypatch.setenv('RELAY_CLAIM_STRATEGY', 'cas')
    assert run.relay_settings()['claim_strategy'] == {'sqlite': 'cas', 'postgres': 'cas'}


def test_an_invalid_lease_setting_starts_no_database_container(monkeypatch, tmp_path):
    """W06 re-check R7: the setting was refused after the container started, and nothing stopped it."""
    started = []

    def postgres_server():
        started.append('container')
        raise AssertionError('the harness started PostgreSQL before it read the setting')
    monkeypatch.setattr(run, 'PostgresServer', postgres_server)
    monkeypatch.setenv('RELAY_LEASE_SECONDS', '4')
    monkeypatch.setattr(run.sys, 'argv', ['run.py', '--db', 'postgres', '--allow-dirty', '--out', str(tmp_path)])
    with pytest.raises(ValueError, match='RELAY_LEASE_SECONDS must be an integer between 5 and 600'):
        run.main()
    assert started == []


def test_the_matrix_runs_32_workers_only_on_postgres():
    cells = run.matrix(['sqlite', 'postgres'], [1, 32], ['w3'], [0], 1)
    assert [(c['database'], c['workers']) for c in cells] == [('sqlite', 1), ('postgres', 1), ('postgres', 32)]


def test_smoke_cell_drains_ten_runs(tmp_path):
    started = time.monotonic()
    cell = run.run_cell('sqlite', None, 1, 'w3', 0, 10, 1, tmp_path, 50)
    assert time.monotonic() - started < 60
    assert cell['statuses'] == {'success': 10}, cell
    assert cell['model_calls'] == 10 and cell['reclaims'] == 0 and cell['double_successes'] == 0
    assert cell['success_events'] == 10  # The double-success check reads real run events.
    assert cell['runs_per_min'] > 0 and cell['flags'] == [], cell
    assert cell['commits_per_run'] is None  # SQLite has no statement counters.
    assert cell['clock_gap_seconds'] is not None and abs(cell['clock_gap_seconds']) < 5
    assert cell['sqlite_bytes']['after'] > 0
