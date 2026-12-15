"""Tests for the Five Stars enrichment bootstrap/verification script.

Tiny temporary fixtures only: no network, no models, no real audio.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import pickle
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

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
