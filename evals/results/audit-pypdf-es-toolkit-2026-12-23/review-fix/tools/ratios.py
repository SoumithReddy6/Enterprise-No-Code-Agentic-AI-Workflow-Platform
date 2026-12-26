"""The memory ratios of the cases in test_pdf_extract.py on the pypdf in use, through measured_extract.
Runs the real test functions; the asserts may fail on an old pypdf.

    python ratios.py <source tree>
"""
import platform, sys, tempfile
from pathlib import Path
import pypdf
sys.path.insert(0, sys.argv[1])
from backend.tests import test_pdf_extract as t
real, seen = t.measured_extract, []
def record(path):
    seen.append(real(path)); return seen[-1]
t.measured_extract = record
cmap = t.test_oversized_character_map_is_refused_before_it_is_split
mark = next(m for m in cmap.pytestmark if m.name == 'parametrize')
runs = [(c.id, lambda p, c=c: cmap(p, *c.values), len(c.values[1])) for c in mark.args[1]]
runs += [('page content', t.test_decoded_page_content_is_not_kept_after_its_page, 24 * (len(t.SHOW_TEXT) + 1_000_000) + sum(len(b'%%%d' % n) for n in range(24))),
         ('ascii85', t.test_ascii85_page_content_is_decoded_in_bounded_memory, len(t.SHOW_TEXT) + 2_000_000)]
for name, run, size in runs:
    with tempfile.TemporaryDirectory() as d:
        try: run(Path(d)); state = 'passes'
        except AssertionError as e: state = 'FAILS: ' + str(e).split('\n')[0]
        peak = seen[-1][0]
        print(f'python {platform.python_version()} pypdf {pypdf.__version__} {name}: peak {peak} B / {size} B = {peak / size:.2f} x, {state}')
with tempfile.TemporaryDirectory() as d:
    path = Path(d) / 'small.pdf'
    t.write_pdf(path, [t.compressed(t.SHOW_TEXT)])
    print(f'python {platform.python_version()} pypdf {pypdf.__version__} one small page (independence case): peak {real(path)[0]} B')
