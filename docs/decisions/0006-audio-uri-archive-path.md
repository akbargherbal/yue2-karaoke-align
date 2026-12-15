# 0006 — `audio_uri` keeps the archive path, not the tar member

Status: **accepted** · date 2026-12-15
Supersedes: none

## Context

The enriched pickle's `audio_uri` column holds
`gs://…/five_stars/v1/audio/<Maqam>/<track_id>.mp3`. No object exists at that
path: the 177 MP3s live inside four tar archives, `v1/audio/<Maqam>.tar`, at
member `audio/<Maqam>/<track_id>.mp3`. `gcloud storage cp` reads a member
directly from
`gs://…/v1/audio/<Maqam>.tar#audio/<Maqam>/<track_id>.mp3`, so the column is
one string away from usable.

## Decision

Keep `audio_uri` as the archive-relative path. Do not rewrite it to the `#`
tar-member form.

## Consequences

- The column was agreed with the downstream agent and appears in
  `/content/final_dataset_form.txt`. Rewriting a shipped column value late is a
  silent break for code that already reads it.
- The value stays one MP3 per row, and its maqam prefix names the archive that
  holds it.
- `scripts/five_stars_pipeline.py` resolves the file both ways
  (`resolve_source_audio`: unpacked local file first, tar member as fallback).
- Consumers need one rule: `audio_uri` is archive-relative. To read one track
  without unpacking:
  `gcloud storage cp "gs://…/v1/audio/Ajam.tar#audio/Ajam/<track_id>.mp3" /tmp/track.mp3`
- If a future export ever stores one MP3 per object, that is a new column
  (`audio_object_uri`) and a new record, not an edit to this one.

## Evidence

- [`results/five-stars-enrichment.md`](../../results/five-stars-enrichment.md),
  workstream 7 export notes.
- `resolve_source_audio` in
  [`scripts/five_stars_pipeline.py`](../../scripts/five_stars_pipeline.py).
