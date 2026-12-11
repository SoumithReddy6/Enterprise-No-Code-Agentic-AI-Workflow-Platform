"""The one authorized real audit, using the archived gate and installed local environment."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time

OUT = Path(__file__).resolve().parent
HEAD = Path(json.loads((OUT / 'locations.json').read_text())['scratch']) / 'head'
sys.path.insert(0, str(HEAD))
from scripts import pip_audit_gate as gate

if __name__ == '__main__':
    calls = []
    def runner(command, **kwargs):
        calls.append(command)
        started = time.monotonic()
        result = subprocess.run(command, **kwargs, timeout=240, cwd=HEAD, env={**os.environ, 'PIP_CACHE_DIR':str(HEAD/'review-pip-cache'), 'XDG_CACHE_HOME':str(HEAD/'review-cache')})
        (OUT/'real-audit.json').write_text(result.stdout)
        (OUT/'real-audit.stderr.txt').write_text(result.stderr)
        (OUT/'real-audit-command.json').write_text(json.dumps({'command':command,'exit':result.returncode,'seconds':time.monotonic()-started},indent=2))
        return result
    stdout, stderr = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = gate.main(exceptions_path=HEAD/'backend/audit-exceptions.json', today='2026-12-11', runner=runner)
    except subprocess.TimeoutExpired:
        code=124
        stdout.write('Real gate exceeded the 240-second review limit; no retry authorized.\n')
    (OUT/'real-gate.txt').write_text(stdout.getvalue()+stderr.getvalue()+f'\nexit={code}\n')
    assert len(calls)==1
    print('gate_exit',code,'real_audit_calls',len(calls))
    print(stdout.getvalue()[:1800])
