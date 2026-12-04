# Relay: rules for AI coding sessions (Claude Code and Codex)

This file is the single source of rules for every AI session in this repository. Codex reads it
directly; `CLAUDE.md` imports it. The repository is public: keep this file free of personal data,
keys and local paths.

## What Relay is

A local-first platform for building and running AI-agent workflows on a canvas (React + React
Flow, FastAPI, LangGraph, SQLAlchemy on SQLite or PostgreSQL, Ollama). The current plan is the
29 handoff cards in `docs/tasks/` (order and status: `docs/tasks/README.md` and
`docs/gap-audit.md` §11). Open defects: `docs/defects.md`.

## Roles

| Role | Tool | Job |
|---|---|---|
| Decision maker | The user | Chooses the direction, answers design questions, commits, pushes and merges |
| Coordinator | Claude Code (one chat, renewed with `docs/tasks/coordinator-handoff.md`) | Chooses the next card, writes the prompts, **reproduces each review finding before acting on it**, records reviews in `docs/reviews/`, prepares the PR, checks CI |
| Implementer | Claude Code (one chat for each card) | Does **one card** (`docs/tasks/NN-*.md`): tests first, the change, mutants, gates, evidence |
| Reviewer | Codex (ChatGPT app, same local repository) | Reviews a **local commit** against its card, this file and the evidence, before the push; tries to break the claims; writes its review and its own probe evidence only (see below) |

Rules between the roles:

- One writer at a time. Only the implementer edits source, tests and docs. The reviewer writes
  only its review file and its own evidence folder.
- **One heavy job at a time on the laptop.** Do not run the suite, the gate, browser tests or
  PostgreSQL checks while another session runs them: parallel runs make the timing tests fail
  for no real reason. The user starts the reviewer only after the implementer is done.
- The roles talk through files in the repository: the card, the evidence README, the review file.
- A finding counts only when it is reproduced. A disagreement is settled by a test or a
  reproduction; if it stays open, the user decides.

## If you are the reviewer (Codex)

1. Review only the commit range you are given (a local commit; it may not be pushed yet). Read
   the card, its spec, the diff and the evidence README in `evals/results/`.
2. Check: the tests fail on the parent for the stated reason; each planned test kills its planned
   mutant; the diff stays inside the card; no invariant (I1–I8) or existing test was weakened;
   the docs and README counts are true; the safety rules below are kept.
3. **Never change the working tree or the git state.** No edits to source, tests or docs; no
   `git checkout`, `switch`, `reset`, `stash`, `commit`, `rebase` or `push`. Run probes and
   mutants in a scratch copy (`git archive <commit>` into a temporary directory), never in place.
4. You may write only: `docs/reviews/<card>-review-<date>.md` (from `docs/reviews/TEMPLATE.md`)
   and `evals/results/<card>-review-<date>/` (your probes and outputs). The implementer and the
   coordinator never edit these files.
5. You can run everything in "Commands", including PostgreSQL on 55433 and the deployed gate.
   Ask the user first for a run longer than 5 minutes. Say what you did not run; do not mark it
   as verified.
6. Each finding needs a severity, a file and line, the steps to reproduce, and the expected and
   actual result. Mark a suspicion that you could not reproduce as "not reproduced".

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
