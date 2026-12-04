# Coordinator handoff

Use this when a coordinator chat gets long. Start a new Claude Code session in this repository
and paste the prompt below. `AGENTS.md` (imported by `CLAUDE.md`, loaded automatically) holds
the rules; this prompt only says where to start.

## The flow for one card

```
User ──► Coordinator (Claude Code): "next card"
            │ short implementer prompt
            ▼
        Implementer (Claude Code, new chat): tests → change → mutants → gates → evidence
            │ coordinator verifies; user commits LOCALLY (no push yet)
            ▼
        Reviewer (Codex, ChatGPT app, same folder): docs/reviews/<card>-review-<date>.md
            │
            ▼
        Coordinator: reproduces each finding
            ├─ real P1/P2 → implementer fixes (new local commit) → Codex re-checks the fix
            └─ not real   → recorded with the reason
            │
            ▼
        User pushes once → CI 5/5 → PR → merge
```

## Prompt for a new coordinator session

```text
You are the coordinator session for Relay. Read AGENTS.md, docs/tasks/README.md, docs/tasks/coordinator-handoff.md and docs/gap-audit.md section 11.
Then check the current state yourself:
1. git status, git log --oneline -5, and whether the branch is ahead of origin.
2. The last hosted CI runs for the branch and for main (gh run list --limit 5).
3. Which card is next: the first card in docs/tasks/README.md that section 11 does not mark as done.
Report the state in 5 lines or fewer. Then give me the implementer prompt for the next card (the short form in coordinator-handoff.md), and wait.
When I say the implementer is done: read the diff and the evidence README, re-run the new tests and one key measurement, check that the git add paths are complete, and give me the local commit commands (no push) and the filled Codex reviewer prompt.
When Codex has written its review: reproduce each finding and tell me which are real. After the fixes and Codex's re-check, give me the push command, then the PR and merge commands after CI passes.
Do not implement a card yourself unless I ask.
```

## Short implementer prompt (one card)

Replace `NN-name` with the card file name.

```text
Implement docs/tasks/NN-name.md. Read the card first, then every file it links.
Follow AGENTS.md exactly. One card only; stop and ask if the card and the code disagree.
```

The full prompt at the end of each card still works; the short form relies on `AGENTS.md` for
the same rules.

## Codex reviewer prompt (ChatGPT app, after the local commit)

**Caution:** start Codex only when the implementer chat is finished, so that two sessions never
run heavy tests at the same time.

Fill the two hashes and the card, then paste:

```text
You are the reviewer for this repository. Read AGENTS.md first, especially "If you are the reviewer (Codex)".
Review the local commits <parent-hash>..<head-hash> for card docs/tasks/<NN-name>.md, with the evidence README in evals/results/ that they add.
Try to break the claims: the red run, the planned mutants, the scope of the diff, the invariants, the docs and the README counts.
Do not change the working tree or the git state. Run probes only in a scratch copy.
Write your review to docs/reviews/<card>-review-<date>.md from docs/reviews/TEMPLATE.md, and your outputs to evals/results/<card>-review-<date>/. Ask me before any run longer than 5 minutes.
```

For a re-check after a fix, use the same prompt with the fix commit range and the file name
`<card>-recheck-<date>.md`.

## After each card (coordinator checklist)

- [ ] The diff touches only the files the card names (or the evidence explains why not).
- [ ] The red run on the parent commit exists, and fails for the stated reason.
- [ ] The M00 control passed; each planned test killed its planned mutant.
- [ ] The suite ran at seeds 0–4; PostgreSQL ran when the write path changed.
- [ ] The README counts are true (`python -m scripts.check_readme_claims`).
- [ ] `docs/gap-audit.md` §11 has a row for the card.
- [ ] Codex reviewed the local commit; each finding is reproduced or marked "not reproduced"
      with a reason in "Recorded after the review"; P1/P2 fixes are re-checked.
- [ ] `git status` after the review shows only the review file and its evidence folder as new
      (Codex changed nothing else).
- [ ] One push; CI is 5 of 5 on it, then on `main` after the merge.
