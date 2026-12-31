"""Mutants of the DEF-08 change. Usage: python mutants.py SRC WORK PYTHON [ids...]

SRC is a clean copy of the change. Each mutant is a fresh copy with its own throwaway repository, in which each text
is replaced once. A row is valid only when the cases that ran are the collected cases, with no skip and no error. The
control must exit 0. A mutant must exit 1, and each planned test must fail; a surviving mutant is INVALID, never a kill.
The rows run one at a time.
"""
import json, os, pathlib, shutil, subprocess, sys
import xml.etree.ElementTree as ET

SRC, WORK, PY = (pathlib.Path(a) for a in sys.argv[1:4])
TESTS = ['backend/tests/test_workflow_save_limits.py']
MAIN, LIMITS = 'backend/app/main.py', 'backend/app/setting_limits.py'


def t(name, *ids): return [f'{TESTS[0]}::{name}[{id}]' for id in ids] or [f'{TESTS[0]}::{name}']


DEFECT = t('test_def08_a_saved_workflow_cannot_hold_a_setting_over_its_declared_limit')
SAME, STOPPED, HIDDEN, UNFINISHED = 'test_a_limit_inside_a_validator_is_the_same_for_save_and_run', 'test_a_limit_is_checked_while_another_setting_is_missing_or_wrong', 'test_a_value_over_its_limit_is_refused_when_its_form_is_also_wrong', 'test_an_unfinished_setting_still_saves_and_cannot_run'
EACH, NEW = 'test_each_limit_that_a_node_type_declares_is_checked_on_save', 'test_a_new_block_with_no_setting_saves'
NESTED = t('test_a_nested_limit_is_checked_while_the_rest_of_the_block_is_missing')
MESSAGE, MANY = t('test_the_message_names_the_block_and_the_setting_and_never_the_value'), t('test_the_number_of_messages_has_a_limit')
UNKNOWN = t('test_an_unknown_setting_keeps_the_general_message')
PUT, OLD = t('test_put_refuses_a_setting_over_its_limit_and_keeps_the_saved_workflow'), t('test_a_workflow_that_is_already_over_a_limit_opens_and_can_be_corrected')
EXAMPLES, DRAFT = t('test_existing_saved_workflows_still_load'), t('test_a_draft_with_an_incomplete_but_valid_config_still_saves')
RULE = t('test_one_field_rule_is_measured_like_its_model')
BIG, EXACT, READ, UPLOAD = 'test_an_oversized_request_body_is_refused_before_parsing', 'test_the_request_size_limit_is_exact', 'test_an_oversized_body_is_not_read_to_its_end', 'test_a_25_mb_document_upload_still_works'
ROUTES = ('POST-/api/workflows', 'PUT-/api/workflows/any', 'POST-/api/validate', 'POST-/api/runs', 'POST-/api/auth/login')
def big(*bodies): return t(BIG, *(f'{route}-{body}' for route in ROUTES for body in bodies))


CHECK = 'if errors := list(islice((error for node in workflow.nodes for error in limit_errors(node)), 20)):'
LOOP = '    for message in _over_model(REGISTRY[node.type].config_model, node.config, ""):\n        yield f"{node.id}: {message}."\n'
ASK = '    from pydantic import ValidationError\n    try:\n        REGISTRY[node.type].config_model.model_validate(node.config)\n    except ValidationError as exc:\n        for e in exc.errors():\n            %syield f"{node.id}: {\'.\'.join(map(str, e[\'loc\']))} is over its limit of ."\n'
TYPES = 'if e["type"] in ("string_too_long", "too_long", "less_than_equal"): '
REFUSE = '                raise HTTPException(\n                    422, "Unknown node configuration.'
BODY = '    app.add_middleware(BodyLimitMiddleware)  # Added first, so it is the innermost: its refusal is journaled too.\n'
JOURNAL = '    app.add_middleware(RequestJournalMiddleware)\n'

# id: ([(file, old, new)], planned)
MUTANTS = {
    'M00': ([], []),
    # Save as a whole.
    'M01-no-limit-check': ([(MAIN, CHECK, 'if errors := []:')], DEFECT + PUT + OLD + MESSAGE),
    'M02-full-validation-on-save': ([(LIMITS, LOOP, ASK % '')], t(UNFINISHED, 'required text is empty', 'case has no rule', 'list is still text, longer than its item limit', 'number is under its minimum') + t(NEW, 'calculate', 'switch', 'request_reader') + EXAMPLES),
    'M03-the-model-is-asked-for-its-limit-errors': ([(LIMITS, LOOP, ASK % TYPES)], t(SAME, 'output schema', 'condition option', 'Switch case id', 'metadata filter', 'extraction checks', 'whole reader') + t(HIDDEN, 'infinity', 'fraction', 'broken character', 'number as text in a strict setting') + NESTED),
    'M04-post-not-checked': ([(MAIN, 'store.save_workflow(safe_draft(workflow), tenant_id=tenant_id)', 'store.save_workflow(workflow.model_dump(mode="json"), tenant_id=tenant_id)')], DEFECT + MESSAGE + UNKNOWN),
    'M05-put-not-checked': ([(MAIN, 'store.save_workflow(safe_draft(document), id,', 'store.save_workflow(document.model_dump(mode="json"), id,')], PUT + OLD),
    'M06-only-the-first-block': ([(MAIN, 'for node in workflow.nodes for error', 'for node in workflow.nodes[:1] for error')], DEFECT + MESSAGE),
    'M07-limits-before-unknown-settings': ([(MAIN, '        for node in workflow.nodes:\n            definition = REGISTRY.get(node.type)\n', '        if errors := [e for node in workflow.nodes if node.type in REGISTRY for e in limit_errors(node)]:\n            raise HTTPException(422, errors)\n        for node in workflow.nodes:\n            definition = REGISTRY.get(node.type)\n')], UNKNOWN),
    'M08-no-limit-on-the-messages': ([(MAIN, 'limit_errors(node)), 20)', 'limit_errors(node)), 100000)')], MANY),
    # The walk.
    'M10-text-limit-off-by-one': ([(LIMITS, 'len(text) > longest', 'len(text) >= longest')], t(EACH, 'prompt', 'agent', 'switch') + t(SAME, 'condition option', 'Switch case id', 'metadata filter')),
    'M11-item-limit-off-by-one': ([(LIMITS, 'len(value) > longest', 'len(value) >= longest')], t(EACH, 'condition', 'switch', 'greeting_cache')),
    'M12-number-limit-off-by-one': ([(LIMITS, '_number(value) > largest', '_number(value) >= largest')], t(EACH, 'agent', 'for_each', 'tool_python') + DRAFT),
    'M13-no-text-limit': ([(LIMITS, 'if kind is str and longest is not None:', 'if False:')], DEFECT + t(EACH, 'prompt')),
    'M14-no-item-limit': ([(LIMITS, 'elif longest is not None and isinstance(value, (list, dict))', 'elif False')], t(EACH, 'condition', 'switch')),
    'M15-no-number-limit': ([(LIMITS, 'elif kind in (int, float) and largest is not None', 'elif False')], t(EACH, 'agent', 'for_each') + t(HIDDEN, 'infinity')),
    'M16-lists-not-walked': ([(LIMITS, 'elif kind is list and isinstance(value, list):', 'elif False:')], NESTED + t(EACH, 'switch', 'request_router') + t(SAME, 'condition option')),
    'M17-nested-models-not-walked': ([(LIMITS, 'elif isinstance(kind, type) and issubclass(kind, BaseModel) and isinstance(value, dict):', 'elif False:')], NESTED + t(EACH, 'repeat', 'switch')),
    'M18-only-the-first-item': ([(LIMITS, 'enumerate(value):\n            yield', 'enumerate(value[:1]):\n            yield')], NESTED + t(SAME, 'condition option', 'option of a Switch case')),
    'M19-item-limit-on-unfinished-text': ([(LIMITS, 'isinstance(value, (list, dict)) and len(value)', 'isinstance(value, (list, dict, str)) and len(value)')], t(UNFINISHED, 'list is still text, longer than its item limit')),
    'M20-optional-setting-counted-two-times': ([(LIMITS, 'if choice is not type(None):', 'if True:')], t(EACH, 'verify_extraction', 'request_reader')),
    'M21-the-key-of-a-filter-in-the-message': ([(LIMITS, 'for item in value.values():\n            yield from _over(inner[1], [], item, path)', 'for key, item in value.items():\n            yield from _over(inner[1], [], item, f"{path}.{key}")')], MESSAGE),
    'M22-the-value-in-the-message': ([(LIMITS, 'limit of {longest:,} characters"\n    elif', 'limit of {longest:,} characters: {text[:30]}"\n    elif')], MESSAGE),
    'M23-no-block-in-the-message': ([(LIMITS, 'yield f"{node.id}: {message}."', 'yield f"{message}."')], MESSAGE + PUT),
    'M24-number-in-text-not-read': ([(LIMITS, '            return float(value)\n', '            return float("nan")\n')], t(HIDDEN, 'number as text', 'very long number as text', 'exponent as text', 'number as text in a strict setting')),
    'M25-a-list-in-a-text-setting-not-measured': ([(LIMITS, 'else json.dumps(value, ensure_ascii=False)\n', 'else ""\n')], t(HIDDEN, 'list in a text setting')),
    # The limits that only a validator applies.
    'M30-no-option-limit': ([(LIMITS, '    (ConditionConfig, "options"): list[Annotated[str, MaxLen(1000)]],\n', '')], t(SAME, 'condition option', 'option of a stop rule', 'option of a Switch case') + t(STOPPED, 'condition option') + NESTED),
    'M31-no-filter-limit': ([(LIMITS, '    (RetrievalOptions, "filter"): dict[str, Annotated[str, MaxLen(240)]],\n', '')], t(SAME, 'metadata filter', 'metadata filter of a Query') + t(STOPPED, 'metadata filter') + NESTED),
    'M32-no-case-id-limit': ([(LIMITS, '    (SwitchCase, "id"): Annotated[str, MaxLen(64)],\n', '')], t(SAME, 'Switch case id') + t(EACH, 'switch')),
    'M33-inherited-setting-not-found': ([(LIMITS, 'for c in model.__mro__ if', 'for c in (model,) if')], t(SAME, 'metadata filter', 'metadata filter of a Query')),
    'M34-no-output-schema-limit': ([(LIMITS, '        model is AgentConfig\n', '        False\n')], t(SAME, 'output schema') + t(STOPPED, 'output schema')),
    'M35-no-limit-for-one-rule': ([(LIMITS, '    FieldRule: ((FieldRule, 20_000),),\n', '')], RULE),
    'M36-no-limit-for-the-checks': ([(LIMITS, '    ExtractionCheckConfig: ((ExtractionCheckConfig, 20_000),),\n', '')], t(SAME, 'extraction checks') + t(STOPPED, 'extraction checks')),
    'M37-no-limit-for-the-checks-of-a-reader': ([(LIMITS, '((ExtractionCheckConfig, 20_000), (RequestReaderConfig, 100_000)),', '((RequestReaderConfig, 100_000),),')], t(SAME, 'checks of a reader') + t(STOPPED, 'checks of a reader')),
    'M38-no-limit-for-the-whole-reader': ([(LIMITS, ', (RequestReaderConfig, 100_000)),', ',),')], t(SAME, 'whole reader') + t(STOPPED, 'whole reader')),
    'M39-defaults-not-counted': ([(LIMITS, '            settings[name] = field.get_default(call_default_factory=True)\n', '            pass\n')], t(SAME, 'extraction checks', 'whole reader') + RULE),
    'M40-defaults-of-nested-settings-not-counted': ([(LIMITS, 'return [_with_defaults(inner[0], item) if isinstance(item, dict) else item for item in value]', 'return value')], t(SAME, 'extraction checks', 'checks of a reader')),
    'M41-white-space-of-unfinished-text-counted': ([(LIMITS, '"".join(value.split())', 'value')], t(UNFINISHED, 'schema is still text, and its finished JSON is under the limit', 'checked schema is still text, and its finished JSON is under the limit')),
    'M42-unfinished-text-not-measured': ([(LIMITS, 'return "x" * (size - 2)', 'return ""')], t(HIDDEN, 'long text in an object setting', 'long text in a measured setting')),
    'M43-a-broken-character-stops-the-count': ([(LIMITS, 'separators=(",", ":")).encode("utf-8", "surrogatepass")', 'separators=(",", ":")).encode("utf-8")')], t(HIDDEN, 'broken character in a measured schema')),
    # The request size limit.
    'M50-no-body-limit': ([(MAIN, BODY, '')], big('declared length', 'no declared length') + t(EXACT, 'declared length')),
    'M51-only-the-declared-length': ([(MAIN, '            if size > limit:\n', '            if False:\n')], big('no declared length', 'false declared length', 'declared length is not a number') + t(READ, 'not declared', 'false')),
    'M52-the-declared-length-not-used': ([(MAIN, 'if declared.isdigit() and (', 'if False and (')], t(READ, 'declared', 'more digits than int() takes')),
    'M53-a-false-length-is-trusted': ([(MAIN, 'await self.app(scope, counted, send)', 'await self.app(scope, receive if declared else counted, send)')], big('false declared length', 'declared length is not a number') + t(READ, 'false')),
    'M54-a-very-long-length-is-converted': ([(MAIN, '(len(declared) > 18 or int(declared) > limit)', 'int(declared) > limit')], t(READ, 'more digits than int() takes')),
    'M55-limit-of-25-mb': ([(MAIN, 'MAX_BODY_MB = 26', 'MAX_BODY_MB = 25')], t(EXACT, 'declared length', 'no declared length') + t(UPLOAD, 'True')),
    'M56-limit-of-24-mb': ([(MAIN, 'MAX_BODY_MB = 26', 'MAX_BODY_MB = 24')], t(UPLOAD, 'True', 'False')),
    'M57-body-limit-off-by-one': ([(MAIN, 'if size > limit:', 'if size >= limit:')], t(EXACT, 'declared length', 'no declared length')),
    'M58-another-error-for-a-large-body': ([(MAIN, 'raise refusal  #', 'raise ValueError("large")  #')], big('no declared length', 'false declared length')),
    'M59-body-limit-outside-the-journal': ([(MAIN, BODY, ''), (MAIN, JOURNAL, JOURNAL + BODY)], big('declared length')),
    'M00-end': ([], []),
}


def prepare(mid):
    root = WORK / mid
    if root.exists(): raise SystemExit(f'{root} exists; use an empty WORK')
    shutil.copytree(SRC, root, ignore=shutil.ignore_patterns('.git', 'results', 'node_modules', '__pycache__'))
    for path, old, new in MUTANTS[mid][0] if mid in MUTANTS else []:
        text = (root / path).read_text()
        if text.count(old) != 1: raise SystemExit(f'{mid}: the mutation point occurs {text.count(old)} times')
        (root / path).write_text(text.replace(old, new))
        subprocess.run([str(PY), '-m', 'py_compile', path], cwd=root, check=True)
    for args in (['init', '-q'], ['add', '-A'], ['-c', 'user.name=m', '-c', 'user.email=m@local', 'commit', '-qm', mid]):
        subprocess.run(['git', *args], cwd=root, check=True)
    return root


def pytest(root, *args):
    return subprocess.run([str(PY), '-m', 'pytest', *TESTS, '-q', '-p', 'no:cacheprovider', *args], cwd=root, capture_output=True, text=True, env={**os.environ, 'DATA_DIR': str(WORK / 'data')})


def cases(xml):
    found = {}
    for c in ET.parse(xml).getroot().iter('testcase'):
        status = next((s for s, tag in (('error', 'error'), ('failed', 'failure'), ('skipped', 'skipped')) if c.find(tag) is not None), 'passed')
        id = c.get('classname').replace('.', '/') + '.py::' + c.get('name')
        if id in found: raise SystemExit(f'repeated case {id}')
        found[id] = status
    return found


def run(mid, expected):
    planned = MUTANTS[mid][1]
    root = prepare(mid)
    done = pytest(root, '--tb=line', '--show-capture=no', '--junitxml=junit.xml')
    found = cases(root / 'junit.xml') if (root / 'junit.xml').exists() else {}
    failed = sorted(i for i, s in found.items() if s == 'failed')
    problems = []
    if not found or set(found) != expected: problems.append('the cases that ran are not the collected cases')
    if any(s in ('skipped', 'error') for s in found.values()): problems.append('skipped or errored cases')
    if done.returncode != (1 if planned else 0): problems.append(f'pytest exit {done.returncode}')
    if set(planned) - set(failed): problems.append(f'planned tests did not fail: {sorted(set(planned) - set(failed))}')
    row = {'cases': len(found), 'exit': done.returncode, 'planned': planned, 'also_failed': sorted(set(failed) - set(planned)),
           'verdict': 'INVALID' if problems else ('killed' if planned else 'control passes'), 'problems': problems}
    if problems: (WORK / f'{mid}.txt').write_text(done.stdout + done.stderr)
    print(mid, row['verdict'], f'{len(failed)} failed of {len(found)}', problems, flush=True)
    return row


if __name__ == '__main__':
    WORK.mkdir(parents=True, exist_ok=True)
    if not (WORK / 'collect').exists(): prepare('collect')
    collected = pytest(WORK / 'collect', '--collect-only')
    expected = {line for line in collected.stdout.splitlines() if '::' in line}
    if collected.returncode or not expected: raise SystemExit('collection failed or selected no test')
    unknown = {id for _, planned in MUTANTS.values() for id in planned} - expected
    if unknown: raise SystemExit(f'planned tests do not exist: {sorted(unknown)}')
    ids = sys.argv[4:] or list(MUTANTS)
    saved = json.loads((WORK / 'summary.json').read_text())['rows'] if (WORK / 'summary.json').exists() else {}
    done = {mid: run(mid, expected) for mid in ids}  # One row at a time (AGENTS.md: one heavy job at a time).
    rows = {**saved, **done}
    invalid = [m for m, r in rows.items() if r['verdict'] == 'INVALID']
    (WORK / 'summary.json').write_text(json.dumps({'collected': len(expected), 'invalid': invalid, 'rows': rows}, indent=1) + '\n')
    sys.exit(1 if invalid else 0)
