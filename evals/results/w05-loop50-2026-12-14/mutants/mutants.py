"""W05 harness mutants. Each mutant is one exact text replacement in scripts/load, applied to a
fresh scratch copy (git archive HEAD of a throwaway repository that holds the change). M00
changes nothing and must pass. An oracle that selects no test stops the run, and each planned
test must be among the results: a kill is real only when that test ran.

Since the W05 review (R2, 2026-12-20) the oracles run one at a time (each starts a real API and
worker in H08), the pytest exit code must agree with the results, and the run exits non-zero when
M00 fails or a planned test does not kill its mutant. Survivors are printed.

Oracle: backend/tests/test_load_harness.py (the only importer of scripts/load), every result recorded.
Usage: python mutants.py <throwaway git repo> <out dir> [ids...]
"""
import json, re, shutil, subprocess, sys, tempfile
from pathlib import Path

W, F, M, S, R, P = (f'scripts/load/{n}.py' for n in ('workflows', 'fixtures', 'measure', 'stack', 'run', 'report'))
T = 'backend/tests/test_load_harness.py::'
MUTANTS = {
    'M00': (None, None, None, []),
    'M01': (W, "'config': {'body': 'item', 'max_items': LOOP_ITEMS}", "'config': {'body': 'item', 'max_items': 49}",
            [T + 'test_loop50_reads_fifty_items_and_calls_the_receiver_once_for_each']),
    'M02': (W, "'loop50': Spec(loop50, 0, LOOP_ITEMS, 40)", "'loop50': Spec(loop50, 0, LOOP_ITEMS, 200)",
            [T + 'test_loop50_reads_fifty_items_and_calls_the_receiver_once_for_each']),
    'M03': (F, "for i in range(LOOP_ITEMS)]", "for i in range(20)]",
            [T + 'test_loop50_reads_fifty_items_and_calls_the_receiver_once_for_each']),
    'M04': (F, "if method == 'POST' and path == '/api/chat':", "if method == 'POST' and path in ('/api/chat', '/api/show'):",
            [T + 'test_the_model_stub_counts_only_chat_calls']),
    'M05': (M, "if statuses.get('success', 0) != runs or lock_lines or poll_failures:", "if lock_lines or poll_failures:",
            [T + 'test_a_cell_with_a_failed_run_is_flagged_degraded']),
    'M06': (M, "        if reclaims == 0 and model_calls != runs * model_calls_per_run:",
            "        if model_calls != runs * model_calls_per_run:",
            [T + 'test_call_counts_are_not_compared_when_a_run_was_reclaimed']),
    'M07': (M, "sum(r.get('successes', 0) > 1 for r", "sum(r.get('successes', 0) > 2 for r",
            [T + 'test_summary_counts_failures_reclaims_and_double_successes']),
    'M08': (M, "if not before or not after or not completed or", "if not before or not after or",
            [T + 'test_a_missing_counter_is_null_not_zero']),
    'M09': (R, "            if not (w == 32 and d != 'postgres') for r", "            for r",
            [T + 'test_the_matrix_runs_32_workers_only_on_postgres']),
    'M10': (S, "                    'AGENT_RUN_BUDGET': str(RUN_BUDGET),", "",
            [T + 'test_the_processes_get_the_receiver_port_and_the_recorded_action_budget']),
    'M11': (M, "            elif event.get('status') == 'success':", "            elif False:",
            [T + 'test_smoke_cell_drains_ten_runs']),
    'M12': (M, "        flags.append('item_request_mismatch')", "        pass",
            [T + 'test_each_correctness_breach_sets_its_flag[changes2-item_request_mismatch]']),
    'M13': (R, "            model_calls, item_requests = stub.calls, receiver.items", "            model_calls, item_requests = 10, receiver.items",
            [T + 'test_the_cell_reports_the_stub_call_count_it_observed']),  # Planned since the review (R3).
    'M14': (P, "    if idle:\n", "    if False:\n", [T + 'test_a_missing_counter_is_null_not_zero']),
    'M15': (S, "    if not (Path(directory) / MARKER).is_file():", "    if False:",
            [T + 'test_stack_refuses_a_directory_without_the_marker']),
    # Added on 2026-12-14 after the host slept in the first matrix run.
    'M16': (M, "clock_gap_seconds > SLEEP_GAP_SECONDS:", "clock_gap_seconds > 1000:",
            [T + 'test_a_small_clock_gap_is_not_a_sleep']),
    'M17': (R, "            clock_gap = round((time.time() - wall_start) - (time.monotonic() - monotonic_start), 2)",
            "            clock_gap = 0.0", [T + 'test_the_cell_measures_the_clock_gap_and_flags_a_sleep']),  # R3.
    # Added on 2026-12-17: the report fixes found in the first valid matrix.
    'M18': (P, "            cells = [c for c in groups[key] if c not in slept]", "            cells = groups[key]",
            [T + 'test_a_repeat_that_spans_a_host_sleep_is_left_out_of_the_median']),
    'M19': (M, "    return {'commits_per_second_per_worker': rate('commits'), 'rollbacks_per_second_per_worker': rate('rollbacks')}",
            "    return {'commits_per_second_per_worker': rate('commits'), 'rollbacks_per_second_per_worker': rate('commits')}",
            [T + 'test_idle_rates_count_commits_and_rollbacks_and_stay_null_without_counters']),
    'M20': (R, "    return ' '.join(['.venv/bin/python -m scripts.load.run', *argv[1:]])", "    return ' '.join(argv)",
            [T + 'test_the_recorded_command_has_no_local_path']),
    # Added on 2026-12-20 for the review fix R1: missing item requests are flagged after a re-claim.
    'M21': (M, "if item_requests < expected_items or (reclaims == 0 and item_requests != expected_items):",
            "if reclaims == 0 and item_requests != expected_items:",
            [T + 'test_missing_item_requests_are_flagged_even_after_a_reclaim']),
    'M22': (M, "if item_requests < expected_items or (reclaims == 0 and item_requests != expected_items):",
            "if item_requests != expected_items:",
            [T + 'test_missing_item_requests_are_flagged_even_after_a_reclaim']),
    # Added on 2026-12-20 for the re-check R4: the first paragraph states decision A.
    'M23': (P, "'**This is recorded first-matrix evidence on one laptop, not a control for a later change. Compare a change '",
            "'**This is a relative baseline for later changes on the same machine. Compare a change '",
            [T + 'test_a_missing_counter_is_null_not_zero']),
}


def pytest(copy, out, targets):
    r = subprocess.run([sys.executable, '-m', 'pytest', *targets, '-q', '-rA', '-p', 'no:cacheprovider'],
                       cwd=copy, capture_output=True, text=True, timeout=600)
    (out / 'oracle.txt').write_text(r.stdout + r.stderr)
    results = {m.group(2): m.group(1).lower() for m in re.finditer(r'^(PASSED|FAILED|ERROR) (\S+?)(?: - .*)?$', r.stdout, re.M)}
    if not results: raise SystemExit(f'{out.name}: the oracle selected no test')
    failed = any(v != 'passed' for v in results.values())
    if r.returncode not in (0, 1) or failed != (r.returncode == 1):  # 0: all passed; 1: some failed.
        raise SystemExit(f'{out.name}: pytest exit {r.returncode} does not match the results (failed={failed})')
    return results


def run(mid, repo, root):
    path, old, new, planned = MUTANTS[mid]
    copy = Path(tempfile.mkdtemp(prefix=f'w05-{mid}-', dir=root)); out = root / 'results' / mid; out.mkdir(parents=True, exist_ok=True)
    subprocess.run(f'git -C "{repo}" archive HEAD | tar -x -C "{copy}"', shell=True, check=True)
    if path:
        text = (copy / path).read_text()
        if text.count(old) != 1: raise SystemExit(f'{mid}: the mutation point occurs {text.count(old)} times')
        (copy / path).write_text(text.replace(old, new))
    subprocess.run('git init -q && git add -A && git -c user.name=m -c user.email=m@local commit -qm m', shell=True, cwd=copy, check=True)
    results = pytest(copy, out, ['backend/tests/test_load_harness.py'])
    for p in planned:
        if p not in results: raise SystemExit(f'{mid}: the planned test {p} did not run')
    failed = sorted(k for k, v in results.items() if v != 'passed')
    planned_hit = [p for p in planned if results[p] != 'passed']
    killed = (not failed) if mid == 'M00' else bool(failed)
    result = {'id': mid, 'file': path, 'planned': planned, 'planned_hit': planned_hit, 'failed': failed, 'killed': killed, 'ran': len(results)}
    (out / 'result.json').write_text(json.dumps(result, indent=1) + '\n')
    shutil.rmtree(copy)  # A path this run created with mkdtemp.
    print(mid, 'control passes' if mid == 'M00' and killed else ('killed' if killed else 'SURVIVED'), len(results), failed, flush=True)
    return result


if __name__ == '__main__':
    repo, root = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(); ids = sys.argv[3:] or list(MUTANTS)
    results = [run(m, repo, root) for m in ids]  # Serial: one heavy job at a time (AGENTS.md).
    (root / 'summary.json').write_text(json.dumps({r['id']: {'control_passes' if r['id'] == 'M00' else 'killed': r['killed'],
        'planned': r['planned'], 'planned_hit': r['planned_hit'], 'failed': r['failed'], 'ran': r['ran']} for r in results}, indent=1) + '\n')
    real = [r for r in results if r['id'] != 'M00']
    survivors = [r['id'] for r in real if not r['killed']]
    missed = [r['id'] for r in real if r['planned'] and sorted(r['planned_hit']) != sorted(r['planned'])]
    control = [r for r in results if r['id'] == 'M00']
    print(f"{sum(r['killed'] for r in real)} of {len(real)} mutants killed;",
          'M00 control ' + ('passes' if control and control[0]['killed'] else 'FAILS' if control else 'not run') + ';',
          'survivors:', survivors or 'none', '; planned tests that did not kill:', missed or 'none', flush=True)
    if (control and not control[0]['killed']) or missed:
        sys.exit(1)
