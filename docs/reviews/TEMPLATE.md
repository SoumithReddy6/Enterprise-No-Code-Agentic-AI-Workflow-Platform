# <Card id> review — <YYYY-MM-DD>

Reviewed commits: `<parent>..<head>` (full hash of the head).
Card: `docs/tasks/<NN-name>.md`. Evidence: `evals/results/<item>-<date>/`.
Reviewer: Codex (ChatGPT app, local repository). Coordinator: Claude Code.

## Review (as received)

<!-- The reviewer's text, unchanged. The reviewer fills the sections below. -->

**Verdict:** approve | approve after changes | block

### Findings

| Id | Severity | File:line | Finding |
|---|---|---|---|
| R1 | P1 / P2 / P3 | `path/file.py:123` | One sentence |

Severity: **P1** wrong behavior, data loss, a broken safety rule or a false claim in the docs;
**P2** a real defect with a narrow trigger, or a test that does not prove what it says;
**P3** a small defect, unclear text or missing evidence.

For each finding:

- **Steps to reproduce:** commands or a test, from a clean checkout of the head commit.
- **Expected:** what the card, the spec or the docs say.
- **Actual:** what happened (output excerpt).
- **Reproduced:** yes / not reproduced (a suspicion only).

### What I ran

| Check | Result |
|---|---|
| Backend tests (seeds, PostgreSQL or not) | e.g. 2,204 collected, N passed |
| Frontend `npm test`, typecheck, lint | |
| Not run | Say which checks you did not run, and why |

### Claims checked against the evidence

- Red run on the parent: checked / not checked
- Planned mutants killed by their planned tests: checked / not checked
- README and docs counts: checked / not checked

## Recorded after the review

<!-- The coordinator fills this part. -->

| Id | Reproduced by the coordinator | Action |
|---|---|---|
| R1 | yes / no (reason) | fixed in `<hash>` / not a defect (reason) / new card |

Hosted CI on the final commit: run `<id>`, <n> of 5.
