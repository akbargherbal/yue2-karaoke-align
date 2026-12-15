# 0002 — Cache two stems, content-addressed, once

Status: **accepted** · date 2026-10-28
Supersedes: none

## Context

The alignment pipeline needs the vocal stem. Demucs is the slowest CPU step and
costs GPU time. The Elissa / Fadl Shaker corpus has 214 in-scope tracks, and the
same audio is reused by alignment, audit and later dataset work.

## Decision

Separate **once per source audio** into exactly two stems:

- `vocals.flac` — Demucs `vocals`;
- `instrumental.flac` — Demucs `no_vocals`.

Store them in a private GCS cache keyed by the **sha256 of the source object**,
not by filename. The layout is `STEMS/htdemucs/v1/<sha256>/`. Four stems are
deferred; if they are ever needed they get a new namespace, never a rewrite of
`v1`.

## Consequences

- A track is never separated twice if its source bytes are unchanged.
- The cache is a derivative of copyrighted audio, so it stays private.
- The manifest is the resume authority; a missing object can be rebuilt from the
  source.
- Four-stem work will need a new contract and a new prefix.

## Evidence

- [STEM-CACHE contract](../reference/STEM-CACHE.md) — layout, manifest, writes.
- [STEM-BATCH-RUNBOOK](../runbooks/STEM-BATCH-RUNBOOK.md) — the one-time pass.
- [STEM-RUN-2026-10-28](../../results/STEM-RUN-2026-10-28.md) — 214/214 ok.
