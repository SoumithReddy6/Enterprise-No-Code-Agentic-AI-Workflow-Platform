# W01 behavior review notes

Reviewed final runtime tree: 9d77f7f. Commits 3–12 were reviewed as present in this tree, not in the implementer's clone. `f5b243c^{tree}` is `71da61cd7ae0924bdc5f965e3e21f2204dd47968`, matching the evidence's tree identifier. The last commit changes no runtime, tests or scripts.

## Format-only check

The archived AST script was run against the source repository's read-only Git objects: `be35d7f 93ea379 --repo <source>`. It compared 365 files with zero differences. The commit changes only 60 Python runtime files. No existing test changed anywhere in the review range; the only test diff adds the eight AST-script tests.

## Lint behavior

- Commit 3 removes unused bindings/imports, removes an unnecessary f-string prefix, renames an unused tuple target, and retains registration imports and historical compiler exports. It does not remove a call or change an exception handler's exception classes.
- Commit 4 preserves imported names per scope and all non-import code (47 files). Fresh-process imports of storage, approvals, execution_policy, compiler, registry, worker, agent_runtime, request_safety and schema pass. Import sorting is not proved behavior-free by an import-name counter alone; the code review, fresh imports and full gates supply additional checks.
- Commit 5 uses identical runtime objects for UTC and TimeoutError. Callable/Awaitable move to collections.abc in registry dataclass annotations. No app code consumes these annotations to select execution behavior.
- Commit 6 preserves short-circuit order when merging nested if statements, including elif arms. The boolean simplification in schema always returned bool already. The dict constructor becomes a literal with the same evaluation order. Grouped async context managers retain left-to-right enter and right-to-left exit. ClassVar annotations affect plain classes, not Pydantic fields. Jira's max() operands are integer counts. PLR1730 remains suppressed at the ORM assignment so unchanged events do not dirty the row.

### B023 closures

The 17 diagnostics occupy 13 annotated source lines in four sites:

1. `agent_runtime.py:646–678`: the operation closes over target_node, task, attached_ctx, identity, target and write_attempt; the eligibility lambda closes over the same iteration's context. The loop awaits execute_with_policy before advancing. execute_with_policy awaits eligibility and operation, including every retry, and neither schedules nor stores these callables. invoke_attached also awaits its work. No callable escapes the iteration.
2. `compiler.py:630–636`: visit is synchronous recursion. visit(node.id) finishes before the loop advances; neither visit nor its mutable attached set escapes.
3. `kb/section_chunking.py:89–93`: emit is synchronous. Every call, including the final emit and flush, is inside the page iteration; append receives values, not the closure.
4. `tool_service.py:216–229`: field is called immediately for the four item fields. The returned item stores values; it does not store field or fields.

The B023 commit and comment repair 12b independently give zero AST differences.

## Type behavior

`type-runtime-diff.txt` strips annotations to make non-annotation edits visible. Each remaining edit was reviewed; casts return their argument unchanged. Local names preserve values and evaluation order. AccountingPublications.latest is assigned only its three-tuple, so the explicit pair in newest matches its old slice. Worker settle_write combines two disjoint keyword dictionaries with identical guards and values. The worker exception import still names the same defining exception class.

### Assertions and error paths

`assert-inventory.json` lists all 25 None-narrowing sites: 13 storage, 9 approvals, 2 accounting_state and 1 worker. The separate policy tail raises only after an empty retry loop; RetryPolicy validates attempts in 0..5 and all valid loop paths return or raise.

- Storage's fence checks keep their prior false/exception results before narrowing. A successful fence identifies the job in the same transaction; its run was inserted atomically with it. The selected claim candidate has its job. No application code deletes run, job or approval rows. A missing dependent row would already indicate inconsistent storage. The explicitly approved AssertionError change on that condition remains a real exception-type change, not literal equivalence for corrupt databases.
- Approval pause keeps TTL validation and missing-accounting refusal before the fence/assertions. begin, complete, resolve, consume_review and checked_review assert dependent rows only after their successful fences. All ordinary unavailable, mismatched, expired, cancelled and wrong-status paths keep their checks and messages for consistent storage.
- `decide` keeps action validation, not-found/tenant refusal, both digest refusals, invalid choices, conflicting repeated decisions and the idempotent reject return before the new assertion at its old first job dereference.
- `expire_pending` retains the conditional row/status/expiry checks and the original job.status dereference (cast is a runtime identity) before narrowing. A disappeared or no-longer-eligible approval still short-circuits. `_rate_limit` narrows only after its insert-on-conflict and locked lookup.
- accounting_trusted's valid marker cannot come from None; ensure_accounting_ready's pending durability cannot come from None. Their existing error/return branches precede narrowing.
- Worker newest returns generation and snapshot together. pause refuses a missing snapshot before worker narrows generation. The pause commit/lock ordering is unchanged.

### ORM and variadic calls

The 68 changed column declarations retain exactly the same positional and keyword argument ASTs (50 storage, 18 approvals). Independently generated SQLite/PostgreSQL DDL and column/default metadata match before and after: 22 tables, 115 columns. M00 and all three schema control mutations were rerun successfully.

The three call-arg ignores preserve the exact call ASTs for kbs.retrieve, memory.read and memory.write, including *args followed by tenant. No manual unpacking changes malformed-call errors.

## Decisions and scope

The Ruff scope, default rule set except TRY004/BLE001, Depends classification, strict five-file mypy scope and untyped_calls_exclude match pyproject.toml and the gap-audit changelog. Assert narrowing, Mapped ORM columns and B023 retention are recorded in the changelog/evidence. The review checks consistency with those recorded decisions; it does not independently authenticate the earlier user conversation.

Runtime requirements lose only five test dependencies, all retained in requirements-dev.txt. CI and documented development setup install the dev file. CI adds the requested checks and branch coverage without a threshold. Existing tests, invariants and xfail markers were not weakened.
