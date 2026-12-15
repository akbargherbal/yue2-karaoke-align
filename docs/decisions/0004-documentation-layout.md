# 0004 — Split docs by type and keep a live checkpoint

Status: **accepted** · date 2026-12-15
Supersedes: the flat `docs/` folder and the `A1-STATUS.md` checkpoint

## Context

`docs/` held twenty files in one folder: runbooks, plans, reports, one-off
prompts and contracts. Nothing on disk said which was current. Several status
lines were stale, the root README stopped in October, and there was no live
checkpoint even though `AGENTS.md` requires one.

## Decision

Split documents by **job**, not by date:

- `docs/reference/` — explanations and contracts;
- `docs/runbooks/` — procedures that are run now;
- `docs/plans/` — active or proposed work;
- `docs/decisions/` — one settled choice per numbered record;
- `docs/archive/YYYY-MM/` — frozen dated snapshots.

Keep `README.md` (orientation), `PLAN.md` (roadmap), `PROGRESS.md` (live
checkpoint), `CHANGELOG.md` (release history) and `THIRD_PARTY_NOTICES.md`
(legal) at the root. Every current doc gets a dated status line. Every archived
doc gets a freeze banner. The conventions are checked by
`scripts/check_docs.py` (added in workstream 5 of the housekeeping plan); it
checks the links, the status lines and the files named in the notices.

## Consequences

- A reader can tell current from history without opening every file.
- Moving a doc is one `git mv` plus a link pass, not a second copy.
- Old paths change. The move is recorded in git and in the archive index.
- The conventions are enforced by a test, not by memory.

## Evidence

- [Documentation conventions](../CONVENTIONS.md).
- [Documentation map](../README.md).
- [Housekeeping plan](../archive/2026-12/2026-12-15-repo-housekeeping.md).
