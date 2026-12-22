"""Run from scratch root with head/ archive, out/ and RELAY_TEST_POSTGRES_URL set."""
from pathlib import Path
import runpy, sys
root = Path.cwd()
src = root / 'head'
driver = src / 'evals/results/w06-2026-12-21/mutants/mutants.py'
text = driver.read_text()
assert text.count('ThreadPoolExecutor(6)') == 1
serial = root / 'serial.py'
serial.write_text(text.replace('ThreadPoolExecutor(6)', 'ThreadPoolExecutor(1)'))
sys.argv = [str(serial), str(src), str(root/'mut'), sys.executable]
runpy.run_path(str(serial), run_name='__main__')
