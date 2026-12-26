"""PDF text extraction (backend/app/pdf_extract.py) on hostile input, with bounded test files.

Each test is about memory that a PDF of a few KB can make pypdf use. The limits are multiples of the
decoded size of the file, measured with tracemalloc on Python 3.12 and 3.14. No file decodes to more
than about 24 MB, so the tests are also safe on a pypdf that has the fault.
"""
import base64
import tracemalloc
from io import BytesIO

import pytest
from pypdf import PdfWriter
from pypdf.errors import LimitReachedError
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject

from backend.app.pdf_extract import extract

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


def peak_memory(action):
    tracemalloc.start()
    try:
        action()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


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

    def refused():
        with pytest.raises(ValueError, match='Could not extract page 1') as error:
            extract(str(path))
        assert isinstance(error.value.__cause__, LimitReachedError)

    ratio = peak_memory(refused) / len(oversized)
    assert ratio < 10, f'{ratio:.1f} times the CMap'


def test_decoded_page_content_is_not_kept_after_its_page(tmp_path):
    """GHSA-rvrg-hgq3-7xhv, fixed in 7.4.1: the reader kept the decoded content of every page.

    24 pages of 1 MB each. The peak is 1.1 times their sum on 7.2.0; on 7.4.2 it is 0.12 times,
    which is about three copies of one page.
    """
    path = tmp_path / 'document.pdf'
    contents = [SHOW_TEXT + b' ' * 1_000_000 + b'%%%d' % number for number in range(24)]
    write_pdf(path, [compressed(content) for content in contents])
    pages = []
    ratio = peak_memory(lambda: pages.extend(extract(str(path)))) / sum(map(len, contents))
    assert pages == ['A' * 24] * 24
    assert ratio < 0.4, f'{ratio:.2f} times the content of all pages'


def test_ascii85_page_content_is_decoded_in_bounded_memory(tmp_path):
    """GHSA-rv89-cpj4-746j, fixed in 7.4.2: the ASCII85 filter decoded the whole stream in one step.

    The peak is 36 times the decoded content on 7.2.0; on 7.4.2 it is 6 times.
    """
    path = tmp_path / 'document.pdf'
    content = SHOW_TEXT + b' ' * 2_000_000
    write_pdf(path, [compressed(content, ascii85=True)])
    pages = []
    ratio = peak_memory(lambda: pages.extend(extract(str(path)))) / len(content)
    assert pages == ['A' * 24]
    assert ratio < 15, f'{ratio:.1f} times the content'
