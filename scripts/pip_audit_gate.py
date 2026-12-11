"""pip-audit with reviewed, expiring exceptions. The Python counterpart of
frontend/scripts/audit-gate.mjs.

    python -m scripts.pip_audit_gate

Runs `python -m pip_audit --format json --aliases` once, over the installed environment,
with no ignore flag, and decides from the full report against backend/audit-exceptions.json.
Running without `--ignore-vuln` keeps every finding in the report, so the gate can also see
an exception whose finding is gone (stale) and a fix that has been published.

Fail closed. The gate fails when:
- a finding has no exception with exactly its advisory id and package;
- an exception has expired (it holds through its `expires` day, never after);
- a listed finding now has a published fix (upgrade to the lowest fixed release and delete
  the exception);
- an exception matches no finding (stale: delete it, or it would silently accept the same
  advisory if it came back);
- the exceptions file is malformed: not the documented shape, a repeated JSON member, an unknown key, an id that is
  not one full PYSEC or GHSA id (no wildcard or prefix: no blanket ignore), a package that is
  not a canonical name, an empty reason, an invalid date, `reviewed` after `expires` or after
  today, or a duplicate id;
- pip-audit cannot run, prints no JSON report, prints a report that is not the documented
  shape (including a repeated JSON member, or a skipped record that is not exactly a name and a
  nonempty skip_reason), or exits other than 0 with no finding or 1 with findings.
A pass with an exception is reported as accepted residual vulnerability, never a clean audit.
Skipped dependencies (pip-audit could not audit them) are listed in the output.

`today` is an argument everywhere, so the policy is tested without the real clock.
"""
import datetime
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCEPTIONS = ROOT / 'backend' / 'audit-exceptions.json'
FIELDS = {'id', 'package', 'reason', 'reviewed', 'expires'}
ADVISORY_ID = re.compile(r'^(PYSEC-\d{4}-\d+|GHSA-[0-9a-z]{4}-[0-9a-z]{4}-[0-9a-z]{4})$')
PACKAGE = re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*$')
DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


@dataclass
class Result:
    ok: bool
    failures: list[str] = field(default_factory=list)
    accepted: list[dict[str, str]] = field(default_factory=list)
    stale: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def _is_text(value):
    return isinstance(value, str) and value.strip() != ''


def _date(value):
    if not isinstance(value, str) or not DATE.match(value):
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


class RepeatedMember(ValueError):
    """A JSON object names the same member twice (review R1)."""


def _unique_members(pairs):
    """object_pairs_hook: plain json.loads keeps the last repeated member, which could replace a
    reviewed expiry or a published fix list without notice. Refuse it instead."""
    doc = {}
    for key, value in pairs:
        if key in doc:
            raise RepeatedMember(f'repeated member {key!r}')
        doc[key] = value
    return doc


def _loads(text):
    return json.loads(text, object_pairs_hook=_unique_members)


def parse_exceptions(text, today):
    """(entries, problems) for the exceptions file; any problem makes the whole file unusable."""
    try:
        doc = _loads(text)
    except RepeatedMember as error:
        return [], [str(error)]
    except ValueError as error:
        return [], [f'not JSON ({error})']
    if not isinstance(doc, dict):
        return [], ['the top level is not an object']
    problems = []
    if set(doc) != {'policy', 'exceptions'}:
        problems.append(f'top-level keys must be exactly policy and exceptions, not {sorted(doc)}')
    if not _is_text(doc.get('policy')):
        problems.append('policy is missing or empty')
    entries = doc.get('exceptions')
    if not isinstance(entries, list):
        return [], [*problems, 'exceptions is not a list']
    today_date = datetime.date.fromisoformat(today)
    seen = set()
    for index, item in enumerate(entries):
        where = f'exception {index}'
        if not isinstance(item, dict):
            problems.append(f'{where} is not an object')
            continue
        if set(item) != FIELDS:
            problems.append(f'{where} must have exactly the keys {sorted(FIELDS)}, not {sorted(item)}')
            continue
        if not isinstance(item['id'], str) or not ADVISORY_ID.match(item['id']):
            problems.append(f'{where} id {item["id"]!r} is not one full PYSEC or GHSA id')
        elif item['id'] in seen:
            problems.append(f'{where} repeats id {item["id"]}')
        else:
            seen.add(item['id'])
        if not isinstance(item['package'], str) or not PACKAGE.match(item['package']):
            problems.append(f'{where} package {item["package"]!r} is not a canonical package name')
        if not _is_text(item['reason']):
            problems.append(f'{where} has no reason')
        reviewed, expires = _date(item['reviewed']), _date(item['expires'])
        if reviewed is None:
            problems.append(f'{where} reviewed {item["reviewed"]!r} is not a YYYY-MM-DD date')
        if expires is None:
            problems.append(f'{where} expires {item["expires"]!r} is not a YYYY-MM-DD date')
        if reviewed and expires and reviewed > expires:
            problems.append(f'{where} was reviewed after it expires')
        if reviewed and reviewed > today_date:
            problems.append(f'{where} is reviewed on {item["reviewed"]}, after today {today}')
    return (entries if not problems else []), problems


def parse_report(text, status):
    """(findings, skipped, problems). findings: [(package, version, vuln)]."""
    try:
        doc = _loads(text)
    except RepeatedMember as error:
        return [], [], [f'report has a {error}']
    except ValueError:
        return [], [], [f'printed no JSON report (exit {status})']
    if not isinstance(doc, dict) or not isinstance(doc.get('dependencies'), list):
        return [], [], ['report has no dependencies list']
    findings, skipped, problems = [], [], []
    for index, dep in enumerate(doc['dependencies']):
        if not isinstance(dep, dict) or not _is_text(dep.get('name')):
            problems.append(f'report dependency {index} has no name')
            continue
        if 'skip_reason' in dep:
            # Review R2: pip-audit writes a skipped dependency as exactly name and skip_reason.
            # Anything else that carries skip_reason is malformed, so its vulns are never dropped.
            if set(dep) != {'name', 'skip_reason'} or not _is_text(dep['skip_reason']):
                problems.append(f'report dependency {dep["name"]} is a malformed skipped record')
                continue
            skipped.append(f'{dep["name"]}: {dep["skip_reason"]}')
            continue
        if not _is_text(dep.get('version')) or not isinstance(dep.get('vulns'), list):
            problems.append(f'report dependency {dep["name"]} has no version or vulns list')
            continue
        for vuln in dep['vulns']:
            fixes = vuln.get('fix_versions') if isinstance(vuln, dict) else None
            if not isinstance(vuln, dict) or not _is_text(vuln.get('id')) or not isinstance(fixes, list) \
                    or not all(_is_text(v) for v in fixes):
                problems.append(f'report lists an incomplete advisory record in {dep["name"]}')
                continue
            findings.append((dep['name'], dep['version'], vuln))
    if not problems and not ((status == 0 and not findings) or (status == 1 and findings)):
        problems.append(
            f'exited {status} with {len(findings)} findings; only 0 with none or 1 with some is a completed audit'
        )
    return findings, skipped, problems


def evaluate(report_text, status, exceptions_text, today):
    entries, file_problems = parse_exceptions(exceptions_text, today)
    findings, skipped, report_problems = parse_report(report_text, status)
    failures = [f'Malformed exceptions file: {p}.' for p in file_problems]
    failures += [f'pip-audit {p}.' for p in report_problems]
    if failures:
        return Result(ok=False, failures=failures, skipped=skipped)
    accepted, used = [], set()
    for package, version, vuln in findings:
        where = f'{vuln["id"]} in {package} {version}'
        exception = next((e for e in entries if e['id'] == vuln['id'] and e['package'] == package), None)
        if exception is None:
            failures.append(f'Unaccepted advisory {where}.')
            continue
        used.add(exception['id'])
        if today > exception['expires']:
            failures.append(
                f'The exception for {where} expired on {exception["expires"]}; '
                'it is not extended automatically. Re-review it.'
            )
            continue
        if vuln['fix_versions']:
            failures.append(
                f'{where}: fixed release {", ".join(vuln["fix_versions"])} is published. '
                'Upgrade to the lowest fixed release and delete the exception.'
            )
            continue
        accepted.append({'id': vuln['id'], 'package': package, 'version': version,
                         'expires': exception['expires'], 'reason': exception['reason']})
    stale = sorted(e['id'] for e in entries if e['id'] not in used)
    for vuln_id in stale:
        failures.append(f'Stale exception {vuln_id}: pip-audit no longer reports it. Delete the entry.')
    return Result(ok=not failures, failures=failures, accepted=accepted, stale=stale, skipped=skipped)


def summary(result):
    lines = []
    if not result.ok:
        lines += ['pip-audit gate: FAILED', *(f'  - {f}' for f in result.failures)]
    elif result.accepted:
        lines += ['pip-audit gate: passed with ACCEPTED RESIDUAL VULNERABILITY - not a clean audit',
                  *(f'  - {a["id"]} in {a["package"]} {a["version"]}, accepted until {a["expires"]}: {a["reason"]}'
                    for a in result.accepted)]
    else:
        lines.append('pip-audit gate: passed, no known vulnerabilities')
    lines += [f'  skipped (not audited): {s}' for s in result.skipped]
    return lines


def command():
    return [sys.executable, '-m', 'pip_audit', '--format', 'json', '--aliases', '--progress-spinner', 'off']


def main(exceptions_path=EXCEPTIONS, today=None, runner=subprocess.run):
    today = today or datetime.date.today().isoformat()
    try:
        exceptions_text = Path(exceptions_path).read_text()
        completed = runner(command(), capture_output=True, text=True, check=False)
    except (OSError, ValueError) as error:
        print(f'pip-audit gate: FAILED - {error}')
        return 1
    if completed.stderr:
        print(completed.stderr.rstrip(), file=sys.stderr)
    result = evaluate(completed.stdout, completed.returncode, exceptions_text, today)
    for line in summary(result):
        print(line)
    return 0 if result.ok else 1


if __name__ == '__main__':
    sys.exit(main())
