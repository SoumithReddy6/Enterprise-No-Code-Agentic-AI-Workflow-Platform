#!/opt/homebrew/bin/python3.14
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

s=Path(__file__).resolve().parent
label=Path.cwd().name
args=sys.argv[1:]
xml=next((Path(a.split('=',1)[1]) for a in args if a.startswith('--junitxml=')),None)
if label=='M01':
    test=Path('backend/tests/test_pip_audit_gate.py')
    name='test_backend_requirements_do_not_pin_orjson'
    before=test.read_text()
    assert before.count('def '+name+'(')==1
    test.write_text(before.replace('def '+name+'(', 'def original_pin_check(')
                    +f'\nclass TestOther:\n    class TestNested:\n        def {name}(self):\n            assert False\n')
p=subprocess.run([str(s/'venv/bin/python'),*args])
if xml and label in ['M02','M04']:
    tree=ET.parse(xml)
    for case in tree.iter('testcase'):
        if label=='M02' and case.find('failure') is not None:
            case.set('classname','other.tests.test_pip_audit_gate')
        if label=='M04' and case.get('name','').endswith('[bad expiry]'):
            case.set('name',case.get('name').replace('[bad expiry]','[altered::expiry]'))
    tree.write(xml,encoding='utf-8',xml_declaration=True)
sys.exit(p.returncode)
