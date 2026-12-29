"""A saved Agent frame is restored only for the delegation that saved it (DEF-18, DEF-06 review R1).

A frame holds the position of one Agent on the call path when a write settles or a run pauses. Its key is
'<checkpoint owner>:<depth>:<node>', so each delegation of one caller to one specialist has the same key.
The caller's own next write or pause saves the caller's position only: the frame of the finished specialist
stays in the run. A resume must not give that frame to the next delegation, because the specialist would
skip its new task and return its old memory entries again. A delegation in progress must still continue
from its frame, and must not send a settled write again.

The model is a function of the transcript. A specialist that starts from the beginning asks for its steps
again, so `Team.calls` shows which delegations started and which continued.
PostgreSQL cases run only with RELAY_TEST_POSTGRES_URL, each in a temporary schema.
"""
import json

import pytest
from sqlalchemy.orm import Session

from backend.app.accounting_state import LEGACY_MODEL, AccountingUnavailable
from backend.app.approvals import ApprovalRecord, decide
from backend.app.compiler import compile_workflow
from backend.app.execution_policy import TransientToolError
from backend.app.models import Workflow
from backend.app.storage import RunRecord
from backend.tests.defects.conftest import call, final
from backend.tests.test_agent_memory_commit import (  # noqa: F401 (client is a fixture)
    answers,
    attempt,
    client,
    delegation,
    memory_agent,
    model_by_prompt,
    resume,
    setup,
    start,
)
from backend.tests.test_execution_safety import jira_payload

STOPS = ['approval pause', 'settled write']


def ticket(text):
    return json.dumps({'ticket': text})


class Team:
    """agent -> mid -> spec (memory), or agent -> mid -> low -> spec with three levels.

    The Agent above `spec` (the worker) delegates its task to `spec`, posts the task with the tool `post`,
    and answers. An Agent of `plans` does its list of steps for each task. `review` is a second write tool.
    """
    def __init__(self, client, monkeypatch, plans, stop, levels=2, body='agent', retry=0, model=None):
        self.client, self.stop = client, stop
        self.store, self.runner, self.connection, self.sent = setup(client, monkeypatch)
        self.worker = 'low' if levels == 3 else 'mid'
        self.plans, self.calls, self.faults = plans, [], {}
        self.levels, self.body, self.retry, self.model = levels, body, retry, model or {'provider': 'demo'}

        async def approved(prepared, tenant='local'):
            if prepared.get('connection_id') != self.connection:
                return jira_payload(2)
            self.sent.append(prepared['payload']['body'])
            return 'accepted'
        execute = self.runner.tools.execute

        async def direct(node_type, settings, input_text, tenant):
            result = await execute(node_type, settings, input_text, tenant)
            self.sent[-1] = json.loads(self.sent[-1])
            return result
        monkeypatch.setattr(self.runner.tools, 'execute', direct)
        monkeypatch.setattr(self.runner.tools, 'execute_prepared', approved)
        model_by_prompt(monkeypatch, self.reply)

    def fail(self, name, task, step, error):
        """The model call of `name` for `task` fails once, when it has done `step` steps."""
        self.faults[name, task, step] = error

    def reply(self, prompt):
        transcript = json.loads(prompt)
        targets = [t['id'] for t in transcript[0]['available_targets']]
        task, done = transcript[0]['task'], sum('tool_result' in p or 'tool_error' in p for p in transcript)
        name = 'spec' if not targets else self.worker if 'spec' in targets else 'mid' if 'low' in targets else 'agent'
        if name == 'agent' and 'PROJ-' in task: task = task[task.index('PROJ-'):][:6]
        fault = self.faults.pop((name, task, done), None)
        if fault: return fault
        self.calls.append((name, task, done))
        if name == 'spec': return final('answer ' + task)
        steps = [call('spec', task), call('post', ticket(task))] if name == self.worker else self.plans[name](task)
        return [*steps, final('finished ' + task)][done]

    def workflow(self):
        write = {'method': 'POST', 'enable_writes': True, 'body': '{input}', 'connection_id': self.connection}
        chain = ['agent', 'mid', 'low', 'spec'] if self.levels == 3 else ['agent', 'mid', 'spec']
        caller = 'mid' if self.levels == 3 and 'review' in str(self.plans['mid']('?')) else 'agent'
        pauses = self.stop == 'approval pause'
        root = {} if self.body == 'loop' else {'inputs': {'input': 'input.message'}}

        def agent(id, **node): return {'id': id, 'type': 'agent', 'config': dict(self.model), **node}
        nodes = [{'id': 'input', 'type': 'chat_input'},
                 {**agent('agent', **root), 'retry': {'attempts': self.retry, 'base_delay': 0}},
                 *[agent(name) for name in chain[1:-1]], memory_agent('spec', config={**self.model, 'role': 'memory', 'memory_key': 'k'}),
                 {'id': 'post', 'type': 'tool_http', 'config': {**write, 'approval': self.stop == 'pause in progress'}},
                 {'id': 'review', 'type': 'tool_http', 'config': {**write, 'approval': pauses}},
                 {'id': 'out', 'type': 'response', 'inputs': {'text': 'input.message' if self.body == 'loop' else 'agent.text'}}]
        edges = [*[delegation(a, b) for a, b in zip(chain, chain[1:], strict=False)],
                 {'id': 'p', 'source': 'post', 'target': self.worker, 'kind': 'tool', 'targetHandle': 'tools'},
                 {'id': 'r', 'source': 'review', 'target': caller, 'kind': 'tool', 'targetHandle': 'tools'}]
        if self.body == 'loop':
            jira = self.client.post('/api/connections', json={'name': 'Jira', 'provider': 'jira', 'endpoint': 'https://jira.example.com',
                                                              'username': 'bot', 'secret': 't'}).json()['id']
            nodes += [{'id': 'tickets', 'type': 'tool_jira', 'inputs': {'input': 'input.message'},
                       'config': {'connection_id': jira, 'operation': 'search', 'jql': 'a=b'}},
                      {'id': 'each', 'type': 'for_each', 'inputs': {'items': 'tickets.items'},
                       'config': {'body': 'agent', 'max_items': 10, 'on_item_error': 'stop'}}]
            edges += [{'id': 'a', 'source': 'input', 'target': 'tickets'}, {'id': 'b', 'source': 'tickets', 'target': 'each'},
                      {'id': 'c', 'source': 'each', 'target': 'out'},
                      {'id': 'd', 'source': 'each', 'target': 'agent', 'kind': 'loop', 'sourceHandle': 'body', 'targetHandle': 'input'}]
        else:
            edges += [{'id': 'a', 'source': 'input', 'target': 'agent'}, {'id': 'b', 'source': 'agent', 'target': 'out'}]
        return Workflow.model_validate({'version': 1, 'name': 'Two delegations', 'nodes': nodes, 'edges': edges})

    async def begin(self):
        self.run_id = start(self.client, self.workflow())
        await attempt(self.store, self.runner)
        return self.run

    async def go_on(self):
        """Approve the action that waits, or resume the failed run."""
        run = self.run
        if run['status'] == 'awaiting_approval':
            waiting = next(a for a in run['approvals'] if a['status'] == 'pending')
            decide(self.store, self.run_id, 'local', waiting['id'], waiting['digest'], 'approve')
            await attempt(self.store, self.runner)
            return self.run
        assert run['status'] == 'failed', run['status']
        return await resume(self.client, self.store, self.runner, self.run_id)

    @property
    def run(self): return self.store.run(self.run_id)

    @property
    def tickets(self): return [body['ticket'] for body in self.sent]

    def started(self, name): return [task for who, task, done in self.calls if who == name and done == 0]

    def outcome(self):
        """The tasks that the worker Agent and the memory specialist started, the writes sent, and the memory."""
        return {'worker': self.started(self.worker), 'spec': self.started('spec'), 'sent': self.tickets, 'memory': answers(self.store)}


def stopped(run, stop):
    assert run['status'] == ('awaiting_approval' if stop == 'approval pause' else 'failed'), (run['status'], run.get('error'))


def finished(run):
    assert run['status'] == 'success', (run['status'], run.get('error'))


# --------------------------------------------------------------------------- the next delegation

@pytest.mark.parametrize('stop', STOPS)
@pytest.mark.parametrize('first', ['first succeeds', 'first fails'])
@pytest.mark.asyncio
async def test_def18_the_next_delegation_does_its_own_task(client, monkeypatch, first, stop):
    """agent: mid 'first', its own write, mid 'second'. The run stops at the Agent's own write, when the
    frame of the first delegation is still in the run. With 'first fails', mid fails after its settled
    write, so its entry must not be saved at all."""
    team = Team(client, monkeypatch, {'agent': lambda _: [call('mid', 'first'), call('review', ticket('review')), call('mid', 'second')]}, stop)
    if first == 'first fails': team.fail('mid', 'first', 2, ValueError('Model provider is unavailable.'))
    if stop == 'settled write': team.fail('agent', '', 2, ValueError('Model provider is unavailable.'))
    stopped(await team.begin(), stop)
    assert {key: value['invocation'] for key, value in team.run['agent_frames'].items()} == {
        'agent:0:agent': 'agent:2:review', 'agent:1:mid': 'agent:1:mid>2:post'}, 'the case needs the frame of the first delegation'
    run = await team.go_on()
    finished(run)
    assert team.outcome() == {
        'worker': ['first', 'second'], 'spec': ['first', 'second'], 'sent': ['first', 'review', 'second'],
        'memory': ['answer second'] if first == 'first fails' else ['answer first', 'answer second']}


@pytest.mark.parametrize('stop', STOPS)
@pytest.mark.parametrize('second', ['of the middle Agent', 'of the first Agent'])
@pytest.mark.asyncio
async def test_def18_three_agent_levels(client, monkeypatch, second, stop):
    """agent -> mid -> low -> spec. The second delegation to low comes from the same mid, or from a new mid
    that a second delegation of the first Agent started. Both must do their own task."""
    if second == 'of the middle Agent':
        plans = {'agent': lambda _: [call('mid', 'job')],
                 'mid': lambda _: [call('low', 'first'), call('review', ticket('review')), call('low', 'second')]}
        fault, middle = ('mid', 'job', 2), ['job']
    else:
        plans = {'agent': lambda _: [call('mid', 'first'), call('review', ticket('review')), call('mid', 'second')],
                 'mid': lambda task: [call('low', task)]}
        fault, middle = ('agent', '', 2), ['first', 'second']
    team = Team(client, monkeypatch, plans, stop, levels=3)
    if stop == 'settled write':  # AccountingUnavailable stops the run; another error of mid is an observation of its caller.
        team.fail(*fault, AccountingUnavailable('Accounting store unavailable.'))
    stopped(await team.begin(), stop)
    assert 'agent:2:low' in team.run['agent_frames']
    run = await team.go_on()
    finished(run)
    assert team.outcome() == {'worker': ['first', 'second'], 'spec': ['first', 'second'],
                              'sent': ['first', 'review', 'second'], 'memory': ['answer first', 'answer second']}
    assert team.started('mid') == middle, 'an Agent in progress started again'


@pytest.mark.parametrize('stop', STOPS)
@pytest.mark.asyncio
async def test_def18_a_for_each_item(client, monkeypatch, stop):
    """The Agent is the body of a For each with two items. Each item stops once at the Agent's own write."""
    team = Team(client, monkeypatch, {'agent': lambda item: [
        call('mid', item + ' first'), call('review', ticket(item)), call('mid', item + ' second')]}, stop, body='loop')
    items = ['PROJ-0', 'PROJ-1']
    if stop == 'settled write':
        for item in items: team.fail('agent', item, 2, AccountingUnavailable('Accounting store unavailable.'))
    stopped(await team.begin(), stop)
    assert 'each:0:1:mid' in team.run['agent_frames']
    stopped(await team.go_on(), stop)
    run = await team.go_on()
    tasks = [f'{item} {n}' for item in items for n in ('first', 'second')]
    finished(run)
    assert team.outcome() == {'worker': tasks, 'spec': tasks, 'memory': ['answer ' + task for task in tasks],
                              'sent': ['PROJ-0 first', 'PROJ-0', 'PROJ-0 second', 'PROJ-1 first', 'PROJ-1', 'PROJ-1 second']}


@pytest.mark.parametrize('levels', [2, 3])
@pytest.mark.asyncio
async def test_two_equal_answers_of_two_delegations_are_two_entries(client, monkeypatch, levels):
    """The caller asks for the same task two times. Each delegation does it, and each entry is correct. With
    three levels, the two calls of low differ only in the step of the first Agent."""
    plans = {'agent': lambda _: [call('mid', 'same'), call('review', ticket('review')), call('mid', 'same')],
             'mid': lambda task: [call('low', task)]}
    team = Team(client, monkeypatch, plans, 'approval pause', levels=levels)
    stopped(await team.begin(), 'approval pause')
    run = await team.go_on()
    finished(run)
    assert team.outcome() == {'worker': ['same', 'same'], 'spec': ['same', 'same'],
                              'sent': ['same', 'review', 'same'], 'memory': ['answer same', 'answer same']}


# --------------------------------------------------------------------------- the delegation in progress

@pytest.mark.parametrize('levels', [2, 3])
@pytest.mark.parametrize('stop', ['pause in progress', 'settled write'])
@pytest.mark.asyncio
async def test_the_delegation_in_progress_continues_and_sends_nothing_again(client, monkeypatch, stop, levels):
    """The second delegation stops at its own write. The resume continues each Agent on the path from its
    frame: no Agent starts again, and the settled write is not sent again. The model gives a different step
    order to an Agent that starts again, which would send the write at a new invocation (DEF-01)."""
    plans = {'agent': lambda _: [call('mid', 'first'), call('mid', 'second')], 'mid': lambda task: [call('low', task)]}
    team = Team(client, monkeypatch, plans, stop, levels=levels)
    if stop == 'settled write':
        team.fail(team.worker, 'second', 2, AccountingUnavailable('Accounting store unavailable.'))
        assert (await team.begin())['status'] == 'failed'
    else:
        assert (await team.begin())['status'] == 'awaiting_approval'
        assert (await team.go_on())['status'] == 'awaiting_approval'
    before = len(team.calls)

    def another_order(prompt):
        starts = len(json.loads(prompt)) == 1
        answer = team.reply(prompt)
        return call('post', ticket('second')) if starts and '"post"' in prompt else answer
    model_by_prompt(monkeypatch, another_order)
    run = await team.go_on()
    assert not [c for c in team.calls[before:] if c[2] == 0], f'an Agent in progress started again: {team.calls[before:]}'
    assert team.tickets == ['first', 'second']
    assert answers(team.store) == ['answer first', 'answer second']
    assert len(run.get('approvals', [])) == (2 if stop == 'pause in progress' else 0)
    finished(run)


@pytest.mark.parametrize('task', ['the same task', 'another task'])
@pytest.mark.asyncio
async def test_a_caller_that_is_retried_after_a_resume(client, monkeypatch, task):
    """The caller has a retry. After the resume its next model call fails for a moment, so the caller starts
    from the beginning and uses the same invocations again. The frame of its first delegation is still in
    the run. For the same task the frame is correct, and prevents a second send. For another task it is not."""
    team = Team(client, monkeypatch, {'agent': lambda _: [call('mid', 'first'), call('review', ticket('review')), call('mid', 'second')]},
                'approval pause', retry=1)
    stopped(await team.begin(), 'approval pause')
    team.fail('agent', '', 2, TransientToolError('The provider is busy.'))
    if task == 'another task':
        steps = [call('mid', 'other'), call('review', ticket('review')), call('mid', 'second')]
        team.plans['agent'] = lambda _: steps
        normal = team.reply

        def only_the_specialist(prompt):  # 'other' needs no write.
            transcript = json.loads(prompt)
            if transcript[0]['task'] == 'other' and len(transcript) > 1: return final('finished other')
            return normal(prompt)
        model_by_prompt(monkeypatch, only_the_specialist)
    run = await team.go_on()
    assert [e for e in run['events'] if e.get('node_id') == 'agent' and e.get('status') == 'retrying'], 'the caller was not retried'
    first = 'first' if task == 'the same task' else 'other'
    finished(run)
    tasks = ['first', 'second'] if task == 'the same task' else ['first', 'other', 'second']
    assert team.outcome() == {'worker': tasks, 'spec': tasks, 'sent': ['first', 'review', 'second'],
                              'memory': [f'answer {first}', 'answer second']}


# --------------------------------------------------------------------------- frames of older releases, and a Repeat

def edit_run(store, run_id, change):
    with Session(store.engine) as s:
        row = s.get(RunRecord, run_id)
        row.data = change(json.loads(json.dumps(row.data)))
        s.commit()


@pytest.mark.asyncio
async def test_a_paused_run_of_a_release_before_def06_continues(client, monkeypatch):
    """Those frames have no memory entries, because that release had already written them."""
    team = Team(client, monkeypatch, {'agent': lambda _: [call('mid', 'first')]}, 'pause in progress')
    assert (await team.begin())['status'] == 'awaiting_approval'

    def older(data):
        for frame in data['agent_frames'].values(): frame.pop('memory_entries', None)
        return data
    edit_run(team.store, team.run_id, older)
    run = await team.go_on()
    assert team.started('mid') == ['first'] and team.started('spec') == ['first'] and team.tickets == ['first']
    assert answers(team.store) == []
    finished(run)


@pytest.mark.parametrize('budget', ['tokens left', 'no tokens left'])
@pytest.mark.asyncio
async def test_a_frame_with_a_counter_invocation_sends_nothing_again(client, monkeypatch, budget):
    """Before 2026-09-27 an invocation was '<owner>:<action counter>:<target>', also for a specialist. Such a
    frame does not match its delegation. That run is older than the accounting contract (2026-10-31), so no
    model request starts for it: the specialist cannot ask for its write again, and nothing is sent."""
    from backend.app import providers, registry
    real = registry.llm_node
    team = Team(client, monkeypatch, {'agent': lambda _: [call('mid', 'first')]}, 'pause in progress', model={'provider': 'ollama', 'model': 'fixture'})
    team.store.allow_model('ollama', 'fixture', '')
    assert (await team.begin())['status'] == 'awaiting_approval'
    # The older release sent the approved write, and the run failed before the Agent's checkpoint.
    team.fail('mid', 'first', 2, AccountingUnavailable('stop'))
    assert (await team.go_on())['status'] == 'failed' and team.tickets == ['first']
    with Session(team.store.engine) as s:
        row = s.query(ApprovalRecord).filter_by(run_id=team.run_id).one()
        assert (row.invocation, row.status) == ('agent:1:mid>2:post', 'completed')
        row.invocation = 'agent:3:post'  # mid is action 1 and spec is action 2.
        s.commit()

    def older(data):
        assert data.pop('accounting_contract')
        for frame in data['agent_frames'].values(): frame.pop('memory_entries', None)
        data['agent_frames']['agent:1:mid']['invocation'] = 'agent:3:post'
        return data
    edit_run(team.store, team.run_id, older)
    requests = []

    async def provider(*args, **kwargs):
        requests.append(args)
        return call('post', ticket('first'))
    monkeypatch.setattr(registry, 'llm_node', real)  # The real admission check, with a provider that asks for the write.
    monkeypatch.setattr(providers, 'ollama_chat', provider)
    if budget == 'no tokens left': monkeypatch.setattr('backend.app.token_budget.exhausted', lambda run: True)
    run = await team.go_on()
    assert team.tickets == ['first'] and requests == [], (run['status'], run.get('error'))
    assert len(run['approvals']) == 1, 'the write was asked for again'
    if budget == 'tokens left': assert run['status'] == 'failed' and run['error'] == LEGACY_MODEL, (run['status'], run.get('error'))


@pytest.mark.asyncio
async def test_a_repeat_iteration_matches_its_own_child_calls(monkeypatch):
    """A Repeat refuses a write and a memory Agent in its closure (test_repeat.py V04, V05), so it saves no
    frame today. Its body and its checker share one owner, so their calls start with their own invocation.
    A frame with that form continues, and a frame of another form does not."""
    from backend.tests import test_repeat as r
    raw = r.standard(body=r.writer(), check=None, until={'operator': 'contains', 'contains': 'done'},
                     extra=[r.jira()], extra_edges=[r.tool_edge('lookup', 'writer')])

    def frame(invocation):
        return {'r:0:0:writer': {'checkpoint_owner': 'r:0', 'step': 1, 'action': json.loads(r.call('lookup', 'x')), 'invocation': invocation,
                                 'transcript': [{'task': 'go', 'memory': '', 'available_targets': []}, {'agent_action': 'a'}, {'tool_result': 'saved step'}],
                                 'evidence': [], 'grounded': False, 'truncations': [], 'provider': 'ollama', 'memory': ''}}

    async def iterate(invocation, replies):
        script = r.Script(monkeypatch, writer=replies)
        platform, calls = r.tools()
        graph = compile_workflow(Workflow.model_validate(raw), message='go', platform_resolver=platform, agent_frames=frame(invocation)).graph
        values = (await graph.ainvoke({'values': {}}))['values']
        return values['r']['text'], calls, script.prompts('writer')
    text, calls, prompts = await iterate('r:0:writer:2:lookup', [r.final('done')])
    assert (text, calls) == ('done', ['r:0:writer:2:lookup']) and 'saved step' in prompts[0]
    text, calls, prompts = await iterate('r:0:2:lookup', [r.call('lookup'), r.final('done')])
    assert (text, calls) == ('done', ['r:0:writer:1:lookup']) and 'saved step' not in prompts[0]
