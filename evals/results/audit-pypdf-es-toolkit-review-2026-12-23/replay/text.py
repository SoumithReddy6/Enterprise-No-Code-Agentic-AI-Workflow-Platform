"""Create benign vector text fixtures once. Extract identical bytes with all three wheels."""
from pathlib import Path
import json,os,subprocess,sys
from pypdf import PdfWriter
from pypdf.generic import NameObject as N, DictionaryObject as D, DecodedStreamObject, ArrayObject, NumberObject

def make(path,ops,mappings=None,diffs=False):
    writer=PdfWriter()
    page=writer.add_blank_page(612,792)
    font=D({N('/Type'):N('/Font'),N('/Subtype'):N('/Type1'),N('/BaseFont'):N('/Helvetica'),N('/Encoding'):N('/WinAnsiEncoding')})
    if diffs:
        font[N('/Encoding')]=D({N('/Type'):N('/Encoding'), N('/BaseEncoding'):N('/WinAnsiEncoding'),
                           N('/Differences'):ArrayObject([NumberObject(44),N('/slash'),NumberObject(150),N('/comma')])})
    def stream(data):
        st=DecodedStreamObject()
        st.set_data(data.encode('ascii'))
        return writer._add_object(st)
    if mappings:
        cmap='/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n/CMapName /Custom-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<00> <FF>\nendcodespacerange\n'
        cmap+=f'{len(mappings)} beginbfchar\n'
        for n,v in mappings.items():
            cmap+=f'<{n:02X}> <{v.encode("utf-16be").hex()}>\n'
        cmap+='endbfchar\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n'
        font[N('/ToUnicode')]=stream(cmap)
    page[N('/Resources')]=D({N('/Font'):D({N('/F1'):writer._add_object(font)})})
    page[N('/Contents')]=stream('BT /F1 12 Tf 1 0 0 1 40 740 Tm '+ops+' ET\n')
    writer.write(str(path))

fixtures={
'columns':('(Left column line one) Tj 275 0 Td (Right column line one) Tj -275 -18 Td (Left second row) Tj 275 0 Td (Right second row) Tj',),
'rotate':('(Horizontal text repeated) Tj 0 1 -1 0 255 200 Tm (Vertical caption rotated) Tj',),
'ligatures':('(offline ABC official ABC efficiency ABC) Tj',{65:'ﬁ',66:'fl',67:'ﬃ'}),
'nonlatin':('(ABCDEF ABCDEF ABCDEF ABCDEF ABCDEF) Tj',{65:'你',66:'好',67:'世',68:'界',69:'Ω',70:'Ж'}),
'rtl':('(ABCDEF 123 ABCDEF 456 ABCDEF 789) Tj',{65:'א',66:'ב',67:'ג',68:'س',69:'ل',70:'م'}),
'encoding':(r'(Invoice, amount 1\226234 unit 5\226678 VAT) Tj',{44:'/'},True),
'kern':('[(Measure) -136 (the) -138 (difference) -140 (in) -142 (spacing)] TJ',),
}
folder=Path('pdfs')
folder.mkdir(exist_ok=True)
for name,args in fixtures.items():
    make(folder/(name+'.pdf'),*args)
rows={}
for v in ['6.21.4','7.2.0','7.4.2']:
    env=dict(os.environ,PYTHONPATH=str(Path(v).resolve()))
    script="""from pathlib import Path
from backend.app.pdf_extract import extract
import json,pypdf,sys
assert pypdf.__version__==sys.argv[1]
print(json.dumps({p.stem:extract(str(p))[0] for p in Path('../pdfs').glob('*.pdf')}))"""
    rows[v]=json.loads(subprocess.check_output([sys.executable,'-c',script,v],cwd='head',env=env,text=True))
for name in fixtures:
    variants=[result[name] for result in rows.values()]
    print(name,'identical' if len(set(variants))==1 else 'whitespace' if len({''.join(s.split()) for s in variants})==1 else 'NON-WHITESPACE')
    for v,row in rows.items(): print(v,repr(row[name]))
