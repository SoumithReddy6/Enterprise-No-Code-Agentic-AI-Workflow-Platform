"""Each case of test_pdf_extract.py while another thread of the test process allocates 8 MB.

    python interference.py <source tree>

The thread allocates after the measurement has started and holds the memory until it has ended.
Works on both helpers: peak_memory (ac197f0, in the test process) and measured_extract (a child).
For the child it also records the environment and the timeout, checks that the tracing of the
caller stays active, and shows that the timeout stops the child. Exit 1 when a case fails.
"""
import os, subprocess, sys, tempfile, threading, time, tracemalloc
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from backend.tests import test_pdf_extract as t
import pypdf
child = hasattr(t, 'measured_extract')
real_run, real_extract = subprocess.run, t.extract
peaks, calls = [], []

def with_noise(size, measured):
    """Runs measured() while a thread holds size bytes that it allocated after the start.
    The child needs time to start, so there the allocation comes 0.05 s later. In the test process
    the shortest case takes less than that, so there the measured call waits for the allocation."""
    done, ready, stamp = threading.Event(), threading.Event(), []
    def noise():
        time.sleep(0.05 if child else 0); held = bytearray(size); stamp.append(time.monotonic()); ready.set(); done.wait(); assert len(held) == size
    thread = threading.Thread(target=noise); start = time.monotonic(); thread.start()
    try:
        assert child or ready.wait(5)
        return measured()
    finally:
        end = time.monotonic(); done.set(); thread.join()
        assert stamp and start < stamp[0] < end, 'the allocation was not during the measurement'

def run_case(case, size):
    def noisy_run(*args, **kwargs):
        calls.append(kwargs); return with_noise(size, lambda: real_run(*args, **kwargs))
    def noisy_extract(path):
        return with_noise(size, lambda: real_extract(path)) if tracemalloc.is_tracing() else real_extract(path)
    if child: subprocess.run = noisy_run
    else: t.extract = noisy_extract
    try:
        with tempfile.TemporaryDirectory() as d: case(Path(d))
        return 'passes'
    except AssertionError as error: return 'FAILS: ' + str(error).split('\n')[0]
    finally: subprocess.run, t.extract = real_run, real_extract

if child:
    real_measure = t.measured_extract
    def record(path): peaks.append(real_measure(path)); return peaks[-1]
    t.measured_extract = record
cmap = t.test_oversized_character_map_is_refused_before_it_is_split
mark = next(m for m in cmap.pytestmark if m.name == 'parametrize')
cases = [(c.id, lambda p, c=c: cmap(p, *c.values)) for c in mark.args[1]]
cases += [('page content', t.test_decoded_page_content_is_not_kept_after_its_page), ('ascii85', t.test_ascii85_page_content_is_decoded_in_bounded_memory)]
print('helper:', 'measured_extract (child process)' if child else 'peak_memory (test process)', '| pypdf', pypdf.__version__)
failed = 0
for name, case in cases:
    quiet, noisy = run_case(case, 0), run_case(case, 8_000_000)
    failed += quiet != 'passes' or noisy != 'passes'
    print(f'{name}: no allocation {quiet}; 8 MB during the measurement {noisy}' + (f'; peaks {peaks[-2][0]} and {peaks[-1][0]} B' if child else ''))
if child:
    os.environ['PYTHONTRACEMALLOC'] = '1'
    tracemalloc.start(); before = tracemalloc.is_tracing(); state = run_case(cases[0][1], 8_000_000)
    print(f'caller traces and PYTHONTRACEMALLOC=1: {cases[0][0]} {state}; tracing of the caller before {before}, after {tracemalloc.is_tracing()}')
    failed += state != 'passes' or not tracemalloc.is_tracing()
    inherited = [c for c in calls if 'PYTHONTRACEMALLOC' in c['env']]
    print(f'child processes: {len(calls)}; with PYTHONTRACEMALLOC in the environment: {len(inherited)}; timeouts: {sorted({c.get("timeout") for c in calls}, key=str)} s')
    failed += bool(inherited) or any(not c.get('timeout') for c in calls)
    subprocess.run = lambda *a, **k: real_run(*a, **{**k, 'timeout': 0.05})
    try: real_measure(Path('none.pdf')); print('timeout: NOT raised'); failed += 1
    except subprocess.TimeoutExpired as error: print(f'timeout shortened to 0.05 s: {type(error).__name__}')
else:
    tracemalloc.start(); t.peak_memory(lambda: None)
    print('tracing of the caller before True, after', tracemalloc.is_tracing()); failed += not tracemalloc.is_tracing()
sys.exit(1 if failed else 0)
