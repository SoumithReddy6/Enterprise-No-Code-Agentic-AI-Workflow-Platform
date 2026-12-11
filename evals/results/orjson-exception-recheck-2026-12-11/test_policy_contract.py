"""Independent regressions for the documented malformed-input rejection contract."""
import json
from pathlib import Path
import sys

OUT=Path(__file__).resolve().parent
HEAD=Path(json.loads((OUT/'locations.json').read_text())['scratch'])/'head'
sys.path.insert(0,str(HEAD))
from scripts import pip_audit_gate as gate


def evaluate(case,today='2026-12-11'):
    return gate.evaluate((OUT/(case+'-report.json')).read_text(),1,(OUT/(case+'-exceptions.json')).read_text(),today)


def test_control_current_policy_accepts_exactly_four():
    result=evaluate('control-four')
    assert result.ok and len(result.accepted)==4


def test_no_report_fails_closed():
    assert not evaluate('no-report').ok


def test_expired_control_fails():
    assert not evaluate('expired-control','2026-12-26').ok


def test_duplicate_expiry_keys_are_rejected_instead_of_silently_renewing():
    assert not evaluate('duplicate-expiry','2026-12-26').ok


def test_duplicate_fix_keys_are_rejected_instead_of_hiding_the_fixed_release():
    assert not evaluate('duplicate-fix').ok


def test_skip_reason_cannot_hide_an_explicit_unlisted_finding():
    assert not evaluate('skip-hides-unlisted').ok
