# DEF-08 independent review evidence

The review covers `33360044146da98db8fb669dd29534f65196f81a..8558b43dd2e04e7def548aea462c2b226d8fa1b5`.
All application calls used temporary SQLite databases and in-process ASGI. The examples use a synthetic marker.
The run submission probes kept the worker off. No provider or network call was needed.

## Results

- [Scope and whitespace](scope.txt) covers the requested range. The saved whitespace check in the submitted evidence used a different command.
- [Fresh tests and saved checks](evidence.txt) compares collection, the moved defect assertion, red failure IDs, the submitted seed summaries and gate hashes. Each replay row checks the exact cases and the planned and additional failures. [Replay output](replay.txt) gives the serial order.
- [Settings on the parent](settings-base.txt) and [settings on HEAD](settings-head.txt) use the same calls. For a 201 the response includes the saved document. For a 422 reflection means the marker was in the error. [Model comparison](comparison.txt) counts generated cases, including repeats. A model refusal alone is expected for many drafts.
- [ASGI parent](bodies-base.txt) and [ASGI HEAD](bodies-head.txt) show request reads, status, stream start and completion. The harness offers one MiB per part unless the case specifies a split or a boundary. An unread part was available to the app. This does not measure transmission on a socket. The event client waits for a heartbeat before delivering its parts, then disconnects. An incomplete stream after disconnect is normal. A raised exception is shown separately.
- [Model-only changes](drift.txt) checks whether changing a single validator also breaks the new tests. These are additional controls and variants, outside the submitted 48.
- [Cost](perf.txt) gives one local sample per row. A fresh process runs each row. The save measurement includes TestClient, parsing, SQLite and response generation. Peak RSS includes input construction and the client. The two numbers are high-water marks before and after the call. Their difference is not an allocation count. The isolated check times an untraced walk of an existing node, then measures extra Python allocations on a separate traced pass. The walk stops at 20 messages, like the route. Results depend on machine and data shape.

## Reproduction

Use an empty temporary directory. Copy this evidence folder there as `out`. Set `REPO` to the repository root and `PY` to the absolute Python executable in a scratch environment with the project dev requirements. This review used Python 3.14.6. Use a local environment with no provider settings. Run the blocks from the temporary directory, in order.

```bash
export ROOT="$PWD" DATA_DIR="$PWD/data" PYTHONDONTWRITEBYTECODE=1
unset DATABASE_URL MILESTONE_POSTGRES_URL RELAY_TEST_POSTGRES_URL PYTHONPATH
mkdir base head refs data
parent=33360044146da98db8fb669dd29534f65196f81a
head_id=8558b43dd2e04e7def548aea462c2b226d8fa1b5
git -C "$REPO" archive "$parent" -- . ':(exclude)evals/results' | tar xf - -C base
git -C "$REPO" archive "$head_id" -- . ':(exclude)evals/results' | tar xf - -C head
git -C "$REPO" archive "$head_id" evals/results/def08-2026-12-29 | tar xf - -C refs
export E="$PWD/refs/evals/results/def08-2026-12-29"
cp -R base red
cp head/backend/tests/test_workflow_save_limits.py red/backend/tests/
for t in base head; do
  (cd "$t" && "$PY" -m pytest backend/tests --collect-only -q -p no:cacheprovider) > "collect-$t.log"
  PYTHONPATH="$ROOT/$t" "$PY" out/settings.py
  PYTHONPATH="$ROOT/$t" "$PY" out/bodies.py
done
(cd head && PYTHONPATH=. "$PY" "$E/limits/full_validation.py") > examples.log
(cd head && PYTHONPATH=. "$PY" "$E/limits/no_limit.py") > inventory.log
(cd head && PYTHONPATH=. "$PY" ../out/compare_models.py)
(cd head && "$PY" -m scripts.check_readme_claims)
```

The red run must exit 1. The HEAD run must exit 0. The driver creates and commits only disposable repositories inside the scratch directory.

```bash
for t in red head; do
  (cd "$t" && "$PY" -m pytest backend/tests/test_workflow_save_limits.py -q -p no:cacheprovider --tb=line --show-capture=no --junitxml="../$t.xml")
  echo "$t $?"
done
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
"$PY" out/drift.py
for case_name in jql keys unfinished rules; do
  for t in base head; do
    PYTHONPATH="$ROOT/$t" "$PY" out/perf.py "$t" "$case_name" save
  done
  PYTHONPATH="$ROOT/head" "$PY" out/perf.py head "$case_name" walk
done
```

The following replay exceeds five minutes. Get approval first. The user approved this review's serial replay.

```bash
"$PY" -u "$E/mutants/mutants.py" "$ROOT/head" "$ROOT/replay" "$PY" > replay.log
"$PY" out/evidence.py --replay
```
