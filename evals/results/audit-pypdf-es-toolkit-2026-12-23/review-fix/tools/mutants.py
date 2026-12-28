"""Mutants for test_pdf_extract.py after the review fix. M00-M05 are the mutants of the audit, unchanged:
scratch copies of the pypdf 7.4.2 package. T01-T03 change the measurement helper, in scratch copies of backend/.

    python mutants.py <source tree> <directory that contains the pypdf package> <empty scratch directory>

M00 is the no-change control. A result counts only when pytest ran exactly the six cases on the mutated
copy. A kill counts only when the planned case, and no other, failed for the planned reason. The parent
of this fix has five cases; the sixth is the independence case.
"""
import json, os, re, shutil, subprocess, sys
from pathlib import Path
tree, wheel, scratch = map(Path, sys.argv[1:4])
CMAP = 'test_oversized_character_map_is_refused_before_it_is_split'
BFCHAR, BFRANGE, DELIMITED = (f'{CMAP}[{c}]' for c in ('bfchar', 'bfrange', 'bfchar-delimited'))
PAGES, ASCII85 = 'test_decoded_page_content_is_not_kept_after_its_page', 'test_ascii85_page_content_is_decoded_in_bounded_memory'
INDEPENDENT = 'test_measurement_is_independent_of_the_test_process'
CASES = {BFCHAR, BFRANGE, DELIMITED, PAGES, ASCII85, INDEPENDENT}
IN_PROCESS = '''def measured_extract(path):
    was_tracing = tracemalloc.is_tracing()
    tracemalloc.start()
    try:
        try: result = extract(str(path))
        except ValueError as error: result = error
        return tracemalloc.get_traced_memory()[1], result
    finally:
        if STOP: tracemalloc.stop()


def unused(path):'''
LOOP = '    map_dict[-1] = len(lst[0]) // 2\n\n    for index in range(0, lst_length - 1, 2):'
MUTANTS = {  # id: (what, file, [(old, new)], planned kills)
    'M00': ('no change (control)', None, [], set()),
    'M01': ('CVE-2026-150312, parse_bfchar: the size is checked after the split', '_cmap.py',
            [('if len(int_entry) + (line.count(b" ") + 1) // 2 > MAPPING_DICTIONARY_SIZE_LIMIT:', 'if False:'),
             (LOOP, '    _check_mapping_size(len(int_entry) + lst_length // 2)\n' + LOOP)], {BFCHAR}),
    'M02': ('CVE-2026-150312, parse_bfrange: the split has no limit', '_cmap.py',
            [('lst = line.split(maxsplit=max_splits)', 'lst = line.split()')], {BFRANGE}),
    'M03': ('GHSA-q6rc-4jr6-xr5p: prepare_cm does not check the number of items before its split', '_cmap.py',
            [('    _check_cmap_preparation_size(structural_items)\n', '')], {DELIMITED}),
    'M04': ('GHSA-rvrg-hgq3-7xhv: the page content stream keeps its decoded data', 'generic/_data_structures.py',
            [('stream_data = stream._get_data_without_caching()', 'stream_data = stream.get_data()')], {PAGES}),
    'M05': ('GHSA-rv89-cpj4-746j: ASCII85 is decoded in one step', 'filters.py',
            [('return ASCII85Decode._decode_chunked(data, adobe=True, limit=limit)', 'return a85decode(data, adobe=True, ignorechars=WHITESPACES_AS_BYTES)')], {ASCII85}),
    'T01': ('helper: the child inherits PYTHONTRACEMALLOC', 'TEST', [(" if key != 'PYTHONTRACEMALLOC'}", '}')], {INDEPENDENT}),
    'T02': ('helper of ac197f0: measures in the test process and always stops the tracing', 'TEST',
            [('def measured_extract(path):', IN_PROCESS.replace('STOP', 'True'))], {INDEPENDENT}),
    'T03': ('helper: measures in the test process and keeps the tracing of the caller', 'TEST',
            [('def measured_extract(path):', IN_PROCESS.replace('STOP', 'not was_tracing'))], {INDEPENDENT}),
}
REASONS = {'T01': 'assert not tracemalloc.is_tracing()', 'T02': 'assert False', 'T03': ' bytes for one small page'}
results, ok = {}, True
for name, (what, file, edits, planned) in MUTANTS.items():
    target = scratch / name
    shutil.copytree(wheel / 'pypdf', target / 'pypdf')
    root = tree
    if file:
        source = target / 'pypdf' / file
        if file == 'TEST':
            root = target / 'tree'
            shutil.copytree(tree / 'backend', root / 'backend'); shutil.copy(tree / 'pyproject.toml', root)
            source = root / 'backend/tests/test_pdf_extract.py'
        text = source.read_text()
        for old, new in edits:
            assert text.count(old) == 1, f'{name}: the anchor occurs {text.count(old)} times'
            text = text.replace(old, new)
        source.write_text(text)
    env = {**os.environ, 'PYTHONPATH': str(target), 'PYTHONDONTWRITEBYTECODE': '1'}
    used = subprocess.run([sys.executable, '-c', 'import pypdf; print(pypdf.__file__, pypdf.__version__)'], cwd=root, env=env, capture_output=True, text=True).stdout.split()
    assert used[0].startswith(str(target)) and used[1] == '7.4.2', used
    run = subprocess.run([sys.executable, '-m', 'pytest', 'backend/tests/test_pdf_extract.py', '-v', '-p', 'no:cacheprovider', '--tb=line'], cwd=root, env=env, capture_output=True, text=True)
    outcome = {case: state for case, state in re.findall(r'test_pdf_extract\.py::(\S+) (PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)', run.stdout)}
    failed = {case for case, state in outcome.items() if state == 'FAILED'}
    reasons = sorted(set(re.findall(r'AssertionError: ([\d.]+ times the [\w ]+)', run.stdout))) if name not in REASONS else [REASONS[name].strip()] * (REASONS[name] in run.stdout)
    good = set(outcome) == CASES and run.returncode == (1 if planned else 0) and failed == planned and len(reasons) == len(planned) and all(outcome[c] == 'PASSED' for c in CASES - planned)
    ok &= good
    results[name] = {'mutant': what, 'cases run': len(outcome), 'failed': sorted(failed), 'planned': sorted(planned), 'reason': reasons,
                     'result': 'NOT AS PLANNED' if not good else 'killed' if planned else 'control passes'}
print(json.dumps(results, indent=1)); sys.exit(0 if ok else 1)
