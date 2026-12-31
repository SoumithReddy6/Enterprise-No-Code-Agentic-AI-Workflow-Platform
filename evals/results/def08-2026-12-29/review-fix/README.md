# DEF-08 review fix (2026-12-30)

Review: `docs/reviews/def08-review-2026-12-30.md` (Codex, verdict: block; R1 to R8, all reproduced by the coordinator).
Parent of the red run: `8558b43`. The fix is in the commit after `ff23502`, which has only the review record. The runs used
clean committed scratch copies on one laptop (Apple M5), with PostgreSQL 17 in a throwaway container on port 55433.

**Re-check.** `docs/reviews/def08-recheck-2026-12-30.md` (Codex): R1 to R8 are closed; R9 to R12 are new. The code
of `42e922f` does not change. The statements marked "corrected after the re-check" have a new text, and M22 ran again.

## What changed

| Finding | Change |
|---|---|
| R1 | `setting_limits.py`: with the provider `claude`, the maximum temperature is 1 in `llm`, `agent` and `query`, for `POST` and `PUT`, also for text such as `"1.5"`. The other providers keep 2 |
| R2 | `setting_limits.py`: the text of a whole-number setting is compared as an exact decimal. A decimal setting keeps the float comparison, because a run reads it as a float: temperature `"2.0000000000000001"` saves. For an exponent that `Decimal` refuses, the float decides, so there is no HTTP 500 |
| R3 | `setting_limits.py`: `_size` measures the JSON text as it arrives and as storage keeps it (`null` for `NaN` and infinity), and the larger size counts. All measured limits use it: the output schema, a list in a text setting, one field rule, the extraction checks and the whole reader |
| R4 | `main.py`: after an answer started, `BodyLimitMiddleware` raises nothing and the route sees a client that went away. It reads no more of the body. No body is kept in memory for this |
| R5 | `main.py`: zeros before the declared length do not count. A length with 19 or more other digits is refused without a conversion |
| R6 | The test compares `FieldRule.model_validate` directly with the save message for that rule, at 20,000 and 20,001 bytes |
| R7 | No code change. The documents say that a block ID is not hidden |
| R8 | The documents give the range and the exception of `git diff --check`, and say when the card got `setting_limits.py`. The raw output `tests-first/parent-red.txt` does not change |

No config model, database schema, route or frontend file changed. The review and its evidence did not change.

**One more path of R4.** The review started the stream first and sent the body after that. When the whole body is there
before the stream starts, `8558b43` raised the same error, and so did my first fix: the size limit came before the answer,
and the answer then started in another task. The middleware now gives an answer that is ready one turn before it decides
(`asyncio.sleep(0)`). Mutant N32 removes this turn, and the two cases `ready at once` fail.

## The contract of the request size limit

- A declared length over 26 MB gives 413 on each route, before the route starts. The action does not occur.
- Without a true declared length, the limit applies when a route reads the body.
- **A route that reads no body does its action.** A cancel with 27 MB in chunks cancels the run and gives 200.
- After an answer started, no 413 is possible. The event stream ends and the server closes the connection.

`docs/defects.md`, `docs/gap-audit.md`, the card and the README of the first commit now say this.

## Tests first

`backend/tests/test_workflow_save_limits.py` has 21 new cases (131 → 152). On `8558b43`: **20 failed, 132 passed**
(`tests-first/parent-red.txt`). With the fix: 152 passed (`tests-first/change-green.txt`).

| Test | Cases | On `8558b43` |
|---|---|---|
| `test_the_temperature_limit_depends_on_the_provider_like_in_the_model` (R1) | 3 | Red: 1.01, `"1.5"` and 2 save with `claude` |
| `test_put_refuses_a_temperature_over_the_limit_of_claude` (R1) | 3 | Red: 200, not 422 |
| `test_number_text_of_a_whole_number_setting_is_compared_exactly` (R2) | 2 | Red: `"12.0000000000000001"` saves |
| `test_a_setting_is_measured_as_it_arrives_and_as_it_is_stored` (R3) | 5 | Red: a value with `NaN` that is over the limit in storage is not refused |
| `test_a_workflow_that_saves_can_be_saved_again_with_no_change` (R3) | 1 | Red: 201, then 422 for the same content |
| `test_a_large_body_ends_the_event_stream_without_an_error` (R4) | 4 | Red: `RuntimeError: Caught handled exception, but response already started.` |
| `test_after_the_answer_started_the_limit_is_a_client_that_went_away` (R4) | 1 | Red: the middleware raises the 413 |
| `test_zeros_before_the_declared_length_do_not_count` (R5) | 1 | Red: 413 for a small request |
| `test_a_route_that_reads_no_body_is_refused_only_for_its_declared_length` (R4) | 1 | **Green.** It records the contract, which was already the behavior. N35, N36 and M52 make it fail |
| `test_one_field_rule_is_measured_like_its_model` (R6, changed, not new) | 1 | **Green.** It is the only test that fails on N50 and on N51, the two model changes. It also fails on nine other mutants: M01, M02, M03, M04, M16, M17, M23, M35 and M39 (corrected after the re-check, R11) |

The controls are inside the red tests: temperature 1 saves with `claude`, the other providers keep 2, an unfinished draft
saves, `"2.0000000000000001"` saves as a temperature, extreme exponents give no error, and `1e400` stays refused.

## Mutants

`mutants/mutants.py` ran 76 rows, one after the other (17:30 to 17:50, `suite/order.txt`). Results: `mutants/console.txt` and
`mutants/summary.json`.

- **74 of 74 mutants killed:** the 48 old mutants and 26 new ones. No row is invalid. **One of these 74 rows, the first M22,
  did not show its planned fault** (corrected after the re-check, R9). M22 puts the value of a setting in the message. Its
  text used a variable that the fix removed, so the mutant crashed with `NameError`. The message test failed because of
  HTTP 500, and it did not compare the message. I corrected M22 and ran it again with the control `M00`. Five tests fail
  now. The planned test fails because the message has the value in it.
  - Corrected run: `mutants/console-m22-corrected.txt` (with the reason of each failure) and
    `mutants/summary-m22-corrected.json`. The first result stays in `console.txt` and `summary.json`.
  - One of the four other failures is an HTTP 500, with a different cause: the value has half of a character pair, and an
    answer that contains it cannot be encoded.
  - A static check (ruff F821) finds no undefined name in the 74 mutants of the corrected script.
- Both controls (`M00` at the start, `M00-end` at the end) pass all 152 cases.
- In each row, all 152 collected cases ran, no case was skipped, and each planned test failed.
- Eleven old mutants have a new text, because the fix changed the code at or beside their mutation point: ten before the
  full run, and M22 after the re-check. The fault and the planned tests are the same. They are marked `text changed` in the
  script.

| New mutants | Finding | Fault |
|---|---|---|
| N01 to N05 | R1 | No lower limit for `claude`; only in `llm`; for each provider; another limit in save, or in the model |
| N10 to N14 | R2 | Whole numbers as a float; each number exactly; no guard for an extreme exponent, for `nan`, or for text that is no number |
| N20 to N24 | R3 | Only the size as it arrives, or only the size in storage; the same for each measured limit alone |
| N30 to N36 | R4 | The error after the start; a read after the limit; no turn for a ready answer; the start forgotten; never a 413; **each body read first**; the action first |
| N40, N41 | R5 | Zeros count; a length of only zeros is an error |
| N50, N51 | R6 | Only the model changes: 19,999 and 20,001 bytes. In each row, only the R6 test fails |

## Gates

| Gate | Result | File |
|---|---|---|
| Backend suite with PostgreSQL, `PYTHONHASHSEED` 0 to 4 | 2,933 passed, 1 xfailed in each seed; no skip | `suite/seed-0.txt` to `seed-4.txt` |
| The outcome of each case, seeds 1 to 4 against seed 0 | the same 2,934 cases, the same outcome in each | `suite/compare.txt` |
| Deployed scenario gate, `--all` | 40 of 40 pass, no source file changed during the run | `gate/console.txt`, `gate/report.json` |
| Backend suite without PostgreSQL (a stage of the deployed gate) | 2,660 passed, 273 skipped, 1 xfailed | `gate/console.txt` has the stage result only |
| `request_enforcement`, SQLite and PostgreSQL 17 on port 55433 | 9 of 9 pass | `request-enforcement/` |
| ruff format, ruff check, mypy, README claims, collection | pass; 2,934 cases collected | `suite/static.txt` |

The xfail is DEF-10. No test failed in a seed run, and no run was repeated. `suite/queue.sh` started the runs, one after the
other. Only short reads and document edits ran beside them.

## The real server

`live/live.py` starts uvicorn with each of its two HTTP parsers and uses raw sockets (`live/parent.txt`, `live/change.txt`).
Both parsers give the same result, except in the second row.

| Request | `8558b43` | With the fix |
|---|---|---|
| Save, true length written with 19 digits | 413 | 201 |
| Save, length of 27 MB written with 40 digits | 413 (`h11` refuses the header itself: 400) | the same |
| Event stream, 27 MB in chunks after the heartbeat, or at once | 200, then `RuntimeError` with a traceback in the server log | 200, then the server closes the connection |
| Event stream, declared length of 27 MB | 413 | the same |
| Cancel, 27 MB in chunks | 200, the run is cancelled | the same |
| Cancel, declared length of 27 MB | 413, the run stays queued | the same |

**One line stays in the server log.** When the event stream ends in this way, uvicorn writes
`ASGI callable returned without completing response.` and closes the connection. There is no exception and no traceback.
The client sees that the stream did not end in the normal way.

## The reviewer's probes

They ran in a scratch copy, with no change to `evals/results/def08-review-2026-12-30/`. Outputs: `reviewer-probes/`.

| Probe | Difference from the reviewer's output for `8558b43` |
|---|---|
| `settings.py` | `claude` with 1.01, `"1.5"` and 2 is now refused by `POST` and `PUT` in the three blocks; a whole number that is over the limit only as a decimal is now refused; a small request with zeros before its length now saves; the output schema that was over the limit only in storage is now refused by the first save |
| `bodies.py` | The zero-padded length now gives 201, not 413. The event stream with no length and with a false low length has no exception. The other rows have the same values |
| `compare_models.py` | The two long decimal texts for `max_steps` are now refused. The other lines are the same |
| `drift.py` | With only the model changed to 19,999 or 20,001 bytes, `test_one_field_rule_is_measured_like_its_model` now fails. The scratch copy expects 152 cases, not 131; there is no other change |
| `perf.py` | See "Not claimed". `perf-nan.py` is the same script with one more case, `nan` |

`evidence.py` was not run. It compares the submitted files of `8558b43`, and these did not change.

In all saved outputs of this folder, local paths were shortened and spaces at the end of a line were removed.

## Not claimed

- **The API does not refuse each request over 26 MB.** See the contract above.
- **A value can be refused although a run accepts it.** An output schema with `NaN` that has exactly 20,000 characters is
  valid for a run. Save refuses it, because storage keeps 20,001 characters. This follows from the decision for R3.
- **"Can be saved again with no change" has a condition** (corrected after the re-check, R10). The complete update request
  must not be over the body limit. This request also has the default settings, which the API adds, and the timestamp. So a
  workflow that is a few bytes under 26 MB can save with `POST` (201), and the unchanged `PUT` gives 413. The saved
  workflow does not change. This is the same on `8558b43`.
- "Can be saved again" is also only for the document as the API returns it. A client that writes numbers in another form can
  change the length of a setting. The browser editor was not tested for this.
- **"The event stream has no exception" is for the middleware order of Relay** (added after the re-check, R12).
  `BodyLimitMiddleware` is the innermost middleware. A middleware inside it that delays the start of an answer can bring the
  error back: the limit waits one turn only. Codex showed this with a test fixture. Keep `BodyLimitMiddleware` innermost.
- The message for the temperature says `over its limit of 1` and does not name the provider.
- These older faults are not changed. They give HTTP 500: `NaN` as the position of a block, about 300 nested levels, half
  of a character pair (`\ud800`), and an interrupted upload.
- The memory for a very long unfinished text is not changed (about 107 MiB, a number of the reviewer).
- **Cost, one local run per row** (`reviewer-probes/perf-fix.txt`). The four cases of the reviewer take about the same time
  as on `8558b43`. A value with `NaN` is written and read one more time: a 23.5 MB draft with 4.7 million `NaN` took 0.51 s,
  not 0.27 s, and the highest memory use of the process was 350 MiB, not 287 MiB. Save refuses this draft, before and after.
- The browser tests were not run: no frontend file and no API contract file changed. The deployed gate runs the frontend unit
  tests, the type check, lint and build.
- CI on this commit is not verified. The runs were on one laptop.
