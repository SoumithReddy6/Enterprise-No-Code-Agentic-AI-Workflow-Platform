"""Offline boundary checks around R1/R2, against the archived fixed gate."""
import json
from pathlib import Path
import sys
import copy
import importlib.metadata

OUT=Path(__file__).resolve().parent
HEAD=Path(json.loads((OUT/'locations.json').read_text())['scratch'])/'head'
sys.path.insert(0,str(HEAD))
from scripts import pip_audit_gate as gate
from pip_audit._format.json import JsonFormat
from pip_audit._service.interface import SkippedDependency

if __name__=='__main__':
    policy=(HEAD/'backend/audit-exceptions.json').read_text()
    baseline=json.loads((OUT/'control-four-report.json').read_text())
    report=json.dumps(baseline)
    rows=[]
    def check(name,report_text=report,exceptions=policy,status=1,expected=False):
        result=gate.evaluate(report_text,status,exceptions,'2026-12-11')
        row={'case':name,'expected_ok':expected,'ok':result.ok,'failures':result.failures,'skipped':result.skipped,'accepted':len(result.accepted)}
        rows.append(row)
        assert result.ok is expected,(name,row)
        return result
    def repeat(text,key,value,escaped=None):
        fragment=json.dumps(key)+': '+json.dumps(value)
        assert fragment in text,(key,fragment)
        repeated=(escaped if escaped else json.dumps(key))+': '+json.dumps(value)
        return text.replace(fragment,fragment+', '+repeated,1)
    # Repeated fields must be refused even when the values are equal.
    compact=json.dumps(json.loads(policy));doc=json.loads(policy)
    for key in ('policy','exceptions'):
        check('policy-root-repeat-'+key,exceptions=repeat(compact,key,doc[key]))
    for key,value in doc['exceptions'][0].items():
        check('policy-entry-repeat-'+key,exceptions=repeat(compact,key,value))
    check('policy-escaped-expiry',exceptions=repeat(compact,'expires','2026-12-25',r'"\u0065xpires"'))
    for key in ('dependencies','fixes'):
        check('report-root-repeat-'+key,report_text=repeat(report,key,baseline[key]))
    dep=baseline['dependencies'][0]
    for key,value in dep.items():
        check('report-dependency-repeat-'+key,report_text=repeat(report,key,value))
    for key,value in dep['vulns'][0].items():
        check('report-vulnerability-repeat-'+key,report_text=repeat(report,key,value))
    check('report-escaped-fix-versions',report_text=repeat(report,'fix_versions',[],r'"fix_\u0076ersions"'))
    nested=report[:-1]+', "unused_metadata": {"outer": [{"x": 1, "x": 1}]}}'
    check('nested-equal-duplicate',report_text=nested)
    def append(record):
        value=copy.deepcopy(baseline);value['dependencies'].append(record);return json.dumps(value)
    for index,reason in enumerate([None,'',' \t\n',0,5,True,False,[],{},float('nan')]):
        check('skip-invalid-reason-'+str(index),report_text=append({'name':'relay','skip_reason':reason}))
    for key,value in [('version',None),('version','1.0.0'),('vulns',[]),('vulns',[{'id':'GHSA-aaaa-bbbb-cccc','fix_versions':[]}]),('aliases',[]),('ignore_all',True)]:
        check('skip-extra-'+key+'-'+str(len(rows)),report_text=append({'name':'relay','skip_reason':'not on PyPI',key:value}))
    for index,record in enumerate([{'skip_reason':'not on PyPI'},{'name':'','skip_reason':'not on PyPI'},{'name':None,'skip_reason':'not on PyPI'},{'name':'relay'},{'name':'relay','skip_reason':{'message':'reason'}}]):
        check('skip-shape-'+str(index),report_text=append(record))
    text=append({'name':'relay','skip_reason':'not on PyPI'})
    check('skip-repeated-reason',report_text=repeat(text,'skip_reason','not on PyPI'))
    check('skip-escaped-reason',report_text=repeat(text,'skip_reason','not on PyPI',r'"skip_\u0072eason"'))
    # Generate actual skipped-record JSON with the pinned pip-audit formatter, offline.
    formatter=JsonFormat(output_desc=False,output_aliases=True)
    actual=formatter.format({SkippedDependency(name='Relay_Local',skip_reason='Dependency not found on PyPI'):[]},[])
    actual_doc=json.loads(actual);(OUT/'formatter-skipped-report.json').write_text(actual)
    empty=json.dumps({'policy':'empty control','exceptions':[]})
    result=check('formatter-real-skip-only',report_text=actual,exceptions=empty,status=0,expected=True)
    assert result.skipped==['relay-local: Dependency not found on PyPI']
    check('formatter-real-skip-with-findings',report_text=append(actual_doc['dependencies'][0]),expected=True)
    multiple=copy.deepcopy(baseline)
    multiple['dependencies'] += actual_doc['dependencies'] + [{'name':'another-local','skip_reason':'not published'}]
    result=check('valid-multiple-skips',report_text=json.dumps(multiple),expected=True)
    assert len(result.skipped)==2
    check('four-advisories-control',expected=True)
    (OUT/'nearby-results.json').write_text(json.dumps({'pip_audit_version':importlib.metadata.version('pip-audit'),'cases':rows,'count':len(rows),'all_expected':True},indent=2))
    print(len(rows),'nearby cases match expectations; actual formatter skip preserved.')
