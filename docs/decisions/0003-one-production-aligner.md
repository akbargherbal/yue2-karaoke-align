# 0003 — Use the base Arabic XLSR mirror as the production aligner

Status: **accepted** · date 2026-10-15
Supersedes: the first B2 pick of the Quran fine-tune (see Evidence)

## Context

B2 ran six CTC models on 8 real YuE2 renders. Three survived the silent-intro
test. The two best were the same lineage: the Quran model is a fine-tune of the
base Arabic model. A first verdict picked the Quran model on a cost tie-break.

A two-song duel of the self-hosted mirrors then put word 0 exactly one CTC frame
apart. Every tie-break axis flipped between runs. That is a real accuracy tie,
not a reason to prefer either model.

## Decision

Use **`akbargherbal/wav2vec2-large-xlsr-53-arabic`** (the base mirror) as the
production aligner, at the revision pinned in `bench/models.lock`. Keep the
Quran fine-tune as a spare. Do not use MMS-1b, the Egyptian model or the phoneme
model for this task.

## Consequences

- The model is self-hosted and revision-pinned, so a run is reproducible.
- The choice is a cost tie, not a gold-anchor accuracy decision. Gold anchors
  remain the honest gap.
- Any later change needs a new benchmark and a new record.

## Evidence

- [BENCH-FINDINGS](../../results/BENCH-FINDINGS.md) — six-model sweep and the
  addendum that changes the pick.
- [BENCH-PLAN](../plans/BENCH-PLAN.md) — metrics and decision rule.
- [`bench/models.lock`](../../bench/models.lock) — the pinned revision.
