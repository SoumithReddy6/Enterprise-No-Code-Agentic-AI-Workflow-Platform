"""DEF-08: what save refuses, what it must still accept, and the request size limit of the API.

User decision (2026-12-29): save refuses a setting only when its value is over a declared limit (text too long, too
many items, a number too large). A missing, empty or unfinished setting still saves. A run keeps its full validation.
"""
import asyncio
import json
import re
from pathlib import Path
from typing import get_args

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.registry import REGISTRY
from backend.app.request_contracts import FieldRule

ROOT = Path(__file__).resolve().parents[2]
MB = 1024 * 1024
UNKNOWN = 'Unknown node configuration. Credentials must be stored separately and referenced by ID.'
# The remote records of the request examples. It has no nodes, so it is not a workflow.
NOT_A_WORKFLOW = 'examples/request-admission/reference-fixtures.json'


@pytest.fixture
def client(tmp_path):
    from backend.app.main import create_app
    app = create_app(f'sqlite:///{tmp_path}/limits.db', Fernet.generate_key(), auth_enabled=False, embedded_worker=False)
    with TestClient(app) as c:
        yield c


def draft(type, config, id='block'):
    """A draft with one block and no other: the graph is never valid, so only save can accept it."""
    return {'version': 1, 'name': 'Draft', 'nodes': [{'id': id, 'type': type, 'config': config}], 'edges': []}


def save(client, workflow, id=None):
    """Save as new, or over the saved workflow `id`. The body is raw JSON, so it can hold 1e400 and a lone surrogate."""
    if id:
        workflow = {**workflow, 'updated_at': client.get(f'/api/workflows/{id}').json()['updated_at']}
    return client.request('PUT' if id else 'POST', f'/api/workflows/{id}' if id else '/api/workflows',
                          content=json.dumps(workflow).replace('Infinity', '1e400'), headers={'Content-Type': 'application/json'})


def refusal(client, type, config):
    """The messages of a refused save, or None when the draft saved."""
    response = save(client, draft(type, config))
    assert response.status_code in (201, 422), response.text
    return None if response.status_code == 201 else response.json()['detail']


def model_refuses(type, config):
    """What a run does: the full validation of the settings."""
    try:
        REGISTRY[type].config_model.model_validate(config)
    except ValidationError:
        return True
    return False


# ------------------------------------------------------------------------------------------ the defect


def test_def08_a_saved_workflow_cannot_hold_a_setting_over_its_declared_limit(client):
    workflow = {'version': 1, 'name': 'Large', 'nodes': [
        {'id': 'input', 'type': 'chat_input'},
        {'id': 'agent', 'type': 'agent', 'inputs': {'input': 'input.message'}, 'config': {'provider': 'demo', 'system': 'x' * 2_000_000}},
        {'id': 'out', 'type': 'response', 'inputs': {'text': 'agent.text'}}],
        'edges': [{'id': 'a', 'source': 'input', 'target': 'agent'}, {'id': 'b', 'source': 'agent', 'target': 'out'}]}
    response = client.post('/api/workflows', json=workflow)
    assert response.status_code == 422, f'DEF-08: a 2 MB setting with a 20,000-character limit was stored ({response.status_code})'


# ------------------------------------------------------------------------------- drafts that must save


def test_a_draft_with_an_incomplete_but_valid_config_still_saves(client):
    workflow = {'version': 1, 'name': 'No response yet', 'nodes': [
        {'id': 'input', 'type': 'chat_input'},
        {'id': 'agent', 'type': 'agent', 'inputs': {'input': 'input.message'}, 'config': {'provider': 'demo', 'max_steps': 12}}],
        'edges': [{'id': 'a', 'source': 'input', 'target': 'agent'}]}
    saved = save(client, workflow)
    assert saved.status_code == 201
    assert save(client, workflow, saved.json()['id']).status_code == 200
    assert client.post('/api/runs', json={'workflow': workflow}).status_code == 422


@pytest.mark.parametrize('type', list(REGISTRY))
def test_a_new_block_with_no_setting_saves(client, type):
    assert refusal(client, type, {}) is None


def pretty(size):
    """An object as the editor shows it, and with its last brace missing. Its finished JSON is much shorter."""
    text = json.dumps({'type': 'object', 'properties': {f'field_{i}': {'type': 'string'} for i in range(size)}}, indent=8)
    return text[:-1]


UNFINISHED = {
    'required text is empty': ('calculate', {'expression': ''}),
    'required text of a reader is empty': ('request_reader', {'purpose': '', 'expected_schema': {}}),
    'model name is empty': ('agent', {'model': '', 'memory_key': ''}),
    'operator has no operand': ('condition', {'operator': 'eq'}),
    'case has no rule': ('switch', {'cases': [{'id': 'a', 'label': ''}]}),
    'no case': ('switch', {'cases': []}),
    # The editor saves the text of a JSON setting while the JSON is not valid (platform-settings.tsx).
    'list is still text, longer than its item limit': ('condition', {'operator': 'in', 'options': '["high", ' * 40}),
    'object is still text': ('retrieve', {'filter': '{"filename": '}),
    'schema is still text, and its finished JSON is under the limit': ('agent', {'output_schema': pretty(400)}),
    'checked schema is still text, and its finished JSON is under the limit': ('verify_extraction', {'expected_schema': pretty(400)}),
    'number is under its minimum': ('agent', {'max_steps': 0, 'temperature': -1}),
    'number is still text': ('agent', {'max_steps': 'ten'}),
    'number is not a number': ('agent', {'temperature': float('nan')}),
    'value of another type': ('agent', {'system': None, 'provider': 5, 'max_steps': [], 'output_schema': 7}),
    'reader rule is not a rule': ('request_reader', {'field_rules': ['rule', None, {}], 'prepared_replies': [3]}),
}


@pytest.mark.parametrize('name', list(UNFINISHED))
def test_an_unfinished_setting_still_saves_and_cannot_run(client, name):
    type, config = UNFINISHED[name]
    assert refusal(client, type, config) is None
    assert model_refuses(type, config), 'the case does not test an unfinished setting'


def test_the_pretty_texts_are_longer_than_the_limits():
    # Without this, the two "still text" cases above would pass with a check that counts white space.
    assert len(pretty(400)) > 20_000 > len(json.dumps(json.loads(pretty(400) + '}')))


def test_existing_saved_workflows_still_load(client):
    paths = [p for p in sorted((ROOT / 'examples').rglob('*.json')) if p.relative_to(ROOT).as_posix() != NOT_A_WORKFLOW]
    assert 'nodes' not in json.loads((ROOT / NOT_A_WORKFLOW).read_text())
    assert len(paths) == 9
    for path in paths:
        workflow = json.loads(path.read_text())
        saved = save(client, workflow)
        assert saved.status_code == 201, (path.name, saved.text)
        opened = client.get(f'/api/workflows/{saved.json()["id"]}').json()['workflow']
        assert [n['config'] for n in opened['nodes']] == [n.get('config', {}) for n in workflow['nodes']]
        assert save(client, workflow, saved.json()['id']).status_code == 200


# ----------------------------------------------------------------------- each limit in a config model


def schema_limits(schema, defs, make=lambda value: value, path=''):
    """(path, keyword, limit, make) for each upper limit in a JSON schema. make(value) is a config with only that
    setting, so every other setting is missing."""
    if '$ref' in schema:
        schema = defs[schema['$ref'].rsplit('/', 1)[-1]]
    for keyword in ('maxLength', 'maxItems', 'maxProperties', 'maximum', 'exclusiveMaximum', 'pattern'):
        if keyword in schema:
            yield path, keyword, schema[keyword], make
    for choice in schema.get('anyOf', []):
        yield from schema_limits(choice, defs, make, path)
    for name, part in schema.get('properties', {}).items():
        yield from schema_limits(part, defs, lambda value, name=name: make({name: value}), f'{path}.{name}'.lstrip('.'))
    if 'items' in schema:
        yield from schema_limits(schema['items'], defs, lambda value: make([value]), f'{path}.0')


def at_and_over(keyword, limit):
    if keyword == 'maximum':
        return limit, limit + 1
    if keyword == 'maxItems':
        return [None] * limit, [None] * (limit + 1)
    if keyword == 'pattern':  # The only one: a letter and at most 63 more characters.
        limit = int(re.search(r'\{0,(\d+)\}\$$', limit).group(1)) + 1
    elif keyword != 'maxLength':
        pytest.fail(f'{keyword} is a new kind of limit: extend backend/app/setting_limits.py and this test')
    return 'x' * limit, 'x' * (limit + 1)


@pytest.mark.parametrize('type', [t for t, d in REGISTRY.items() if d.config_model.model_fields])
def test_each_limit_that_a_node_type_declares_is_checked_on_save(client, type):
    schema = REGISTRY[type].config_model.model_json_schema()
    limits = list(schema_limits(schema, schema.get('$defs', {})))
    assert limits
    wrong = []
    for path, keyword, limit, make in limits:
        at, over = at_and_over(keyword, limit)
        if refusal(client, type, make(at)) is not None:
            wrong.append(f'{path}: {keyword} {limit} is refused at the limit')
        messages = refusal(client, type, make(over))
        if messages is None:
            wrong.append(f'{path}: {keyword} {limit} saves over the limit')
        elif len(messages) != 1 or not messages[0].startswith(f'block: {path} is over its limit of '):
            wrong.append(f'{path}: {messages}')
    assert wrong == []


# ------------------------------------------------------------------ limits that only a validator applies


CASE = {'id': 'a', 'label': 'A', 'when': {'contains': 'a'}}
RULE = {'field': '/a', 'kind': 'quoted'}
SCHEMA = {'type': 'object', 'properties': {'a': {'type': 'string'}}}
READER = {'purpose': 'p', 'expected_schema': SCHEMA, 'required_fields': ['/a'], 'field_rules': [RULE]}


def compact(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode())


def dumped(type, config, **changes):
    """The settings as the model writes them when it measures itself."""
    return REGISTRY[type].config_model.model_validate({**config, **changes}).model_dump()


def described(schema, size):
    """The schema with a description, so that something measured with it gets `size` more bytes."""
    return {**schema, 'description': 'd' * size}


def output_schema(limit):
    return {'output_schema': described({'type': 'object'}, limit - len(json.dumps(described({'type': 'object'}, 0))))}


def enum_rule(limit):
    rule = {'field': '/a', 'kind': 'enum', 'allowed_values': ['']}
    base = dumped('verify_extraction', {'expected_schema': {}, 'field_rules': [rule]})['field_rules'][0]
    return {**rule, 'allowed_values': ['v' * (limit - compact(base))]}


CHECKS = ('expected_schema', 'required_fields', 'required_any', 'field_rules', 'cross_checks')


def checked(type, config):
    """The config with a schema that brings its five check settings to `limit` bytes."""
    whole = dumped(type, {**config, 'expected_schema': described(SCHEMA, 0)})
    base = compact({name: whole[name] for name in CHECKS})
    return lambda limit: {**config, 'expected_schema': described(SCHEMA, limit - base)}


def replies(limit):
    entries = [{'message': f'm{i}', 'reply': 'r' * 2000} for i in range(49)]
    base = compact(dumped('request_reader', READER, prepared_replies=[*entries, {'message': 'last', 'reply': 'r'}]))
    assert 0 < limit - base < 2000
    return {**READER, 'prepared_replies': [*entries, {'message': 'last', 'reply': 'r' * (limit - base + 1)}]}


# name: (node type, config(size), limit, the setting that the message must name, changes that stop the validator)
VALIDATOR_LIMITS = {
    'output schema': ('agent', output_schema, 20_000, 'output_schema', {'model': ''}),
    'condition option': ('condition', lambda n: {'operator': 'in', 'options': ['ok', 'o' * n]}, 1000, 'options.1', {'operator': 'eq'}),
    'option of a stop rule': ('repeat', lambda n: {'until': {'operator': 'in', 'options': ['o' * n]}}, 1000, 'until.options.0', {'max_iterations': 0}),
    'option of a Switch case': ('switch', lambda n: {'cases': [CASE, {**CASE, 'id': 'b', 'when': {'operator': 'in', 'options': ['o' * n]}}]}, 1000, 'cases.1.when.options.0', None),
    'Switch case id': ('switch', lambda n: {'cases': [{**CASE, 'id': 'i' * n}]}, 64, 'cases.0.id', None),
    'metadata filter': ('retrieve', lambda n: {'filter': {'filename': 'f' * n}}, 240, 'filter', {'top_k': 0}),
    'metadata filter of a Query': ('query', lambda n: {'filter': {'document_id': 'f' * n}}, 240, 'filter', {'model': ''}),
    'one field rule': ('verify_extraction', lambda n: {'expected_schema': {}, 'field_rules': [enum_rule(n)]}, 20_000, 'field_rules.0.allowed_values', {'required_fields': None}),
    'extraction checks': ('verify_extraction', checked('verify_extraction', {'field_rules': [RULE]}), 20_000, 'expected_schema', {'cross_checks': None}),
    'checks of a reader': ('request_reader', checked('request_reader', READER), 20_000, 'expected_schema', {'purpose': ' '}),
    'whole reader': ('request_reader', replies, 100_000, 'prepared_replies', {'purpose': ' '}),
}


@pytest.mark.parametrize('name', list(VALIDATOR_LIMITS))
def test_a_limit_inside_a_validator_is_the_same_for_save_and_run(client, name):
    type, config, limit, setting, _ = VALIDATOR_LIMITS[name]
    if name != 'one field rule':  # At its own limit, this rule is already over the limit of all checks together.
        assert not model_refuses(type, config(limit)), 'the case is not valid at the limit'
        assert refusal(client, type, config(limit)) is None
    assert model_refuses(type, config(limit + 1))
    messages = refusal(client, type, config(limit + 1))
    assert messages and all(m.startswith('block: ') for m in messages)
    assert any(setting in m and f'{limit:,}' in m for m in messages), messages


def test_one_field_rule_is_measured_like_its_model(client):
    # The model of the rule alone: at 20,000 bytes, the model of all checks refuses the rule for its own limit.
    found = {}
    for size in (20_000, 20_001):
        rule = enum_rule(size)
        try:
            accepted = bool(FieldRule.model_validate(rule))
        except ValidationError:
            accepted = False
        messages = refusal(client, 'verify_extraction', {'field_rules': [rule]}) or []
        found[size] = {'model': accepted, 'save': not any(m.startswith('block: field_rules.0.') for m in messages)}
    assert found == {20_000: {'model': True, 'save': True}, 20_001: {'model': False, 'save': False}}


# ------------------------------------------------------------ the lower temperature limit of one provider


TEMPERATURE_TYPES = [t for t, d in REGISTRY.items() if {'provider', 'temperature'} <= set(d.config_model.model_fields)]


@pytest.mark.parametrize('type', TEMPERATURE_TYPES)
def test_the_temperature_limit_depends_on_the_provider_like_in_the_model(client, type):
    wrong = []
    for provider in get_args(REGISTRY[type].config_model.model_fields['provider'].annotation):
        limit = 1 if provider == 'claude' else 2
        # The float of the last text is 1 or 2, so a run accepts it.
        for value in (1, '1', 1.01, '1.5', 2, 2.01, '2.5', f'{limit}.0000000000000001'):
            config = {'provider': provider, 'temperature': value}
            expected = [f'block: temperature is over its limit of {limit}.'] if model_refuses(type, config) else None
            if (messages := refusal(client, type, config)) != expected:
                wrong.append((provider, value, messages))
    # Drafts: no provider yet, no temperature yet, and two settings that Claude does not take together.
    for config in ({'provider': '', 'temperature': 2}, {'provider': 'claude', 'model': '', 'temperature': ''},
                   {'provider': 'claude', 'temperature': None}, {'provider': 'claude', 'temperature': 1, 'top_p': 0.5}):
        if (messages := refusal(client, type, config)) is not None:
            wrong.append((config, messages))
    assert TEMPERATURE_TYPES == ['llm', 'agent', 'query'] and wrong == []


@pytest.mark.parametrize('type', TEMPERATURE_TYPES)
def test_put_refuses_a_temperature_over_the_limit_of_claude(client, type):
    kept = {'provider': 'claude', 'temperature': 1}
    id = save(client, draft(type, kept)).json()['id']
    for value in (1.01, '1.5', 2):
        refused = save(client, draft(type, {**kept, 'temperature': value}), id)
        assert (refused.status_code, refused.json()) == (422, {'detail': ['block: temperature is over its limit of 1.']})
        assert client.get(f'/api/workflows/{id}').json()['workflow']['nodes'][0]['config'] == kept
    # The same value is over the limit only when the provider becomes Claude.
    assert save(client, draft(type, {'provider': 'openai', 'temperature': 2}), id).status_code == 200
    assert save(client, draft(type, {'provider': 'claude', 'temperature': 2}), id).status_code == 422


@pytest.mark.parametrize('name', [n for n, case in VALIDATOR_LIMITS.items() if case[4]])
def test_a_limit_is_checked_while_another_setting_is_missing_or_wrong(client, name):
    type, config, limit, setting, change = VALIDATOR_LIMITS[name]
    stopped = {**config(limit + 1), **change}
    with pytest.raises(ValidationError) as refused:
        REGISTRY[type].config_model.model_validate(stopped)
    assert not any(e['type'] in ('string_too_long', 'too_long', 'less_than_equal') for e in refused.value.errors())
    messages = refusal(client, type, stopped)
    assert messages and any(setting in m and f'{limit:,}' in m for m in messages), messages


def test_a_nested_limit_is_checked_while_the_rest_of_the_block_is_missing(client):
    assert refusal(client, 'switch', {'cases': [{}, {'when': {'operator': 'eq', 'options': ['o' * 1001]}}]}) == [
        'block: cases.1.when.options.0 is over its limit of 1,000 characters.']
    assert refusal(client, 'switch', {'cases': [{'label': 'l' * 81}, {'when': {'compare_to': 'c' * 1001}}]}) == [
        'block: cases.0.label is over its limit of 80 characters.',
        'block: cases.1.when.compare_to is over its limit of 1,000 characters.']
    assert refusal(client, 'retrieve', {'filter': {'document_id': 5, 'filename': 'f' * 241}}) == [
        'block: filter is over its limit of 240 characters.']


# A value that its model refuses for another reason, before it measures the value.
HIDDEN = {
    'infinity': ('agent', {'max_steps': float('inf')}, 'max_steps'),
    'integer too large for a float': ('agent', {'temperature': 10 ** 400}, 'temperature'),
    'fraction': ('agent', {'max_steps': 12.5}, 'max_steps'),
    'number as text': ('agent', {'max_steps': '999'}, 'max_steps'),
    'very long number as text': ('agent', {'max_steps': '9' * 5000}, 'max_steps'),
    'exponent as text': ('agent', {'max_steps': '1e9'}, 'max_steps'),
    'number as text in a strict setting': ('request_router', {'max_tokens': '99999'}, 'max_tokens'),
    'float in a strict setting': ('request_router', {'max_tokens': 99999.0}, 'max_tokens'),
    'broken character': ('agent', {'system': '\ud800' + 'x' * 20_000}, 'system'),
    'broken character in a measured schema': ('verify_extraction', {'expected_schema': {'d': '\ud800' * 7_000}}, 'expected_schema'),
    'list in a text setting': ('agent', {'system': ['x' * 20_000]}, 'system'),
    'long text in an object setting': ('agent', {'output_schema': '{' + 'x' * 20_000}, 'output_schema'),
    'long text in a measured setting': ('verify_extraction', {'field_rules': '[' + 'x' * 20_000}, 'field_rules'),
}


@pytest.mark.parametrize('name', list(HIDDEN))
def test_a_value_over_its_limit_is_refused_when_its_form_is_also_wrong(client, name):
    type, config, setting = HIDDEN[name]
    messages = refusal(client, type, config)
    assert messages and len(messages) == 1 and messages[0].startswith(f'block: {setting}'), messages


HUGE = '1000000000000000000'  # An exponent that Decimal refuses. A float gives infinity or 0 for it.


@pytest.mark.parametrize('type,setting,limit', [('agent', 'max_steps', 12), ('request_router', 'max_tokens', 16384)])
def test_number_text_of_a_whole_number_setting_is_compared_exactly(client, type, setting, limit):
    over = [f'{limit}.0000000000000001', f'{limit}.{"0" * 5000}1', f' {limit}.0000000000000001 ', f'{limit}0000000000000000.1e-15',
            f'1e{HUGE}', 'Infinity']
    under = [f'{limit}', f'{limit}.0', f'{limit}0e-1', f'-1e{HUGE}', f'1e-{HUGE}', f'0e{HUGE}', 'NaN', 'sNaN', '', 'ten', '9__9999']
    found = {text: refusal(client, type, {setting: text}) for text in over + under}
    message = [f'block: {setting} is over its limit of {limit:,}.']
    assert found == {**dict.fromkeys(over, message), **dict.fromkeys(under)}
    # A decimal setting is compared as a run reads it: this text is the float 2.
    config = {'temperature': '2.0000000000000001'}
    assert not model_refuses('agent', config) and refusal(client, 'agent', config) is None


# Storage writes null for NaN (one character more) and for infinity (four characters less).
def with_default(size, value, cost):
    """The checked schema of `checked`, with a default of `cost` bytes, so that all of it still has `size` bytes."""
    config = checked('verify_extraction', {'field_rules': [RULE]})(size - cost)
    return {**config, 'expected_schema': {**config['expected_schema'], 'default': value}}


def reader_with_default(size, value, cost):
    config = replies(size - cost)
    return {**config, 'expected_schema': {**SCHEMA, 'default': value}}


def schema_with_default(size, value, cost):  # The text of an output schema has a space after each comma and colon.
    schema = output_schema(size - cost - 2)['output_schema']
    return {'output_schema': {**schema, 'default': value}}


def rule_with_value(size, value, cost):
    rule = enum_rule(size - (cost - len('"default":')))
    return {'field_rules': [{**rule, 'allowed_values': [*rule['allowed_values'], value]}]}


def text_with_value(size, value, cost):  # A list in a text setting: ["xxx", NaN]
    number = cost - len(',"default":')
    return {'system': ['x' * (size - number - len('["", ]')), value]}


STORED = {
    'output schema': ('agent', schema_with_default, 20_000, 'output_schema is over'),
    'list in a text setting': ('agent', text_with_value, 20_000, 'system is over'),
    'one field rule': ('verify_extraction', rule_with_value, 20_000, 'field_rules.0.allowed_values, together'),
    'extraction checks': ('verify_extraction', with_default, 20_000, 'expected_schema, together'),
    'whole reader': ('request_reader', reader_with_default, 100_000, 'prepared_replies, together'),
}


@pytest.mark.parametrize('name', list(STORED))
def test_a_setting_is_measured_as_it_arrives_and_as_it_is_stored(client, name):
    type, config, limit, part = STORED[name]

    def refused(size, value):
        """Is this limit in the messages, for a setting that arrives with `size` characters?"""
        cost = len(',"default":') + len(json.dumps(value))
        return any(part in m and f'{limit:,}' in m for m in refusal(client, type, config(size, value, cost)) or [])
    nan, infinity = float('nan'), float('inf')
    assert {'NaN': [refused(n, nan) for n in (limit - 1, limit)], '1e400': [refused(n, infinity) for n in (limit, limit + 1)]} == {
        'NaN': [False, True],  # At the limit, storage would keep one character more than the limit.
        '1e400': [False, True]}


def test_a_workflow_that_saves_can_be_saved_again_with_no_change(client):
    nan = float('nan')
    cost = len(',"default":NaN')
    wrong = {}
    for size in (19_999, 20_000):
        for name in ('output schema', 'list in a text setting', 'extraction checks'):
            type, config, _, _ = STORED[name]
            saved = save(client, draft(type, config(size, nan, cost)))
            if saved.status_code == 201:
                opened = client.get(f'/api/workflows/{saved.json()["id"]}').json()
                again = client.put(f'/api/workflows/{opened["id"]}', json={**opened['workflow'], 'updated_at': opened['updated_at']})
                if (again.status_code, again.json().get('workflow')) != (200, opened['workflow']):
                    wrong[name, size] = again.json()
            elif size == 19_999:
                wrong[name, size] = saved.json()
    assert wrong == {}


# ---------------------------------------------------------------------------------------- the message


def test_the_message_names_the_block_and_the_setting_and_never_the_value(client):
    secret = 'sk-never-show-this'
    workflow = {'version': 1, 'name': 'Two blocks', 'nodes': [
        {'id': 'writer', 'type': 'agent', 'label': secret, 'config': {'system': secret * 2000, 'max_steps': 13, 'output_schema': {secret: 'x' * 20_000}}},
        {'id': 'search', 'type': 'retrieve', 'config': {'filter': {secret: 'f' * 241}}},
        {'id': 'choose', 'type': 'switch', 'config': {'cases': [{'id': secret * 9, 'label': secret, 'when': {secret: 'x' * 5000}}]}},
        {'id': 'check', 'type': 'verify_extraction', 'config': {'expected_schema': {secret: 'x' * 20_000}}}], 'edges': []}
    response = save(client, workflow)
    assert response.status_code == 422
    assert response.json()['detail'] == [
        'writer: system is over its limit of 20,000 characters.',
        'writer: max_steps is over its limit of 12.',
        'writer: output_schema is over its limit of 20,000 characters.',
        'search: filter is over its limit of 240 characters.',
        'choose: cases.0.id is over its limit of 64 characters.',
        'check: expected_schema, together with the settings that are counted with it, is over the limit of 20,000 bytes.']
    assert 'never-show' not in response.text and 'xxx' not in response.text


def test_the_number_of_messages_has_a_limit(client):
    options = {'operator': 'in', 'options': ['o' * 1001] * 100}
    messages = refusal(client, 'switch', {'cases': [{**CASE, 'when': options}] * 15})
    assert messages and len(messages) == 20


def test_an_unknown_setting_keeps_the_general_message(client):
    # Also when an earlier block is over a limit: the name of an unknown setting can be a credential.
    for config in ({'sk-secret': 'x'}, {'sk-secret': 'x' * 30_000, 'system': 'x' * 30_000}):
        response = save(client, {'version': 1, 'name': 'W', 'edges': [], 'nodes': [
            {'id': 'first', 'type': 'agent', 'config': {'system': 'x' * 30_000}}, {'id': 'second', 'type': 'agent', 'config': config}]})
        assert (response.status_code, response.json()) == (422, {'detail': UNKNOWN})
    assert client.get('/api/workflows').json() == []


# ------------------------------------------------------------------------------ PUT, and older workflows


def test_put_refuses_a_setting_over_its_limit_and_keeps_the_saved_workflow(client):
    saved = save(client, draft('switch', {'cases': [CASE]})).json()
    refused = save(client, draft('switch', {'cases': [CASE, {'label': 'l' * 81}]}), saved['id'])
    assert (refused.status_code, refused.json()) == (422, {'detail': ['block: cases.1.label is over its limit of 80 characters.']})
    opened = client.get(f'/api/workflows/{saved["id"]}').json()
    assert (opened['workflow'], opened['updated_at']) == (saved['workflow'], saved['updated_at'])


def test_a_workflow_that_is_already_over_a_limit_opens_and_can_be_corrected(client):
    # Saved by an older version: written directly, because the route now refuses it.
    large = draft('agent', {'system': 'x' * 30_000})
    id = client.app.state.store.save_workflow(large)['id']
    opened = client.get(f'/api/workflows/{id}')
    assert opened.status_code == 200 and opened.json()['workflow'] == large
    assert [w['id'] for w in client.get('/api/workflows').json()] == [id]
    # The same content again, also with only a new name, is refused. The saved workflow does not change.
    refused = save(client, {**large, 'name': 'New name'}, id)
    assert (refused.status_code, refused.json()) == (422, {'detail': ['block: system is over its limit of 20,000 characters.']})
    assert client.get(f'/api/workflows/{id}').json() == opened.json()
    assert save(client, draft('agent', {'system': 'x' * 20_000}), id).status_code == 200


# ----------------------------------------------------------------------------- the request size limit


LIMIT = 26 * MB
# Not JSON: a parser that saw it would answer 422.
JUNK = b'x' * MB


def chunks(size):
    for _ in range(size // MB):
        yield JUNK
    yield b'x' * (size % MB)


BODIES = {
    'declared length': lambda size: {'content': b'x' * size},
    'no declared length': lambda size: {'content': chunks(size)},
    'false declared length': lambda size: {'content': b'x' * size, 'headers': {'Content-Length': '10'}},
    'declared length is not a number': lambda size: {'content': b'x' * size, 'headers': {'Content-Length': 'ten'}},
}
ROUTES = [('POST', '/api/workflows'), ('PUT', '/api/workflows/any'), ('POST', '/api/validate'), ('POST', '/api/runs'), ('POST', '/api/auth/login')]


@pytest.mark.parametrize('body', list(BODIES))
@pytest.mark.parametrize('method,path', ROUTES)
def test_an_oversized_request_body_is_refused_before_parsing(client, method, path, body):
    request = BODIES[body](27 * MB)
    headers = {'Content-Type': 'application/json', 'Origin': 'http://testserver', **request.pop('headers', {})}
    response = client.request(method, path, headers=headers, **request)
    assert (response.status_code, response.json()) == (413, {'detail': 'The request is over the 26 MB limit.'})
    assert response.headers['x-request-id']


@pytest.mark.parametrize('body', ['declared length', 'no declared length'])
def test_the_request_size_limit_is_exact(client, body):
    sizes = [client.post('/api/workflows', headers={'Content-Type': 'application/json'}, **BODIES[body](size)).status_code for size in (LIMIT, LIMIT + 1)]
    assert sizes == [422, 413]


async def exchange(client, headers, parts, method='POST', path='/api/workflows', after_the_first_part=False):
    """Call the app directly with some 1 MB parts, or with the given ones. Returns the status and the number of parts
    that it read. `after_the_first_part` keeps the body back until the app sent a part of its answer."""
    parts = [JUNK] * parts if isinstance(parts, int) else parts
    read, sent, answered = 0, [], asyncio.Event()

    async def receive():
        nonlocal read
        if after_the_first_part:
            await answered.wait()
        read += 1
        return {'type': 'http.request', 'body': parts[read - 1], 'more_body': read < len(parts)}

    async def send(message):
        sent.append(message)
        if message['type'] == 'http.response.body':
            answered.set()
    await asyncio.wait_for(client.app({
        'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.3'}, 'http_version': '1.1', 'method': method, 'scheme': 'http',
        'path': path, 'raw_path': path.encode(), 'root_path': '', 'query_string': b'', 'server': ('testserver', 80),
        'client': ('127.0.0.1', 1), 'headers': [(b'host', b'testserver'), (b'content-type', b'application/json'), *headers]}, receive, send), 20)
    assert [m['type'] for m in sent].count('http.response.start') == 1
    return sent[0]['status'], read


@pytest.mark.asyncio
@pytest.mark.parametrize('declared,read', [
    (str(100 * MB).encode(), 0),  # Refused from the header.
    (b'9' * 5000, 0),             # A number that int() refuses.
    (None, 27),                   # Stops at the first part over the limit, not at the end.
    (b'1', 27),
], ids=['declared', 'more digits than int() takes', 'not declared', 'false'])
async def test_an_oversized_body_is_not_read_to_its_end(client, declared, read):
    headers = [(b'content-length', declared)] if declared else []
    assert await exchange(client, headers, parts=100) == (413, read)


@pytest.mark.asyncio
async def test_zeros_before_the_declared_length_do_not_count(client):
    body = json.dumps(draft('agent', {})).encode()
    found = {}
    for digits in (19, 5000):
        for name, length, parts in (('small', len(body), [body]), ('large', 27 * MB, 27)):
            found[name, digits] = await exchange(client, [(b'content-length', str(length).zfill(digits).encode())], parts)
        found['zero', digits] = (await exchange(client, [(b'content-length', b'0' * digits)], [b'']))[0]
    assert found == {(name, digits): answer for digits in (19, 5000) for name, answer in (('small', (201, 1)), ('large', (413, 0)), ('zero', 422))}


def queued_run(client):
    return client.app.state.store.create_run(json.loads((ROOT / 'examples/hello-workflow.json').read_text()), 'test')['id']


@pytest.mark.asyncio
@pytest.mark.parametrize('body', ['after the first part of the answer', 'ready at once'])
@pytest.mark.parametrize('declared', [None, b'1'], ids=['no declared length', 'false declared length'])
async def test_a_large_body_ends_the_event_stream_without_an_error(client, declared, body):
    # The stream reads the request only to see a client that goes away. Another task sends its answer.
    headers = [(b'content-length', declared)] if declared else []
    path = f'/api/runs/{queued_run(client)}/events'
    assert await exchange(client, headers, 100, 'GET', path, after_the_first_part=body != 'ready at once') == (200, 27)


@pytest.mark.asyncio
async def test_after_the_answer_started_the_limit_is_a_client_that_went_away():
    from backend.app.main import BodyLimitMiddleware
    read, seen = 0, []

    async def app(scope, receive, send):
        seen.append((await receive())['type'])
        await send({'type': 'http.response.start', 'status': 200, 'headers': []})
        for _ in range(29):
            seen.append((await receive())['type'])

    async def receive():
        nonlocal read
        read += 1
        return {'type': 'http.request', 'body': JUNK, 'more_body': True}

    async def send(message): pass
    await BodyLimitMiddleware(app)({'type': 'http', 'headers': []}, receive, send)
    assert (seen, read) == (['http.request'] * 26 + ['http.disconnect'] * 4, 27)


@pytest.mark.asyncio
async def test_a_route_that_reads_no_body_is_refused_only_for_its_declared_length(client):
    # The contract of the limit (review of DEF-08, R4). No route reads a body only to measure it.
    found = {}
    for declared in (str(27 * MB).encode(), None, b'1'):
        id = queued_run(client)
        headers = [(b'content-length', declared)] if declared else []
        found[declared] = (*await exchange(client, headers, 27, path=f'/api/runs/{id}/cancel'), client.app.state.store.run_status(id))
    assert found == {str(27 * MB).encode(): (413, 0, 'queued'), None: (200, 0, 'cancelled'), b'1': (200, 0, 'cancelled')}


@pytest.mark.parametrize('declared', [True, False])
def test_a_25_mb_document_upload_still_works(tmp_path, declared):
    from backend.app.kb.management import Management
    from backend.app.kb_gateway import KnowledgeServices
    from backend.app.main import create_app

    class Local:
        def __init__(self, domain): self.domain = domain
        async def call(self, action, tenant='local', payload=None): return self.domain.call(action, tenant, payload or {})
    key = Fernet.generate_key()
    management = Management(f'sqlite:///{tmp_path}/management.db', tmp_path / 'files', key)
    app = create_app(f'sqlite:///{tmp_path}/upload.db', key, auth_enabled=False, embedded_worker=False,
                     knowledge_services=KnowledgeServices(Local(management), Local(None)))
    kb = management.call('create', 'local', {'name': 'Large', 'config': {'search_defaults': {'mode': 'keyword'}}})['id']
    with TestClient(app) as client:
        def upload(size):
            return client.post(f'/api/knowledge-bases/{kb}/documents?filename=large.txt', content=b'x' * size if declared else chunks(size))
        accepted = upload(25 * MB)
        assert accepted.status_code == 202, accepted.text
        stored = management.call('download', 'local', {'kb_id': kb, 'document_id': accepted.json()['id']})
        assert len(stored['content_b64']) == (25 * MB + 2) // 3 * 4
        # One byte more is still the answer of the upload itself, not of the general limit.
        assert (upload(25 * MB + 1).status_code, upload(25 * MB + 1).json()) == (413, {'detail': 'File limit is 25 MB'})
    management.engine.dispose()
