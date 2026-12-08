"""Controls for dump_schema.py: each mutant changes one schema detail, and the dump must differ.

M00 changes nothing and must give the same dump as the checkout. Each copy is a git archive
of the checkout's HEAD plus its working-tree storage.py and approvals.py.

    python controls.py <checkout> <before.json> <scratch dir>
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MUTANTS = {
    'M00': (None, None, None),
    # A default value.
    'M01': ('backend/app/storage.py', 'String(24), nullable=False, default="queued", index=True)\n    name', 'String(24), nullable=False, default="queue", index=True)\n    name'),
    # Nullability: drop both nullable=True and the `| None` that would keep it nullable.
    'M02': (
        'backend/app/approvals.py',
        'result: Mapped[str | None] = mapped_column(Text, nullable=True)',
        'result: Mapped[str] = mapped_column(Text)',
    ),
    # A column type length.
    'M03': (
        'backend/app/storage.py',
        'payload_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)',
        'payload_sha256: Mapped[str | None] = mapped_column(String(65), nullable=True)',
    ),
}

checkout, before, scratch = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).read_text(), Path(sys.argv[3]).resolve()
bad = []
for mid, (path, old, new) in MUTANTS.items():
    copy = Path(tempfile.mkdtemp(prefix=f'w01-ddl-{mid}-', dir=scratch))
    subprocess.run(f'git -C "{checkout}" archive HEAD | tar -x -C "{copy}"', shell=True, check=True)
    for name in ('storage.py', 'approvals.py'):
        shutil.copy(checkout / 'backend/app' / name, copy / 'backend/app' / name)
    if path:
        text = (copy / path).read_text()
        if text.count(old) != 1:
            raise SystemExit(f'{mid}: the mutation point occurs {text.count(old)} times')
        (copy / path).write_text(text.replace(old, new))
    out = copy / 'dump.json'
    subprocess.run([sys.executable, '-I', str(HERE / 'dump_schema.py'), str(copy), str(out)], check=True,
                   capture_output=True)
    same = out.read_text() == before
    ok = same if mid == 'M00' else not same
    print(mid, ('control: same dump' if same else 'control: DIFFERENT') if mid == 'M00' else
          ('detected' if ok else 'NOT DETECTED'))
    if not ok:
        bad.append(mid)
    shutil.rmtree(copy)  # A path this run created with mkdtemp.
sys.exit(1 if bad else 0)
