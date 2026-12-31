# DEF-08 re-check evidence

The starting source is `8558b43dd2e04e7def548aea462c2b226d8fa1b5`. The review record is `ff23502c131d6e6b0f0cf3a64ae6657532f4ba69`. The fix is `42e922f109303f19e047077eb22caa62f59bd901`. [Scope](scope.txt) includes both commits and the combined whitespace check. [Static results](static.txt) came from HEAD.

## Read the results

- [Checks](checks.txt) compares fresh collection and red and green JUnit with the saved failure IDs. It also checks the submitted seed logs, gate hashes, request checks and mutation plans. A change in additional failures counts the old case IDs whose outcomes differ. Only the ten marked mutants are expected to have edited replacements.
- [Planned cases](selected.txt) gives the serial replay. Both controls ran all 152 cases. Each mutant ran its own planned IDs. [M22](message.txt) adds three full rows. The direct checks use a synthetic marker. [Field rule](drift.txt) repeats the two model changes and a control with the earlier reviewer probe.
- [Previous settings probe](settings.txt), [model comparison](compare_models.txt) and [request traces](bodies.txt) match the corresponding submitted reviewer-probe outputs after stripping spaces at line ends. [Additional numeric cases](numbers.txt) compare each upper bound, including incomplete drafts. A model may refuse the draft on other grounds.
- [Stream schedules](streams.txt) reports status codes recorded by the transport, receive calls and any exception. Position 3 is Relay's normal order. Each position uses three repeats, three delivery times, two lengths and two transport timings. An empty status tuple means that the stream stopped while the transport was waiting to record the first send. The extra middleware fixtures run only in the probe. YieldStart waits one scheduling turn before forwarding the start message. Pass uses Starlette BaseHTTPMiddleware. The fixture captures error types from the request journal.
- [Small parent](base-small.txt) and [small fix](head-small.txt) give the POST status, then the PUT status and equality after reloading each accepted workflow. [Large parent](base-large.txt) and [large fix](head-large.txt) compare a compact GET document plus the current timestamp with the original minimal fields plus the current timestamp. All requests use temporary SQLite files and in-process ASGI.

## Reproduction

Use Python 3.14.6 with the project dev dependencies. Start in an empty temporary directory with a copy of this folder as `out`. Set `REPO` to the repository root and `PY` to an absolute scratch Python executable. Run one job at a time. Use no provider settings. The only repositories that the drivers initialize and commit are disposable copies in the temporary directory.

```bash
export ROOT="$PWD" DATA_DIR="$PWD/data" PYTHONDONTWRITEBYTECODE=1
unset PYTHONPATH DATABASE_URL RELAY_TEST_POSTGRES_URL MILESTONE_POSTGRES_URL
mkdir base head clean refs data
parent=8558b43dd2e04e7def548aea462c2b226d8fa1b5
fix=42e922f109303f19e047077eb22caa62f59bd901
git -C "$REPO" archive "$parent" -- . ':(exclude)evals/results' | tar xf - -C base
git -C "$REPO" archive "$fix" -- . ':(exclude)evals/results' | tar xf - -C head
git -C "$REPO" archive "$fix" evals/results/def08-2026-12-29 evals/results/def08-review-2026-12-30 | tar xf - -C refs
export E="$ROOT/refs/evals/results/def08-2026-12-29/review-fix"
export O="$ROOT/refs/evals/results/def08-review-2026-12-30"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
cp -R head/. clean/
cp -R base red
cp head/backend/tests/test_workflow_save_limits.py red/backend/tests/
for t in red head; do
  (cd "$t" && "$PY" -m pytest backend/tests/test_workflow_save_limits.py -q -p no:cacheprovider --tb=line --show-capture=no --junitxml="../$t.xml")
  echo "$t $?"
done
for t in base head; do
  (cd "$t" && "$PY" -m pytest backend/tests --collect-only -q -p no:cacheprovider) > "collect-$t.log"
  PYTHONPATH="$ROOT/$t" "$PY" out/roundtrip.py small
  PYTHONPATH="$ROOT/$t" "$PY" out/roundtrip.py large
done
(cd head && "$PY" -m scripts.check_readme_claims)
(cd head && "$PY" -m ruff format --check backend/app && "$PY" -m ruff check backend/app && "$PY" -m mypy)
for p in settings bodies compare_models; do
  (cd head && PYTHONPATH=. "$PY" "$O/$p.py") | sed 's/[[:blank:]]*$//' > "$p.log"
  cmp "$p.log" "out/$p.txt"
done
(cd head && PYTHONPATH=. "$PY" ../out/streams.py && PYTHONPATH=. "$PY" ../out/number_limits.py)
```

The parent test command should exit 1 and HEAD should exit 0. The targeted replay uses the original driver and checks explicit IDs. It stops starting rows after 255 seconds. Each of the following checks is separate.

```bash
"$PY" -u out/targeted.py
"$PY" out/verify.py selected
"$PY" -u out/check_m22.py
sed 's/== 131/== 152/g; s|str(base / "head")|str(base / "clean")|' "$O/drift.py" > drift.py
"$PY" -u drift.py
```
