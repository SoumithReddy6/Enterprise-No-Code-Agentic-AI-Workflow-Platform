"""W01: the format commit changes no behavior (docs/tasks/05-W01-python-tooling-baseline.md).

scripts/check_format_is_behavior_free.py compares `ast.dump(ast.parse(...))` of every Python
file at two commits. These tests build small throwaway git repositories and check that the
script finds each kind of difference and that a pure reformat reports none.
"""
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import check_format_is_behavior_free as check

ROOT = Path(__file__).resolve().parents[2]


def git(repo, *args):
    return subprocess.run(
        ['git', '-c', 'user.name=test', '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false', *args],
        cwd=repo, check=True, capture_output=True, text=True,
    ).stdout.strip()


def commit(repo, files, message):
    """Write {path: text} (None deletes the file) and commit; return the commit id."""
    for name, text in files.items():
        path = repo / name
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    git(repo, 'add', '-A')
    git(repo, 'commit', '-q', '--allow-empty', '-m', message)
    return git(repo, 'rev-parse', 'HEAD')


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, 'init', '-q')
    return tmp_path


DENSE = "import os\nx=1;y=2\nif x:print(y)\ndef f(a,b=None): return a if b is None else b # pick\n"
FORMATTED = (
    "import os\n\nx = 1\ny = 2\nif x:\n    print(y)\n\n\n"
    "def f(a, b=None):\n    return a if b is None else b  # pick one\n"
)


def test_a_reformat_and_a_comment_change_are_no_difference(repo):
    parent = commit(repo, {'pkg/a.py': DENSE, 'pkg/b.py': 'z = 3\n'}, 'dense')
    child = commit(repo, {'pkg/a.py': FORMATTED}, 'format')
    result = check.compare(parent, child, cwd=repo)
    assert result.compared == ['pkg/a.py', 'pkg/b.py']
    assert result.differences == []


def test_a_changed_constant_is_a_difference(repo):
    parent = commit(repo, {'pkg/a.py': DENSE}, 'dense')
    child = commit(repo, {'pkg/a.py': FORMATTED.replace('x = 1', 'x = 2')}, 'format and change')
    result = check.compare(parent, child, cwd=repo)
    assert result.differences == ['pkg/a.py: syntax tree differs']


def test_added_and_deleted_python_files_are_differences(repo):
    parent = commit(repo, {'pkg/a.py': DENSE, 'pkg/old.py': 'z = 3\n'}, 'dense')
    child = commit(repo, {'pkg/old.py': None, 'pkg/new.py': 'z = 3\n'}, 'move')
    result = check.compare(parent, child, cwd=repo)
    assert result.differences == ['pkg/new.py: only in the second commit', 'pkg/old.py: only in the first commit']


def test_a_changed_file_that_is_not_python_is_a_difference(repo):
    parent = commit(repo, {'pkg/a.py': DENSE, 'pyproject.toml': '[tool.x]\n'}, 'dense')
    child = commit(repo, {'pkg/a.py': FORMATTED, 'pyproject.toml': '[tool.y]\n'}, 'format and config')
    result = check.compare(parent, child, cwd=repo)
    assert result.differences == ['pyproject.toml: not a Python file, changed']


def test_a_file_that_does_not_parse_is_a_difference(repo):
    parent = commit(repo, {'pkg/a.py': DENSE}, 'dense')
    child = commit(repo, {'pkg/a.py': 'def broken(:\n'}, 'broken')
    result = check.compare(parent, child, cwd=repo)
    assert result.differences == ['pkg/a.py: does not parse in the second commit']


def run_cli(repo, *args):
    return subprocess.run(
        [sys.executable, '-m', 'scripts.check_format_is_behavior_free', '--repo', str(repo), *args],
        cwd=ROOT, capture_output=True, text=True,
    )


def test_cli_prints_zero_differences_and_exits_0_on_a_reformat(repo):
    parent = commit(repo, {'pkg/a.py': DENSE}, 'dense')
    child = commit(repo, {'pkg/a.py': FORMATTED}, 'format')
    out = run_cli(repo, parent, child)
    assert out.returncode == 0, out.stdout + out.stderr
    assert out.stdout.splitlines()[-2:] == ['Python files compared: 1', 'differences: 0']


def test_cli_exits_1_and_names_the_file_on_a_difference(repo):
    parent = commit(repo, {'pkg/a.py': DENSE}, 'dense')
    child = commit(repo, {'pkg/a.py': DENSE.replace('x=1', 'x=2')}, 'change')
    out = run_cli(repo, parent, child)
    assert out.returncode == 1
    assert 'pkg/a.py: syntax tree differs' in out.stdout
    assert out.stdout.splitlines()[-1] == 'differences: 1'


def test_cli_refuses_a_range_with_no_python_file(repo):
    # A wrong range or an empty tree must not pass as "0 differences".
    parent = commit(repo, {'README.md': 'a\n'}, 'docs')
    child = commit(repo, {'README.md': 'a\n'}, 'same')
    out = run_cli(repo, parent, child)
    assert out.returncode == 1
    assert 'no Python file to compare' in out.stdout + out.stderr
