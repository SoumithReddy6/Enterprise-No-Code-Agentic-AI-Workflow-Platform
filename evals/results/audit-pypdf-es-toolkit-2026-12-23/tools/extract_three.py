"""Extract the PDF of the existing test and the two PDFs of evals/real through Relay's pdf_extract.extract.

    python extract_three.py <source tree> <output.json>
"""
import hashlib, json, sys, tempfile, time
from pathlib import Path
import pypdf
tree = Path(sys.argv[1]); sys.path.insert(0, str(tree))
from backend.app.pdf_extract import extract
from backend.tests.test_kb_services_integration import text_pdf
with tempfile.TemporaryDirectory() as d:
    first = Path(d) / 'existing-test.pdf'; first.write_bytes(text_pdf())
    files = {}
    for path in (first, *sorted((tree / 'evals/real').glob('*.pdf'))):
        start = time.perf_counter(); pages = extract(str(path))
        files[path.name] = {'seconds': round(time.perf_counter() - start, 2), 'pages': pages}
json.dump({'pypdf': pypdf.__version__, 'files': files}, open(sys.argv[2], 'w'))
for name, row in files.items():
    print(pypdf.__version__, name, len(row['pages']), 'pages', sum(map(len, row['pages'])), 'characters', 'sha256', hashlib.sha256(json.dumps(row['pages']).encode()).hexdigest()[:16], row['seconds'], 's')
