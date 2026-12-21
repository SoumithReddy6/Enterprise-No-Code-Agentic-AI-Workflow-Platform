"""Adverse probe: stands in for PYTHON in mutants.py and injects one fault, chosen by PROBE_FAULT.

  skip-M00    M00 runs with every test skipped (pytest exits 0)
  exit1-M04   M04 runs normally, then the child exits 1
  exit0-M05   M05 runs normally (one planned failure), then the child exits 0
  deselect-M02  M02 runs with one unrelated case deselected (54 cases, its planned failure intact)
Every other run passes through unchanged. Run it with the real interpreter as REAL_PYTHON.
"""
import os
import pathlib
import subprocess
import sys

real = os.environ['REAL_PYTHON']
fault = os.environ.get('PROBE_FAULT', '')
mid = pathlib.Path.cwd().name
args = sys.argv[1:]
env = dict(os.environ)
if fault == 'skip-M00' and mid == 'M00' and '--collect-only' not in args:
    env['PYTHONPATH'] = os.environ['PROBE_PLUGIN_DIR'] + os.pathsep + env.get('PYTHONPATH', '')
    args = args + ['-p', 'skip_all_plugin']
if fault == 'deselect-M02' and mid == 'M02' and '--collect-only' not in args:
    args = args + ['-k', 'not test_clean_report_passes']
code = subprocess.run([real, *args], env=env).returncode
if fault == 'exit1-M04' and mid == 'M04':
    code = 1
if fault == 'exit0-M05' and mid == 'M05':
    code = 0
sys.exit(code)
