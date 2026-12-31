"""List the settings that have no declared upper limit. It reads the models only.

Usage, from the repository root: PYTHONPATH=. python evals/results/def08-2026-12-29/limits/no_limit.py
"""
from backend.app.models import Workflow
from backend.app.registry import REGISTRY
from backend.app.setting_limits import TEXTS

# Free objects that a size rule of the whole model measures (backend/app/setting_limits.py).
MEASURED = {'output_schema', 'expected_schema'}
VALIDATED = {name for _, name in TEXTS}


def walk(schema, defs, path='', limited=False):
    if '$ref' in schema:
        schema = defs[schema['$ref'].rsplit('/', 1)[-1]]
    name = path.rsplit('.', 1)[-1].rstrip('[]{}')
    kind = schema.get('type')
    if kind == 'string' and not {'maxLength', 'enum', 'const', 'pattern'} & set(schema) and name not in VALIDATED:
        yield path, 'text: no maximum length'
    if kind in ('integer', 'number') and not {'maximum', 'enum', 'const'} & set(schema):
        yield path, 'number: no maximum'
    if kind == 'array' and 'maxItems' not in schema:
        yield path, 'list: no maximum number of items'
    if kind == 'object' and 'properties' not in schema and name not in MEASURED and schema.get('additionalProperties') is not False:
        yield path, 'object: no maximum number of keys, and no maximum length of a key'
    for choice in schema.get('anyOf', []):
        yield from walk(choice, defs, path)
    for key, part in schema.get('properties', {}).items():
        yield from walk(part, defs, f'{path}.{key}'.lstrip('.'))
    if 'items' in schema:
        yield from walk(schema['items'], defs, path + '[]')
    if isinstance(schema.get('additionalProperties'), dict):
        yield from walk(schema['additionalProperties'], defs, path + '{}')


for type, definition in REGISTRY.items():
    schema = definition.config_model.model_json_schema()
    for path, why in walk(schema, schema.get('$defs', {})):
        print(f'{type:18} {path:34} {why}')
schema = Workflow.model_json_schema()
for path, why in walk(schema, schema['$defs']):
    if not path.endswith('.config'):
        print(f'{"(the workflow)":18} {path:34} {why}')
