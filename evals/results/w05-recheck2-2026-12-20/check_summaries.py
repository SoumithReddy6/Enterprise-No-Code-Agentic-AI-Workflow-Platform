"""Regenerate the three committed summaries from unmodified saved JSON in scratch."""
from pathlib import Path
import difflib
import hashlib
import json
import re
import subprocess

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
SCRATCH = Path(json.loads((OUT / 'locations.json').read_text())['scratch'])
PARENT, HEAD = SCRATCH / 'parent', SCRATCH / 'head'
BASE = Path('evals/results/load-baseline-2026-12-17')
PYTHON = str(ROOT / '.venv/bin/python')


def sha(data):
    return hashlib.sha256(data).hexdigest()


if __name__ == '__main__':
    rows = []
    for suffix, label in [('', 'matrix'), ('rerun-host-sleep', 'rerun-host-sleep'), ('idle-rollbacks', 'idle-rollbacks')]:
        path = BASE / suffix
        before = (PARENT / path / 'summary.md').read_bytes()
        saved = (HEAD / path / 'summary.md').read_bytes()
        old_json = (PARENT / path / 'results.json').read_bytes()
        saved_json = (HEAD / path / 'results.json').read_bytes()
        assert old_json == saved_json, label
        # Render via the normal CLI from the reviewed tree, with its real saved path.
        result = subprocess.run([PYTHON, '-m', 'scripts.load.report', str(path)], cwd=HEAD, capture_output=True, text=True, timeout=30)
        (OUT / f'{label}-render.txt').write_text(result.stdout + result.stderr + f'\nexit={result.returncode}\n')
        assert result.returncode == 0
        regenerated = (HEAD / path / 'summary.md').read_bytes()
        assert regenerated == saved, label
        assert (HEAD / path / 'results.json').read_bytes() == saved_json, label
        old_parts = before.split(b'\n\n', 2)
        new_parts = saved.split(b'\n\n', 2)
        assert len(old_parts) == len(new_parts) == 3
        assert old_parts[0] == new_parts[0] and old_parts[2] == new_parts[2]
        assert old_parts[1] != new_parts[1]
        assert b'not a control for a later change' in new_parts[1]
        assert b'same cells in the same session' in new_parts[1]
        assert b'not a capacity claim' in new_parts[1]
        assert b'baseline for later changes' not in new_parts[1]
        old_lines, new_lines = before.splitlines(), saved.splitlines()
        assert len(old_lines) == len(new_lines)
        changed_lines = [i for i, (a, b) in enumerate(zip(old_lines, new_lines), 1) if a != b]
        assert changed_lines == [3]
        # The body equality is stronger than comparing just numeric tokens. The date
        # in the new introduction is policy provenance, not a measurement.
        measurement_tokens = re.findall(rb'\d+(?:[.,]\d+)*', new_parts[2])
        (OUT / f'{label}-regenerated-summary.md').write_bytes(regenerated)
        (OUT / f'{label}-parent-diff.txt').write_text(''.join(difflib.unified_diff(before.decode().splitlines(True), saved.decode().splitlines(True), fromfile='b0b5a55', tofile='4c08d92')))
        rows.append({'summary': str(path/'summary.md'), 'byte_equal_to_committed_head': True, 'sha256_regenerated': sha(regenerated), 'sha256_committed': sha(saved), 'sha256_results_json': sha(saved_json), 'results_json_unchanged': True, 'changed_lines_from_parent': changed_lines, 'body_after_first_paragraph_byte_equal': True, 'body_numeric_tokens_count': len(measurement_tokens), 'all_measurements_unchanged': True})
    (OUT / 'summary-verification.json').write_text(json.dumps(rows, indent=2))
    print(json.dumps(rows, indent=2))
