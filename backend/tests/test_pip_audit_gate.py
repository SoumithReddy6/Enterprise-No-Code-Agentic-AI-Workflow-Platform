"""pip-audit with reviewed, expiring exceptions (scripts/pip_audit_gate.py).

The Python counterpart of frontend/scripts/audit-gate.mjs. The gate runs pip-audit once,
with no ignore flag, and decides from the full JSON report. These tests feed it fake
pip-audit results and an injected date: no network, no real clock.
"""
import importlib.metadata
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

from scripts import pip_audit_gate as gate

ROOT = Path(__file__).resolve().parents[2]
IDS = ['PYSEC-2026-4403', 'PYSEC-2026-4404', 'PYSEC-2026-4405', 'PYSEC-2026-4406']
POLICY = 'test policy'


def entry(vuln_id='PYSEC-2026-4403', package='orjson', reviewed='2026-12-11', expires='2026-12-25'):
    return {'id': vuln_id, 'package': package, 'reason': 'no fixed release', 'reviewed': reviewed, 'expires': expires}


def document(*entries):
    return json.dumps({'policy': POLICY, 'exceptions': list(entries)})


def vuln(vuln_id='PYSEC-2026-4403', fix_versions=()):
    return {'id': vuln_id, 'fix_versions': list(fix_versions), 'aliases': []}


def report(*packages):
    """packages: (name, version, [vulns]) tuples; a clean package has an empty list."""
    deps = [{'name': name, 'version': version, 'vulns': vulns} for name, version, vulns in packages]
    return json.dumps({'dependencies': deps, 'fixes': []})


def run(report_text, exceptions_text, today='2026-12-11', status=None):
    """Evaluate as pip-audit would exit: 1 when the report lists a finding, else 0."""
    if status is None:
        status = 1 if any(dep.get('vulns') for dep in json.loads(report_text)['dependencies']) else 0
    return gate.evaluate(report_text=report_text, status=status, exceptions_text=exceptions_text, today=today)


ORJSON_ONE = report(('orjson', '3.12.0', [vuln()]), ('fastapi', '0.1.0', []))


def test_unlisted_finding_fails():
    result = run(report(('orjson', '3.12.0', [vuln('PYSEC-2026-9999')])), document(entry()))
    assert not result.ok
    assert any('Unaccepted' in f and 'PYSEC-2026-9999' in f for f in result.failures)


def test_finding_with_no_exceptions_at_all_fails():
    result = run(ORJSON_ONE, document())
    assert not result.ok
    assert any('Unaccepted' in f for f in result.failures)


def test_listed_unexpired_finding_passes_as_accepted_residual_risk():
    result = run(ORJSON_ONE, document(entry()))
    assert result.ok, result.failures
    assert [a['id'] for a in result.accepted] == ['PYSEC-2026-4403']
    lines = gate.summary(result)
    assert 'ACCEPTED RESIDUAL VULNERABILITY' in lines[0]
    assert 'not a clean audit' in lines[0]


def test_clean_report_passes():
    result = run(report(('fastapi', '0.1.0', [])), document())
    assert result.ok, result.failures
    assert result.accepted == []


def test_expired_exception_fails():
    result = run(ORJSON_ONE, document(entry()), today='2026-12-26')
    assert not result.ok
    assert any('expired on 2026-12-25' in f for f in result.failures)


def test_exception_holds_on_its_expiry_day():
    result = run(ORJSON_ONE, document(entry()), today='2026-12-25')
    assert result.ok, result.failures


def test_entry_whose_finding_is_gone_is_stale_and_fails():
    result = run(report(('orjson', '3.13.1', [])), document(entry()))
    assert not result.ok
    assert result.stale == ['PYSEC-2026-4403']
    assert any('Stale exception PYSEC-2026-4403' in f for f in result.failures)


def test_same_id_in_another_package_is_not_accepted():
    result = run(report(('ujson', '5.0.0', [vuln()])), document(entry()))
    assert not result.ok
    assert any('Unaccepted' in f and 'ujson' in f for f in result.failures)


def test_published_fix_fails_and_asks_for_the_upgrade():
    result = run(report(('orjson', '3.12.0', [vuln(fix_versions=['3.13.1', '3.14.0'])])), document(entry()))
    assert not result.ok
    assert any('3.13.1' in f and 'Upgrade to the lowest' in f for f in result.failures)


def test_every_unexpired_entry_is_needed_one_unlisted_still_fails():
    four = [vuln(i) for i in IDS] + [vuln('GHSA-aaaa-bbbb-cccc')]
    result = run(report(('orjson', '3.12.0', four)), document(*[entry(i) for i in IDS]))
    assert not result.ok
    assert [f for f in result.failures if 'Unaccepted' in f] == [
        'Unaccepted advisory GHSA-aaaa-bbbb-cccc in orjson 3.12.0.'
    ]


MALFORMED = {
    'not json': '{',
    'not an object': '[]',
    'no policy': json.dumps({'exceptions': []}),
    'exceptions not a list': json.dumps({'policy': POLICY, 'exceptions': {}}),
    'unknown top-level key': json.dumps({'policy': POLICY, 'exceptions': [], 'ignore_all': True}),
    'entry not an object': json.dumps({'policy': POLICY, 'exceptions': ['PYSEC-2026-4403']}),
    'missing field': json.dumps({'policy': POLICY, 'exceptions': [{k: v for k, v in entry().items() if k != 'reason'}]}),
    'unknown field': json.dumps({'policy': POLICY, 'exceptions': [{**entry(), 'paths': []}]}),
    'wildcard id': document(entry('*')),
    'prefix id': document(entry('PYSEC-')),
    'empty id': document(entry('')),
    'wildcard package': document(entry(package='*')),
    'empty reason': json.dumps({'policy': POLICY, 'exceptions': [{**entry(), 'reason': ' '}]}),
    'bad expiry': document(entry(expires='2026-12-32')),
    'no expiry': document(entry(expires=None)),
    'loose date format': document(entry(expires='20261225')),
    'reviewed after expiry': document(entry(reviewed='2026-12-26', expires='2026-12-25')),
    'reviewed in the future': document(entry(reviewed='2026-12-12', expires='2026-12-25')),
    'duplicate id': document(entry(), entry()),
}


@pytest.mark.parametrize('name', sorted(MALFORMED))
def test_malformed_exceptions_file_fails(name):
    result = run(ORJSON_ONE, MALFORMED[name])
    assert not result.ok
    assert any(f.startswith('Malformed exceptions file') for f in result.failures), result.failures
    assert result.accepted == []


BAD_REPORTS = {
    'no output': ('', 1),
    'not json': ('Tip: your network may be blocking this service', 1),
    'no dependencies list': (json.dumps({'fixes': []}), 0),
    'vulns not a list': (json.dumps({'dependencies': [{'name': 'orjson', 'version': '3.12.0', 'vulns': {}}], 'fixes': []}), 1),
    'vuln with no id': (json.dumps({'dependencies': [{'name': 'orjson', 'version': '3.12.0', 'vulns': [{'fix_versions': []}]}], 'fixes': []}), 1),
    'exit 0 with a finding': (ORJSON_ONE, 0),
    'exit 1 with no finding': (report(('fastapi', '0.1.0', [])), 1),
    'exit 2': (report(('fastapi', '0.1.0', [])), 2),
}


@pytest.mark.parametrize('name', sorted(BAD_REPORTS))
def test_untrusted_pip_audit_result_fails(name):
    text, status = BAD_REPORTS[name]
    result = run(text, document(entry()), status=status)
    assert not result.ok
    assert any(f.startswith('pip-audit') for f in result.failures), result.failures


def test_skipped_dependency_is_reported_not_hidden():
    text = json.dumps({'dependencies': [{'name': 'relay', 'skip_reason': 'not on PyPI'}], 'fixes': []})
    result = run(text, document(), status=0)
    assert result.ok, result.failures
    assert result.skipped == ['relay: not on PyPI']
    assert any('relay: not on PyPI' in line for line in gate.summary(result))


class FakeAudit:
    def __init__(self, stdout, returncode):
        self.stdout, self.returncode, self.calls = stdout, returncode, []

    def __call__(self, command, **kwargs):
        self.calls.append(command)
        return subprocess.CompletedProcess(command, self.returncode, stdout=self.stdout, stderr='')


def test_main_runs_pip_audit_once_without_any_ignore_flag(tmp_path, capsys):
    path = tmp_path / 'audit-exceptions.json'
    path.write_text(document(entry()))
    fake = FakeAudit(ORJSON_ONE, 1)
    assert gate.main(exceptions_path=path, today='2026-12-11', runner=fake) == 0
    [command] = fake.calls
    assert command[:3] == [sys.executable, '-m', 'pip_audit']
    assert '--format' in command and 'json' in command
    assert not any('ignore' in part for part in command)
    assert 'ACCEPTED RESIDUAL VULNERABILITY' in capsys.readouterr().out


def test_main_uses_the_injected_date(tmp_path):
    path = tmp_path / 'audit-exceptions.json'
    path.write_text(document(entry()))
    assert gate.main(exceptions_path=path, today='2026-12-26', runner=FakeAudit(ORJSON_ONE, 1)) == 1


def test_main_fails_when_pip_audit_cannot_start(tmp_path, capsys):
    path = tmp_path / 'audit-exceptions.json'
    path.write_text(document())

    def missing(command, **kwargs):
        raise FileNotFoundError('no python')

    assert gate.main(exceptions_path=path, today='2026-12-11', runner=missing) == 1
    assert 'FAILED' in capsys.readouterr().out


def test_live_exceptions_file_holds_no_exception():
    # 2026-12-20: the four orjson entries (reviewed 2026-12-11) were removed when langsmith and
    # langgraph-sdk moved to meteorjson and orjson left the install set
    # (evals/results/orjson-review-2026-12-20/).
    text = (ROOT / 'backend/audit-exceptions.json').read_text()
    entries, problems = gate.parse_exceptions(text, today='2026-12-20')
    assert problems == []
    assert entries == []


def runtime_requirements():
    """Every requirement in backend/requirements.txt, by canonical name, parsed as requirement syntax.

    A line that is not a valid requirement fails the parse (no silent skip), and a repeated name fails.
    """
    found = {}
    for line in (ROOT / 'backend/requirements.txt').read_text().splitlines():
        text = line.split('#', 1)[0].strip()
        if not text:
            continue
        requirement = Requirement(text)
        name = canonicalize_name(requirement.name)
        assert name not in found, f'{name} is listed twice'
        found[name] = requirement
    return found


def pinned_version(requirement):
    specifiers = list(requirement.specifier)
    assert len(specifiers) == 1 and specifiers[0].operator == '==', f'{requirement} is not one exact pin'
    return Version(specifiers[0].version)


def test_backend_requirements_do_not_pin_orjson():
    # orjson has no fixed release for PYSEC-2026-4403..4406; nothing in the runtime set requires it.
    # Review R2 (docs/reviews/orjson-review-2026-12-20-review.md): any specifier, not only '=='.
    names = set(runtime_requirements())
    assert {'langsmith', 'langgraph-sdk', 'meteorjson'} <= names, names
    assert 'orjson' not in names


def test_langsmith_and_langgraph_sdk_pins_are_releases_without_orjson():
    # langsmith < 0.16.11 and langgraph-sdk < 0.4.16 require orjson; restoring either pin alone would
    # bring orjson back into a fresh install (review R2).
    requirements = runtime_requirements()
    assert pinned_version(requirements['langsmith']) >= Version('0.16.11')
    assert pinned_version(requirements['langgraph-sdk']) >= Version('0.4.16')


def test_installed_environment_has_no_orjson():
    # The environment that runs the tests (a fresh install of backend/requirements-dev.txt in CI) must
    # hold neither an orjson distribution nor an importable orjson module (review R2).
    with pytest.raises(importlib.metadata.PackageNotFoundError):
        importlib.metadata.distribution('orjson')
    assert importlib.util.find_spec('orjson') is None


# Review R1 (docs/reviews/orjson-exception-review-2026-12-11.md): a repeated JSON member must not
# silently replace reviewed data. Plain json.loads keeps the last one.

def test_repeated_expires_member_makes_the_file_malformed():
    reviewed = json.dumps(entry())[:-1]
    text = '{"policy": "%s", "exceptions": [%s, "expires": "2099-12-25"}]}' % (POLICY, reviewed)
    result = run(ORJSON_ONE, text, today='2026-12-26')
    assert not result.ok
    assert any(f.startswith('Malformed exceptions file') and 'expires' in f for f in result.failures), result.failures
    assert result.accepted == []


def test_repeated_fix_versions_member_makes_the_report_malformed():
    text = ('{"dependencies": [{"name": "orjson", "version": "3.12.0", "vulns": [{"id": "PYSEC-2026-4403", '
            '"fix_versions": ["3.14.0"], "fix_versions": [], "aliases": []}]}], "fixes": []}')
    result = run(text, document(entry()), status=1)
    assert not result.ok
    assert any(f.startswith('pip-audit') and 'fix_versions' in f for f in result.failures), result.failures
    assert result.accepted == []


# Review R2: only a well-formed skipped record (a nonempty string skip_reason, no version, no
# vulns) is skipped; any other record with skip_reason is malformed.

UNLISTED_SKIP = {'name': 'unreviewed-package', 'version': '1.0.0',
                 'vulns': [{'id': 'GHSA-aaaa-bbbb-cccc', 'fix_versions': ['1.0.1']}]}


@pytest.mark.parametrize('skip_reason', [None, ''])
def test_record_with_an_invalid_skip_reason_is_malformed(skip_reason):
    deps = json.loads(ORJSON_ONE)['dependencies'] + [{**UNLISTED_SKIP, 'skip_reason': skip_reason}]
    result = run(json.dumps({'dependencies': deps, 'fixes': []}), document(entry()), status=1)
    assert not result.ok
    assert any(f.startswith('pip-audit') and 'unreviewed-package' in f for f in result.failures), result.failures
    assert result.skipped == []


def test_skip_reason_beside_version_and_vulns_is_malformed():
    deps = json.loads(ORJSON_ONE)['dependencies'] + [{**UNLISTED_SKIP, 'skip_reason': 'not on PyPI'}]
    result = run(json.dumps({'dependencies': deps, 'fixes': []}), document(entry()), status=1)
    assert not result.ok
    assert any(f.startswith('pip-audit') and 'unreviewed-package' in f for f in result.failures), result.failures


def test_valid_skipped_record_beside_an_accepted_finding_still_passes():
    deps = json.loads(ORJSON_ONE)['dependencies'] + [{'name': 'relay', 'skip_reason': 'not on PyPI'}]
    result = run(json.dumps({'dependencies': deps, 'fixes': []}), document(entry()), status=1)
    assert result.ok, result.failures
    assert result.skipped == ['relay: not on PyPI']
    assert [a['id'] for a in result.accepted] == ['PYSEC-2026-4403']


@pytest.mark.parametrize('skip_reason', [None, '', ' ', 5])
def test_name_only_skipped_record_needs_a_nonempty_text_reason(skip_reason):
    deps = json.loads(ORJSON_ONE)['dependencies'] + [{'name': 'relay', 'skip_reason': skip_reason}]
    result = run(json.dumps({'dependencies': deps, 'fixes': []}), document(entry()), status=1)
    assert not result.ok
    assert any(f.startswith('pip-audit') and 'relay' in f for f in result.failures), result.failures
