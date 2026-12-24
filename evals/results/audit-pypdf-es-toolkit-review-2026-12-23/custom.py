from pathlib import Path
import sys,pypdf
from backend.tests.test_pdf_extract import compressed,write_pdf
from backend.app.pdf_extract import extract
cases={
'ligatures':('1 0 0 1 40 680 Tm (office ABC ABC office) Tj','ﬁﬂﬃ'),
'columns':('1 0 0 1 40 680 Tm (Left one) Tj 280 0 Td (Right one) Tj 1 0 0 1 40 650 Tm (Left two) Tj 280 0 Td (Right two) Tj',''),
'rotated':('0 1 -1 0 120 100 Tm (Vertical rotation) Tj 1 0 0 1 40 650 Tm (Horizontal) Tj',''),
'greek-cjk':('1 0 0 1 40 680 Tm (ABCDEF ABCDEF) Tj','αβγ日本語'),
'rtl':('1 0 0 1 40 680 Tm (order ABCDE 1234 status) Tj','אבגדה'),
'mixed':('1 0 0 1 40 680 Tm [(ABC) -200 (DEF) 50 (GHI)] TJ','אבגαβγ日本語')}
for key,(ops,chars) in cases.items():
 path=Path(key+'.pdf')
 if 'make' in sys.argv:
  entries=''.join(f'<{65+i:02x}> <{ord(c):04x}>\n' for i,c in enumerate(chars))
  cmap=f'begincmap\n1 begincodespacerange\n<00> <FF>\nendcodespacerange\n{len(chars)} beginbfchar\n{entries}endbfchar\nendcmap'.encode() if chars else None
  write_pdf(path,[compressed(f'BT /F1 18 Tf {ops} 1 0 0 1 40 80 Tm (sample text to avoid ocr fallback) Tj ET'.encode())],cmap)
 print(key,pypdf.__version__,repr(extract(str(path))))
