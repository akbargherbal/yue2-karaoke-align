# Five Stars dataset enrichment — result report

Status: **in progress** · last reviewed 2026-12-15

Live plan: [`docs/plans/2026-12-15-five-stars-enrichment.md`](../docs/plans/2026-12-15-five-stars-enrichment.md).

## Workstream 1 — assets fetched and verified (2026-12-15)

Checkpoint: `enrich-assets-done`. Script:
[`scripts/five_stars_pipeline.py`](../scripts/five_stars_pipeline.py).

Local scratch root: `/content/five_stars_assets/` (not committed). Source prefix:
`gs://akbar-december-2024-backup/arabmaqamrock/datasets/five_stars/v1/`.
Derived root created under `.../v1/derived/`:

- `scratch_stems_delete_after_alignment/README.txt` — exact disposable-stems note;
- `manifests/stems.jsonl` — 177 rows, all `pending`;
- `manifests/a1.jsonl` — 177 rows, all `pending`.

| Asset | Size (bytes) | SHA-256 |
|---|---|---|
| `audio/Ajam.tar` | 258,078,720 | `30da57d93dca2965272337270734cd0590b4911f1f592707e99883ae3a241e04` |
| `audio/Hijaz.tar` | 290,426,880 | `aed6a0cc5614cf650748eb933c0c2793371abfc76106d3328e69a8471b099648` |
| `audio/Kurd.tar` | 251,269,120 | `86b2d2e2d51969a02a4f727c1d28fb5cb9403eb5308bea94b38acc6dc1a778d6` |
| `audio/Nahawand.tar` | 242,421,760 | `d8980199256d5cdd788257326537bdf14b0bd1fde29ee214fca8b892fd32e0b3` |
| `audio/SHA256SUMS` | 313 | `bb771a2613e8111e5f87d4eb1fd60cfcb70c9ff4044a6206be231715a08d0a2c` |
| `transcripts.zip` | 15,566,832 | `f97a90b1c7e756bd3b2aee076deb7c5cc8efe94958bf593e7c070425e6d176aa` |
| `corpus/manifest.jsonl` | 170,827 | `648f5dcbd4ee8b84827bda47d0609aa146bdab41351cd0e3437b7249ce683401` |

Verification results:

- Four audio tars match `audio/SHA256SUMS`; unpacked layout is
  `audio/<Maqam>/<track_id>.mp3`.
- 177/177 MP3 files match the manifest byte size and SHA-256; total
  1,042,048,992 bytes.
- 177 transcript folders exist. All 177 `meta.json` files have
  `status: ok`; `transcribe_manifest.json` reports `n_ok: 177` and
  `n_failed: 0` (three reused rows are marked `skipped` but have `meta.json`
  `status: ok`). All source hashes match the manifest and all durations match
  exactly.
- 177/177 `score.abc` files are byte-identical to the pickle's `ABC_SCORE`.
- All nine timing sidecars (`downbeat.lab`, `beat.lab`, `chord.lab`,
  `structure.lab`, `key.lab`, `melody_vocal.lab`,
  `melody_instrumental.lab`, `melody_full.lab`, `rhythm_events.lab`) are
  present and non-empty for every track: 1,593/1,593 files.

The original `/content/177_abc_lyrics_dataset.pkl` was not modified. Next:
workstream 2, symbolic metadata enrichment.
