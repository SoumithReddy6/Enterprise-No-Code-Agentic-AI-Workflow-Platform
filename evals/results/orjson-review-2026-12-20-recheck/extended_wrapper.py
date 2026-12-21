#!/opt/homebrew/bin/python3.14
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

s=Path(__file__).resolve().parent
root=Path.cwd()
label=root.name
args=sys.argv[1:]
env=os.environ.copy()
xml=next((Path(a.split('=',1)[1]) for a in args if a.startswith('--junitxml=')),None)
if xml is not None:
    if label=='M00':
        env['PYTHONPATH']=str(s)+os.pathsep+env.get('PYTHONPATH','')
        args+=['-p','extra_control_plugin']
    if label=='M02':
        args+=['-k','not test_clean_report_passes']
    if label in ('M04','M06'):
        path=root/'backend/tests/test_pip_audit_gate.py'
        if label=='M06':
            text=path.read_text()
            assert 'def test_clean_report_passes(' in text
            path.write_text(text.replace('def test_clean_report_passes(','def test_review_replacement_passes(',1))
        else:
            with path.open('a') as f:
                f.write('\n\ndef test_review_extra_case():\n    assert True\n')
p=subprocess.run([str(s/'venv/bin/python'),*args],env=env)
code=p.returncode
if xml is not None:
    if label=='M05':
        code=0
    if label=='M07':
        # A malformed report with the same count but a duplicate test name.
        tree=ET.parse(xml)
        cases=list(tree.getroot().iter('testcase'))
        names=[c.get('name') for c in cases]
        target=cases[names.index('test_clean_report_passes')]
        donor=cases[names.index('test_finding_with_no_exceptions_at_all_fails')]
        target.attrib.update(donor.attrib)
        tree.write(xml,encoding='utf-8',xml_declaration=True)
    if label=='M08':
        xml.unlink()
    with (s/'extended-wrapper-results.txt').open('a') as f:
        f.write(f'{label}: actual pytest exit {p.returncode}; wrapper returns {code}\n')
sys.exit(code)
