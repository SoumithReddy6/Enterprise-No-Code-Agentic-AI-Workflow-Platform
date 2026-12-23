"""Peak traced memory of Relay's pdf_extract.extract on an oversized /ToUnicode line. Bounded: at most 4 MB of CMap text."""
import sys, tempfile, time, tracemalloc
from io import BytesIO
from pathlib import Path
import pypdf
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
sys.path.insert(0, sys.argv[1])
from backend.app.pdf_extract import extract

def pdf(cmap, compress=False):
    writer = PdfWriter(); page = writer.add_blank_page(612, 792)
    unicode_map = DecodedStreamObject(); unicode_map.set_data(cmap)
    if compress: unicode_map = unicode_map.flate_encode()
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica'), NameObject('/ToUnicode'): writer._add_object(unicode_map)})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
    content = DecodedStreamObject(); content.set_data(b'BT /F1 18 Tf 50 700 Td (AAAAAAAAAAAAAAAAAAAAAAAA) Tj ET')
    page[NameObject('/Contents')] = writer._add_object(content)
    out = BytesIO(); writer.write(out); return out.getvalue()

def char(n): return b'beginbfchar\n' + b'<41> <42> ' * n + b'\nendbfchar'
def rng(n): return b'beginbfrange\n<0000> <FFFF> [' + b'<0042> ' * n + b']\nendbfrange'

if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as d:
        for kind, build, sizes in (('bfchar', char, (1, 100_001, 250_000, 400_000)), ('bfrange', rng, (66, 100_001, 250_000, 500_000))):
            for n in sizes:
                cmap = build(n); data = pdf(cmap, True); p = Path(d) / 'x.pdf'; p.write_bytes(data)
                tracemalloc.start(); t = time.perf_counter()
                try: result = extract(str(p))
                except Exception as exc: result = f'{type(exc).__name__}: {exc} <- {type(exc.__cause__).__name__}: {exc.__cause__}'
                peak = tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
                print(f'{pypdf.__version__} {kind} n={n} file={len(data)}B cmap={len(cmap)/1e6:.2f}MB peak={peak/1e6:.1f}MB ratio={peak/len(cmap):.1f} {time.perf_counter()-t:.2f}s {str(result)[:170]}')
