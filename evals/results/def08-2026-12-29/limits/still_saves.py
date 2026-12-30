"""Large or unusual drafts on the save route: what still saves, what is refused, and how long it takes.

Usage: PYTHONPATH=<tree> python still_saves.py. It uses a temporary database.
"""
import json
import tempfile
import time

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from backend.app.main import create_app

M = 1_000_000
CASE = {'id': 'a', 'label': 'A', 'when': {'contains': 'a'}}


def nested(depth): return '{"a":' * depth + '1' + '}' * depth


ROWS = {
    'No declared limit': [
        ('24 MB text in jql', 'tool_jira', {'jql': 'x' * 24 * M}),
        ('24 MB of filter keys', 'retrieve', {'filter': {str(i): 'a' * 10 for i in range(M)}}),
        ('number 10**300 in issue_number', 'tool_github', {'issue_number': 10 ** 300}),
    ],
    'A value of a wrong type, so the declared limit does not apply to it': [
        ('2 MB text in provider (a choice)', 'agent', {'provider': 'x' * 2 * M}),
        ('2 MB text in enable_writes (on or off)', 'tool_http', {'enable_writes': 'x' * 2 * M}),
        ('2 MB text in max_steps (a number)', 'agent', {'max_steps': 'x' * 2 * M}),
        ('2 MB text in options (a list)', 'condition', {'options': 'x' * 2 * M}),
    ],
    'An unknown setting inside a nested setting': [
        ('unknown setting in a Switch case', 'switch', {'cases': [{**CASE, 'api_key': 'x' * 2 * M}]}),
        ('unknown setting in a stop rule', 'repeat', {'until': {'contains': 'a', 'api_key': 'x'}}),
    ],
    'Limits of an expression or a number text that are not a length, a count or a maximum of the setting': [
        ('expression of 201 parts, 401 characters', 'calculate', {'expression': '+'.join('1' * 101) + '+' + '+'.join('1' * 100)}),
        ('compare_to with a number of 101 digits', 'condition', {'operator': 'gt', 'compare_to': '9' * 101}),
        ('field path with 9 keys', 'condition', {'operator': 'empty', 'field': '.'.join('abcdefghi')}),
    ],
    'Older faults, not changed': [
        ('schema with 250 levels', 'verify_extraction', '{"expected_schema":%s}' % nested(250)),
        ('schema with 300 levels', 'verify_extraction', '{"expected_schema":%s}' % nested(300)),
        ('half of a character pair (\\ud800) in system', 'agent', {'system': '\ud800'}),
    ],
    'Time': [
        ('24 MB schema', 'verify_extraction', {'expected_schema': {str(i): 'a' * 10 for i in range(M)}}),
        ('64 rules of 300 kB', 'verify_extraction', {'field_rules': [{'field': '/a', 'kind': 'enum', 'allowed_values': ['x' * 300_000]}] * 64}),
    ],
}
app = create_app(f'sqlite:///{tempfile.mkdtemp()}/drafts.db', Fernet.generate_key(), auth_enabled=False, embedded_worker=False)
with TestClient(app, raise_server_exceptions=False) as client:
    for title, rows in ROWS.items():
        print(f'\n{title}')
        for name, type, config in rows:
            config = config if isinstance(config, str) else json.dumps(config)
            body = '{"version":1,"name":"w","edges":[],"nodes":[{"id":"n","type":"%s","config":%s}]}' % (type, config)
            start = time.perf_counter()
            response = client.post('/api/workflows', content=body, headers={'Content-Type': 'application/json'})
            print(f'  {name:46} {response.status_code} {time.perf_counter() - start:5.2f} s  {response.text[:130] if response.status_code == 422 else ""}')
