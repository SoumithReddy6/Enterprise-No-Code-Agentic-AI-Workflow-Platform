"""The one changed backend file has the same code as before: only a comment is different.

    python comment_only.py        (from the repository root; compares the working tree with 81b24e2)
"""
import ast, subprocess
BASE = "81b24e2"
def git(*a): return subprocess.run(["git", *a], capture_output=True, text=True, check=True).stdout
files = git("diff", "--name-only", BASE, "--", "backend", "scripts", "pyproject.toml", "alembic.ini").split()
print("changed backend, script and configuration files:", files)
for f in files:
    old, new = git("show", f"{BASE}:{f}"), open(f).read()
    print(f, "| same syntax tree:", ast.dump(ast.parse(old)) == ast.dump(ast.parse(new)))
    print(git("diff", "-U0", BASE, "--", f))
