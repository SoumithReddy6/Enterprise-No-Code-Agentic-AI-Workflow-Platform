"""Check that a commit range changes only the order and grouping of import statements."""
import ast, subprocess, sys
from collections import Counter
a, b = sys.argv[1], sys.argv[2]
files = subprocess.run(['git','diff','--name-only',a,b],capture_output=True,text=True,check=True).stdout.split()
def split(text):
    tree = ast.parse(text); imports = Counter()
    for scope in ast.walk(tree):
        for field in ('body','orelse','finalbody','handlers'):
            body = getattr(scope, field, None)
            if not isinstance(body, list): continue
            keep = []
            for node in body:
                if isinstance(node,(ast.Import,ast.ImportFrom)):
                    for alias in node.names:
                        imports[(id(scope) and type(scope).__name__, getattr(scope,'name',''), getattr(node,'module',None), getattr(node,'level',0), alias.name, alias.asname)] += 1
                else: keep.append(node)
            setattr(scope, field, keep)
    return ast.dump(tree), imports
bad = 0
for f in files:
    if not f.endswith('.py'): print('NOT PYTHON', f); bad += 1; continue
    old = subprocess.run(['git','show',f'{a}:{f}'],capture_output=True,text=True,check=True).stdout
    new = subprocess.run(['git','show',f'{b}:{f}'],capture_output=True,text=True,check=True).stdout
    (co, io_), (cn, in_) = split(old), split(new)
    if co != cn: print('CODE DIFFERS', f); bad += 1
    if io_ != in_: print('IMPORTED NAMES DIFFER', f, io_ - in_, in_ - io_); bad += 1
print(f'files: {len(files)}  differences: {bad}')
sys.exit(1 if bad else 0)
