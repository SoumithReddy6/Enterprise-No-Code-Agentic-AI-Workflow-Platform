"""What full validation on save would refuse: the reason for the user decision of 2026-12-29.

Usage, from the repository root: PYTHONPATH=. python evals/results/def08-2026-12-29/limits/full_validation.py
"""
import json
import pathlib

from pydantic import ValidationError

from backend.app.registry import REGISTRY


def errors(type, config):
    try:
        REGISTRY[type].config_model.model_validate(config)
    except ValidationError as exc:
        return [f"{'.'.join(map(str, e['loc']))} {e['type']}" for e in exc.errors()]
    return []


files = [p for p in sorted(pathlib.Path('examples').rglob('*.json')) if p.name != 'reference-fixtures.json']
refused = 0
for path in files:
    found = [f"{n['id']}: {e}" for n in json.loads(path.read_text())['nodes'] for e in errors(n['type'], n.get('config', {}))]
    refused += bool(found)
    print(path, 'refused: ' + '; '.join(found) if found else 'accepted')
print(f'full validation of each config refuses {refused} of {len(files)} workflows')
print('a new block with no setting is refused for:', ', '.join(t for t in REGISTRY if errors(t, {})))
