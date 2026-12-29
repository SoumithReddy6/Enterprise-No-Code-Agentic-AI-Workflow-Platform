"""An Agent's memory entry commits with the checkpoint that covers the Agent (DEF-06).

Card: docs/tasks/09-DEF-06-fenced-memory-write.md. The entry travels with the Agent's outputs to
the event that saves them, and Store.worker_event writes it in that event's fenced transaction:

- a flow step: its success event, with its checkpoint;
- a For each body: the item's event, with the item's result;
- a specialist: the event of the Agent that called it, because a specialist has no checkpoint. The
  caller's frame keeps the entry while the caller waits for an approval or resumes after a write.

`test_def06_...` moved here from backend/tests/defects/. PostgreSQL cases run only with
RELAY_TEST_POSTGRES_URL, each in a temporary schema.
"""
import json
import threading

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import event as sa_event
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.accounting_state import zero_snapshot
from backend.app.agent_memory import MemoryService
from backend.app.models import Workflow
from backend.app.worker import Worker
from backend.tests.defects.conftest import call, final, script_model
from backend.tests.test_agent_write_resume import ACCEPTED, X, loop_agent_flow, model_by_prompt, resume, setup, start
from backend.tests.test_parallel_accounting import database


@pytest.fixture(params=['sqlite', 'postgres'])
def client(request, tmp_path, monkeypatch):
    from backend.app.main import create_app
    monkeypatch.setenv('VECTOR_DATA_DIR', str(tmp_path / 'vectors'))
    with database(request.param, tmp_path) as url:
        app = create_app(url, Fernet.generate_key(), auth_enabled=False, embedded_worker=False)
        with TestClient(app) as c:
            yield c
        app.state.store.engine.dispose()


def memory_agent(id, key='k', **node):
    return {'id': id, 'type': 'agent', 'config': {'provider': 'demo', 'role': 'memory', 'memory_key': key}, **node}


def memory_flow(after=(), contract=1):
    """Input -> memory Agent -> (plain Agent ->) Response."""
    steps = ['input', 'agent', *[n['id'] for n in after], 'out']
    return Workflow.model_validate({'version': 1, 'contract': contract, 'name': 'Memory', 'nodes': [
        {'id': 'input', 'type': 'chat_input'},
        memory_agent('agent', inputs={'input': 'input.message'}), *after,
        {'id': 'out', 'type': 'response', 'inputs': {'text': 'agent.text'}}],
        'edges': [{'id': f'f{i}', 'source': a, 'target': b} for i, (a, b) in enumerate(zip(steps, steps[1:], strict=False))]})


def delegation(caller, specialist):
    return {'id': f'{caller}-{specialist}', 'source': caller, 'target': specialist, 'kind': 'agent',
            'sourceHandle': 'agents', 'targetHandle': 'input'}


def specialist_flow(tool=None):
    """Input -> Agent (delegates to the memory specialist 'spec', and can call the tool) -> Response."""
    nodes = [{'id': 'input', 'type': 'chat_input'},
             {'id': 'agent', 'type': 'agent', 'inputs': {'input': 'input.message'}, 'config': {'provider': 'demo'}},
             memory_agent('spec'),
             {'id': 'out', 'type': 'response', 'inputs': {'text': 'agent.text'}}]
    edges = [{'id': 'a', 'source': 'input', 'target': 'agent'}, {'id': 'b', 'source': 'agent', 'target': 'out'},
             delegation('agent', 'spec')]
    if tool:
        nodes.append({'id': 'post', 'type': 'tool_http', 'config': {'method': 'POST', 'enable_writes': True, 'body': '{input}', **tool}})
        edges.append({'id': 't', 'source': 'post', 'target': 'agent', 'kind': 'tool', 'targetHandle': 'tools'})
    return Workflow.model_validate({'version': 1, 'name': 'Memory specialist', 'nodes': nodes, 'edges': edges})


def entries(store, key='k', tenant='local'):
    return json.loads(MemoryService(store).read(key, tenant))


def answers(store, key='k'):
    return [entry['answer'] for entry in entries(store, key)]


def agent_done(event):
    return event.get('node_id') == 'agent' and event.get('status') == 'success' and not event.get('transient')


def item_done(index):
    return lambda event: event.get('kind') == 'loop_item' and event.get('item_index') == index


async def attempt(store, worker):
    await worker.execute(store.claim_next(worker.owner))


def assert_key_is_never_saved(store):
    with store.engine.connect() as connection:  # tuple: the text of a Row leaves out the middle of a long value.
        rows = [repr(tuple(row)) for table in ('runs', 'run_events', 'run_loop_items') for row in connection.execute(text(f'SELECT * FROM {table}'))]
    assert rows and not [row for row in rows if '"_memory"' in row or "'_memory'" in row]


class Commits:
    """Every commit inside a worker_event that `covers` selects.

    `seen` holds, for each one, what another connection reads before and after it. With
    `fail_first`, the database refuses the first such commit, as a lost connection does.
    """
    def __init__(self, monkeypatch, store, covers, read=lambda: None, fail_first=False):
        self.seen, self.failed, self.statements = [], [], []
        here = threading.local()  # The heartbeat commits in another thread.
        real_event, real_commit = store.worker_event, Session.commit

        def worker_event(id, owner, event, **kwargs):
            here.inside = covers(event)
            try: return real_event(id, owner, event, **kwargs)
            finally: here.inside = False

        def commit(session):
            if not getattr(here, 'inside', False):
                return real_commit(session)
            session.flush()
            here.inside = False  # The reads of this class are not statements of the event.
            try:
                if fail_first and not self.failed:
                    self.failed.append(1)
                    raise RuntimeError('database connection lost')
                before = read()
                real_commit(session)
                self.seen.append((before, read()))
            finally: here.inside = True

        def statement(conn, cursor, sql, *_):
            if getattr(here, 'inside', False): self.statements.append(sql)
        monkeypatch.setattr(store, 'worker_event', worker_event)
        monkeypatch.setattr(Session, 'commit', commit)
        sa_event.listen(store.engine, 'before_cursor_execute', statement)


# --------------------------------------------------------------------------- one commit, once

@pytest.mark.asyncio
async def test_def06_one_run_adds_one_memory_entry_when_the_checkpoint_commit_fails_once(client, monkeypatch):
    store = client.app.state.store
    worker = Worker(store)
    created = client.post('/api/runs', json={'workflow': memory_flow().model_dump(), 'message': 'remember this'})
    assert created.status_code == 201, created.text
    run_id = created.json()['id']
    real = store.worker_event
    failed = []

    def commit_fails_once(id, owner, event, **kwargs):
        # The database refuses the Agent's checkpoint commit once, as a lost connection would.
        if event.get('node_id') == 'agent' and event.get('status') == 'success' and not failed:
            failed.append(1)
            raise RuntimeError('database connection lost')
        return real(id, owner, event, **kwargs)
    monkeypatch.setattr(store, 'worker_event', commit_fails_once)
    script_model(monkeypatch, [final('noted')])
    await worker.execute(store.claim_next(worker.owner))
    run = store.run(run_id)
    assert failed and run['status'] == 'failed' and 'agent' not in run['checkpoints'], run['status']
    assert client.post(f'/api/runs/{run_id}/resume').status_code == 202
    script_model(monkeypatch, [final('noted')])
    await worker.execute(store.claim_next(worker.owner))
    assert store.run(run_id)['status'] == 'success'
    entries = json.loads(MemoryService(store).read('k', 'local'))
    assert len(entries) == 1, f'DEF-06: one run wrote {len(entries)} memory entries'


def saved(store, run_id):
    """(success event, checkpoint, memory row) of the Agent, as another connection reads them."""
    with store.engine.connect() as connection:
        rows = connection.execute(text('SELECT payload FROM run_events WHERE run_id=:id'), {'id': run_id}).scalars()
        payloads = [json.loads(p) if isinstance(p, str) else p for p in rows]
        document = connection.execute(text('SELECT data FROM runs WHERE id=:id'), {'id': run_id}).scalar_one()
        document = json.loads(document) if isinstance(document, str) else document
        memory = connection.execute(text('SELECT count(*) FROM agent_memories')).scalar_one()
    return any(agent_done(p) for p in payloads), 'agent' in document.get('checkpoints', {}), bool(memory)


@pytest.mark.asyncio
async def test_memory_entry_commits_with_the_agent_checkpoint(client, monkeypatch):
    """One commit holds the event, the checkpoint and the memory row, and the fence is its first statement."""
    store = client.app.state.store
    run_id = start(client, memory_flow())
    commits = Commits(monkeypatch, store, agent_done, lambda: saved(store, run_id))
    script_model(monkeypatch, [final('noted')])
    await attempt(store, Worker(store))
    assert store.run(run_id)['status'] == 'success'
    assert commits.seen == [((False, False, False), (True, True, True))], commits.seen
    assert commits.statements[0].startswith('UPDATE execution_jobs'), f'I1: the fence is first, not {commits.statements[0]}'
    assert not any('advisory' in sql for sql in commits.statements), 'the global memory lock stays out of the fenced transaction'


@pytest.mark.asyncio
async def test_a_refused_checkpoint_commit_saves_no_part_of_it(client, monkeypatch):
    store = client.app.state.store
    worker = Worker(store)
    run_id = start(client, memory_flow())
    commits = Commits(monkeypatch, store, agent_done, fail_first=True)
    script_model(monkeypatch, [final('noted'), final('noted again')])
    await attempt(store, worker)
    assert commits.failed and store.run(run_id)['status'] == 'failed'
    assert saved(store, run_id) == (False, False, False)
    assert (await resume(client, store, worker, run_id))['status'] == 'success'
    assert saved(store, run_id) == (True, True, True) and answers(store) == ['noted again']


@pytest.mark.asyncio
async def test_a_worker_without_the_lease_writes_no_memory(client, monkeypatch):
    store = client.app.state.store
    late, next_worker = Worker(store), Worker(store)
    run_id = start(client, memory_flow())
    real, expired = store.worker_event, []

    def lease_expires_before_the_event(id, owner, event, **kwargs):
        if agent_done(event) and not expired:
            expired.append(1)
            with store.engine.begin() as connection:
                connection.execute(text('UPDATE execution_jobs SET lease_until=0 WHERE run_id=:id'), {'id': id})
        return real(id, owner, event, **kwargs)
    monkeypatch.setattr(store, 'worker_event', lease_expires_before_the_event)
    script_model(monkeypatch, [final('late'), final('current')])
    await attempt(store, late)
    assert expired and 'agent' not in store.run(run_id)['checkpoints']
    assert answers(store) == [], 'a worker without the lease wrote memory'
    await attempt(store, next_worker)
    assert store.run(run_id)['status'] == 'success' and answers(store) == ['current']


@pytest.mark.asyncio
async def test_the_entry_belongs_to_the_workspace_of_the_run(client, monkeypatch):
    store = client.app.state.store
    run_id = store.create_run(memory_flow().model_dump(), 'go', tenant_id='one')['id']
    script_model(monkeypatch, [final('noted')])
    await attempt(store, Worker(store))
    assert store.run(run_id, 'one')['status'] == 'success'
    assert [e['answer'] for e in entries(store, tenant='one')] == ['noted'] and entries(store) == []


@pytest.mark.asyncio
async def test_only_an_agent_can_return_memory_entries(client, monkeypatch):
    """The key is refused from every other node type, as an output outside the declared contract."""
    from dataclasses import replace

    from backend.app.registry import REGISTRY

    async def handler(inputs, config, ctx):
        return {'text': 'x', '_memory': [{'key': 'k', 'input': 'x', 'answer': 'not from an Agent'}]}
    monkeypatch.setitem(REGISTRY, 'prompt', replace(REGISTRY['prompt'], handler=handler))
    store = client.app.state.store
    step = {'id': 'step', 'type': 'prompt', 'inputs': {'message': 'agent.text'}, 'config': {'template': '{message}'}}
    script_model(monkeypatch, [final('noted')])
    run_id = start(client, memory_flow([step]))
    await attempt(store, Worker(store))
    run = store.run(run_id)
    assert run['status'] == 'failed' and 'declared contract' in run['error'], (run['status'], run.get('error'))
    assert answers(store) == ['noted']


@pytest.mark.parametrize('output', ['with the key', 'without the key'])
@pytest.mark.parametrize('place', ['loop body', 'attached tool'])
@pytest.mark.asyncio
async def test_only_an_attached_agent_can_return_memory_entries(client, monkeypatch, place, output):
    """The same rule for a For each body and for a tool of an Agent (review R2). No handler returns the key
    today, so a Query with another handler does it here. Without the key, the same workflow succeeds."""
    from dataclasses import replace

    from backend.app.registry import REGISTRY
    from backend.tests.test_execution_safety import jira_payload
    store, worker, connection, _ = setup(client, monkeypatch)

    async def handler(inputs, config, ctx):
        extra = {'_memory': [{'key': 'k', 'input': 'x', 'answer': 'not from an Agent'}]} if output == 'with the key' else {}
        return {'text': 'found', 'provider': 'demo', 'sources': '[]', 'grounding': '{}', **extra}
    monkeypatch.setitem(REGISTRY, 'query', replace(REGISTRY['query'], handler=handler))

    async def available(*args, **kwargs): return {}
    monkeypatch.setattr(worker.kbs.management, 'call', available)
    monkeypatch.setattr(client.app.state.knowledge_services.management, 'call', available)
    query = {'id': 'lookup', 'type': 'query', 'config': {'provider': 'demo', 'knowledge_base_id': 'kb'}}
    if place == 'loop body':
        jira = client.post('/api/connections', json={'name': 'Jira', 'provider': 'jira', 'endpoint': 'https://jira.example.com',
                                                     'username': 'bot', 'secret': 't'}).json()['id']

        async def prepared(_p, tenant_id='local'): return jira_payload(2)
        monkeypatch.setattr(worker.tools, 'execute_prepared', prepared)
        graph = loop_agent_flow(jira, connection).model_dump()
        graph['nodes'] = [{**query, 'id': 'agent'} if n['id'] == 'agent' else n for n in graph['nodes'] if n['id'] != 'post']
        graph['edges'] = [e for e in graph['edges'] if e['source'] != 'post']
        next(n for n in graph['nodes'] if n['id'] == 'each')['config']['on_item_error'] = 'continue'
    else:
        graph = specialist_flow().model_dump()
        graph['nodes'] = [query if n['id'] == 'spec' else n for n in graph['nodes']]
        graph['edges'] = [e for e in graph['edges'] if e['kind'] != 'agent']
        graph['edges'].append({'id': 't', 'source': 'lookup', 'target': 'agent', 'kind': 'tool', 'targetHandle': 'tools'})
        script_model(monkeypatch, [call('lookup', 'x'), final(json.dumps({'answer': '', 'citations': [], 'abstain': True, 'reason': 'no evidence'}))])
    run_id = start(client, Workflow.model_validate(graph))
    await attempt(store, worker)
    run = store.run(run_id)
    assert answers(store) == [], 'a node that is not an Agent wrote memory'
    id = 'agent' if place == 'loop body' else 'lookup'
    ended = [e for e in run['events'] if e.get('node_id') == id and e.get('status') in ('success', 'failed')]
    assert len(ended) == (2 if place == 'loop body' else 1), run.get('error')
    if output == 'with the key':
        assert all(e['status'] == 'failed' and 'declared contract' in e['error'] for e in ended), ended
    else:
        assert all(e['status'] == 'success' for e in ended) and run['status'] == 'success', (ended, run.get('error'))
    assert_key_is_never_saved(store)


@pytest.mark.parametrize('contract', [1, 2])
@pytest.mark.asyncio
async def test_a_restored_agent_adds_no_entry_and_the_reserved_key_is_never_saved(client, monkeypatch, contract):
    """A later step fails, so the resume restores the memory Agent from its checkpoint. Contract 2 also
    refuses reserved metadata that it does not know (request_safety.finalize)."""
    if contract == 2:  # Only the runtime check matters here, not the entry nodes that contract 2 needs.
        monkeypatch.setattr('backend.app.compiler.request_contract_errors', lambda *a: [])
    store = client.app.state.store
    worker = Worker(store)
    later = {'id': 'later', 'type': 'agent', 'inputs': {'input': 'agent.text'}, 'config': {'provider': 'demo'}}
    run_id = start(client, memory_flow([later], contract))
    script_model(monkeypatch, [final('noted'), ValueError('Model provider is unavailable.'), final('done')])
    await attempt(store, worker)
    run = store.run(run_id)
    assert run['status'] == 'failed' and 'agent' in run['checkpoints'], (run['status'], run.get('error'))
    assert answers(store) == ['noted']
    run = await resume(client, store, worker, run_id)
    assert run['status'] == 'success' and answers(store) == ['noted']
    assert '"_memory"' not in client.get(f'/api/runs/{run_id}').text
    assert_key_is_never_saved(store)


# --------------------------------------------------------------------------- For each and specialists

@pytest.mark.parametrize('place', ['loop_body', 'specialist'])
@pytest.mark.asyncio
async def test_a_specialist_or_loop_body_memory_agent(client, monkeypatch, place):
    """The commit that covers the Agent fails once. A For each body writes one entry for each item, in the
    item's commit. A specialist writes one entry, in the commit of the Agent that called it."""
    store, worker, connection, _ = setup(client, monkeypatch)
    if place == 'loop_body':
        from backend.tests.test_execution_safety import jira_payload
        jira = client.post('/api/connections', json={'name': 'Jira', 'provider': 'jira', 'endpoint': 'https://jira.example.com',
                                                     'username': 'bot', 'secret': 't'}).json()['id']

        async def prepared(_p, tenant_id='local'):
            return jira_payload(3)
        monkeypatch.setattr(worker.tools, 'execute_prepared', prepared)
        graph = loop_agent_flow(jira, connection).model_dump()
        graph['nodes'] = [memory_agent('agent') if n['id'] == 'agent' else n for n in graph['nodes'] if n['id'] != 'post']
        graph['edges'] = [e for e in graph['edges'] if e['source'] != 'post']
        flow = Workflow.model_validate(graph)
        model_by_prompt(monkeypatch, lambda p: 'answer ' + next(k for k in ('PROJ-2', 'PROJ-1', 'PROJ-0') if k in p.rsplit('"task"')[-1][:60]))
        covers, first, complete = item_done(1), ['answer PROJ-0'], ['answer PROJ-0', 'answer PROJ-1', 'answer PROJ-2']
    else:
        flow = specialist_flow()
        model_by_prompt(monkeypatch, lambda p: (final('done') if 'tool_result' in p else call('spec', 'remember this'))
                        if '"spec"' in p else final('noted'))
        covers, first, complete = agent_done, [], ['noted']
    run_id = start(client, flow)
    commits = Commits(monkeypatch, store, covers, lambda: answers(store), fail_first=True)
    await attempt(store, worker)
    run = store.run(run_id)
    assert commits.failed and run['status'] == 'failed', (run['status'], run.get('error'))
    assert answers(store) == first, 'an entry is saved without the commit that covers its Agent'
    run = await resume(client, store, worker, run_id)
    assert run['status'] == 'success' and answers(store) == complete, (run['status'], run.get('error'), answers(store))
    after = complete[:2] if place == 'loop_body' else complete
    assert commits.seen == [(first, after)], commits.seen
    assert_key_is_never_saved(store)


@pytest.mark.asyncio
async def test_a_caller_that_fails_after_its_memory_specialist_adds_one_entry(client, monkeypatch):
    store = client.app.state.store
    worker = Worker(store)
    failed = []

    def reply(prompt):
        if '"spec"' not in prompt: return final('noted')
        if 'tool_result' not in prompt: return call('spec', 'remember this')
        if failed: return final('done')
        failed.append(1)
        return ValueError('Model provider is unavailable.')
    model_by_prompt(monkeypatch, reply)
    run_id = start(client, specialist_flow())
    await attempt(store, worker)
    assert failed and store.run(run_id)['status'] == 'failed'
    assert (await resume(client, store, worker, run_id))['status'] == 'success'
    assert answers(store) == ['noted']


@pytest.mark.asyncio
async def test_a_caller_that_fails_and_is_called_again_adds_one_entry(client, monkeypatch):
    """agent -> mid -> spec (memory). mid fails after spec finished; the run goes on and calls mid again."""
    store = client.app.state.store
    graph = specialist_flow().model_dump()
    graph['nodes'].append({'id': 'mid', 'type': 'agent', 'config': {'provider': 'demo'}})
    graph['edges'] = [e for e in graph['edges'] if e['kind'] != 'agent'] + [delegation('agent', 'mid'), delegation('mid', 'spec')]
    failed = []

    def reply(prompt):
        if '"mid"' in prompt:
            return final('done') if 'tool_result' in prompt else call('mid', 'ask the specialist')
        if '"spec"' not in prompt: return final('noted')
        if 'tool_result' not in prompt: return call('spec', 'remember this')
        if failed: return final('mid is done')
        failed.append(1)
        return ValueError('Model provider is unavailable.')
    model_by_prompt(monkeypatch, reply)
    run_id = start(client, Workflow.model_validate(graph))
    await attempt(store, Worker(store))
    run = store.run(run_id)
    assert failed and run['status'] == 'success', (run['status'], run.get('error'))
    assert answers(store) == ['noted']


@pytest.mark.parametrize('stop', ['settled write', 'approval pause'])
@pytest.mark.asyncio
async def test_the_callers_frame_keeps_the_entry_of_a_finished_specialist(client, monkeypatch, stop):
    """The caller resumes from its saved frame, after the specialist's step, so the specialist does not
    run again. Its entry must be in the frame, or it is lost."""
    from backend.app.approvals import decide
    store, worker, connection, sent = setup(client, monkeypatch)

    async def approved_receiver(prepared, tenant):
        sent.append(X)
        return 'accepted'
    monkeypatch.setattr(worker.tools, 'execute_prepared', approved_receiver)
    calls = []

    def reply(prompt):
        if '"spec"' not in prompt:
            calls.append('spec')
            return final('noted')
        if ACCEPTED in prompt:
            if stop == 'approval pause' or calls[-1] == 'failed': return final('done')
            calls.append('failed')
            return ValueError('Model provider is unavailable.')
        return call('post', X) if 'noted' in prompt else call('spec', 'remember this')
    model_by_prompt(monkeypatch, reply)
    run_id = start(client, specialist_flow({'connection_id': connection, 'approval': stop == 'approval pause'}))
    await attempt(store, worker)
    run = store.run(run_id)
    assert answers(store) == [], 'an entry is saved before the checkpoint that covers its Agent'
    if stop == 'approval pause':
        assert run['status'] == 'awaiting_approval', (run['status'], run.get('error'))
        approval = run['approvals'][0]
        decide(store, run_id, 'local', approval['id'], approval['digest'], 'approve')
        await attempt(store, worker)
        run = store.run(run_id)
    else:
        assert run['status'] == 'failed' and sent == [X], (run['status'], run.get('error'))
        run = await resume(client, store, worker, run_id)
    assert run['status'] == 'success' and sent == [X] and calls.count('spec') == 1, (run['status'], run.get('error'), sent, calls)
    assert answers(store) == ['noted']


@pytest.mark.asyncio
async def test_memory_specialists_of_one_caller_see_the_entries_before_them(client, monkeypatch):
    """agent (memory) -> spec1 (memory), then agent -> mid -> spec2 (memory), all with one key. As before
    the fix, spec2 reads the entry of spec1, and the entries keep the order in which the Agents finished."""
    store = client.app.state.store
    MemoryService(store).write('k', 'old', 'before the run', 'local')
    flow = Workflow.model_validate({'version': 1, 'name': 'Team memory', 'nodes': [
        {'id': 'input', 'type': 'chat_input'},
        memory_agent('agent', inputs={'input': 'input.message'}),
        memory_agent('spec1'), memory_agent('spec2'), memory_agent('other', key='other'),
        {'id': 'mid', 'type': 'agent', 'config': {'provider': 'demo'}},
        {'id': 'out', 'type': 'response', 'inputs': {'text': 'agent.text'}}],
        'edges': [{'id': 'a', 'source': 'input', 'target': 'agent'}, {'id': 'b', 'source': 'agent', 'target': 'out'},
                  delegation('agent', 'spec1'), delegation('agent', 'mid'), delegation('mid', 'spec2'), delegation('mid', 'other')]})
    memories = {}

    def reply(prompt):
        value = json.loads(prompt)
        transcript = value if isinstance(value, list) else []
        targets = [t['id'] for t in transcript[0]['available_targets']]
        done = sum('tool_result' in part for part in transcript)
        if targets == ['spec1', 'mid']:
            return [call('spec1', 'one'), call('mid', 'two'), final('last')][done]
        if targets == ['spec2', 'other']:
            return [call('spec2', 'two'), call('other', 'three'), final('mid is done')][done]
        name = transcript[0]['task']
        memories[name] = [entry['answer'] for entry in json.loads(transcript[0]['memory'])]
        return final('answer ' + name)
    model_by_prompt(monkeypatch, reply)
    run_id = start(client, flow)
    await attempt(store, Worker(store))
    run = store.run(run_id)
    assert run['status'] == 'success', run.get('error')
    assert memories == {'one': ['before the run'], 'two': ['before the run', 'answer one'], 'three': []}
    assert answers(store) == ['before the run', 'answer one', 'answer two', 'last']
    assert answers(store, 'other') == ['answer three']


# --------------------------------------------------------------------------- two runs, one key

def claimed(store, owner):
    created = store.create_run(memory_flow().model_dump(), 'go')
    assert store.claim_next(owner)['id'] == created['id']
    return created['id']


def checkpoint_event(*remembered):
    outputs = {'text': 'noted', 'provider': 'demo', 'sources': '[]', 'grounding': '{}'}
    return {'node_id': 'agent', 'status': 'success', 'outputs': outputs,
            '_memory': [{'key': key, 'input': 'go', 'answer': answer} for key, answer in remembered]}


def in_threads(*jobs):
    errors = []

    def guarded(job):
        try: job()
        except Exception as exc: errors.append(exc)
    threads = [threading.Thread(target=guarded, args=(job,)) for job in jobs]
    return threads, errors


@pytest.mark.parametrize('row', ['new', 'existing'])
def test_two_runs_that_write_one_key_keep_both_entries(client, row):
    """The fence orders the writers of one run only. The memory row orders the writers of two runs. The
    first run stops between its read of the row and its write, where a second read would lose its entry."""
    store = client.app.state.store
    if row == 'existing': MemoryService(store).write('k', 'old', 'old', 'local')
    first, second = claimed(store, 'A'), claimed(store, 'B')
    held, release, finished = threading.Event(), threading.Event(), threading.Event()

    def after(conn, cursor, sql, *_):
        if threading.current_thread() is threads[0] and 'agent_memories' in sql and sql.lstrip().startswith('SELECT'):
            held.set()
            assert release.wait(20), 'the first run was never released'

    def write_second():
        assert held.wait(20)
        store.worker_event(second, 'B', checkpoint_event(('k', 'from B')), accounting=zero_snapshot())
        finished.set()
    threads, errors = in_threads(
        lambda: store.worker_event(first, 'A', checkpoint_event(('k', 'from A')), accounting=zero_snapshot()), write_second)
    sa_event.listen(store.engine, 'after_cursor_execute', after)
    for thread in threads: thread.start()
    try:
        assert held.wait(3), errors or 'the first run did not read the memory row'
        assert not finished.wait(0.5), 'the second run did not wait for the first one'
    finally:
        release.set()
        held.set()
        for thread in threads: thread.join(30)
        sa_event.remove(store.engine, 'after_cursor_execute', after)
    assert errors == [] and finished.is_set()
    assert answers(store) == [*(['old'] if row == 'existing' else []), 'from A', 'from B']


def test_two_runs_that_write_two_keys_in_the_opposite_order_do_not_deadlock(client):
    """Each run holds its first memory row until the other has one too, or until one second passed.
    Rows are locked in one order for every run, so the second run waits and no run fails."""
    store = client.app.state.store
    for key in ('one', 'two'): MemoryService(store).write(key, 'old', 'old', 'local')
    first, second = claimed(store, 'A'), claimed(store, 'B')
    both, locked = threading.Barrier(2, timeout=1), threading.local()

    def after(conn, cursor, sql, *_):
        if 'agent_memories' in sql and sql.lstrip().startswith('SELECT') and not getattr(locked, 'row', False):
            locked.row = True
            try: both.wait()
            except threading.BrokenBarrierError: pass
    threads, errors = in_threads(
        lambda: store.worker_event(first, 'A', checkpoint_event(('one', 'A1'), ('two', 'A2')), accounting=zero_snapshot()),
        lambda: store.worker_event(second, 'B', checkpoint_event(('two', 'B2'), ('one', 'B1')), accounting=zero_snapshot()))
    sa_event.listen(store.engine, 'after_cursor_execute', after)
    for thread in threads: thread.start()
    for thread in threads: thread.join(40)
    sa_event.remove(store.engine, 'after_cursor_execute', after)
    assert errors == []
    assert sorted(answers(store, 'one')) == ['A1', 'B1', 'old'] and sorted(answers(store, 'two')) == ['A2', 'B2', 'old']
