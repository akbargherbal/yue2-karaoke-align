# 0001 — Use forced alignment, not ASR alignment, for Track A

Status: **accepted** · date 2026-10-15
Supersedes: the earlier WhisperX-based attempt (not a written record)

## Context

The first attempt used WhisperX on the rendered songs. It invented or looped
words on music and silence. That is a known failure of the ASR family on sung
audio, not a failure of alignment in general.

The lyrics are already known. An aligner does not need to recognise words; it
needs to place known words on the audio. A forced aligner walks the known text
once and cannot invent a new word.

## Decision

Track A uses a **forced** CTC aligner with the known diacritized lyrics. It does
not use WhisperX, stable-ts, or any other ASR-first path.

## Consequences

- The pipeline needs a vocal stem (Demucs) and a CTC acoustic model.
- A0a passed on the Suno proxy; B2 passed on 8 real YuE2 renders.
- The result is validated at word level, not against gold human timings.
- The aligner can still stretch a line when the singer repeats it more often
  than the sheet lists it. That is handled by the repeat gate, not by ASR.

## Evidence

- [ROUTE-A](../reference/ROUTE-A.md) — why the ASR failure was not conclusive.
- [A0-RUNBOOK](../runbooks/A0-RUNBOOK.md) — the one-track trial.
- [A0-FINDINGS](../../results/A0-FINDINGS.md) — 120/120 words, monotone.
- [BENCH-FINDINGS](../../results/BENCH-FINDINGS.md) — 8 real YuE2 renders.
