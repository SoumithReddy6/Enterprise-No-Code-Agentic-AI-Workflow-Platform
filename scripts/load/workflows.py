"""The fixed load workflows. Version them by name; never edit one in place.

Each builder takes the cell's connection ids: {'jira': ..., 'http': ...}. w3 and w20 use none.
"""
from typing import Callable, NamedTuple

MODEL = 'load-stub'
LOOP_ITEMS = 50


class Spec(NamedTuple):
    build: Callable[[dict], dict]
    model_calls: int  # Model stub calls for each run.
    item_requests: int  # Receiver GET /item requests for each run.
    runs: int  # Runs for each cell (spec section 2.4, step 3).


def _agent():
    return {'id': 'agent', 'type': 'agent', 'inputs': {'input': 'input.message'},
            'config': {'provider': 'ollama', 'model': MODEL, 'max_steps': 1}}


def w3(connections):
    """Input -> Agent (one model call) -> Response: 3 nodes."""
    return {'version': 1, 'name': 'load-w3', 'nodes': [
        {'id': 'input', 'type': 'chat_input'}, _agent(),
        {'id': 'out', 'type': 'response', 'inputs': {'text': 'agent.text'}}],
        'edges': [{'id': 'e0', 'source': 'input', 'target': 'agent'}, {'id': 'e1', 'source': 'agent', 'target': 'out'}]}


def w20(connections):
    """Input -> Agent -> 17 Prompt nodes in a chain -> Response: 20 nodes, one model call."""
    nodes = [{'id': 'input', 'type': 'chat_input'}, _agent()]
    edges = [{'id': 'e0', 'source': 'input', 'target': 'agent'}]
    previous = 'agent'
    for index in range(17):
        node = f'p{index:02d}'
        nodes.append({'id': node, 'type': 'prompt', 'inputs': {'message': f'{previous}.text'}, 'config': {'template': '{message}'}})
        edges.append({'id': f'c{index:02d}', 'source': previous, 'target': node})
        previous = node
    nodes.append({'id': 'out', 'type': 'response', 'inputs': {'text': f'{previous}.text'}})
    edges.append({'id': 'eo', 'source': previous, 'target': 'out'})
    return {'version': 1, 'name': 'load-w20', 'nodes': nodes, 'edges': edges}


def loop50(connections):
    """Input -> Jira search (50 issues from the receiver) -> For each (body: HTTP GET /item) -> Response.

    The spec's HTTP GET list is replaced by a Jira search: the HTTP node outputs only text, and
    the validator requires For each items from a list output (spec section 2.2, note of 2026-12-14).
    """
    return {'version': 1, 'name': 'load-loop50', 'nodes': [
        {'id': 'input', 'type': 'chat_input'},
        {'id': 'list', 'type': 'tool_jira', 'inputs': {'input': 'input.message'},
         'config': {'connection_id': connections['jira'], 'operation': 'search', 'jql': 'load'}},
        {'id': 'each', 'type': 'for_each', 'inputs': {'items': 'list.items'}, 'config': {'body': 'item', 'max_items': LOOP_ITEMS}},
        {'id': 'item', 'type': 'tool_http', 'inputs': {},
         'config': {'connection_id': connections['http'], 'method': 'GET', 'path': '/item'}},
        {'id': 'out', 'type': 'response', 'inputs': {'text': 'each.summary'}}],
        'edges': [{'id': 'e0', 'source': 'input', 'target': 'list'}, {'id': 'e1', 'source': 'list', 'target': 'each'},
                  {'id': 'e2', 'source': 'each', 'target': 'out'},
                  {'id': 'body', 'source': 'each', 'target': 'item', 'kind': 'loop', 'sourceHandle': 'body', 'targetHandle': 'input'}]}


WORKFLOWS = {
    'w3': Spec(w3, 1, 0, 200),
    'w20': Spec(w20, 1, 0, 200),
    'loop50': Spec(loop50, 0, LOOP_ITEMS, 40),
}
