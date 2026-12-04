# Relay: rules for coding sessions

This file is loaded by every Claude Code session in this repository. The repository is public:
keep this file free of personal data, keys and local paths.

## What Relay is

A local-first platform for building and running AI-agent workflows on a canvas (React + React
Flow, FastAPI, LangGraph, SQLAlchemy on SQLite or PostgreSQL, Ollama). The current plan is the
29 handoff cards in `docs/tasks/` (order and status: `docs/tasks/README.md` and
`docs/gap-audit.md` §11). Open defects: `docs/defects.md`.

## Roles

| Role | Job |
|---|---|
| Coordinator session | Chooses the next card, writes its prompt, verifies the implementer's work and the evidence, checks CI, prepares the PR. Start a new one with `docs/tasks/coordinator-handoff.md` when a coordinator chat gets long |
| Implementer session | Does **one card** (`docs/tasks/NN-*.md`), from the card's prompt. One card for each session |
| Reviewer (optional) | A fresh session or `/code-review` on the diff before the commit; findings are verified, not trusted |

Run one implementer at a time. Parallel suites on one laptop make the timing tests fail for no
real reason, and the cards share files.

## Delivery loop (every change)

1. Read the card, its spec and the cited code first. Do not make a design decision that the
   spec already made. If the spec and the code disagree, stop and ask.
2. Write the tests first. Show that each fails on the parent commit for the reason the card
   states (keep the output as evidence).
3. Implement. Never weaken an existing invariant (I1–I8, `docs/gap-audit.md` §6) or an existing
   test to make a new test pass. If they conflict, stop and ask.
4. Mutants: only in scratch copies (`git archive` of the commit, committed in a throwaway
   repository), with an M00 no-change control, a guard that fails when no test ran, and a check
   that each planned test kills its planned mutant. Do not pass `-p no:logging` (it removes
   `caplog`). Pattern: `evals/results/def01-02-2026-11-27/mutants/mutants.py`.
5. Gates (see Commands): the backend suite at `PYTHONHASHSEED` 0–4; the deployed scenario gate
   when scripts or runtime change; frontend checks when a frontend or API contract file changes;
   `request_enforcement` on PostgreSQL when the write path, storage or approvals change (its
   test-only wrapper `scripts/scenarios/request_review_worker.py` breaks on a new keyword
   argument).
6. Evidence: `evals/results/<item>-<date>/README.md` with the red run, the mutants, every gate
   result and a "Not claimed" section. Report only measured numbers.
7. Docs: update `docs/gap-audit.md` §11; add only verified numbers to `docs/resume-evidence.md`;
   keep the README counts true (`python -m scripts.check_readme_claims` runs in CI). Remove a
   defect's `xfail` marker only in the commit that fixes it.
8. Give the exact `git add` (explicit paths) and `git commit` commands, each in its own bash
   block. **No `Co-Authored-By` line.** The user commits and pushes; then check the five CI jobs.

## Safety rules

- Ask before any run longer than 5 minutes, any network access, any download, or any API key use.
- PostgreSQL: use a throwaway container on port 55433. Never touch the user's container
  `relay-workflow-foundation-postgres-1` on 55432 (several scripts default to 55432: pass
  `MILESTONE_POSTGRES_URL` / `RELAY_TEST_POSTGRES_URL` explicitly).
- Never touch the user's running Relay or `.data/`. Never commit `.data/credential.key` or
  `.data/kb-service.key`. Use a scratch `DATA_DIR`.
- Never use `git stash`. Never `rm -rf` a variable path. Never edit reviewer or auditor evidence;
  back it up and restore it when you run their probes.
- Do not change source code unless the card asks for it.
- Dependency audits: upgrade to the lowest fixed release. Never `npm audit fix --force`, never
  blanket-ignore a finding. `frontend/audit-exceptions.json` is empty since 2026-12-04; a new
  exception needs a dated review and an expiry. Never call an audit "clean" while findings remain.
- Never repeat test credentials in chat. Cite web sources as links.
- A path that starts with `:` is git pathspec magic: write `./:name`.

## Commands

```bash
# Backend suite, five hash seeds (about 2 minutes each)
for s in 0 1 2 3 4; do PYTHONHASHSEED=$s .venv/bin/python -m pytest backend/tests -q || break; done
# Throwaway PostgreSQL on 55433 (the same image and dev credentials as compose.yaml and CI)
docker run -d --rm --name relay-pg-throwaway -e POSTGRES_DB=relay -e POSTGRES_USER=relay -e POSTGRES_PASSWORD=relay_local -p 127.0.0.1:55433:5432 postgres:17-alpine
# With the PostgreSQL cases
RELAY_TEST_POSTGRES_URL=postgresql+psycopg://relay:relay_local@127.0.0.1:55433/relay .venv/bin/python -m pytest backend/tests -q
# Deployed scenario gate (about 5 minutes)
.venv/bin/python -u -m scripts.check_production_scenarios --all --out <scratch>
# request_enforcement on PostgreSQL (write path, storage, approvals)
MILESTONE_POSTGRES_URL=<throwaway 55433 url> .venv/bin/python -u -m scripts.scenarios.request_enforcement --out <scratch>
# Frontend
(cd frontend && npm test && npm run typecheck && npm run lint && npm run build && npm run test:browser)
(cd frontend && node scripts/audit-gate.mjs)
# README claims
.venv/bin/python -m scripts.check_readme_claims
```

## Known noise

- One backend test aborts a child Python process on purpose
  (`backend/tests/test_onnxruntime_telemetry.py`); macOS shows "Python quit unexpectedly" once
  for each full suite run. It is expected.
- The browser tests print thousands of React Flow "Couldn't create edge" warnings; they exist on
  `main` too (`evals/results/w03-2026-11-27/browser-warnings.txt`).
- GitHub sometimes cancels `native-macos` for runner capacity. That is not a test failure:
  re-run the job with `gh run rerun <run-id> --failed`.

## Replies

Write replies to the user in about 80% ASD-STE100 Simplified Technical English: short sentences,
active voice, one instruction per step, numbered steps, a caution before the step it applies to.
