# W04 independent re-check — 2026-12-04

Range: `d78866e9214b6fa4fd7fe0ee08577ac955e0b988..6f8e9648486e627c46b383ffa7b892e1dd633f00`.
Report: `docs/reviews/w04-recheck-2026-12-04.md`.

R1 and R2 are fixed. R3 is one stale conclusion sentence in `docs/gap-audit.md:54`.

## Fresh results

- `parent-guards.txt`: five failures, two passes when the new guards target the old runner.
- `head-guards.txt`: all seven implementer guard tests pass with the fixed runner.
- `guard-parent/guard-results.json`: 13 earlier-probe observations over the parent.
- `guard-head/guard-results.json`: 17 fixed-runner observations, including all original guard cases, explicit refusals of R2 failures, and preservation of the planned PostgreSQL failure.
- `pg-integrity-real/result.json`: the real business row passes, but an unused scratch source changes after the checker freezes its hashes. The child exits 1 and reports failed source integrity. The fixed oracle refuses it. Measured check: 33.379 s. The probe asserts every condition.
- `postgres-lifecycle.json`: a new disposable PostgreSQL on 55433, cached image with no pull, stopped after the probe. The user's PostgreSQL on 55432 is not accessed.
- `readme-claims.txt`: claims checker passes.
- `saved-evidence-audit.json`: saved M00/M01/M02 outcomes and PostgreSQL hash audit. Only M02's exact planned `repeat.py` edit differs from the archived head.
- `preservation.json`: original checkout status and scratch-source preservation.

## Reproduction and adaptations

`scratch.json` records archive paths and exact commits. Guard tests ran from the archived `head/evals/results/w04-2026-12-04/mutants/guards` with `W04_RUNNER` selecting the parent or head runner and the original checkout virtualenv Python. No network is used by those tests.

`probe_guards_parent.py` is the earlier probe unchanged. `probe_guards_head.py` catches the newly expected refusals instead of treating the formerly broken return as normal. Both act on copied runners and tiny throwaway repositories; oracle children are fakes in these cheap guard probes.

`probe_pg_integrity_fixed.py` runs the real PostgreSQL storage checker through the fixed `pg()`. It changes only the observation of the new expected refusal, adding assertions and recording its message. `integrity-probe-adaptation.diff` shows that adaptation. Product/checker/oracle code is not mocked or edited. The unused source marker exists only in the archive and is removed in `finally`.

The source checkout's virtualenv was used; no dependencies were installed. One initial supervisor invocation with system Python lacked PyYAML and stopped before any container or probe started. It was rerun with the repository virtualenv. Local loopback permission was already granted earlier in this chat. No run exceeded five minutes. No external request, download, API key or user Relay data was used.

## Not claimed

No new full M00/M01/M02 campaigns, full backend or frontend gates, browser execution, hosted CI, hosted mutant branches or CI timings. The re-check closes only local findings R1/R2, with R3 still needing the documentation correction. It does not mark W04 complete or modify any earlier review/evidence file.
