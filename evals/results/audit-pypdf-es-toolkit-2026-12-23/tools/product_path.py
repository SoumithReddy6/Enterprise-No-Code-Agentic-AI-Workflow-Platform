"""Run the command that ingestion runs (python -m backend.app.vector_extract) on a bounded PDF; print the child's peak RSS and its result."""
import json, os, resource, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from probe_cmap import pdf, pypdf
n = 1_500_000
with tempfile.TemporaryDirectory() as d:
    for name, cmap in (('control', b'beginbfchar\n41 42 \nendbfchar'), ('undelimited', b'beginbfchar\n' + b'41 42 ' * n + b'\nendbfchar')):
        src, out = Path(d)/'document.pdf', Path(d)/'out.json'; src.write_bytes(pdf(cmap, True))
        pid = os.posix_spawn(sys.executable, [sys.executable, '-m', 'backend.app.vector_extract', str(src), str(out)], {**os.environ, 'PYTHONPATH': sys.argv[1]})
        _, status, usage = os.wait4(pid, 0)
        print(f'{pypdf.__version__} {name}: upload {src.stat().st_size} B, CMap {len(cmap)/1e6:.1f} MB, child peak RSS {usage.ru_maxrss/1e6:.0f} MB, exit {status}, {out.read_text()[:90]}')
