"""Prove that a format commit changes no behavior (W01, docs/tasks/05-W01-python-tooling-baseline.md).

For every Python file in either commit, compare `ast.dump(ast.parse(text))` at the two commits.
`ast.dump` leaves out line and column numbers, so a pure reformat (layout, quotes, comments)
gives equal dumps; any change to code, a constant or a docstring does not.

A difference is reported for:
- a Python file whose syntax tree differs;
- a Python file that exists in only one of the two commits;
- a Python file that does not parse in one of the commits;
- any file that is not Python and changed (a format commit changes Python files only).

Exit status 0 only when at least one Python file was compared and there are no differences.

    python -m scripts.check_format_is_behavior_free <parent> <commit>
"""

import argparse
import ast
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Result:
    compared: list[str] = field(default_factory=list)
    differences: list[str] = field(default_factory=list)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def python_files(commit: str, cwd: Path) -> set[str]:
    names = git(cwd, 'ls-tree', '-r', '--name-only', '-z', commit).split('\0')
    return {name for name in names if name.endswith('.py')}


def syntax_tree(commit: str, name: str, cwd: Path) -> str | None:
    text = git(cwd, 'show', f'{commit}:{name}')
    try:
        return ast.dump(ast.parse(text, filename=name))
    except SyntaxError:
        return None


def compare(first: str, second: str, cwd: Path = ROOT) -> Result:
    result = Result()
    before, after = python_files(first, cwd), python_files(second, cwd)
    for name in sorted(before | after):
        if name not in after:
            result.differences.append(f'{name}: only in the first commit')
            continue
        if name not in before:
            result.differences.append(f'{name}: only in the second commit')
            continue
        result.compared.append(name)
        old, new = syntax_tree(first, name, cwd), syntax_tree(second, name, cwd)
        if old is None:
            result.differences.append(f'{name}: does not parse in the first commit')
        elif new is None:
            result.differences.append(f'{name}: does not parse in the second commit')
        elif old != new:
            result.differences.append(f'{name}: syntax tree differs')
    changed = git(cwd, 'diff', '--name-only', '-z', first, second).split('\0')
    for name in sorted(n for n in changed if n and not n.endswith('.py')):
        result.differences.append(f'{name}: not a Python file, changed')
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('first', help='the parent of the format commit')
    parser.add_argument('second', help='the format commit')
    parser.add_argument('--repo', type=Path, default=ROOT, help='the git repository (default: this one)')
    args = parser.parse_args(argv)
    result = compare(args.first, args.second, cwd=args.repo)
    if not result.compared:
        print('no Python file to compare: check the commit range')
        return 1
    for line in result.differences:
        print(line)
    print(f'Python files compared: {len(result.compared)}')
    print(f'differences: {len(result.differences)}')
    return 1 if result.differences else 0


if __name__ == '__main__':
    sys.exit(main())
