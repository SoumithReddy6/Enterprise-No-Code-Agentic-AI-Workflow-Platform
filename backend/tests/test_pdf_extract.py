"""PDF text extraction (backend/app/pdf_extract.py) on hostile input, with bounded test files.

Each test is about memory that a PDF of a few KB can make pypdf use. The limits are multiples of the
decoded size of the file, measured with tracemalloc on Python 3.12 and 3.14. No file decodes to more
than about 24 MB, so the tests are also safe on a pypdf that has the fault.

Each measurement runs in a new process, because tracemalloc counts every allocation of its process:
those of other threads, and those from before the measurement when tracing was already active.
"""
import base64
import os
import pickle
import subprocess
import sys
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.errors import LimitReachedError
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject

from backend.app.pdf_extract import extract

ROOT = Path(__file__).resolve().parents[2]
SHOW_TEXT = b'BT /F1 18 Tf 50 700 Td (' + b'A' * 24 + b') Tj ET\n'


def compressed(data, ascii85=False):
    stream = DecodedStreamObject()
    stream.set_data(base64.a85encode(data) + b'~>' if ascii85 else data)
    stream = stream.flate_encode()
    if ascii85:
        stream[NameObject('/Filter')] = ArrayObject([NameObject('/FlateDecode'), NameObject('/ASCII85Decode')])
    return stream


def write_pdf(path, contents, character_map=None):
    """One page for each content stream. The font has this /ToUnicode CMap, or none."""
    writer = PdfWriter()
    font = DictionaryObject({
        NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica'),
    })
    if character_map is not None:
        font[NameObject('/ToUnicode')] = writer._add_object(compressed(character_map))
    for content in contents:
        page = writer.add_blank_page(612, 792)
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
        page[NameObject('/Contents')] = writer._add_object(content)
    out = BytesIO()
    writer.write(out)
    path.write_bytes(out.getvalue())
    assert path.stat().st_size < 50_000


# pypdf is imported before the start, so the peak does not include the import. Pickle drops __cause__.
MEASURE = '''
import pickle, sys, tracemalloc
import pypdf
from backend.app.pdf_extract import extract
assert not tracemalloc.is_tracing()
tracemalloc.start()
try:
    result = extract(sys.argv[1])
except ValueError as error:
    result = error
peak = tracemalloc.get_traced_memory()[1]
pickle.dump((peak, result, getattr(result, "__cause__", None)), sys.stdout.buffer)
'''


def measured_extract(path):
    """(peak of the traced memory, the pages or the ValueError) of extract() in a new process."""
    env = {key: value for key, value in os.environ.items() if key != 'PYTHONTRACEMALLOC'}
    child = subprocess.run([sys.executable, '-c', MEASURE, str(path)], cwd=ROOT, env=env, capture_output=True, timeout=60)
    assert child.returncode == 0, child.stderr.decode(errors='replace')[-2000:]
    peak, result, cause = pickle.loads(child.stdout)
    if isinstance(result, ValueError):
        result.__cause__ = cause
    return peak, result


def test_measurement_is_independent_of_the_test_process(tmp_path, monkeypatch):
    """Active tracing and 8 MB of another thread do not change the peak, and the tracing stays active."""
    path = tmp_path / 'document.pdf'
    write_pdf(path, [compressed(SHOW_TEXT)])
    monkeypatch.setenv('PYTHONTRACEMALLOC', '1')
    was_tracing = tracemalloc.is_tracing()
    tracemalloc.start()
    try:
        with ThreadPoolExecutor(1) as other_thread:
            held = other_thread.submit(bytearray, 8_000_000)
            assert len(held.result()) == 8_000_000
            peak, pages = measured_extract(path)
        assert tracemalloc.is_tracing()
        assert tracemalloc.get_traced_memory()[0] > 8_000_000  # The 8 MB were live all the time.
    finally:
        if not was_tracing:
            tracemalloc.stop()
    assert pages == ['A' * 24]
    assert peak < 8_000_000, f'{peak} bytes for one small page'


@pytest.mark.parametrize(('valid', 'oversized'), [
    # CVE-2026-150312, fixed in 7.2.0. 400,000 entries on one line; pypdf accepts 100,000.
    pytest.param(b'beginbfchar\n41 42\nendbfchar',
                 b'beginbfchar\n' + b'41 42 ' * 400_000 + b'\nendbfchar', id='bfchar'),
    # The same advisory: a 17-digit source code (the limit is 16) before 800,000 destinations on one line.
    pytest.param(b'beginbfrange\n41 41 [ 0042 ]\nendbfrange',
                 b'beginbfrange\n' + b'0' * 17 + b' 41 [ ' + b'42 ' * 800_000 + b']\nendbfrange', id='bfrange'),
    # GHSA-q6rc-4jr6-xr5p, fixed in 7.3.1. Tokens in <> were split earlier, before every limit.
    pytest.param(b'beginbfchar\n<41> <42>\nendbfchar',
                 b'beginbfchar\n' + b'<41> <42> ' * 400_000 + b'\nendbfchar', id='bfchar-delimited'),
])
def test_oversized_character_map_is_refused_before_it_is_split(tmp_path, valid, oversized):
    """A pypdf with the fault splits the CMap into tokens and only then checks the size limit.

    Every version refuses the file with the same Relay error, so the peak is the difference.
    With the fault it is 17 to 28 times the CMap; on 7.4.2 it is 2 to 6 times (plain copies).
    """
    path = tmp_path / 'document.pdf'
    write_pdf(path, [compressed(SHOW_TEXT)], valid)
    assert extract(str(path)) == ['B' * 24]  # The page does use the CMap: 0x41 reads as B.

    write_pdf(path, [compressed(SHOW_TEXT)], oversized)
    peak, error = measured_extract(path)
    assert isinstance(error, ValueError) and 'Could not extract page 1' in str(error), error
    assert isinstance(error.__cause__, LimitReachedError)
    ratio = peak / len(oversized)
    assert ratio < 10, f'{ratio:.1f} times the CMap'


def test_decoded_page_content_is_not_kept_after_its_page(tmp_path):
    """GHSA-rvrg-hgq3-7xhv, fixed in 7.4.1: the reader kept the decoded content of every page.

    24 pages of 1 MB each. The peak is 1.1 times their sum on 7.2.0; on 7.4.2 it is 0.14 times,
    which is about three copies of one page.
    """
    path = tmp_path / 'document.pdf'
    contents = [SHOW_TEXT + b' ' * 1_000_000 + b'%%%d' % number for number in range(24)]
    write_pdf(path, [compressed(content) for content in contents])
    peak, pages = measured_extract(path)
    assert pages == ['A' * 24] * 24
    ratio = peak / sum(map(len, contents))
    assert ratio < 0.4, f'{ratio:.2f} times the content of all pages'


def test_ascii85_page_content_is_decoded_in_bounded_memory(tmp_path):
    """GHSA-rv89-cpj4-746j, fixed in 7.4.2: the ASCII85 filter decoded the whole stream in one step.

    The peak is 36 times the decoded content on 7.2.0; on 7.4.2 it is 6 times.
    """
    path = tmp_path / 'document.pdf'
    content = SHOW_TEXT + b' ' * 2_000_000
    write_pdf(path, [compressed(content, ascii85=True)])
    peak, pages = measured_extract(path)
    assert pages == ['A' * 24]
    ratio = peak / len(content)
    assert ratio < 15, f'{ratio:.1f} times the content'
