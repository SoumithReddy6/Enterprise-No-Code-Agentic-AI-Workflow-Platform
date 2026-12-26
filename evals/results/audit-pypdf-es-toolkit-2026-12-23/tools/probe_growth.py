"""Does the memory of one extraction grow with the number of pages? Bounded: 1 MB for each page, 48 pages at most.
Each page has its own font CMap (valid, padded with spaces) or its own padded content stream.

    python probe_growth.py <source tree>
"""
import sys, tempfile, tracemalloc, zlib
from io import BytesIO
from pathlib import Path
import pypdf
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, EncodedStreamObject, NameObject
sys.path.insert(0, sys.argv[1])
from backend.app.pdf_extract import extract
SHOW = b'BT /F1 18 Tf 50 700 Td (' + b'A' * 24 + b') Tj ET\n'
def stream(data):
    s = EncodedStreamObject(); s[NameObject('/Filter')] = NameObject('/FlateDecode'); s._data = zlib.compress(data, 9); return s
def document(count, kind):
    w = PdfWriter()
    for i in range(count):
        page = w.add_blank_page(612, 792); pad = b' ' * 1_000_000 + b'%%%d' % i
        cmap = b'beginbfchar\n<41> <42>\nendbfchar\n' + (pad if kind == 'CMap' else b'')
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica'), NameObject('/ToUnicode'): w._add_object(stream(cmap))})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
        page[NameObject('/Contents')] = w._add_object(stream(SHOW + (pad if kind == 'content' else b'')))
    out = BytesIO(); w.write(out); return out.getvalue()
with tempfile.TemporaryDirectory() as d:
    for kind in ('content', 'CMap'):
        for count in (12, 24, 48):
            path = Path(d) / 'd.pdf'; path.write_bytes(document(count, kind))
            tracemalloc.start(); pages = extract(str(path)); peak = tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
            assert pages == ['B' * 24] * count
            print(f'pypdf {pypdf.__version__} 1 MB {kind} on each page, {count} pages: file {path.stat().st_size} B, peak {peak / 1e6:.1f} MB')
