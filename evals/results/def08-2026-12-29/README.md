# DEF-08: save refuses a setting over its declared limit; the API has a request size limit (2026-12-29)

Card: `docs/tasks/10-DEF-08-workflow-save-validation.md`. Parent: `3336004`. The runs used clean scratch copies
(`git archive` of the parent, and the same with the changed files), on one laptop (Apple M5), with PostgreSQL 17 in
a throwaway container on port 55433.

**Review.** Codex blocked the push of this commit (`8558b43`; R1 to R8, `docs/reviews/def08-review-2026-12-30.md`). The fix
and its evidence are in [`review-fix/`](review-fix/README.md). The numbers below are for `8558b43`. The statements marked
"corrected 2026-12-30" have a new text.

## The decision

The card said "validate each node config with its model". The user replaced this on 2026-12-29:

- Save refuses a setting only when its value is over a declared limit: too long, too many items, or too large a number.
- A missing, empty or unfinished setting still saves. A run keeps its full validation.

`limits/full_validation.py` measures the reason. Full validation refuses 5 of the 9 workflows in `examples/`. It also
refuses a new block with no setting for 7 node types (`limits/full-validation-of-the-examples.txt`).

## What changed

| File | Change |
|---|---|
| `backend/app/setting_limits.py` (new; the card did not list it before, and this commit added it to the card. Corrected 2026-12-30, R8) | `limit_errors(node)`: a message for each setting that is over its limit, also inside nested settings |
| `backend/app/main.py` | `safe_draft` (`POST` and `PUT /api/workflows`) answers 422 with at most 20 of these messages, after the check for unknown settings. `BodyLimitMiddleware` applies the 26 MB limit; its contract is below |
| `backend/tests/test_workflow_save_limits.py` (new) | 131 cases. `test_def08_…` moved here from `backend/tests/defects/`, with no `xfail` |

No config model, database schema, route or frontend file changed.

**Why save does not ask the model for its limit errors.** The model often stops before it measures. A missing setting
skips the size rules of the whole model. `1e400`, `12.5` or a broken character skip the limit of their own setting. Thus
the module reads the limits from the model and measures the raw value itself. Mutant M03 asks the model; 40 cases fail.

**Limits that are repeated.** These limits are only in a validator or a pattern, where the module cannot read them:
a condition option (1,000 characters), a metadata filter value (240), a Switch case id (64), an Agent output schema
(20,000), a field rule or the extraction checks (20,000 bytes), and a whole request reader (100,000 bytes). The module
repeats them. `test_a_limit_inside_a_validator_is_the_same_for_save_and_run` and
`test_one_field_rule_is_measured_like_its_model` compare save with the model, at the limit and over it. If one side
changes alone, these tests fail.

**The message.** It names the block, the setting and the limit, for example
`block: cases.1.when.options.0 is over its limit of 1,000 characters.` It never has the value of a setting. The keys of a
free object (a metadata filter, a schema) are values too, so they are not in the message. An unknown setting keeps the
general message. **The block ID is not hidden** (corrected 2026-12-30, R7): the message starts with it, the editor uses it
to find the block, its pattern is fixed, and the message goes only to the sender.

**The request size limit** (corrected 2026-12-30, R4). A declared length over 26 MB gives 413 on each route. Without a true
declared length, the limit applies when a route reads the body. A route that reads no body still does its action: for
example, a cancel with 27 MB in chunks cancels the run and gives 200. In `8558b43`, a body that went over the limit after
an answer started gave an exception in the server; the review fix closes this.

## Tests first

The final test file on the parent: **86 failed, 45 passed** (`tests-first/parent-red.txt`). With the change: 131 passed
(`tests-first/change-green.txt`).

| Tests | Red on the parent | Reason |
|---|---|---|
| Limits on save (11 tests) | 60 | The parent saves the value (201 or 200), so there is no 422 and no message. Two of these 60 cases, with a broken character, give HTTP 500 |
| Request size (3 tests) | 26 | The parent reads the whole body and answers 422 for the JSON, not 413 |
| Drafts, examples, new blocks, unknown setting, 25 MB upload, one check of the test data | 0 of 45 | These protect the existing behavior |

`examples/request-admission/reference-fixtures.json` is not a workflow. The test of the examples skips it by name, and a
new file that is not a workflow makes the test fail.

## Mutants

`mutants/mutants.py`, results in `mutants/summary.json`. **48 of 48 mutants killed**, each by all its planned tests. The
controls M00 and M00-end pass. Each row ran all 131 cases with no skip and no error. The rows ran one at a time.

Three errors were in the plan and not in the code. I corrected them and ran these rows again:

- M20: the first planned tests could not see this mutant. They are now the `verify_extraction` and `request_reader` cases.
- M37: the first text of the mutant was not a valid tuple, so the code stopped with an error. That kill did not count.
- M21 was left out of the first part of the run. It ran with the last part.

## Gates

| Gate | Result | File |
|---|---|---|
| Backend suite with PostgreSQL, `PYTHONHASHSEED` 0 to 4 | 2,912 passed, 1 xfailed at each seed | `suite/seed-0.txt` … `seed-4.txt` |
| The outcome of each case, seeds 1 to 4 against seed 0 | the same 2,913 cases, the same outcome in each | `suite/compare.txt` |
| Backend suite without PostgreSQL, seed 0 | 2,639 passed, 273 skipped, 1 xfailed | `suite/seed-0-no-postgres.txt` |
| Deployed scenario gate, `--all` | 40 of 40 pass, no source file changed during the run | `gate/console.txt`, `gate/report.json` |
| ruff format, ruff check, mypy, README claims | pass | `suite/static.txt` |
| `git diff --check` | pass for the changed files, before the commit; see below | `suite/static.txt` |

**The whitespace check** (corrected 2026-12-30, R8). `suite/static.txt` has a `git diff --check` of the working tree. It did not
read the new files. For the commit, `git diff --check 3336004..8558b43` gives exit 2, with 49 lines, all in
`tests-first/parent-red.txt`. That file is raw pytest output and it does not change. Without this file, the same range
gives exit 0.

The xfail is DEF-10. No test failed in a seed run, and no run was repeated. The runs were on a clean committed copy of the
final source and tests, one after the other (`suite/order.txt`). Only short checks and document edits ran beside them.

## The request limit on a real server

`live/live.py` starts uvicorn and uses raw sockets, because an HTTP client corrects a false length. Output:
`live/parent.txt`, `live/change.txt`.

| Request | Parent | With the change |
|---|---|---|
| 27 MB with its true length | 422, all 27 MB sent | 413, before the body is read (0.3 MB sent) |
| 27 MB or 200 MB in chunks, no `Content-Length` | 422, all sent | 413 after 26.2 MB |
| 27 MB with a false length of 10 | 422; the server uses 10 bytes | the same |
| 1 MB with a false length of 27 MB | no answer until the client closes | 413 at once |
| 1 MB with a false length of 2 MB | no answer until the client closes | the same |
| Chunks and a `Content-Length` together | 400 from uvicorn | the same |
| Document upload of 25 MB, with a length or in chunks | 202, stored | 202, stored |
| Document upload of 25 MB and 1 byte | 413 `File limit is 25 MB` | the same |

"MB sent" is what the client could give to the socket. It includes the network buffers, so it is a little more than the
server read. A refusal by the declared length is in the log with the path `<unmatched>`, because no route ran.

## A saved workflow that is already over a limit

1. It opens (200) and it is in the list, with no change.
2. **Each new save is refused with 422 until the setting is shorter. This includes a save that changes only the name.**
   The message names the block and the setting.
3. The saved copy does not change after the refusal.
4. When the setting is at its limit or shorter, the workflow saves.

Test: `test_a_workflow_that_is_already_over_a_limit_opens_and_can_be_corrected`. No migration looks for such workflows.

## Settings with no declared limit

This change adds no limit to them. The list comes from the models (`limits/no_limit.py`, `limits/no-declared-limit.txt`).
Only the 26 MB request limit applies.

| Where | Settings |
|---|---|
| HTTP, email, Jira, Confluence and GitHub tools | `connection_id` |
| Jira | `project`, `issue_key`, `jql` |
| Confluence | `space`, `page_id`, `title`, `query` |
| GitHub | `repository`, `title`, `issue_number` (no maximum) |
| Retrieve and Query | `score_threshold` (no maximum); the keys of `filter` (count and length) |
| Verify extraction and Request reader | one item of `field_rules[].allowed_values` (the 20,000 bytes for the rule still apply) |
| Each block and connection of the workflow | `type` (it must be a known type), `position`, `inputs`; `source`, `target`, `sourceHandle`, `targetHandle` |

## What still saves

`limits/still_saves.py` sends these drafts to both trees (`limits/still-saves-parent.txt`,
`limits/still-saves-change.txt`). The status is the same on both, except for the last two rows of the file, which are over
a limit.

- **A value of a wrong type.** 2 MB of text in a choice, an on/off setting, a number or a list saves. The declared limit
  is for another type, and the editor saves an unfinished list as text. A run refuses it.
- **An unknown setting inside a nested setting,** for example `api_key` in a Switch case. The check for unknown settings
  looks only at the first level, as before. Such a setting could hold a credential.
- **Rules that are not a length, a count or a maximum of the setting:** an expression of more than 200 parts, a number text
  of more than 100 characters, a field path with too many parts.

## Older faults, not changed

Both give HTTP 500 on save, on the parent and with the change. They have no DEF number yet.

- A setting with about 300 nested levels (250 levels save).
- Half of a character pair (`\ud800`) in a text that is under its limit.

## Text corrections of the DEF-06 re-check

In the same commit, for `docs/reviews/def06-recheck-2026-12-28.md` (the review file is not changed):

- **R4:** `docs/defects.md`, DEF-18: the condition for a later retry of a whole Agent.
- **R5:** `docs/defects.md`, DEF-18: the check compares the rendered task text, not the raw task.
- **R6:** `evals/results/def06-2026-12-28/review-fix/README.md` and the DEF-18 row of `docs/gap-audit.md` §11: the cause of
  the failure at seed 3 is not known, and the times for that test are not in the saved files.

## Not claimed

- **The 26 MB limit does not refuse each large request** (added 2026-12-30, R4). See the contract above.
- **The 26 MB limit is for one request.** There is no limit for many requests at the same time, and no time limit for a
  slow request. Nothing here measures the memory of the API process.
- The check adds time to a save. For the largest drafts, one run each: 24 MB of filter keys took 1.5 s on the parent and
  2.9 s with the change; 24 MB in `jql` took 0.15 s and 0.26 s. This is one measurement on one laptop, not a benchmark.
- `POST /api/validate` and `POST /api/runs` do not use the new setting check. They validate the full config, as before.
- The browser tests were not run: no frontend file and no API contract file changed. The deployed gate ran the frontend
  unit tests, the type check, lint and build. By reading (`frontend/lib/workflow.ts:176-205`), the editor shows a list of
  messages. I did not check this in a browser.
- `request_enforcement` on PostgreSQL was not run alone: the write path, the storage and the approvals did not change.
