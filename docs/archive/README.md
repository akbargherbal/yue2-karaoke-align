# Archive

Status: **active** index · last reviewed 2026-12-15

These files are frozen records. They are useful for the history of a decision
or a run, but they are **not current instructions**. Do not update the prose or
the numbers; if something changes, write a new document and link it here.

The freeze banners are added per file. This index says what each one was and
what replaced it.

| Snapshot | Original date | What it was | Read instead |
|---|---|---|---|
| [A1-STATUS.md](2026-10/A1-STATUS.md) | 2026-10-28 | live checkpoint for the A1 corpus work | [PROGRESS.md](../../PROGRESS.md) |
| [A1-READY-RUN.md](2026-10/A1-READY-RUN.md) | 2026-10-28 | run log for staging the 10 `ready` tracks and switching to GPU | [A1-RUNBOOK.md](../runbooks/A1-RUNBOOK.md) |
| [A1-COHORTS.md](2026-10/A1-COHORTS.md) | 2026-10-28 | dispositions for the 236-track inventory | `index/lyrics/readiness.csv` and [PROGRESS.md](../../PROGRESS.md) |
| [COLAB-SESSION-PROMPT.md](2026-10/COLAB-SESSION-PROMPT.md) | 2026-10-28 | one-time prompt for the Colab Demucs run | [STEM-BATCH-RUNBOOK.md](../runbooks/STEM-BATCH-RUNBOOK.md) |
| [COLAB_HANDOFF_PROMPT.md](2026-10/COLAB_HANDOFF_PROMPT.md) | 2026-10-15 | one-time handoff for the model benchmark | [BENCH-PLAN.md](../plans/BENCH-PLAN.md) |
| [COLAB_DUEL_PROMPT.md](2026-10/COLAB_DUEL_PROMPT.md) | 2026-10-15 | one-time prompt for the two-model duel | [BENCH-FINDINGS.md](../../results/BENCH-FINDINGS.md) |
| [VIEWER-UI-PLAN.md](2026-11/VIEWER-UI-PLAN.md) | 2026-11-27 | design brief and shipped result for the viewer redesign | [SCORE-PLAYER.md](../reference/SCORE-PLAYER.md) |
| [2026-12-15-repo-housekeeping.md](2026-12/2026-12-15-repo-housekeeping.md) | 2026-12-15 | completed docs and git housekeeping plan | [decision 0004](../decisions/0004-documentation-layout.md) and the [`v0.2.0` release](https://github.com/akbargherbal/yue2-karaoke-align/releases/tag/v0.2.0) |

The stem run report is not in this folder. It is evidence, so it lives at
[`results/STEM-RUN-2026-10-28.md`](../../results/STEM-RUN-2026-10-28.md).

## Why keep these?

- **The status files** show what was known and what was uncertain at the time.
- **The Colab prompts** are the exact instructions that produced the stem cache
  and the benchmark. They are not reusable as-is because their state is old.
- **The viewer brief** holds the acceptance criteria that the shipped viewer was
  checked against.
