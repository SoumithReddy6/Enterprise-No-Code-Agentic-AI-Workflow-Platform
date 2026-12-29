# W07 follow-up: DEF-15 to DEF-17, the batch size text, and the Switch browser test (2026-12-28)

Source: `docs/reviews/W07-recheck3-2026-12-28.md` (R19–R22, with "Recorded after the review") and the coordinator's
measurement of the browser test. Parent: `81b24e2580273b59a4928d8c7d0cd2ff0042c025`. **No runtime behavior changes.**
The only change in the backend is a comment. The runs used clean scratch copies (`git archive` of the parent, and the
same with the changed files), one heavy job at a time, on one laptop (Apple M5, mains power), Node 24.14.0,
Playwright 1.63.0.

## What changed

| Item | Change |
|---|---|
| R19 to R21 | Recorded as DEF-15, DEF-16 and DEF-17 (all Low, open) in `docs/defects.md`, `README.md` §7 and `docs/gap-audit.md` §11. Not fixed, no test |
| R19 | `docs/specs/concurrency.md` names the exception to "the status and the output are from the same version" |
| R22 | 10 is the batch size (`yield_per`), not a fixed number of rows for each round trip. Corrected in the comment in `backend/app/storage.py`, in `docs/gap-audit.md` and in `../w07-2026-12-26/review-fix-3/README.md`. That README keeps its measurements, names their text, and has the plain-text example as a separate workload |
| Browser test | `frontend/tests/browser/switch.spec.ts`, "fifteen cases with long labels": the rule "> 100" reads the layout width (`offsetWidth`). The limit and every other check are the same |
| Audit | The W07 row in `docs/gap-audit.md` §11 said "Re-review by Codex pending". It now has the third re-check and the merge |

## DEF-15 is also in the run page (`def15/`)

R19 is about the run list. The run page (`GET /api/runs/{id}`) uses the same two reads, so I tested it too.
`repair_race.py` repairs the document and ends the run between the two reads, on SQLite and on PostgreSQL:

| Commit | Run list | Run page |
|---|---|---|
| `b9b2fb6` (second fix) | old status `running`, damage message | **new status `success`, old damage message** |
| `30a592a` (third fix) and `81b24e2` | **new status `success`, old damage message** | **new status `success`, old damage message** |

The next read is correct in each case. Thus the fault is new in `30a592a` for the list only. Commits before `b9b2fb6`
were not tested. `docs/defects.md` has both parts in DEF-15.

## The browser test (`browser/`)

**Cause.** The import of a workflow starts a zoom of the canvas (`fitView`, 250 ms). `getBoundingClientRect` gives the
width on the screen, that is, the layout width multiplied by the zoom. `zoom_probe.py` reads both in each frame
(`zoom_probe.txt`):

| Moment, window 1440 × 1000 | Zoom | Rectangle of the narrowest label | Layout width |
|---|---|---|---|
| Before the zoom | 1.0000 | 166.3 px | 166 px |
| In the zoom | 0.7326 | 121.9 px | 166 px |
| After the zoom | 0.6234 | 103.7 px | 166 px |

After the zoom, the old rule has a margin of only 3.7 px on this Mac. The final zoom depends on the window: the
rectangle is 84.2 px wide in a window 900 high, and 142.9 px in a window 1400 high. The layout width stays 166 px.

**Proof with the real test** (`check_width.py`, `check_width.txt`). Each row runs the one test in a scratch copy:

| Row | Old rule | New rule |
|---|---|---|
| The test as it is (M00 for the new rule) | pass | pass |
| Measured after the zoom | pass | pass |
| Measured after the zoom, window 900 high | **fails**, 85.1 | pass |
| Measured after the zoom, text about 6% narrower (font size 9.4 px in place of 10 px) | **fails**, 99.3 | pass |

So the old rule depends on the zoom, and the new rule does not. The last row stands for another system font.

**Mutants.** CSS that makes the labels narrow fails the new rule, each time at the "> 100" line and for no other reason:

| Mutant in `frontend/app/globals.css` (`.port-label.route`) | Result |
|---|---|
| M01: `max-width: 60px` | killed, received 60 |
| M02: `max-width: 100px` (exactly the limit) | killed, received 100 |
| M03: `max-width: 40%` | killed, received 84 |

The script counts a row only when exactly one test ran, and it puts each changed file back.

## Gates

| Gate | Result | File |
|---|---|---|
| `switch.spec.ts`, ten complete runs one after the other | 10 of 10 runs, 16 passed in each | `browser/ten_times.txt` |
| All browser tests, once | 68 passed | `frontend/browser.txt` |
| Frontend unit tests | 132 passed | `frontend/unit.txt` |
| Typecheck, lint, build | pass | `frontend/typecheck.txt`, `lint.txt`, `build.txt` |
| ruff check, ruff format, mypy, README claims | pass | `backend/static.txt` |
| The backend change is a comment only | the syntax trees are equal | `backend/comment_only.txt` |
| Backend suite with PostgreSQL, `PYTHONHASHSEED` 0 | 2,694 passed, 3 xfailed | `backend/suite-0.txt` |
| Per-case comparison with the saved seed 0 of `30a592a` | 2,697 cases, the same outcome in each; none added, none removed | `backend/compare.txt` |

## Not claimed

- **DEF-15, DEF-16 and DEF-17 are open.** No test shows them as expected failures yet.
- The CI failure (width 97.8) was not reproduced on a Linux runner. The probes show the cause on this Mac. The layout
  width of the labels on the CI runner was not measured.
- The new rule does not check how large a label is on the screen. In a small window, or with many cases, the zoom can
  make the labels small.
- The other checks of this test still use the rectangles on the screen (no overlap of labels and handles). All the
  rectangles come from one read, so they have the same zoom.
- The plain-text timing is from the review record. It was not measured again here.
- The backend suite started twice. I stopped the first start at 8%, because the scratch copy was not a Git repository
  and some tests need one. The result above is the second, complete run, on a new database.
- Not run, because no runtime code changed: the backend suite at seeds 1–4, the storage checks,
  `request_enforcement`, the deployed scenario gate and the npm audit gate.
