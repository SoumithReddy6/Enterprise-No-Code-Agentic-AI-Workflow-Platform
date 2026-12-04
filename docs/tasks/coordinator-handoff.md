# Coordinator handoff

Use this when a coordinator chat gets long. Start a new Claude Code session in this repository
and paste the prompt below. `CLAUDE.md` (loaded automatically) holds the rules; this prompt only
says where to start.

## Prompt for a new coordinator session

```text
You are the coordinator session for Relay. Read CLAUDE.md, docs/tasks/README.md and docs/gap-audit.md section 11.
Then check the current state yourself:
1. git status, git log --oneline -5, and whether the branch is ahead of origin.
2. The last hosted CI runs for the branch and for main (gh run list --limit 5).
3. Which card is next: the first card in docs/tasks/README.md that section 11 does not mark as done.
Report the state in 5 lines or fewer. Then give me the implementer prompt for the next card (the short form below), and wait.
When I say an implementer session is done, verify its work: read the diff and the evidence README, re-run the new tests and one key measurement, check that the git add paths are complete, then give me the commit, push and PR commands, and check CI.
Do not implement a card yourself unless I ask.
```

## Short implementer prompt (one card)

Replace `NN-name` with the card file name.

```text
Implement docs/tasks/NN-name.md. Read the card first, then every file it links.
Follow CLAUDE.md exactly. One card only; stop and ask if the card and the code disagree.
```

The full prompt at the end of each card still works; the short form relies on `CLAUDE.md` for
the same rules.

## After each card (coordinator checklist)

- [ ] The diff touches only the files the card names (or the evidence explains why not).
- [ ] The red run on the parent commit exists, and fails for the stated reason.
- [ ] The M00 control passed; each planned test killed its planned mutant.
- [ ] The suite ran at seeds 0–4; PostgreSQL ran when the write path changed.
- [ ] The README counts are true (`python -m scripts.check_readme_claims`).
- [ ] `docs/gap-audit.md` §11 has a row for the card.
- [ ] CI is 5 of 5 on the pushed commit, then on `main` after the merge.
