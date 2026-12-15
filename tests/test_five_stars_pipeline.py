"""Tests for the Five Stars enrichment bootstrap/verification script.

Tiny temporary fixtures only: no network, no models, no real audio.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import pickle
import sys
import tarfile
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import five_stars_pipeline as fsp  # noqa: E402


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_fixture(root: Path) -> dict:
    """Create a tiny two-track asset tree plus source archives."""
    root.mkdir(parents=True, exist_ok=True)
    rows = []
    tracks = [
        {
            "track_id": "track-ajam",
            "maqam": "Ajam",
            "audio": b"fake-mp3-ajam-bytes",
            "abc": "X:1\nK:Fm\nA2|\n",
            "duration_s": 12.5,
        },
        {
            "track_id": "track-hijaz",
            "maqam": "Hijaz",
            "audio": b"fake-mp3-hijaz-bytes-longer",
            "abc": "X:1\nK:Dm\nB2|\n",
            "duration_s": 20.25,
        },
    ]
    audio_dir = root / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    tars_by_maqam: dict[str, list[dict]] = {m: [] for m in fsp.MAQAMS}
    for t in tracks:
        tars_by_maqam[t["maqam"]].append(t)
        rows.append({
            "track_id": t["track_id"],
            "maqam": t["maqam"],
            "audio_path": f"audio/{t['maqam']}/{t['track_id']}.mp3",
            "audio_sha256": _sha(t["audio"]),
            "duration_s": t["duration_s"],
            "bytes": len(t["audio"]),
        })
    sums_lines = []
    for maqam in fsp.MAQAMS:
        tar_path = audio_dir / f"{maqam}.tar"
        with tarfile.open(tar_path, "w") as tf:
            for t in tars_by_maqam[maqam]:
                name = f"audio/{maqam}/{t['track_id']}.mp3"
                info = tarfile.TarInfo(name)
                info.size = len(t["audio"])
                tf.addfile(info, io.BytesIO(t["audio"]))
        sums_lines.append(
            f"{_sha(tar_path.read_bytes())}  ./{maqam}.tar"
        )
    (audio_dir / "SHA256SUMS").write_text(
        "\n".join(sums_lines) + "\n", encoding="utf-8"
    )
    corpus = root / "corpus"
    corpus.mkdir(parents=True, exist_ok=True)
    (corpus / "manifest.jsonl").write_text(
        "\n".join(json.dumps(r, sort_keys=True) for r in rows) + "\n",
        encoding="utf-8",
    )

    zip_path = root / "transcripts.zip"
    tm_tracks = []
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("transcripts/_driver.log", "log\n")
        for t in tracks:
            tid = t["track_id"]
            base = f"transcripts/{tid}"
            zf.writestr(f"{base}/score.abc", t["abc"])
            meta = {
                "status": "ok",
                "source_wav_sha256": _sha(t["audio"]),
                "duration_s": t["duration_s"],
            }
            zf.writestr(f"{base}/meta.json", json.dumps(meta))
            dur = t["duration_s"]
            sidecar_text = {
                "key.lab": f"0.0\t{dur}\tD:minor\n",
                "beat.lab": "0.0\t1\t4\t4\n1.0\t2\t4\t4\n",
                "downbeat.lab": "0.0\n4.0\n",
                "chord.lab": f"0.0\t{min(5.0, dur)}\tD:min\n",
                "structure.lab": f"0.0\t{dur}\tintro\n",
                "melody_vocal.lab": "0.5\t1.0\t60\n",
                "melody_instrumental.lab": "1.0\t1.5\t62\n",
                "melody_full.lab": "0.5\t1.0\t60\t0\n",
                "rhythm_events.lab": (
                    '0.0\t{"meter": [4, 4], "eighth_position": 0}\n'
                ),
            }
            for sidecar in fsp.REQUIRED_SIDECARS:
                zf.writestr(f"{base}/{sidecar}", sidecar_text[sidecar])
            tm_tracks.append({
                "stem": tid,
                "source_wav_sha256": _sha(t["audio"]),
                "status": "ok",
            })
        tm = {
            "n": len(tracks),
            "n_ok": len(tracks),
            "n_failed": 0,
            "tracks": tm_tracks,
        }
        zf.writestr(
            "transcripts/transcribe_manifest.json", json.dumps(tm)
        )

    pickle_path = root / "dataset.pkl"
    records = [
        {"track_id": t["track_id"], "ABC_SCORE": t["abc"], "maqam": t["maqam"]}
        for t in tracks
    ]
    pickle_path.write_bytes(pickle.dumps(records))
    return {
        "root": root,
        "manifest": corpus / "manifest.jsonl",
        "pickle": pickle_path,
        "zip": zip_path,
    }


class FiveStarsPipelineTest(unittest.TestCase):
    def test_unpack_and_verify_valid_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fx = make_fixture(Path(tmp) / "assets")
            unpacked = fsp.unpack_assets(fx["root"])
            self.assertEqual(unpacked["extracted_files"]["audio/Ajam.tar"], 1)
            self.assertTrue(
                (fx["root"] / "transcripts" / "track-ajam" / "score.abc")
                .is_file()
            )
            errors, summary = fsp.verify_assets(
                fx["root"], fx["pickle"], expected_tracks=None
            )
            self.assertEqual(errors, [])
            self.assertTrue(summary["ok"] if "ok" in summary else True)
            self.assertEqual(summary["mp3_verified"], 2)
            self.assertEqual(summary["transcripts_verified"], 2)
            self.assertEqual(summary["abc_matches"], 2)
            self.assertEqual(summary["sidecars_present"], 18)

    def test_verify_catches_bad_audio_and_sidecar_and_abc(self) -> None:
        cases = [
            ("audio", "track-ajam", lambda r: (
                r / "audio" / "Ajam" / "track-ajam.mp3"
            ).write_bytes(b"corrupted")),
            ("sidecar", "track-ajam", lambda r: (
                r / "transcripts" / "track-ajam" / "beat.lab"
            ).unlink()),
            ("abc", "track-hijaz", lambda r: (
                r / "transcripts" / "track-hijaz" / "score.abc"
            ).write_text("different\n", encoding="utf-8")),
            ("tar", "Ajam.tar", lambda r: (
                r / "audio" / "Ajam.tar"
            ).write_bytes(b"not the tar")),
        ]
        for label, target, mutate in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                fx = make_fixture(Path(tmp) / "assets")
                fsp.unpack_assets(fx["root"])
                mutate(fx["root"])
                errors, _ = fsp.verify_assets(
                    fx["root"], fx["pickle"], expected_tracks=None
                )
                self.assertTrue(
                    any(target in e or label in e for e in errors),
                    errors,
                )

    def test_verify_catches_track_count_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fx = make_fixture(Path(tmp) / "assets")
            fsp.unpack_assets(fx["root"])
            errors, summary = fsp.verify_assets(
                fx["root"], fx["pickle"], expected_tracks=177
            )
            self.assertTrue(errors)
            self.assertEqual(summary["manifest_rows"], 2)

    def test_safe_extract_zip_rejects_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            zip_path = tmp / "bad.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("../escape.txt", "no")
            with self.assertRaises(ValueError):
                fsp.safe_extract_zip(zip_path, tmp / "out")
            self.assertFalse((tmp / "escape.txt").exists())

    def test_init_derived_local_writes_layout_and_preserves_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fx = make_fixture(tmp / "assets")
            derived = tmp / "derived"
            first = fsp.init_derived(
                fx["manifest"], str(derived), staging_dir=tmp / "stage"
            )
            self.assertEqual(first["tracks"], 2)
            readme = derived / "scratch_stems_delete_after_alignment" / "README.txt"
            self.assertEqual(readme.read_text(encoding="utf-8"), fsp.SCRATCH_README)
            stems = fsp.load_manifest_rows(derived / "manifests" / "stems.jsonl")
            a1 = fsp.load_manifest_rows(derived / "manifests" / "a1.jsonl")
            self.assertEqual([r["track_id"] for r in stems],
                             ["track-ajam", "track-hijaz"])
            self.assertEqual([r["track_id"] for r in a1],
                             ["track-ajam", "track-hijaz"])
            for row in stems:
                self.assertEqual(row["status"], "pending")
                self.assertEqual(row["sha256"], None)
                self.assertEqual(row["bytes"], None)
                self.assertIsNone(row["error"])
                self.assertTrue(row["artifact_uri"].endswith(
                    f"/{row['track_id']}/vocals.flac"
                ))
                self.assertTrue(row["audio_sha256"])
                for field in ("created_at", "updated_at", "started_at",
                              "finished_at"):
                    self.assertIn(field, row)
            for row in a1:
                self.assertEqual(row["status"], "pending")
                self.assertEqual(set(row["artifacts"]),
                                 {"words_json", "srt", "vtt"})
                self.assertIsNone(row["qa"])
                self.assertTrue(row["artifacts"]["words_json"]["uri"]
                                .endswith(f"/{row['track_id']}/words.json"))

            # A second init must not reset an existing manifest.
            stems_path = derived / "manifests" / "stems.jsonl"
            rows = fsp.load_manifest_rows(stems_path)
            rows[0]["status"] = "done"
            stems_path.write_text(
                "\n".join(json.dumps(r, sort_keys=True) for r in rows) + "\n",
                encoding="utf-8",
            )
            before = stems_path.read_bytes()
            second = fsp.init_derived(
                fx["manifest"], str(derived), staging_dir=tmp / "stage"
            )
            self.assertTrue(second["preserved"])
            self.assertEqual(stems_path.read_bytes(), before)

            fsp.init_derived(
                fx["manifest"], str(derived), staging_dir=tmp / "stage",
                force=True,
            )
            reset = fsp.load_manifest_rows(stems_path)
            self.assertTrue(all(r["status"] == "pending" for r in reset))

    def test_attach_symbolic_writes_enriched_pickle(self) -> None:
        import pandas as pd

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fx = make_fixture(tmp / "assets")
            fsp.unpack_assets(fx["root"])
            source = tmp / "source.pkl"
            original = pd.DataFrame([
                {"track_id": "track-ajam", "maqam": "Ajam", "ABC_SCORE": "x"},
                {"track_id": "track-hijaz", "maqam": "Hijaz", "ABC_SCORE": "y"},
            ])
            original.to_pickle(source)
            before = fsp.sha256_file(source)
            out = tmp / "enriched.pkl"
            summary = fsp.build_enriched(
                source, out, fx["root"], expected_tracks=None,
                manifest_path=fx["manifest"],
            )
            self.assertTrue(summary["qa_ok"])
            self.assertEqual(summary["rows"], 2)
            self.assertEqual(summary["input_sha256"], before)
            self.assertEqual(fsp.sha256_file(source), before)
            enriched = pd.read_pickle(out)
            self.assertEqual(
                list(enriched.columns), list(original.columns) + list(
                    fsp.SYMBOLIC_COLUMNS
                )
            )
            for col in original.columns:
                self.assertTrue(enriched[col].equals(original[col]))
            first = enriched.iloc[0]
            self.assertEqual(first["duration_s"], 12.5)
            self.assertEqual(first["audio_uri"],
                             fsp.DEFAULT_GCS_BASE.rstrip("/")
                             + "/audio/Ajam/track-ajam.mp3")
            self.assertEqual(first["audio_sha256"],
                             fsp.sha256_bytes(b"fake-mp3-ajam-bytes"))
            self.assertEqual(first["score_key"], [[0.0, 12.5, "D:minor"]])
            self.assertEqual(first["score_beats"][0], [0.0, 1, 4, 4])
            self.assertEqual(first["score_downbeats"], [0.0, 4.0])
            self.assertEqual(first["score_chords"], [[0.0, 5.0, "D:min"]])
            self.assertEqual(first["score_structure"],
                             [[0.0, 12.5, "intro"]])
            self.assertEqual(first["score_melody_vocal"], [[0.5, 1.0, 60]])
            self.assertEqual(first["score_melody_instrumental"],
                             [[1.0, 1.5, 62]])
            self.assertEqual(enriched.iloc[1]["duration_s"], 20.25)

    def test_attach_symbolic_rejects_bad_timing_and_overwrite(self) -> None:
        import pandas as pd

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fx = make_fixture(tmp / "assets")
            fsp.unpack_assets(fx["root"])
            source = tmp / "source.pkl"
            pd.DataFrame([
                {"track_id": "track-ajam", "maqam": "Ajam", "ABC_SCORE": "x"},
            ]).to_pickle(source)
            out = tmp / "enriched.pkl"
            with self.assertRaises(ValueError):
                fsp.build_enriched(
                    source, source, fx["root"], expected_tracks=None,
                    manifest_path=fx["manifest"],
                )
            chord = (fx["root"] / "transcripts" / "track-ajam" / "chord.lab")
            chord.write_text("5.0\t1.0\tD:min\n", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                fsp.build_enriched(
                    source, out, fx["root"], expected_tracks=None,
                    manifest_path=fx["manifest"],
                )
            self.assertIn("invalid pair", str(ctx.exception))
            self.assertFalse(out.exists())

            chord.write_text("0.0\t1.0\tD:min\n", encoding="utf-8")
            (fx["root"] / "transcripts" / "track-ajam" / "key.lab").write_text(
                "0.0\t999.0\tD:minor\n", encoding="utf-8"
            )
            with self.assertRaises(ValueError) as ctx:
                fsp.build_enriched(
                    source, out, fx["root"], expected_tracks=None,
                    manifest_path=fx["manifest"],
                )
            self.assertIn("outside", str(ctx.exception))

            (fx["root"] / "transcripts" / "track-ajam" / "key.lab").write_text(
                "0.0\t12.5\tD:minor\n", encoding="utf-8"
            )
            (fx["root"] / "transcripts" / "track-ajam" / "beat.lab").write_text(
                "", encoding="utf-8"
            )
            with self.assertRaises(ValueError) as ctx:
                fsp.build_enriched(
                    source, out, fx["root"], expected_tracks=None,
                    manifest_path=fx["manifest"],
                )
            self.assertIn("empty column score_beats", str(ctx.exception))
            self.assertFalse(out.exists())

    def _local_derived(self, tmp: Path) -> tuple[Path, Path, dict]:
        fx = make_fixture(tmp / "assets")
        fsp.unpack_assets(fx["root"])
        derived = tmp / "derived"
        work = tmp / "work"
        fsp.init_derived(
            fx["manifest"], str(derived), staging_dir=tmp / "stage"
        )
        stems = fsp.load_stage_manifest(str(derived), "stems", work)
        for tid, row in stems.items():
            row["audio_uri"] = str(
                fx["root"] / "audio" / row["maqam"] / f"{tid}.mp3"
            )
        fsp.save_stage_manifest(stems, str(derived), "stems", work)
        return derived, work, fx

    def test_separation_queue_runs_and_skips_verified_done(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            derived, work, fx = self._local_derived(tmp)
            stems = fsp.load_stage_manifest(str(derived), "stems", work)
            ajam = stems["track-ajam"]
            ajam_path = Path(ajam["artifact_uri"])
            ajam_path.parent.mkdir(parents=True, exist_ok=True)
            ajam_path.write_bytes(b"existing-flac")
            ajam.update({
                "status": "done",
                "bytes": len(b"existing-flac"),
                "sha256": fsp.sha256_bytes(b"existing-flac"),
            })
            # The per-track GCS URI does not exist on GCS; the queue must use
            # the unpacked local asset layout.
            stems["track-hijaz"]["audio_uri"] = (
                "gs://example.invalid/audio/Hijaz/"
                "track-hijaz.mp3"
            )
            fsp.save_stage_manifest(stems, str(derived), "stems", work)

            calls = []

            def fake_separator(source: Path, out_flac: Path, device: str):
                calls.append((source.name, source.read_bytes(), device))
                out_flac.write_bytes(b"new-flac-bytes")
                return out_flac

            summary = fsp.run_separation_queue(
                str(derived), device="cpu", work_dir=work,
                assets_root=fx["root"], separator=fake_separator,
                max_failures=1,
            )
            self.assertEqual(calls[0][1], b"fake-mp3-hijaz-bytes-longer")
            self.assertEqual(summary["exit_code"], 0)
            self.assertEqual(summary["done"], 1)
            self.assertEqual(summary["skipped"], 1)
            self.assertEqual(summary["failed"], 0)
            self.assertEqual(len(calls), 1)
            rows = fsp.load_stage_manifest(str(derived), "stems", work)
            hijaz = rows["track-hijaz"]
            self.assertEqual(hijaz["status"], "done")
            self.assertEqual(hijaz["bytes"], len(b"new-flac-bytes"))
            self.assertEqual(
                hijaz["sha256"], fsp.sha256_bytes(b"new-flac-bytes")
            )
            self.assertEqual(Path(hijaz["artifact_uri"]).read_bytes(),
                             b"new-flac-bytes")
            self.assertEqual(ajam_path.read_bytes(), b"existing-flac")
            self.assertIn("separate_s", hijaz)
            self.assertIn("upload_s", hijaz)

            second = fsp.run_separation_queue(
                str(derived), device="cpu", work_dir=work,
                separator=fake_separator, max_failures=1,
            )
            self.assertEqual(second["done"], 0)
            self.assertEqual(second["skipped"], 2)
            self.assertEqual(len(calls), 1)

    def test_separation_queue_reconciles_stale_rows_and_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            derived, work, _fx = self._local_derived(tmp)
            stems = fsp.load_stage_manifest(str(derived), "stems", work)
            # One done row has the wrong object size; one is a stale running row.
            stems["track-ajam"].update({
                "status": "done", "bytes": 999, "sha256": "x",
            })
            stems["track-hijaz"]["status"] = "running"
            fsp.save_stage_manifest(stems, str(derived), "stems", work)

            def ok_separator(source: Path, out_flac: Path, device: str):
                out_flac.write_bytes(b"fixed-flac")
                return out_flac

            summary = fsp.run_separation_queue(
                str(derived), device="cpu", work_dir=work,
                separator=ok_separator, max_failures=1,
            )
            self.assertEqual(summary["reconciled"]["marked_stale"], 1)
            self.assertEqual(summary["reconciled"]["reset_running"], 1)
            self.assertEqual(summary["done"], 2)

            # A failing track becomes failed, then retries on the next run.
            stems = fsp.load_stage_manifest(str(derived), "stems", work)
            stems["track-ajam"]["status"] = "pending"
            fsp.save_stage_manifest(stems, str(derived), "stems", work)

            def fail_separator(source: Path, out_flac: Path, device: str):
                raise RuntimeError("boom")

            failed = fsp.run_separation_queue(
                str(derived), device="cpu", work_dir=work,
                separator=fail_separator, max_failures=1,
            )
            self.assertEqual(failed["exit_code"], 2)
            self.assertEqual(failed["stopped"], "max_failures")
            self.assertEqual(failed["failed"], 1)
            rows = fsp.load_stage_manifest(str(derived), "stems", work)
            self.assertEqual(rows["track-ajam"]["status"], "failed")
            self.assertIn("boom", rows["track-ajam"]["error"])

            retried = fsp.run_separation_queue(
                str(derived), device="cpu", work_dir=work,
                separator=ok_separator, max_failures=1,
            )
            self.assertEqual(retried["exit_code"], 0)
            self.assertEqual(retried["done"], 1)

    def _alignment_setup(self, tmp: Path) -> tuple[Path, Path]:
        derived, work, _fx = self._local_derived(tmp)
        stems = fsp.load_stage_manifest(str(derived), "stems", work)
        for tid, row in stems.items():
            stem_path = Path(row["artifact_uri"])
            stem_path.parent.mkdir(parents=True, exist_ok=True)
            data = f"stem-{tid}".encode()
            stem_path.write_bytes(data)
            row.update({
                "status": "done",
                "bytes": len(data),
                "sha256": fsp.sha256_bytes(data),
            })
        fsp.save_stage_manifest(stems, str(derived), "stems", work)
        return derived, work

    def test_alignment_queue_runs_from_stem_and_records_qa(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            derived, work = self._alignment_setup(tmp)
            seen = []

            def fake_aligner(tid, stem_path, lyrics_path, out_dir, device):
                seen.append((
                    tid,
                    Path(stem_path).read_bytes(),
                    Path(lyrics_path).read_text(encoding="utf-8"),
                    device,
                ))
                out_dir.mkdir(parents=True, exist_ok=True)
                words = {
                    "n_words_in": 2,
                    "n_words_aligned": 2,
                    "duration_s": 12.5,
                    "qa": {
                        "coverage": 1.0, "monotone_starts": True,
                        "overlaps": 0, "zero_length_words": 0,
                        "max_gap_s": 0.1, "word_dur_max_s": 1.0,
                        "words_per_min": 20.0,
                    },
                    "energy": {"on_off_ratio": 2.0},
                    "lead_silence_s": 0.5,
                    "intro_violation": False,
                    "line_mapping": "line",
                    "warnings": [],
                    "repeats": {"suspected_extra_rendition": 0},
                }
                paths = {
                    "words_json": out_dir / "w.json",
                    "srt": out_dir / "s.srt",
                    "vtt": out_dir / "s.vtt",
                }
                paths["words_json"].write_text(
                    json.dumps(words), encoding="utf-8"
                )
                paths["srt"].write_text("1\n00:00:00,000 --> 00:00:01,000\nx\n",
                                        encoding="utf-8")
                paths["vtt"].write_text("WEBVTT\n\n", encoding="utf-8")
                return {k: str(v) for k, v in paths.items()}

            summary = fsp.run_alignment_queue(
                str(derived),
                lyrics_by_id={
                    "track-ajam": "line one\nline two",
                    "track-hijaz": "another line",
                },
                device="cpu", work_dir=work, aligner=fake_aligner,
                max_failures=1,
            )
            self.assertEqual(summary["exit_code"], 0)
            self.assertEqual(summary["done"], 2)
            self.assertEqual(summary["failed"], 0)
            self.assertEqual(len(seen), 2)
            ajam_seen = [s for s in seen if s[0] == "track-ajam"][0]
            self.assertEqual(ajam_seen[1], b"stem-track-ajam")
            self.assertEqual(ajam_seen[2], "line one\nline two")
            self.assertEqual(ajam_seen[3], "cpu")

            rows = fsp.load_stage_manifest(str(derived), "a1", work)
            row = rows["track-ajam"]
            self.assertEqual(row["status"], "done")
            self.assertEqual(row["qa"]["n_words_in"], 2)
            self.assertEqual(row["qa"]["coverage"], 1.0)
            self.assertEqual(row["qa"]["on_off_ratio"], 2.0)
            self.assertEqual(row["qa"]["suspected_extra_rendition"], 0)
            self.assertIn("align_s", row)
            self.assertIn("upload_s", row)
            for key, name in (("words_json", "words.json"),
                              ("srt", "song.srt"), ("vtt", "song.vtt")):
                art = row["artifacts"][key]
                self.assertEqual(Path(art["uri"]).name, name)
                self.assertTrue(Path(art["uri"]).is_file())
                self.assertEqual(art["bytes"], Path(art["uri"]).stat().st_size)
                self.assertEqual(
                    art["sha256"],
                    fsp.sha256_file(Path(art["uri"])),
                )
            self.assertEqual(
                row["sha256"],
                fsp.sha256_file(Path(row["artifact_uri"])),
            )

            second = fsp.run_alignment_queue(
                str(derived), lyrics_by_id={"track-ajam": "x"},
                device="cpu", work_dir=work, aligner=fake_aligner,
                max_failures=1,
            )
            self.assertEqual(second["done"], 0)
            self.assertEqual(second["skipped"], 2)

            # A done row whose SRT object disappears is redone by reconciliation.
            srt_path = Path(rows["track-ajam"]["artifacts"]["srt"]["uri"])
            srt_path.unlink()
            third = fsp.run_alignment_queue(
                str(derived), lyrics_by_id={
                    "track-ajam": "line one\nline two",
                    "track-hijaz": "another line",
                },
                device="cpu", work_dir=work, aligner=fake_aligner,
                max_failures=1,
            )
            self.assertEqual(third["reconciled"]["marked_stale"], 1)
            self.assertEqual(third["done"], 1)
            self.assertEqual(third["skipped"], 1)

    def test_alignment_queue_fails_without_verified_stem(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            derived, work = self._alignment_setup(tmp)
            stems = fsp.load_stage_manifest(str(derived), "stems", work)
            stems["track-ajam"]["status"] = "failed"
            fsp.save_stage_manifest(stems, str(derived), "stems", work)

            def unused_aligner(*args, **kwargs):  # noqa: ANN002, ANN003
                raise AssertionError("aligner should not run without stem")

            summary = fsp.run_alignment_queue(
                str(derived), lyrics_by_id={"track-ajam": "x"},
                limit=1, device="cpu", work_dir=work,
                aligner=unused_aligner, max_failures=1,
            )
            self.assertEqual(summary["failed"], 1)
            rows = fsp.load_stage_manifest(str(derived), "a1", work)
            self.assertEqual(rows["track-ajam"]["status"], "failed")
            self.assertIn("stems.jsonl", rows["track-ajam"]["error"])

    def test_reconcile_uses_one_gcs_listing(self) -> None:
        def row(tid: str) -> dict:
            return {
                "track_id": tid,
                "status": "done",
                "artifacts": {
                    key: {
                        "uri": f"gs://b/d/a1/{tid}/{name}",
                        "bytes": 3,
                        "sha256": "same",
                    }
                    for key, name in (
                        ("words_json", "words.json"),
                        ("srt", "song.srt"),
                        ("vtt", "song.vtt"),
                    )
                },
            }

        rows = {"t1": row("t1"), "t2": row("t2")}
        listing = {
            f"gs://b/d/a1/t1/{name}": {
                "uri": f"gs://b/d/a1/t1/{name}", "size": 3, "md5": "x",
            }
            for name in ("words.json", "song.srt", "song.vtt")
        }
        # t2 is missing its song.srt object.
        for name in ("words.json", "song.vtt"):
            listing[f"gs://b/d/a1/t2/{name}"] = {
                "uri": f"gs://b/d/a1/t2/{name}", "size": 3, "md5": "x",
            }
        with mock.patch.object(
            fsp, "gcs_list_objects", return_value=listing
        ) as listing_mock, mock.patch.object(
            fsp, "object_metadata",
            side_effect=AssertionError("per-object lookup"),
        ):
            stats = fsp.reconcile_stage_manifest(rows, "a1")
        self.assertEqual(listing_mock.call_count, 1)
        self.assertEqual(stats["verified_done"], 1)
        self.assertEqual(stats["marked_stale"], 1)
        self.assertEqual(rows["t1"]["status"], "done")
        self.assertEqual(rows["t2"]["status"], "pending")
        self.assertIn("missing object", rows["t2"]["error"])

    def test_alignment_queue_reuses_staged_record_without_aligner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            derived, work = self._alignment_setup(tmp)
            tid = "track-ajam"
            tracks_root = work / "a1_staged" / "tracks"
            records_root = work / "a1_staged" / "records"
            staged = tracks_root / tid
            staged.mkdir(parents=True)
            records_root.mkdir(parents=True)
            words = {
                "n_words_in": 2, "n_words_aligned": 2,
                "qa": {"coverage": 1.0},
                "repeats": {"suspected_extra_rendition": 0},
            }
            files = {
                "words_json": ("words.json", json.dumps(words).encode()),
                "srt": ("song.srt", b"1\n00:00:00,000 --> 00:00:01,000\nx\n"),
                "vtt": ("song.vtt", b"WEBVTT\n\n"),
            }
            meta = {}
            for key, (name, data) in files.items():
                (staged / name).write_bytes(data)
                meta[key] = {"bytes": len(data), "sha256": _sha(data)}
            (records_root / f"{tid}.json").write_text(json.dumps({
                "track_id": tid,
                "align_s": 1.234,
                "device": "cpu",
                "model": "fake-model",
                "finished_at": "2026-12-15T00:00:00Z",
                "qa": {"n_words_in": 2, "n_words_aligned": 2,
                       "coverage": 1.0, "suspected_extra_rendition": 0},
                "artifacts": meta,
            }), encoding="utf-8")

            def unused_aligner(*args, **kwargs):  # noqa: ANN002, ANN003
                raise AssertionError("staged track was re-aligned")

            summary = fsp.run_alignment_queue(
                str(derived), lyrics_by_id={tid: "x"},
                limit=1, device="cpu", work_dir=work,
                aligner=unused_aligner, max_failures=1,
            )
            self.assertEqual(summary["done"], 1)
            self.assertEqual(summary["uploaded"], 1)
            rows = fsp.load_stage_manifest(str(derived), "a1", work)
            row = rows[tid]
            self.assertEqual(row["status"], "done")
            self.assertEqual(row["align_s"], 1.234)
            self.assertEqual(row["qa"]["n_words_in"], 2)
            self.assertEqual(
                Path(row["artifacts"]["words_json"]["uri"]).read_bytes(),
                files["words_json"][1],
            )
            self.assertFalse(staged.exists())
            self.assertFalse((records_root / f"{tid}.json").exists())

    def test_publish_alignment_batch_bulk_uploads_to_gcs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            tracks_root = tmp / "tracks"
            files = {"words_json": "words.json", "srt": "song.srt",
                     "vtt": "song.vtt"}
            rows = {}
            pending = {}
            for tid in ("t1", "t2"):
                d = tracks_root / tid
                d.mkdir(parents=True)
                arts = {}
                for key, name in files.items():
                    data = f"{tid}-{key}".encode()
                    (d / name).write_bytes(data)
                    arts[key] = {
                        "uri": f"gs://b/d/a1/{tid}/{name}",
                        "bytes": len(data),
                        "sha256": _sha(data),
                    }
                rows[tid] = {"track_id": tid, "artifacts": arts}
                pending[tid] = {"track_id": tid}
            listing = {}
            for tid in ("t1", "t2"):
                for key, name in files.items():
                    art = rows[tid]["artifacts"][key]
                    listing[art["uri"]] = {
                        "uri": art["uri"],
                        "size": art["bytes"],
                        "md5": fsp.md5_b64_file(tracks_root / tid / name),
                    }
            with mock.patch.object(fsp, "run_cmd") as run_mock, \
                    mock.patch.object(
                        fsp, "gcs_list_objects", return_value=listing
                    ) as list_mock:
                elapsed = fsp.publish_alignment_batch(
                    pending, rows, "gs://b/d", tracks_root, files
                )
            self.assertGreaterEqual(elapsed, 0.0)
            self.assertEqual(run_mock.call_count, 1)
            cmd = run_mock.call_args[0][0]
            self.assertIn("rsync", cmd)
            self.assertIn("--recursive", cmd)
            self.assertEqual(list_mock.call_count, 1)
            self.assertEqual(list_mock.call_args[0][0], "gs://b/d/a1/")

    def test_sync_scratch_one_way_skips_tmp_part_and_logs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            local = tmp / "local"
            derived = tmp / "derived"
            valid = [
                "scratch_stems_delete_after_alignment/htdemucs-v1/t1/vocals.flac",
                "a1/t1/words.json",
            ]
            ignored = [
                "a1/t1/words.json.tmp",
                "a1/t1/song.srt.part",
                "a1/t1/run.log",
                "other/file.txt",
            ]
            for rel in valid + ignored:
                p = local / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(rel.encode())
            first = fsp.sync_scratch_once(local, str(derived))
            self.assertEqual(len(first["copied"]), 2)
            self.assertEqual(len(first["skipped"]), 0)
            self.assertEqual(len(first["ignored"]), 4)
            for rel in valid:
                self.assertEqual((derived / rel).read_bytes(), rel.encode())
            for rel in ignored:
                self.assertFalse((derived / rel).exists())
            self.assertFalse((derived / "manifests").exists())
            second = fsp.sync_scratch_once(local, str(derived))
            self.assertEqual(len(second["copied"]), 0)
            self.assertEqual(len(second["skipped"]), 2)

    def test_launch_detached_writes_pid_log_and_exit_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            res = fsp.launch_detached(
                "demo", [
                    sys.executable, "-c",
                    "print('hello'); import sys; sys.exit(0)",
                ],
                run_dir=tmp / "run", log_dir=tmp / "logs",
            )
            exit_path = Path(res["exit_file"])
            deadline = time.time() + 5
            while not exit_path.exists() and time.time() < deadline:
                time.sleep(0.05)
            self.assertTrue(exit_path.is_file())
            self.assertEqual(exit_path.read_text(encoding="utf-8").strip(), "0")
            log_text = Path(res["log"]).read_text(encoding="utf-8")
            self.assertIn("hello", log_text)
            self.assertIn("EXIT=0", log_text)
            self.assertEqual(
                int(Path(res["pid_file"]).read_text(encoding="utf-8").strip()),
                res["pid"],
            )
            fail = fsp.launch_detached(
                "fail", [
                    sys.executable, "-c",
                    "import sys; print('bad'); sys.exit(3)",
                ],
                run_dir=tmp / "run", log_dir=tmp / "logs",
            )
            fail_exit = Path(fail["exit_file"])
            deadline = time.time() + 5
            while not fail_exit.exists() and time.time() < deadline:
                time.sleep(0.05)
            self.assertEqual(
                fail_exit.read_text(encoding="utf-8").strip(), "3"
            )
            self.assertIn(
                "EXIT=3", Path(fail["log"]).read_text(encoding="utf-8")
            )

    def test_pipeline_status_reports_pid_log_tail_and_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            derived, work, fx = self._local_derived(tmp)
            stems = fsp.load_stage_manifest(str(derived), "stems", work)
            stems["track-ajam"]["status"] = "failed"
            fsp.save_stage_manifest(stems, str(derived), "stems", work)
            run_dir = tmp / "run"
            log_dir = tmp / "logs"
            run_dir.mkdir()
            log_dir.mkdir()
            (run_dir / "separate.pid").write_text(
                f"{os.getpid()}\n", encoding="utf-8"
            )
            log_path = log_dir / "separate-20261215-000000.log"
            log_path.write_text("line1\nline2\nEXIT=0\n", encoding="utf-8")
            status = fsp.pipeline_status(
                str(derived), work_dir=work, run_dir=run_dir,
                log_dir=log_dir, log_lines=2,
            )
            self.assertTrue(status["stages"]["separate"]["active"])
            self.assertEqual(status["stages"]["separate"]["pid"], os.getpid())
            self.assertEqual(status["stages"]["separate"]["log_tail"],
                             ["line2", "EXIT=0"])
            self.assertEqual(status["manifests"]["stems"]["total"], 2)
            self.assertEqual(status["manifests"]["stems"]["failed"], 1)
            self.assertEqual(status["manifests"]["stems"]["pending"], 1)
            self.assertEqual(status["manifests"]["a1"]["pending"], 2)
            self.assertTrue(status["manifests"]["a1"]["present"])

    def _a1_row(self, derived: Path, tid: str, words: list[dict],
                lines: list[dict], *, status: str = "done") -> dict:
        track_dir = derived / "a1" / tid
        track_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "n_words_in": len(words),
            "n_words_aligned": len(words),
            "duration_s": 12.5,
            "words": words,
            "lines": lines,
            "qa": {"coverage": 1.0, "overlaps": 0,
                   "zero_length_words": 0},
            "energy": {"on_off_ratio": 2.0},
            "warnings": ["gap 1"],
            "repeats": {"suspected_extra_rendition": 0},
        }
        (track_dir / "words.json").write_text(
            json.dumps(record), encoding="utf-8"
        )
        (track_dir / "song.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nx\n",
                                            encoding="utf-8")
        (track_dir / "song.vtt").write_text("WEBVTT\n\n", encoding="utf-8")
        artifacts = {}
        for key, name in fsp.A1_ARTIFACT_FILES.items():
            path = track_dir / name
            artifacts[key] = {
                "uri": str(path),
                "bytes": path.stat().st_size,
                "sha256": fsp.sha256_file(path),
            }
        return {"track_id": tid, "status": status, "artifacts": artifacts}

    def _export_setup(self, tmp: Path) -> tuple[Path, Path, Path]:
        import pandas as pd

        derived = tmp / "derived"
        work = tmp / "work"
        source = tmp / "enriched.pkl"
        rows = []
        for track_id, maqam in (("track-ajam", "Ajam"), ("track-hijaz", "Hijaz")):
            row = {"track_id": track_id, "maqam": maqam, "ABC_SCORE": "X:1"}
            for col in fsp.SYMBOLIC_COLUMNS:
                row[col] = 12.5 if col == "duration_s" else None
            rows.append(row)
        pd.DataFrame(rows).to_pickle(source)
        words = [
            {"word": "one", "start": 1.0, "end": 1.5, "line": 0},
            {"word": "two", "start": 1.5, "end": 2.0, "line": 0},
            {"word": "three", "start": 2.5, "end": 3.0, "line": 1},
        ]
        lines = [
            {"i": 0, "text": "one two"},
            {"i": 1, "text": "three"},
        ]
        manifest = {
            "track-ajam": self._a1_row(derived, "track-ajam", words, lines),
            "track-hijaz": {
                "track_id": "track-hijaz",
                "status": "failed",
                "error": "aligner crashed",
            },
        }
        fsp.save_stage_manifest(manifest, str(derived), "a1", work)
        return derived, work, source

    def test_export_merges_alignment_columns_and_keeps_base(self) -> None:
        import pandas as pd

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            derived, work, source = self._export_setup(tmp)
            base = pd.read_pickle(source)
            summary = fsp.export_alignment(
                source, str(derived), work_dir=work, expected_tracks=2,
            )
            self.assertEqual(summary["rows"], 2)
            self.assertEqual(summary["done"], 1)
            self.assertEqual(summary["failed"], 1)
            self.assertEqual(summary["failed_track_ids"], ["track-hijaz"])
            self.assertEqual(summary["words_total"], 3)
            self.assertEqual(summary["lines_total"], 2)
            self.assertEqual(summary["protocol"], "8004")
            self.assertEqual(summary["output"], str(source))
            out = pd.read_pickle(source)
            self.assertEqual(
                list(out.columns),
                list(base.columns) + list(fsp.ALIGNMENT_COLUMNS),
            )
            for col in base.columns:
                self.assertTrue(out[col].equals(base[col]))
            first = out.iloc[0]
            self.assertEqual(
                [w["word"] for w in first["alignment_words"]],
                ["one", "two", "three"],
            )
            self.assertEqual(first["alignment_lines"][1]["start"], 2.5)
            self.assertEqual(first["alignment_lines"][1]["end"], 3.0)
            self.assertEqual(first["alignment_qa"]["status"], "done")
            self.assertEqual(first["alignment_qa"]["coverage"], 1.0)
            self.assertEqual(first["alignment_qa"]["suspected_extra_rendition"], 0)
            self.assertEqual(
                set(first["alignment_uris"]),
                set(fsp.A1_ARTIFACT_FILES),
            )
            second = out.iloc[1]
            self.assertIsNone(second["alignment_words"])
            self.assertIsNone(second["alignment_lines"])
            self.assertIsNone(second["alignment_uris"])
            self.assertEqual(second["alignment_qa"]["status"], "failed")
            self.assertEqual(second["alignment_qa"]["error"], "aligner crashed")

    def test_export_rejects_missing_a1_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            derived, work, source = self._export_setup(tmp)
            (derived / "a1" / "track-ajam" / "song.srt").unlink()
            with self.assertRaises(ValueError):
                fsp.export_alignment(
                    source, str(derived), work_dir=work, expected_tracks=2,
                )

    def test_alignment_fields_reject_bad_spans_and_stray_lines(self) -> None:
        artifacts = {
            key: {"uri": f"gs://bucket/a1/t/{name}"}
            for key, name in fsp.A1_ARTIFACT_FILES.items()
        }
        good = {
            "n_words_in": 2,
            "n_words_aligned": 2,
            "words": [
                {"word": "a", "start": 0.5, "end": 1.0, "line": 0},
                {"word": "b", "start": 1.0, "end": 1.5, "line": 0},
            ],
            "lines": [{"i": 0, "text": "a b"}],
            "qa": {"coverage": 1.0},
        }
        words, lines, qa, uris = fsp.alignment_fields_from_record(
            good, artifacts, 12.5
        )
        self.assertEqual(len(words), 2)
        self.assertEqual(len(lines), 1)
        self.assertEqual(set(uris), set(fsp.A1_ARTIFACT_FILES))
        bad_span = json.loads(json.dumps(good))
        bad_span["words"][1]["end"] = 99.0
        with self.assertRaises(ValueError):
            fsp.alignment_fields_from_record(bad_span, artifacts, 12.5)
        stray = json.loads(json.dumps(good))
        stray["words"].append(
            {"word": "c", "start": 2.0, "end": 2.5, "line": 9}
        )
        with self.assertRaises(ValueError):
            fsp.alignment_fields_from_record(stray, artifacts, 12.5)
        no_words = {"words": [], "lines": [{"i": 0, "text": "a"}]}
        with self.assertRaises(ValueError):
            fsp.alignment_fields_from_record(no_words, artifacts, 12.5)

    def test_cli_unpack_and_verify_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fx = make_fixture(Path(tmp) / "assets")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(fsp.main([
                    "unpack-assets", "--assets-root", str(fx["root"]),
                ]), 0)
                self.assertEqual(fsp.main([
                    "verify-assets",
                    "--assets-root", str(fx["root"]),
                    "--pickle", str(fx["pickle"]),
                    "--expected-tracks", "-1",
                ]), 0)


if __name__ == "__main__":
    unittest.main()
