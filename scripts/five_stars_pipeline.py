#!/usr/bin/env python3
"""Fetch, verify, and drive the Five Stars enrichment pipeline.

The source assets live on GCS under ``five_stars/v1/``; all new derived
artifacts go under ``five_stars/v1/derived/``.  This script is intentionally
stdlib-only for the bootstrap/verification path so it runs on a small box
without a virtualenv or models.

Commands implemented:

    fetch-assets     download the transcript zip, audio tars, checksums, manifest
    unpack-assets    extract audio tars to the pinned layout and transcripts.zip
    verify-assets    verify hashes, sizes, statuses, ABC scores and sidecars
    init-derived     create the derived layout, scratch README and pending manifests
    bootstrap        fetch + unpack + verify + init-derived
    attach-symbolic  parse .lab timing sidecars into the enriched pickle
    separate         resumable Demucs vocal-stem queue (one track at a time)
    align            resumable A1 alignment queue from saved vocal stems
    sync-scratch     optional one-way local sealed-file sweep to GCS
    status           active PID, log tail, and manifest counts
    launch           start a queue detached with PID/log/exit files

The symbolic columns are compact JSON-friendly lists.  Ranged labels use
``[start_s, end_s, label]``; beats use ``[time_s, beat_in_bar,
beats_per_bar, beat_unit]``; melody notes use ``[start_s, end_s, midi_pitch]``;
downbeats are a list of ``time_s`` floats.

Examples
--------
    python3 scripts/five_stars_pipeline.py bootstrap

    python3 scripts/five_stars_pipeline.py verify-assets

    python3 scripts/five_stars_pipeline.py init-derived --local-only \\
        --derived-root work/five_stars/derived
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import pickle
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_GCS_BASE = (
    "gs://akbar-december-2024-backup/arabmaqamrock/datasets/five_stars/v1"
)
DEFAULT_ASSETS_ROOT = Path("/content/five_stars_assets")
DEFAULT_PICKLE = Path("/content/177_abc_lyrics_dataset.pkl")
DEFAULT_STAGING_DIR = Path("work/five_stars/derived")
DEFAULT_WORK_DIR = Path("work/five_stars")
DEFAULT_DERIVED_ROOT = f"{DEFAULT_GCS_BASE.rstrip('/')}/derived"
DEFAULT_ENRICHED_PICKLE = Path("/content/177_abc_lyrics_dataset_enriched.pkl")
DEFAULT_EXPECTED_TRACKS = 177
MAQAMS = ("Ajam", "Hijaz", "Kurd", "Nahawand")
REQUIRED_SIDECARS = (
    "downbeat.lab",
    "beat.lab",
    "chord.lab",
    "structure.lab",
    "key.lab",
    "melody_vocal.lab",
    "melody_instrumental.lab",
    "melody_full.lab",
    "rhythm_events.lab",
)
SCRATCH_README = (
    "Temporary processing stems. Safe to delete after every track has "
    "`align_status = done`.\n"
)
STEMS_MANIFEST = "manifests/stems.jsonl"
A1_MANIFEST = "manifests/a1.jsonl"
SCRATCH_README_REL = (
    "scratch_stems_delete_after_alignment/README.txt"
)
SHA256SUMS_RE = re.compile(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$")
SYMBOLIC_COLUMNS = (
    "duration_s",
    "audio_uri",
    "audio_sha256",
    "score_key",
    "score_beats",
    "score_downbeats",
    "score_chords",
    "score_structure",
    "score_melody_vocal",
    "score_melody_instrumental",
)
ALIGNMENT_COLUMNS = (
    "alignment_words",
    "alignment_lines",
    "alignment_qa",
    "alignment_uris",
)
A1_ARTIFACT_FILES = {
    "words_json": "words.json",
    "srt": "song.srt",
    "vtt": "song.vtt",
}
SYMBOLIC_LAB_FILES = (
    "key.lab",
    "beat.lab",
    "downbeat.lab",
    "chord.lab",
    "structure.lab",
    "melody_vocal.lab",
    "melody_instrumental.lab",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_gcs(uri: str) -> bool:
    return uri.startswith("gs://")


def run_cmd(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    print("+", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0 and check:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        out = proc.stdout.decode("utf-8", errors="replace").strip()
        raise RuntimeError(
            f"command failed ({proc.returncode}): {' '.join(cmd)}\n"
            f"{err or out}"
        )
    return proc


def gcs_exists(uri: str) -> bool:
    proc = subprocess.run(
        ["gcloud", "storage", "ls", uri], capture_output=True, text=True
    )
    return proc.returncode == 0 and bool(proc.stdout.strip())


def gcs_read_bytes(uri: str) -> bytes:
    proc = subprocess.run(
        ["gcloud", "storage", "cat", uri], capture_output=True
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"could not read {uri}: {err}")
    return proc.stdout


def write_atomic_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def write_atomic_text(path: Path, text: str) -> None:
    write_atomic_bytes(path, text.encode("utf-8"))


def publish_bytes(data: bytes, target: str, staging_dir: Path) -> None:
    """Write bytes locally under a temp name, rename, publish, and verify."""
    if is_gcs(target):
        staging_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=staging_dir, prefix="publish-", delete=False
        ) as fh:
            tmp = Path(fh.name)
            fh.write(data)
        final = tmp.with_name(tmp.name + ".final")
        tmp.replace(final)
        try:
            run_cmd(["gcloud", "storage", "cp", str(final), target])
            remote = gcs_read_bytes(target)
            if remote != data:
                raise RuntimeError(
                    f"upload verify failed for {target}: bytes differ"
                )
        finally:
            final.unlink(missing_ok=True)
        return
    path = Path(target)
    write_atomic_bytes(path, data)
    if path.read_bytes() != data:
        raise RuntimeError(f"write verify failed for {path}")


def fetch_assets(assets_root: Path, gcs_base: str, force: bool = False) -> dict:
    """Download the source assets into ``assets_root`` atomically."""
    root = Path(assets_root)
    base = gcs_base.rstrip("/")
    rels = ["transcripts.zip", "audio/SHA256SUMS", "corpus/manifest.jsonl"]
    rels += [f"audio/{maqam}.tar" for maqam in MAQAMS]
    downloaded = []
    skipped = []
    for rel in rels:
        dst = root / rel
        if dst.exists() and not force:
            skipped.append(rel)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".part")
        tmp.unlink(missing_ok=True)
        run_cmd(["gcloud", "storage", "cp", f"{base}/{rel}", str(tmp)])
        tmp.replace(dst)
        downloaded.append(rel)
    return {
        "assets_root": str(root),
        "downloaded": downloaded,
        "skipped": skipped,
    }


def _safe_target(dest: Path, member_name: str) -> Path:
    dest_resolved = dest.resolve()
    target = (dest / member_name).resolve()
    if target != dest_resolved and dest_resolved not in target.parents:
        raise ValueError(f"unsafe archive member path: {member_name!r}")
    return target


def safe_extract_tar(tar_path: Path, dest: Path) -> int:
    """Extract regular files and directories from a tar, refusing escapes."""
    count = 0
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tar_path, "r:*") as tf:
        for member in tf.getmembers():
            target = _safe_target(dest, member.name)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                raise ValueError(
                    f"unsupported tar member type for {member.name!r}"
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(member)
            if src is None:
                raise ValueError(f"could not read tar member {member.name!r}")
            tmp = target.with_name(target.name + ".part")
            with open(tmp, "wb") as out:
                shutil.copyfileobj(src, out)
            tmp.replace(target)
            count += 1
    return count


def safe_extract_zip(zip_path: Path, dest: Path) -> int:
    """Extract regular files from a zip, refusing path traversal."""
    count = 0
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            target = _safe_target(dest, info.filename)
            target.parent.mkdir(parents=True, exist_ok=True)
            data = zf.read(info)
            write_atomic_bytes(target, data)
            count += 1
    return count


def unpack_assets(assets_root: Path) -> dict:
    """Unpack the audio tars and transcripts zip under ``assets_root``."""
    root = Path(assets_root)
    audio_dir = root / "audio"
    extracted = {}
    for maqam in MAQAMS:
        tar_path = audio_dir / f"{maqam}.tar"
        if not tar_path.is_file():
            raise FileNotFoundError(f"missing audio tar: {tar_path}")
        extracted[f"audio/{maqam}.tar"] = safe_extract_tar(tar_path, root)
    zip_path = root / "transcripts.zip"
    if not zip_path.is_file():
        raise FileNotFoundError(f"missing transcript zip: {zip_path}")
    extracted["transcripts.zip"] = safe_extract_zip(zip_path, root)
    return {"assets_root": str(root), "extracted_files": extracted}


def load_manifest_rows(path: Path) -> list[dict]:
    rows: list[dict] = []
    for lineno, line in enumerate(
        Path(path).read_text(encoding="utf-8").splitlines(), 1
    ):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{lineno}: bad JSON: {exc}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"{path}:{lineno}: row is not an object")
        rows.append(row)
    if not rows:
        raise ValueError(f"manifest is empty: {path}")
    seen: set[str] = set()
    for row in rows:
        tid = row.get("track_id")
        if not tid:
            raise ValueError(f"{path}: row missing track_id")
        if tid in seen:
            raise ValueError(f"{path}: duplicate track_id {tid}")
        seen.add(tid)
    return rows


def load_pickle_records(path: Path) -> list[dict]:
    """Read the dataset pickle as a list of row dicts.

    The real file is a pandas DataFrame; tests use a tiny list of dicts.
    """
    with open(path, "rb") as fh:
        obj = pickle.load(fh)
    if hasattr(obj, "to_dict"):
        try:
            return list(obj.to_dict("records"))
        except TypeError:
            pass
    if isinstance(obj, dict):
        return [dict(v, track_id=k) if isinstance(v, dict) else {"track_id": k}
                for k, v in obj.items()]
    if isinstance(obj, (list, tuple)):
        return [dict(r) for r in obj]
    raise ValueError(f"unsupported pickle object type: {type(obj).__name__}")


def parse_sha256sums(path: Path) -> dict[str, str]:
    sums: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = SHA256SUMS_RE.match(line)
        if not match:
            raise ValueError(f"bad SHA256SUMS line: {line!r}")
        digest, name = match.groups()
        sums[Path(name).name] = digest.lower()
    return sums


def verify_assets(
    assets_root: Path,
    pickle_path: Path,
    *,
    manifest_path: Path | None = None,
    expected_tracks: int | None = DEFAULT_EXPECTED_TRACKS,
) -> tuple[list[str], dict]:
    """Verify every local source asset; return ``(errors, summary)``."""
    root = Path(assets_root)
    errors: list[str] = []
    summary: dict = {
        "assets_root": str(root),
        "tracks_expected": expected_tracks,
        "tar_hashes": {},
        "mp3_verified": 0,
        "mp3_bytes_total": 0,
        "transcripts_verified": 0,
        "abc_matches": 0,
        "sidecars_present": 0,
        "sidecars_expected": 0,
        "manifest_rows": 0,
    }

    manifest_file = Path(manifest_path) if manifest_path else (
        root / "corpus" / "manifest.jsonl"
    )
    if not manifest_file.is_file():
        return [f"manifest missing: {manifest_file}"], summary
    try:
        rows = load_manifest_rows(manifest_file)
    except ValueError as exc:
        return [str(exc)], summary
    summary["manifest_rows"] = len(rows)
    if expected_tracks is not None and len(rows) != expected_tracks:
        errors.append(
            f"manifest has {len(rows)} tracks, expected {expected_tracks}"
        )
    by_id = {r["track_id"]: r for r in rows}
    for row in rows:
        for key in ("track_id", "maqam", "audio_sha256", "duration_s", "bytes"):
            if row.get(key) is None:
                errors.append(f"manifest {row.get('track_id')}: missing {key}")

    # 1. tar SHA-256 against audio/SHA256SUMS
    sums_file = root / "audio" / "SHA256SUMS"
    sums = {}
    if not sums_file.is_file():
        errors.append(f"SHA256SUMS missing: {sums_file}")
    else:
        try:
            sums = parse_sha256sums(sums_file)
        except ValueError as exc:
            errors.append(str(exc))
        for maqam in MAQAMS:
            name = f"{maqam}.tar"
            tar_path = root / "audio" / name
            if name not in sums:
                errors.append(f"SHA256SUMS missing entry for {name}")
                continue
            if not tar_path.is_file():
                errors.append(f"audio tar missing: {tar_path}")
                continue
            digest = sha256_file(tar_path)
            summary["tar_hashes"][name] = digest
            if digest != sums[name]:
                errors.append(
                    f"{name}: sha256 {digest} != SHA256SUMS {sums[name]}"
                )
        extra = sorted(set(sums) - {f"{m}.tar" for m in MAQAMS})
        if extra:
            errors.append(f"unexpected SHA256SUMS entries: {', '.join(extra)}")

    # 2. unpacked MP3 sizes and SHA-256 against the corpus manifest
    expected_mp3s: set[Path] = set()
    for tid, row in by_id.items():
        rel = row.get("audio_path") or (
            f"audio/{row.get('maqam')}/{tid}.mp3"
        )
        mp3_path = root / rel
        expected_mp3s.add(mp3_path.resolve())
        if not mp3_path.is_file():
            errors.append(f"{tid}: audio file missing: {mp3_path}")
            continue
        size = mp3_path.stat().st_size
        if row.get("bytes") is not None and size != row["bytes"]:
            errors.append(
                f"{tid}: audio bytes {size} != manifest {row['bytes']}"
            )
        digest = sha256_file(mp3_path)
        if row.get("audio_sha256") and digest != row["audio_sha256"]:
            errors.append(
                f"{tid}: audio sha256 {digest} != manifest {row['audio_sha256']}"
            )
        summary["mp3_verified"] += 1
        summary["mp3_bytes_total"] += size

    for maqam in sorted({r.get("maqam", "") for r in rows}):
        folder = root / "audio" / maqam
        if folder.is_dir():
            for found in sorted(folder.glob("*.mp3")):
                if found.resolve() not in expected_mp3s:
                    errors.append(f"unexpected audio file: {found}")

    # 3. pickle rows and ABC scores
    abc_by_id: dict[str, str] = {}
    try:
        records = load_pickle_records(Path(pickle_path))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"could not load pickle {pickle_path}: {exc}")
        records = []
    if records:
        if expected_tracks is not None and len(records) != expected_tracks:
            errors.append(
                f"pickle has {len(records)} rows, expected {expected_tracks}"
            )
        pickle_ids = {r.get("track_id") for r in records}
        missing_pickle = sorted(set(by_id) - pickle_ids)
        extra_pickle = sorted(pickle_ids - set(by_id))
        if missing_pickle:
            errors.append(
                f"pickle missing {len(missing_pickle)} manifest tracks"
            )
        if extra_pickle:
            errors.append(
                f"pickle has {len(extra_pickle)} tracks not in manifest"
            )
        for record in records:
            tid = record.get("track_id")
            abc = record.get("ABC_SCORE")
            if tid and isinstance(abc, str):
                abc_by_id[tid] = abc
    # 4. transcripts: folders, statuses, ABC bytes and sidecars
    transcripts = root / "transcripts"
    tm_path = transcripts / "transcribe_manifest.json"
    tm_tracks: dict[str, dict] = {}
    if not transcripts.is_dir():
        errors.append(f"transcripts directory missing: {transcripts}")
    if not tm_path.is_file():
        errors.append(f"transcribe_manifest.json missing: {tm_path}")
    else:
        try:
            tm = json.loads(tm_path.read_text(encoding="utf-8"))
            if expected_tracks is not None:
                if tm.get("n") != expected_tracks:
                    errors.append(
                        f"transcribe_manifest n={tm.get('n')}, "
                        f"expected {expected_tracks}"
                    )
                if tm.get("n_ok") != expected_tracks:
                    errors.append(
                        f"transcribe_manifest n_ok={tm.get('n_ok')}, "
                        f"expected {expected_tracks}"
                    )
            if tm.get("n_failed", 0) != 0:
                errors.append(
                    f"transcribe_manifest n_failed={tm.get('n_failed')}"
                )
            for item in tm.get("tracks", []):
                tm_tracks[item["stem"]] = item
        except Exception as exc:  # noqa: BLE001
            errors.append(f"bad transcribe_manifest.json: {exc}")

    if transcripts.is_dir():
        folders = {p.name for p in transcripts.iterdir() if p.is_dir()}
        missing_dirs = sorted(set(by_id) - folders)
        extra_dirs = sorted(folders - set(by_id))
        if missing_dirs:
            errors.append(f"missing transcript folders: {len(missing_dirs)}")
        if extra_dirs:
            errors.append(f"unexpected transcript folders: {len(extra_dirs)}")

    for tid, row in sorted(by_id.items()):
        track_dir = transcripts / tid
        if not track_dir.is_dir():
            continue
        summary["transcripts_verified"] += 1

        meta_path = track_dir / "meta.json"
        meta = {}
        if not meta_path.is_file():
            errors.append(f"{tid}: meta.json missing")
        else:
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{tid}: bad meta.json: {exc}")
        if meta and meta.get("status") != "ok":
            errors.append(f"{tid}: meta.json status={meta.get('status')!r}")
        if meta and row.get("audio_sha256") and (
            meta.get("source_wav_sha256") != row["audio_sha256"]
        ):
            errors.append(f"{tid}: meta source_wav_sha256 mismatch")
        if meta and row.get("duration_s") is not None:
            try:
                diff = abs(float(meta["duration_s"]) - float(row["duration_s"]))
                if diff > 0.05:
                    errors.append(
                        f"{tid}: meta duration {meta['duration_s']} != "
                        f"manifest {row['duration_s']}"
                    )
            except (KeyError, TypeError, ValueError):
                errors.append(f"{tid}: invalid duration in meta/manifest")

        item = tm_tracks.get(tid)
        if item is None:
            if tm_tracks:
                errors.append(f"{tid}: missing from transcribe_manifest")
        else:
            if item.get("status") not in ("ok", "skipped"):
                errors.append(
                    f"{tid}: transcribe_manifest status={item.get('status')!r}"
                )
            if item.get("source_wav_sha256") != row.get("audio_sha256"):
                errors.append(
                    f"{tid}: transcribe_manifest source hash mismatch"
                )

        abc_path = track_dir / "score.abc"
        if not abc_path.is_file():
            errors.append(f"{tid}: score.abc missing")
        elif tid in abc_by_id:
            actual = abc_path.read_bytes()
            expected = abc_by_id[tid].encode("utf-8")
            if actual != expected:
                errors.append(f"{tid}: score.abc differs from pickle ABC_SCORE")
            else:
                summary["abc_matches"] += 1
            if item and item.get("abc_sha256"):
                if sha256_bytes(actual) != item["abc_sha256"]:
                    errors.append(f"{tid}: score.abc sha256 != manifest")

        for sidecar in REQUIRED_SIDECARS:
            summary["sidecars_expected"] += 1
            path = track_dir / sidecar
            if not path.is_file():
                errors.append(f"{tid}: sidecar missing: {sidecar}")
            elif path.stat().st_size == 0:
                errors.append(f"{tid}: sidecar empty: {sidecar}")
            else:
                summary["sidecars_present"] += 1

    return errors, summary


# --- symbolic metadata / timing sidecars ----------------------------------

def _lab_rows(path: Path) -> list[tuple[int, list[str]]]:
    rows: list[tuple[int, list[str]]] = []
    for lineno, raw in enumerate(
        Path(path).read_text(encoding="utf-8").splitlines(), 1
    ):
        line = raw.strip()
        if not line:
            continue
        fields = [f.strip() for f in line.split("\t")] if "\t" in line else line.split()
        fields = [f for f in fields if f != ""]
        if not fields:
            continue
        rows.append((lineno, fields))
    return rows


def _number(value: str, path: Path, lineno: int) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise ValueError(f"{path}:{lineno}: bad number {value!r}") from exc
    if not math.isfinite(number):
        raise ValueError(f"{path}:{lineno}: non-finite number {value!r}")
    return number


def _integer(value: str, path: Path, lineno: int) -> int:
    number = _number(value, path, lineno)
    if not number.is_integer():
        raise ValueError(f"{path}:{lineno}: expected integer, got {value!r}")
    return int(number)


def parse_downbeat_lab(path: Path) -> list[float]:
    out: list[float] = []
    for lineno, fields in _lab_rows(path):
        if len(fields) != 1:
            raise ValueError(f"{path}:{lineno}: expected 1 field")
        out.append(round(_number(fields[0], path, lineno), 6))
    return out


def parse_beat_lab(path: Path) -> list[list]:
    out: list[list] = []
    for lineno, fields in _lab_rows(path):
        if len(fields) != 4:
            raise ValueError(f"{path}:{lineno}: expected 4 fields")
        out.append([
            round(_number(fields[0], path, lineno), 6),
            _integer(fields[1], path, lineno),
            _integer(fields[2], path, lineno),
            _integer(fields[3], path, lineno),
        ])
    return out


def parse_ranged_lab(path: Path) -> list[list]:
    out: list[list] = []
    for lineno, fields in _lab_rows(path):
        if len(fields) < 3:
            raise ValueError(f"{path}:{lineno}: expected start end label")
        start = round(_number(fields[0], path, lineno), 6)
        end = round(_number(fields[1], path, lineno), 6)
        label = " ".join(fields[2:]).strip()
        if not label:
            raise ValueError(f"{path}:{lineno}: empty label")
        out.append([start, end, label])
    return out


def parse_melody_lab(path: Path) -> list[list]:
    out: list[list] = []
    for lineno, fields in _lab_rows(path):
        if len(fields) != 3:
            raise ValueError(f"{path}:{lineno}: expected start end pitch")
        out.append([
            round(_number(fields[0], path, lineno), 6),
            round(_number(fields[1], path, lineno), 6),
            _integer(fields[2], path, lineno),
        ])
    return out


def parse_score_sidecars(transcript_dir: Path) -> dict:
    """Parse all seven required .lab sidecars into compact lists."""
    d = Path(transcript_dir)
    key = parse_ranged_lab(d / "key.lab")
    beats = parse_beat_lab(d / "beat.lab")
    downbeats = parse_downbeat_lab(d / "downbeat.lab")
    chords = parse_ranged_lab(d / "chord.lab")
    structure = parse_ranged_lab(d / "structure.lab")
    vocal = parse_melody_lab(d / "melody_vocal.lab")
    instrumental = parse_melody_lab(d / "melody_instrumental.lab")
    return {
        "score_key": key,
        "score_beats": beats,
        "score_downbeats": downbeats,
        "score_chords": chords,
        "score_structure": structure,
        "score_melody_vocal": vocal,
        "score_melody_instrumental": instrumental,
    }


def validate_symbolic_track(
    track_id: str, columns: dict, duration_s: float, tolerance: float = 0.05
) -> list[str]:
    """Check timing bounds, ranged pairs, labels, pitches and non-empty data."""
    errors: list[str] = []
    if not math.isfinite(duration_s) or duration_s <= 0:
        return [f"{track_id}: invalid duration_s {duration_s!r}"]

    def check_time(value, where: str) -> None:
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            errors.append(f"{track_id}: {where}: non-finite time {value!r}")
        elif value < -tolerance or value > duration_s + tolerance:
            errors.append(
                f"{track_id}: {where}: time {value} outside "
                f"[0, {duration_s}]"
            )

    for col in ("score_key", "score_chords", "score_structure"):
        rows = columns.get(col)
        if not rows:
            errors.append(f"{track_id}: empty column {col}")
            continue
        for i, row in enumerate(rows):
            if not isinstance(row, list) or len(row) != 3:
                errors.append(f"{track_id}: {col}[{i}]: malformed row")
                continue
            start, end, label = row
            check_time(start, f"{col}[{i}].start")
            check_time(end, f"{col}[{i}].end")
            if end <= start:
                errors.append(
                    f"{track_id}: {col}[{i}]: invalid pair {start}..{end}"
                )
            if not isinstance(label, str) or not label.strip():
                errors.append(f"{track_id}: {col}[{i}]: empty label")

    beats = columns.get("score_beats")
    if not beats:
        errors.append(f"{track_id}: empty column score_beats")
    else:
        for i, row in enumerate(beats):
            if not isinstance(row, list) or len(row) != 4:
                errors.append(f"{track_id}: score_beats[{i}]: malformed row")
                continue
            check_time(row[0], f"score_beats[{i}].time")
            if not all(isinstance(v, int) for v in row[1:]):
                errors.append(f"{track_id}: score_beats[{i}]: bad meter data")

    downbeats = columns.get("score_downbeats")
    if not downbeats:
        errors.append(f"{track_id}: empty column score_downbeats")
    else:
        for i, t in enumerate(downbeats):
            check_time(t, f"score_downbeats[{i}]")

    for col in ("score_melody_vocal", "score_melody_instrumental"):
        rows = columns.get(col)
        if not rows:
            errors.append(f"{track_id}: empty column {col}")
            continue
        for i, row in enumerate(rows):
            if not isinstance(row, list) or len(row) != 3:
                errors.append(f"{track_id}: {col}[{i}]: malformed row")
                continue
            start, end, pitch = row
            check_time(start, f"{col}[{i}].start")
            check_time(end, f"{col}[{i}].end")
            if end <= start:
                errors.append(
                    f"{track_id}: {col}[{i}]: invalid pair {start}..{end}"
                )
            if not isinstance(pitch, int):
                errors.append(f"{track_id}: {col}[{i}]: non-integer pitch")
    return errors


def build_enriched(
    pickle_path: Path,
    out_path: Path,
    assets_root: Path,
    gcs_base: str = DEFAULT_GCS_BASE,
    *,
    manifest_path: Path | None = None,
    expected_tracks: int | None = DEFAULT_EXPECTED_TRACKS,
    tolerance: float = 0.05,
) -> dict:
    """Attach symbolic metadata and timing columns to a new pickle."""
    import pandas as pd  # deferred so bootstrap/verify stay stdlib-only

    src = Path(pickle_path)
    out = Path(out_path)
    if src.resolve() == out.resolve():
        raise ValueError("refusing to overwrite the source pickle; choose a new output path")
    if not src.is_file():
        raise FileNotFoundError(f"source pickle missing: {src}")
    input_hash = sha256_file(src)
    df = pd.read_pickle(src)
    if not hasattr(df, "columns") or not hasattr(df, "to_dict"):
        raise ValueError(f"pickle is not a pandas DataFrame: {src}")
    original_columns = list(df.columns)
    if expected_tracks is not None and len(df) != expected_tracks:
        raise ValueError(
            f"pickle has {len(df)} rows, expected {expected_tracks}"
        )
    for col in SYMBOLIC_COLUMNS:
        if col in df.columns:
            raise ValueError(f"source pickle already has column {col!r}")

    manifest_file = Path(manifest_path) if manifest_path else (
        Path(assets_root) / "corpus" / "manifest.jsonl"
    )
    manifest_rows = load_manifest_rows(manifest_file)
    by_id = {r["track_id"]: r for r in manifest_rows}
    errors: list[str] = []
    if expected_tracks is not None and len(manifest_rows) != expected_tracks:
        errors.append(
            f"manifest has {len(manifest_rows)} rows, expected {expected_tracks}"
        )
    pickle_ids = list(df["track_id"]) if "track_id" in df.columns else []
    if not pickle_ids:
        errors.append("pickle has no track_id column")
    missing_in_manifest = sorted(set(pickle_ids) - set(by_id))
    missing_in_pickle = sorted(set(by_id) - set(pickle_ids))
    if missing_in_manifest:
        errors.append(
            f"{len(missing_in_manifest)} pickle tracks missing from manifest"
        )
    if missing_in_pickle:
        errors.append(
            f"{len(missing_in_pickle)} manifest tracks missing from pickle"
        )

    base = gcs_base.rstrip("/")
    values: dict[str, list] = {col: [] for col in SYMBOLIC_COLUMNS}
    timing_counts = {col: 0 for col in SYMBOLIC_COLUMNS if col.startswith("score_")}
    tracks_with_timing = 0
    original_df = df.copy(deep=True)

    for idx, record in df.iterrows():
        tid = record.get("track_id")
        row = by_id.get(tid)
        if row is None:
            for col in SYMBOLIC_COLUMNS:
                values[col].append(None)
            continue
        duration = float(row["duration_s"])
        transcript_dir = Path(assets_root) / "transcripts" / str(tid)
        columns = parse_score_sidecars(transcript_dir)
        track_errors = validate_symbolic_track(
            str(tid), columns, duration, tolerance=tolerance
        )
        if track_errors:
            errors.extend(track_errors)
        values["duration_s"].append(duration)
        values["audio_sha256"].append(row.get("audio_sha256"))
        values["audio_uri"].append(
            f"{base}/audio/{row.get('maqam')}/{tid}.mp3"
        )
        for col, col_rows in columns.items():
            values[col].append(col_rows)
            timing_counts[col] += len(col_rows)
        if all(columns[c] for c in columns):
            tracks_with_timing += 1

    if errors:
        shown = "; ".join(errors[:20])
        more = f" (+{len(errors) - 20} more)" if len(errors) > 20 else ""
        raise ValueError(
            f"symbolic enrichment QA failed with {len(errors)} error(s): "
            f"{shown}{more}"
        )

    out_df = original_df.copy(deep=True)
    for col in SYMBOLIC_COLUMNS:
        out_df[col] = values[col]
    for col in original_columns:
        if not out_df[col].equals(original_df[col]):
            raise ValueError(f"original column {col!r} changed")
    for col, count in timing_counts.items():
        if count == 0:
            raise ValueError(f"timing column {col!r} is empty")

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    try:
        out_df.to_pickle(tmp)
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)

    after_hash = sha256_file(src)
    if after_hash != input_hash:
        raise RuntimeError("source pickle changed during enrichment")
    check = pd.read_pickle(out)
    if list(check.columns) != original_columns + list(SYMBOLIC_COLUMNS):
        raise RuntimeError("written pickle columns do not match expected schema")
    if len(check) != len(original_df):
        raise RuntimeError("written pickle row count changed")
    return {
        "input": str(src),
        "input_sha256": input_hash,
        "output": str(out),
        "output_sha256": sha256_file(out),
        "output_bytes": out.stat().st_size,
        "rows": len(check),
        "original_columns": original_columns,
        "added_columns": list(SYMBOLIC_COLUMNS),
        "timing_counts": timing_counts,
        "tracks_with_all_timing": tracks_with_timing,
        "qa_ok": True,
    }


def pending_stems_row(row: dict, gcs_base: str, derived_root: str,
                      now: str) -> dict:
    tid = row["track_id"]
    maqam = row["maqam"]
    base = gcs_base.rstrip("/")
    derived = derived_root.rstrip("/")
    artifact = (
        f"{derived}/scratch_stems_delete_after_alignment/"
        f"htdemucs-v1/{tid}/vocals.flac"
    )
    return {
        "track_id": tid,
        "maqam": maqam,
        "audio_uri": f"{base}/audio/{maqam}/{tid}.mp3",
        "audio_sha256": row.get("audio_sha256"),
        "status": "pending",
        "artifact_uri": artifact,
        "bytes": None,
        "sha256": None,
        "created_at": now,
        "updated_at": now,
        "started_at": None,
        "finished_at": None,
        "error": None,
    }


def pending_a1_row(row: dict, gcs_base: str, derived_root: str,
                   now: str) -> dict:
    tid = row["track_id"]
    maqam = row["maqam"]
    base = gcs_base.rstrip("/")
    derived = derived_root.rstrip("/")
    a1_dir = f"{derived}/a1/{tid}"
    words_uri = f"{a1_dir}/words.json"
    outcomes = {
        "words_json": {"uri": words_uri, "bytes": None, "sha256": None},
        "srt": {"uri": f"{a1_dir}/song.srt", "bytes": None, "sha256": None},
        "vtt": {"uri": f"{a1_dir}/song.vtt", "bytes": None, "sha256": None},
    }
    return {
        "track_id": tid,
        "maqam": maqam,
        "audio_uri": f"{base}/audio/{maqam}/{tid}.mp3",
        "audio_sha256": row.get("audio_sha256"),
        "status": "pending",
        "artifact_uri": words_uri,
        "artifacts": outcomes,
        "bytes": None,
        "sha256": None,
        "created_at": now,
        "updated_at": now,
        "started_at": None,
        "finished_at": None,
        "error": None,
        "qa": None,
    }


def manifest_bytes(rows: list[dict]) -> bytes:
    ordered = sorted(rows, key=lambda r: r["track_id"])
    payload = "\n".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True) for row in ordered
    ) + "\n"
    return payload.encode("utf-8")


def derived_path(root: str, rel: str) -> str:
    return f"{root.rstrip('/')}/{rel}"


def init_derived(
    manifest_file: Path,
    derived_root: str,
    gcs_base: str = DEFAULT_GCS_BASE,
    *,
    staging_dir: Path = DEFAULT_STAGING_DIR,
    force: bool = False,
) -> dict:
    """Create the derived layout, scratch README and pending stage manifests."""
    rows = load_manifest_rows(Path(manifest_file))
    now = utc_now()
    staging = Path(staging_dir)
    root = derived_root.rstrip("/")
    result: dict = {
        "derived_root": root,
        "tracks": len(rows),
        "created": [],
        "preserved": [],
        "readme_uri": derived_path(root, SCRATCH_README_REL),
    }

    readme_bytes = SCRATCH_README.encode("utf-8")
    readme_target = derived_path(root, SCRATCH_README_REL)
    if is_gcs(readme_target):
        if force or not gcs_exists(readme_target) or (
            gcs_read_bytes(readme_target) != readme_bytes
        ):
            publish_bytes(readme_bytes, readme_target, staging)
            result["created"].append(readme_target)
    else:
        write_atomic_bytes(Path(readme_target), readme_bytes)
        result["created"].append(readme_target)

    stage_specs = [
        (STEMS_MANIFEST, pending_stems_row),
        (A1_MANIFEST, pending_a1_row),
    ]
    for rel, builder in stage_specs:
        target = derived_path(root, rel)
        exists = gcs_exists(target) if is_gcs(target) else Path(target).exists()
        payload = manifest_bytes(
            [builder(row, gcs_base, root, now) for row in rows]
        )
        if exists and not force:
            result["preserved"].append(target)
            continue
        if is_gcs(target):
            publish_bytes(payload, target, staging)
        else:
            write_atomic_bytes(Path(target), payload)
        result["created"].append(target)
    return result


# --- GCS helpers, manifests, reconciliation --------------------------------

def md5_b64_file(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return base64.b64encode(h.digest()).decode("ascii")


def gcs_glob_escape(uri: str) -> str:
    return uri.replace("[", "[[]").replace("*", "[*]").replace("?", "[?]")


def object_metadata(uri: str) -> dict | None:
    """Return size and MD5 (base64) for a GCS/local object, or None."""
    if is_gcs(uri):
        proc = subprocess.run(
            ["gcloud", "storage", "ls", "--json", uri],
            capture_output=True, text=True,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        try:
            items = json.loads(proc.stdout)
        except json.JSONDecodeError:
            return None
        if not items:
            return None
        meta = items[0].get("metadata") or {}
        size = meta.get("size")
        try:
            size = int(size)
        except (TypeError, ValueError):
            return None
        return {"uri": uri, "size": size, "md5": meta.get("md5Hash")}
    path = Path(uri)
    if not path.is_file():
        return None
    return {
        "uri": uri,
        "size": path.stat().st_size,
        "md5": md5_b64_file(path),
        "sha256": sha256_file(path),
    }


def gcs_list_objects(prefix: str) -> dict[str, dict]:
    """List every object under one GCS prefix in a single gcloud call."""
    if not prefix.endswith("/"):
        prefix += "/"
    proc = subprocess.run(
        ["gcloud", "storage", "ls", "--recursive", "--json", prefix],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        err = proc.stderr.strip()
        if "matched no objects" in err.lower():
            return {}
        raise RuntimeError(f"could not list {prefix}: {err}")
    try:
        items = json.loads(proc.stdout or "[]")
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"bad JSON from gcloud storage ls {prefix}"
        ) from exc
    objects: dict[str, dict] = {}
    for item in items:
        if not isinstance(item, dict) or item.get("type") != "cloud_object":
            continue
        url = str(item.get("url", "")).split("#", 1)[0]
        meta = item.get("metadata") or {}
        try:
            size = int(meta.get("size"))
        except (TypeError, ValueError):
            continue
        objects[url] = {"uri": url, "size": size, "md5": meta.get("md5Hash")}
    return objects


def common_gcs_dir(uris: list[str]) -> str:
    """Return the directory prefix shared by a list of GCS URIs."""
    common = os.path.commonprefix(uris)
    if not common.endswith("/"):
        common = common.rsplit("/", 1)[0] + "/"
    return common


def fetch_uri(uri: str, dst: Path) -> None:
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    tmp.unlink(missing_ok=True)
    if is_gcs(uri):
        run_cmd(["gcloud", "storage", "cp", gcs_glob_escape(uri), str(tmp)])
    else:
        shutil.copy2(uri, tmp)
    tmp.replace(dst)


def extract_tar_member(tar_path: Path, member_name: str, dst: Path) -> None:
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tar_path, "r:*") as tf:
        try:
            member = tf.getmember(member_name)
        except KeyError as exc:
            raise FileNotFoundError(
                f"{member_name} not found in {tar_path}"
            ) from exc
        if not member.isfile():
            raise ValueError(f"tar member is not a regular file: {member_name}")
        src = tf.extractfile(member)
        if src is None:
            raise ValueError(f"could not read tar member: {member_name}")
        tmp = dst.with_name(dst.name + ".part")
        with open(tmp, "wb") as out:
            shutil.copyfileobj(src, out)
        tmp.replace(dst)


def resolve_source_audio(row: dict, assets_root: Path, dst: Path) -> str:
    """Fetch one source MP3 from local unpacked assets or the GCS tar."""
    root = Path(assets_root)
    tid = row["track_id"]
    maqam = row.get("maqam")
    if maqam:
        local = root / "audio" / maqam / f"{tid}.mp3"
        if local.is_file():
            shutil.copy2(local, dst)
            return str(local)
    uri = row.get("audio_uri")
    if uri and is_gcs(uri) and gcs_exists(uri):
        fetch_uri(uri, dst)
        return uri
    if uri and not is_gcs(uri) and Path(uri).is_file():
        fetch_uri(uri, dst)
        return uri
    if uri and is_gcs(uri) and maqam:
        tar_uri = f"{uri.rsplit('/', 2)[0]}/{maqam}.tar"
        local_tar = root / "audio" / f"{maqam}.tar"
        if not local_tar.is_file():
            fetch_uri(tar_uri, local_tar)
        member = f"audio/{maqam}/{tid}.mp3"
        extract_tar_member(local_tar, member, dst)
        return f"{tar_uri}#{member}"
    raise FileNotFoundError(f"source audio not found for {tid}")


def publish_file_verified(local_path: Path, target_uri: str) -> dict:
    """Copy a finished local file to target and verify bytes/hash there."""
    src = Path(local_path)
    if not src.is_file():
        raise FileNotFoundError(f"artifact to publish missing: {src}")
    size = src.stat().st_size
    digest = sha256_file(src)
    local_md5 = md5_b64_file(src)
    if is_gcs(target_uri):
        run_cmd(["gcloud", "storage", "cp", str(src), target_uri])
        info = object_metadata(target_uri)
        if info is None:
            raise RuntimeError(f"upload verify failed: missing {target_uri}")
        if info["size"] != size:
            raise RuntimeError(
                f"upload verify failed for {target_uri}: size "
                f"{info['size']} != {size}"
            )
        if info.get("md5"):
            if info["md5"] != local_md5:
                raise RuntimeError(
                    f"upload verify failed for {target_uri}: md5 mismatch"
                )
        elif sha256_bytes(gcs_read_bytes(target_uri)) != digest:
            raise RuntimeError(
                f"upload verify failed for {target_uri}: sha256 mismatch"
            )
    else:
        dst = Path(target_uri)
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".part")
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
        if dst.stat().st_size != size or sha256_file(dst) != digest:
            raise RuntimeError(f"write verify failed for {dst}")
    return {"uri": target_uri, "bytes": size, "sha256": digest}


def stage_manifest_target(derived_root: str, stage: str) -> str:
    rel = STEMS_MANIFEST if stage == "stems" else A1_MANIFEST
    return derived_path(derived_root, rel)


def stage_manifest_local_path(derived_root: str, stage: str,
                              work_dir: Path) -> Path:
    target = stage_manifest_target(derived_root, stage)
    if is_gcs(target):
        return Path(work_dir) / "manifests" / f"{stage}.jsonl"
    return Path(target)


def load_stage_manifest(derived_root: str, stage: str,
                        work_dir: Path) -> dict[str, dict]:
    target = stage_manifest_target(derived_root, stage)
    local = stage_manifest_local_path(derived_root, stage, work_dir)
    if is_gcs(target):
        if not gcs_exists(target):
            raise FileNotFoundError(f"stage manifest missing on GCS: {target}")
        write_atomic_bytes(local, gcs_read_bytes(target))
    rows = load_manifest_rows(local)
    return {row["track_id"]: row for row in rows}


def save_stage_manifest(rows: dict[str, dict], derived_root: str, stage: str,
                        work_dir: Path) -> None:
    target = stage_manifest_target(derived_root, stage)
    payload = manifest_bytes(list(rows.values()))
    local = stage_manifest_local_path(derived_root, stage, work_dir)
    write_atomic_bytes(local, payload)
    if is_gcs(target):
        run_cmd(["gcloud", "storage", "cp", str(local), target])
        info = object_metadata(target)
        if info is None or info["size"] != len(payload):
            raise RuntimeError(f"manifest upload verify failed: {target}")


def _row_artifacts(row: dict, stage: str) -> list[dict]:
    if stage == "stems":
        return [{
            "uri": row.get("artifact_uri"),
            "bytes": row.get("bytes"),
            "sha256": row.get("sha256"),
        }]
    arts = row.get("artifacts") or {}
    out = []
    for key in ("words_json", "srt", "vtt"):
        art = arts.get(key) or {}
        out.append({
            "uri": art.get("uri"),
            "bytes": art.get("bytes"),
            "sha256": art.get("sha256"),
        })
    return out


def reconcile_stage_manifest(rows: dict[str, dict], stage: str,
                             now: str | None = None) -> dict:
    """Reset stale running rows and redo done rows with bad/missing objects."""
    now = now or utc_now()
    stats = {"reset_running": 0, "marked_stale": 0, "verified_done": 0}
    gcs_uris = []
    for row in rows.values():
        if row.get("status") != "done":
            continue
        for art in _row_artifacts(row, stage):
            uri = art.get("uri")
            if uri and is_gcs(uri):
                gcs_uris.append(uri)
    gcs_index = (
        gcs_list_objects(common_gcs_dir(gcs_uris)) if gcs_uris else None
    )
    for row in rows.values():
        status = row.get("status")
        if status == "running":
            row["status"] = "pending"
            row["updated_at"] = now
            row["started_at"] = None
            row["error"] = "stale running row reset on startup"
            stats["reset_running"] += 1
        elif status == "done":
            reason = None
            for art in _row_artifacts(row, stage):
                uri = art.get("uri")
                expected_bytes = art.get("bytes")
                if not uri or expected_bytes is None:
                    reason = "missing artifact metadata"
                    break
                if is_gcs(uri):
                    info = gcs_index.get(uri) if gcs_index is not None else None
                else:
                    info = object_metadata(uri)
                if info is None:
                    reason = f"missing object {uri}"
                    break
                if info["size"] != expected_bytes:
                    reason = (
                        f"size {info['size']} != {expected_bytes} for {uri}"
                    )
                    break
                if art.get("sha256") and info.get("sha256") and (
                    info["sha256"] != art["sha256"]
                ):
                    reason = f"sha256 mismatch for {uri}"
                    break
            if reason:
                row["status"] = "pending"
                row["updated_at"] = now
                row["started_at"] = None
                row["finished_at"] = None
                row["bytes"] = None
                row["sha256"] = None
                row["error"] = f"stale: {reason}"
                if stage == "a1":
                    for art in (row.get("artifacts") or {}).values():
                        art["bytes"] = None
                        art["sha256"] = None
                stats["marked_stale"] += 1
            else:
                stats["verified_done"] += 1
    return stats


def manifest_status_counts(rows: dict[str, dict]) -> dict:
    counts = {"total": len(rows), "pending": 0, "running": 0,
              "done": 0, "failed": 0}
    for row in rows.values():
        status = row.get("status", "pending")
        if status not in counts:
            counts[status] = 0
        counts[status] += 1
    return counts


def _default_device() -> str:
    try:
        import torch
        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:  # noqa: BLE001
        return "cpu"


def _temp_root(work_dir: Path) -> Path:
    root = Path(work_dir) / "tmp"
    root.mkdir(parents=True, exist_ok=True)
    return root


# --- separation queue ------------------------------------------------------

def separate_with_demucs(source: Path, out_flac: Path, device: str,
                         *, model: str = "htdemucs", shifts: int = 1,
                         overlap: float = 0.25,
                         segment: int | None = None) -> Path:
    """Run Demucs two-stem separation and convert vocals to PCM_16 FLAC."""
    source = Path(source)
    out_flac = Path(out_flac)
    demucs_dir = out_flac.parent / "demucs"
    cmd = [
        sys.executable, "-m", "demucs", "--two-stems=vocals",
        "-n", model, "-d", device, "--shifts", str(shifts),
        "--overlap", str(overlap), "-o", str(demucs_dir),
    ]
    if segment:
        cmd += ["--segment", str(segment)]
    cmd.append(str(source))
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)
    vocals_wav = demucs_dir / model / source.stem / "vocals.wav"
    if not vocals_wav.is_file():
        raise FileNotFoundError(f"Demucs did not write {vocals_wav}")
    import numpy as np
    import soundfile as sf

    data, sr = sf.read(str(vocals_wav), always_2d=True, dtype="int16")
    if not len(data):
        raise ValueError("demucs produced an empty vocal stem")
    rms = float(np.sqrt(np.mean(np.square(data.astype("float32") / 32768.0))))
    if not math.isfinite(rms) or rms < 1e-6:
        raise ValueError(f"demucs vocal stem is silent (rms={rms})")
    out_flac.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_flac.with_name(out_flac.name + ".tmp")
    sf.write(str(tmp), data, sr, format="FLAC", subtype="PCM_16")
    tmp.replace(out_flac)
    return out_flac


def run_separation_queue(
    derived_root: str = DEFAULT_DERIVED_ROOT,
    *,
    device: str | None = None,
    limit: int | None = None,
    max_minutes: float = 0.0,
    max_failures: int = 5,
    force: bool = False,
    dry_run: bool = False,
    work_dir: Path = DEFAULT_WORK_DIR,
    assets_root: Path = DEFAULT_ASSETS_ROOT,
    separator=None,
) -> dict:
    """Process the resumable separation queue one track at a time."""
    device = device or _default_device()
    work_dir = Path(work_dir)
    separator = separator or separate_with_demucs
    rows = load_stage_manifest(derived_root, "stems", work_dir)
    recon = reconcile_stage_manifest(rows, "stems")
    if recon["reset_running"] or recon["marked_stale"]:
        save_stage_manifest(rows, derived_root, "stems", work_dir)

    ordered = [rows[k] for k in sorted(rows)]
    if limit:
        ordered = ordered[:limit]
    started = time.monotonic()
    deadline = started + max_minutes * 60 if max_minutes else None
    done = skipped = failed = 0
    consecutive_failures = 0
    stopped = None
    log_entries = []

    for i, row in enumerate(ordered, 1):
        tid = row["track_id"]
        if deadline and time.monotonic() >= deadline:
            stopped = "time_budget"
            print(f"[sep] time budget reached after {i-1}/{len(ordered)}")
            break
        if row.get("status") == "done" and not force:
            skipped += 1
            print(f"[sep] {i}/{len(ordered)} skip verified done: {tid}",
                  flush=True)
            continue
        if dry_run:
            print(f"[sep] {i}/{len(ordered)} would separate: {tid}")
            continue
        now = utc_now()
        row.update({
            "status": "running",
            "started_at": now,
            "updated_at": now,
            "finished_at": None,
            "error": None,
        })
        save_stage_manifest(rows, derived_root, "stems", work_dir)
        tmp = Path(tempfile.mkdtemp(prefix=f"sep-{tid[:8]}-",
                                    dir=str(_temp_root(work_dir))))
        try:
            source = tmp / "source.mp3"
            resolve_source_audio(row, assets_root, source)
            actual_sha = sha256_file(source)
            if row.get("audio_sha256") and actual_sha != row["audio_sha256"]:
                raise ValueError(
                    f"source audio sha256 mismatch: {actual_sha} != "
                    f"{row['audio_sha256']}"
                )
            vocals = tmp / "vocals.flac"
            t0 = time.monotonic()
            result = separator(source, vocals, device)
            sep_s = round(time.monotonic() - t0, 3)
            if result is not None:
                vocals = Path(result)
            if not vocals.is_file() or vocals.stat().st_size == 0:
                raise ValueError("separator produced no non-empty vocal FLAC")
            t1 = time.monotonic()
            meta = publish_file_verified(vocals, row["artifact_uri"])
            upload_s = round(time.monotonic() - t1, 3)
            now = utc_now()
            row.update({
                "status": "done",
                "bytes": meta["bytes"],
                "sha256": meta["sha256"],
                "finished_at": now,
                "updated_at": now,
                "error": None,
                "separate_s": sep_s,
                "upload_s": upload_s,
                "device": device,
                "model": "htdemucs",
            })
            save_stage_manifest(rows, derived_root, "stems", work_dir)
            done += 1
            consecutive_failures = 0
            msg = (f"[sep] {i}/{len(ordered)} done {tid} "
                   f"bytes={meta['bytes']} sep={sep_s}s upload={upload_s}s")
            print(msg, flush=True)
            log_entries.append(msg)
        except Exception as exc:  # noqa: BLE001 - per-track isolation
            now = utc_now()
            row.update({
                "status": "failed",
                "bytes": None,
                "sha256": None,
                "updated_at": now,
                "finished_at": now,
                "error": f"{type(exc).__name__}: {exc}",
            })
            try:
                save_stage_manifest(rows, derived_root, "stems", work_dir)
            except Exception as save_exc:  # noqa: BLE001
                print(f"[fatal] cannot save stems manifest: {save_exc}",
                      file=sys.stderr)
                return {
                    "stage": "separate", "exit_code": 2,
                    "error": f"manifest save failed: {save_exc}",
                }
            failed += 1
            consecutive_failures += 1
            print(f"[sep] {i}/{len(ordered)} FAILED {tid}: {exc}",
                  file=sys.stderr, flush=True)
            log_entries.append(f"FAILED {tid}: {exc}")
            if max_failures and consecutive_failures >= max_failures:
                stopped = "max_failures"
                print(f"[sep] {consecutive_failures} consecutive failures; "
                      "stopping", file=sys.stderr, flush=True)
                break
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    elapsed = round(time.monotonic() - started, 3)
    exit_code = 2 if stopped == "max_failures" else (1 if failed else 0)
    return {
        "stage": "separate",
        "selected": len(ordered),
        "done": done,
        "skipped": skipped,
        "failed": failed,
        "reconciled": recon,
        "elapsed_s": elapsed,
        "stopped": stopped,
        "exit_code": exit_code,
        "manifest": stage_manifest_target(derived_root, "stems"),
        "log": log_entries,
    }


# --- alignment queue -------------------------------------------------------

def default_model_for_repo(repo: Path) -> str:
    models_file = Path(repo) / "bench" / "models.txt"
    if models_file.is_file():
        for line in models_file.read_text(encoding="utf-8").splitlines():
            model = line.split("#", 1)[0].strip()
            if model:
                return model
    return "akbargherbal/wav2vec2-large-xlsr-53-arabic"


def load_plain_lyrics(pickle_path: Path) -> dict[str, str]:
    records = load_pickle_records(Path(pickle_path))
    return {
        str(r["track_id"]): (r.get("plain") or "")
        for r in records if r.get("track_id")
    }


def run_a1_aligner(
    track_id: str, stem_path: Path, lyrics_path: Path, out_dir: Path,
    device: str, *, model: str | None = None,
    lock_path: Path | None = None, repo_root: Path | None = None,
) -> dict:
    """Run scripts/a1_align_run.py on one saved vocal stem."""
    repo = Path(repo_root) if repo_root else Path(__file__).resolve().parents[1]
    model = model or default_model_for_repo(repo)
    lock = Path(lock_path) if lock_path else repo / "bench" / "models.lock"
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    songs_file = out_dir / "songs.json"
    songs_file.write_text(json.dumps([{
        "name": track_id,
        "audio": str(Path(stem_path).resolve()),
        "caption": str(Path(lyrics_path).resolve()),
        "stems_dir": str(Path(stem_path).resolve()),
    }], ensure_ascii=False), encoding="utf-8")
    a1_out = out_dir / "a1"
    cmd = [
        sys.executable, "-u", str(repo / "scripts" / "a1_align_run.py"),
        "--songs", str(songs_file), "--data-dir", str(out_dir),
        "--out", str(a1_out), "--skip-separation", "--no-player",
        "--device", device, "--model", model,
    ]
    if lock.is_file():
        cmd += ["--lock", str(lock)]
    print("+", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd)
    if proc.returncode != 0:
        raise RuntimeError(f"A1 exited with code {proc.returncode}")
    base = a1_out / track_id
    paths = {
        "words_json": base.with_name(base.name + ".words.json"),
        "srt": base.with_name(base.name + ".srt"),
        "vtt": base.with_name(base.name + ".vtt"),
    }
    missing = [str(p) for p in paths.values() if not p.is_file()]
    if missing:
        raise FileNotFoundError(f"A1 outputs missing: {', '.join(missing)}")
    return {key: str(path) for key, path in paths.items()}


def extract_alignment_qa(record: dict) -> dict:
    qa = dict(record.get("qa") or {})
    repeats = record.get("repeats") or {}
    energy = record.get("energy") or {}
    return {
        "n_words_in": record.get("n_words_in"),
        "n_words_aligned": record.get("n_words_aligned"),
        "duration_s": record.get("duration_s"),
        "coverage": qa.get("coverage"),
        "monotone_starts": qa.get("monotone_starts"),
        "overlaps": qa.get("overlaps"),
        "zero_length_words": qa.get("zero_length_words"),
        "max_gap_s": qa.get("max_gap_s"),
        "word_dur_max_s": qa.get("word_dur_max_s"),
        "words_per_min": qa.get("words_per_min"),
        "on_off_ratio": energy.get("on_off_ratio"),
        "lead_silence_s": record.get("lead_silence_s"),
        "intro_violation": record.get("intro_violation"),
        "line_mapping": record.get("line_mapping"),
        "warnings": record.get("warnings", []),
        "suspected_extra_rendition": repeats.get("suspected_extra_rendition"),
        "repeat_gate_skipped": repeats.get("skipped"),
    }


def _staged_record_valid(tracks_root: Path, tid: str, record: dict,
                         file_map: dict[str, str]) -> bool:
    arts = record.get("artifacts")
    if not isinstance(arts, dict):
        return False
    for key, final_name in file_map.items():
        meta = arts.get(key) or {}
        path = tracks_root / tid / final_name
        if not path.is_file() or path.stat().st_size == 0:
            return False
        if meta.get("bytes") != path.stat().st_size:
            return False
        if meta.get("sha256") != sha256_file(path):
            return False
    return True


def load_staged_record(tracks_root: Path, records_root: Path, tid: str,
                       file_map: dict[str, str]) -> dict | None:
    path = records_root / f"{tid}.json"
    if not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not _staged_record_valid(tracks_root, tid, record, file_map):
        return None
    return record


def remove_staged_track(tracks_root: Path, records_root: Path, tid: str) -> None:
    shutil.rmtree(tracks_root / tid, ignore_errors=True)
    (records_root / f"{tid}.json").unlink(missing_ok=True)


def publish_alignment_batch(
    pending: dict[str, dict],
    rows: dict[str, dict],
    derived_root: str,
    tracks_root: Path,
    file_map: dict[str, str],
) -> float:
    """Upload all staged alignment outputs in one bulk copy and verify them."""
    if not pending:
        return 0.0
    t0 = time.monotonic()
    base = derived_path(derived_root, "a1").rstrip("/")
    if is_gcs(derived_root):
        layout_ok = all(
            ((rows[tid].get("artifacts") or {}).get(key) or {}).get("uri")
            == f"{base}/{tid}/{final_name}"
            for tid in pending
            for key, final_name in file_map.items()
        )
        if layout_ok:
            run_cmd([
                "gcloud", "storage", "rsync", "--recursive",
                str(tracks_root), base,
            ])
            objects = gcs_list_objects(base + "/")
            for tid in pending:
                for key, final_name in file_map.items():
                    uri = rows[tid]["artifacts"][key]["uri"]
                    local = tracks_root / tid / final_name
                    info = objects.get(uri)
                    if info is None:
                        raise RuntimeError(
                            f"upload verify failed: missing {uri}"
                        )
                    size = local.stat().st_size
                    if info["size"] != size:
                        raise RuntimeError(
                            f"upload verify failed for {uri}: size "
                            f"{info['size']} != {size}"
                        )
                    if info.get("md5"):
                        if info["md5"] != md5_b64_file(local):
                            raise RuntimeError(
                                f"upload verify failed for {uri}: md5 mismatch"
                            )
                    elif sha256_bytes(gcs_read_bytes(uri)) != sha256_file(local):
                        raise RuntimeError(
                            f"upload verify failed for {uri}: sha256 mismatch"
                        )
        else:
            for tid in pending:
                for key, final_name in file_map.items():
                    publish_file_verified(
                        tracks_root / tid / final_name,
                        rows[tid]["artifacts"][key]["uri"],
                    )
    else:
        for tid in pending:
            for key, final_name in file_map.items():
                publish_file_verified(
                    tracks_root / tid / final_name,
                    rows[tid]["artifacts"][key]["uri"],
                )
    return round(time.monotonic() - t0, 3)


def run_alignment_queue(
    derived_root: str = DEFAULT_DERIVED_ROOT,
    *,
    pickle_path: Path = DEFAULT_ENRICHED_PICKLE,
    lyrics_by_id: dict[str, str] | None = None,
    device: str | None = None,
    limit: int | None = None,
    max_minutes: float = 0.0,
    max_failures: int = 5,
    force: bool = False,
    dry_run: bool = False,
    work_dir: Path = DEFAULT_WORK_DIR,
    aligner=None,
    model: str | None = None,
    lock_path: Path | None = None,
    repo_root: Path | None = None,
    stem_cache_dir: Path | None = None,
) -> dict:
    """Align tracks locally, then upload all new outputs in one bulk pass."""
    device = device or _default_device()
    work_dir = Path(work_dir)
    rows = load_stage_manifest(derived_root, "a1", work_dir)
    stems_rows = load_stage_manifest(derived_root, "stems", work_dir)
    recon = reconcile_stage_manifest(rows, "a1")
    if recon["reset_running"] or recon["marked_stale"]:
        save_stage_manifest(rows, derived_root, "a1", work_dir)
    lyrics = lyrics_by_id if lyrics_by_id is not None else load_plain_lyrics(
        pickle_path
    )

    if aligner is None:
        def aligner(tid, stem, lyrics_file, out_dir, dev):
            return run_a1_aligner(
                tid, stem, lyrics_file, out_dir, dev, model=model,
                lock_path=lock_path, repo_root=repo_root,
            )

    ordered = [rows[k] for k in sorted(rows)]
    if limit:
        ordered = ordered[:limit]
    started = time.monotonic()
    deadline = started + max_minutes * 60 if max_minutes else None
    done = skipped = failed = 0
    consecutive_failures = 0
    dirty = bool(recon["reset_running"] or recon["marked_stale"])
    stopped = None
    log_entries = []
    file_map = {
        "words_json": "words.json",
        "srt": "song.srt",
        "vtt": "song.vtt",
    }
    model_name = model or default_model_for_repo(
        Path(repo_root) if repo_root
        else Path(__file__).resolve().parents[1]
    )
    stage_root = work_dir / "a1_staged"
    tracks_root = stage_root / "tracks"
    records_root = stage_root / "records"
    tracks_root.mkdir(parents=True, exist_ok=True)
    records_root.mkdir(parents=True, exist_ok=True)
    cache_dir = (
        Path(stem_cache_dir) if stem_cache_dir
        else work_dir / "stems-cache"
    )

    for row in ordered:
        tid = row["track_id"]
        if row.get("status") == "done" and not force:
            remove_staged_track(tracks_root, records_root, tid)

    if is_gcs(derived_root) and not dry_run:
        needed = [
            row["track_id"] for row in ordered
            if row.get("status") != "done" or force
        ]
        missing = [
            tid for tid in needed
            if not (cache_dir / tid / "vocals.flac").is_file()
        ]
        if missing:
            scratch = derived_path(
                derived_root,
                "scratch_stems_delete_after_alignment/htdemucs-v1",
            )
            print(
                f"[align] prefetching {len(needed)} vocal stems in one bulk "
                f"copy to {cache_dir}",
                flush=True,
            )
            run_cmd([
                "gcloud", "storage", "rsync", "--recursive",
                scratch.rstrip("/") + "/", str(cache_dir),
            ])

    pending: dict[str, dict] = {}

    for i, row in enumerate(ordered, 1):
        tid = row["track_id"]
        if deadline and time.monotonic() >= deadline:
            stopped = "time_budget"
            print(f"[align] time budget reached after {i-1}/{len(ordered)}")
            break
        if row.get("status") == "done" and not force:
            skipped += 1
            print(f"[align] {i}/{len(ordered)} skip verified done: {tid}",
                  flush=True)
            continue
        if dry_run:
            print(f"[align] {i}/{len(ordered)} would align: {tid}")
            continue
        now = utc_now()
        row.update({
            "status": "running",
            "started_at": now,
            "updated_at": now,
            "finished_at": None,
            "error": None,
        })
        tmp = Path(tempfile.mkdtemp(prefix=f"align-{tid[:8]}-",
                                    dir=str(_temp_root(work_dir))))
        try:
            record = None if force else load_staged_record(
                tracks_root, records_root, tid, file_map
            )
            if record is not None:
                pending[tid] = record
                done += 1
                consecutive_failures = 0
                msg = (
                    f"[align] {i}/{len(ordered)} reuse staged {tid} "
                    f"align={record.get('align_s')}s "
                    f"words={(record.get('qa') or {}).get('n_words_aligned')}/"
                    f"{(record.get('qa') or {}).get('n_words_in')} "
                    f"repeat={(record.get('qa') or {}).get('suspected_extra_rendition')}"
                )
                print(msg, flush=True)
                log_entries.append(msg)
                continue

            stem_row = stems_rows.get(tid)
            if not stem_row or stem_row.get("status") != "done":
                raise ValueError("vocal stem is not verified done in stems.jsonl")
            stem_uri = stem_row.get("artifact_uri")
            if not stem_uri:
                raise ValueError("stems manifest row has no artifact_uri")
            if is_gcs(stem_uri):
                cached = cache_dir / tid / "vocals.flac"
                if cached.is_file():
                    stem_path = cached
                else:
                    stem_path = tmp / "vocals.flac"
                    fetch_uri(stem_uri, stem_path)
            else:
                stem_path = Path(stem_uri)
                if not stem_path.is_file():
                    raise ValueError("vocal stem file is missing")
            if stem_row.get("bytes") is not None and (
                stem_path.stat().st_size != stem_row["bytes"]
            ):
                raise ValueError(
                    f"stem size {stem_path.stat().st_size} != "
                    f"{stem_row['bytes']}"
                )
            if stem_row.get("sha256") and (
                sha256_file(stem_path) != stem_row["sha256"]
            ):
                raise ValueError("stem sha256 mismatch")

            text = lyrics.get(tid)
            if not text:
                raise ValueError("missing plain lyrics for track")
            lyrics_path = tmp / "lyrics.txt"
            write_atomic_text(lyrics_path, text)

            out_dir = tmp / "out"
            t0 = time.monotonic()
            out_paths = aligner(tid, stem_path, lyrics_path, out_dir, device)
            align_s = round(time.monotonic() - t0, 3)
            if not isinstance(out_paths, dict):
                raise ValueError("aligner did not return an output map")
            missing = [k for k in file_map if not out_paths.get(k)]
            if missing:
                raise ValueError(f"aligner missing outputs: {', '.join(missing)}")

            staged_dir = tracks_root / tid
            staged_dir.mkdir(parents=True, exist_ok=True)
            art_meta = {}
            sealed: dict[str, Path] = {}
            for key, final_name in file_map.items():
                src = Path(out_paths[key])
                if not src.is_file() or src.stat().st_size == 0:
                    raise ValueError(f"aligner output missing/empty: {src}")
                dst = staged_dir / final_name
                data = src.read_bytes()
                write_atomic_bytes(dst, data)
                sealed[key] = dst
                art_meta[key] = {
                    "bytes": len(data),
                    "sha256": sha256_bytes(data),
                }

            record = json.loads(
                sealed["words_json"].read_text(encoding="utf-8")
            )
            qa = extract_alignment_qa(record)
            for key in file_map:
                art = (row.get("artifacts") or {}).get(key)
                if not isinstance(art, dict) or not art.get("uri"):
                    raise ValueError(f"alignment manifest missing URI for {key}")
            now = utc_now()
            rec = {
                "track_id": tid,
                "align_s": align_s,
                "device": device,
                "model": model_name,
                "finished_at": now,
                "qa": qa,
                "artifacts": art_meta,
            }
            write_atomic_text(
                records_root / f"{tid}.json",
                json.dumps(rec, ensure_ascii=False, sort_keys=True),
            )
            pending[tid] = rec
            done += 1
            consecutive_failures = 0
            msg = (
                f"[align] {i}/{len(ordered)} staged {tid} "
                f"align={align_s}s "
                f"words={qa.get('n_words_aligned')}/{qa.get('n_words_in')} "
                f"repeat={qa.get('suspected_extra_rendition')}"
            )
            print(msg, flush=True)
            log_entries.append(msg)
        except Exception as exc:  # noqa: BLE001 - per-track isolation
            now = utc_now()
            row.update({
                "status": "failed",
                "bytes": None,
                "sha256": None,
                "updated_at": now,
                "finished_at": now,
                "error": f"{type(exc).__name__}: {exc}",
            })
            if isinstance(row.get("artifacts"), dict):
                for art in row["artifacts"].values():
                    if isinstance(art, dict):
                        art["bytes"] = None
                        art["sha256"] = None
            dirty = True
            failed += 1
            consecutive_failures += 1
            print(f"[align] {i}/{len(ordered)} FAILED {tid}: {exc}",
                  file=sys.stderr, flush=True)
            log_entries.append(f"FAILED {tid}: {exc}")
            remove_staged_track(tracks_root, records_root, tid)
            pending.pop(tid, None)
            if max_failures and consecutive_failures >= max_failures:
                stopped = "max_failures"
                print(f"[align] {consecutive_failures} consecutive failures; "
                      "stopping", file=sys.stderr, flush=True)
                break
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    batch_upload_s = 0.0
    if pending:
        try:
            batch_upload_s = publish_alignment_batch(
                pending, rows, derived_root, tracks_root, file_map
            )
            share = round(batch_upload_s / len(pending), 3)
            now = utc_now()
            for tid, rec in pending.items():
                row = rows[tid]
                artifacts = row["artifacts"]
                for key, final_name in file_map.items():
                    local = tracks_root / tid / final_name
                    artifacts[key]["bytes"] = local.stat().st_size
                    artifacts[key]["sha256"] = sha256_file(local)
                row.update({
                    "status": "done",
                    "bytes": artifacts["words_json"]["bytes"],
                    "sha256": artifacts["words_json"]["sha256"],
                    "finished_at": rec.get("finished_at") or now,
                    "updated_at": now,
                    "error": None,
                    "align_s": rec.get("align_s"),
                    "upload_s": share,
                    "device": rec.get("device"),
                    "model": rec.get("model"),
                    "qa": rec.get("qa"),
                })
                dirty = True
            print(
                f"[align] bulk uploaded {len(pending)} tracks in "
                f"{batch_upload_s}s",
                flush=True,
            )
            log_entries.append(
                f"bulk upload {len(pending)} tracks {batch_upload_s}s"
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[fatal] alignment upload failed: {exc}",
                  file=sys.stderr, flush=True)
            return {
                "stage": "align", "exit_code": 2,
                "error": f"alignment upload failed: {exc}",
            }

    if dirty:
        try:
            save_stage_manifest(rows, derived_root, "a1", work_dir)
        except Exception as save_exc:  # noqa: BLE001
            print(f"[fatal] cannot save a1 manifest: {save_exc}",
                  file=sys.stderr)
            return {
                "stage": "align", "exit_code": 2,
                "error": f"manifest save failed: {save_exc}",
            }
        for tid in pending:
            remove_staged_track(tracks_root, records_root, tid)

    elapsed = round(time.monotonic() - started, 3)
    exit_code = 2 if stopped == "max_failures" else (1 if failed else 0)
    return {
        "stage": "align",
        "selected": len(ordered),
        "done": done,
        "skipped": skipped,
        "failed": failed,
        "uploaded": len(pending),
        "batch_upload_s": batch_upload_s,
        "reconciled": recon,
        "elapsed_s": elapsed,
        "stopped": stopped,
        "exit_code": exit_code,
        "manifest": stage_manifest_target(derived_root, "a1"),
        "log": log_entries,
    }


def alignment_fields_from_record(
    record: dict, artifacts: dict, duration_s: float,
) -> tuple[list[dict], list[dict], dict, dict]:
    """Turn one A1 `words.json` record into the four alignment columns."""
    words = record.get("words") or []
    lines = record.get("lines") or []
    if not words:
        raise ValueError("words.json has no words")
    if not lines:
        raise ValueError("words.json has no lines")
    if duration_s <= 0:
        raise ValueError("track duration is not positive")
    spans_by_line: dict[int, list[tuple[float, float]]] = {}
    out_words = []
    for word in words:
        try:
            start = float(word["start"])
            end = float(word["end"])
            line = int(word["line"])
            text = str(word["word"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"bad word record: {word!r}") from exc
        if not text:
            raise ValueError("empty word text")
        if start < 0 or end < start:
            raise ValueError(f"bad word span {start}..{end}")
        if end > duration_s + 0.05:
            raise ValueError(f"word end {end} past duration {duration_s}")
        spans_by_line.setdefault(line, []).append((start, end))
        out_words.append({
            "word": text, "start": start, "end": end, "line": line,
        })
    out_lines = []
    seen = set()
    for line in lines:
        try:
            index = int(line["i"])
            text = str(line["text"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"bad line record: {line!r}") from exc
        if index in seen:
            raise ValueError(f"duplicate line index {index}")
        seen.add(index)
        spans = spans_by_line.get(index) or []
        if not spans:
            raise ValueError(f"line {index} has no aligned words")
        if not text:
            raise ValueError(f"line {index} has no text")
        out_lines.append({
            "line": index,
            "text": text,
            "start": min(start for start, _ in spans),
            "end": max(end for _, end in spans),
        })
    stray = sorted(set(spans_by_line) - seen)
    if stray:
        raise ValueError(f"words point at missing lines: {stray[:5]}")
    qa = {"status": "done"}
    qa.update(extract_alignment_qa(record))
    if qa.get("n_words_in") is None:
        qa["n_words_in"] = len(words)
    if qa.get("n_words_aligned") is None:
        qa["n_words_aligned"] = len(words)
    uris = {}
    for key in A1_ARTIFACT_FILES:
        uri = (artifacts.get(key) or {}).get("uri")
        if not uri:
            raise ValueError(f"missing artifact URI for {key}")
        uris[key] = uri
    return out_words, out_lines, qa, uris


def export_alignment(
    pickle_path: Path = DEFAULT_ENRICHED_PICKLE,
    derived_root: str = DEFAULT_DERIVED_ROOT,
    *,
    out: Path | None = None,
    work_dir: Path = DEFAULT_WORK_DIR,
    a1_dir: Path | None = None,
    expected_tracks: int = DEFAULT_EXPECTED_TRACKS,
) -> dict:
    """Merge verified A1 words, lines, QA and URIs into the enriched pickle."""
    import pandas as pd

    src = Path(pickle_path)
    dest = Path(out) if out else src
    work_dir = Path(work_dir)
    df = pd.read_pickle(src)
    base_columns = [c for c in df.columns if c not in ALIGNMENT_COLUMNS]
    if len(df) != expected_tracks:
        raise ValueError(f"expected {expected_tracks} rows, found {len(df)}")
    missing = [c for c in SYMBOLIC_COLUMNS if c not in base_columns]
    if missing:
        raise ValueError(
            f"enriched pickle is missing timing columns: {missing}"
        )

    manifest = load_stage_manifest(derived_root, "a1", work_dir)
    if is_gcs(derived_root):
        if a1_dir is None:
            a1_dir = work_dir / "a1-export"
        a1_dir = Path(a1_dir)
        needed = [
            row["track_id"] for row in manifest.values()
            if row.get("status") == "done"
        ]
        have_all = bool(needed) and all(
            (a1_dir / tid / name).is_file()
            for tid in needed
            for name in A1_ARTIFACT_FILES.values()
        )
        if not have_all:
            base = derived_path(derived_root, "a1").rstrip("/")
            run_cmd([
                "gcloud", "storage", "rsync", "--recursive",
                base + "/", str(a1_dir),
            ])

    words_col: list = []
    lines_col: list = []
    qa_col: list = []
    uris_col: list = []
    done = failed = words_total = lines_total = repeat_tracks = 0
    coverage_values: list[float] = []
    failed_ids: list[str] = []
    for _, row in df.iterrows():
        tid = row["track_id"]
        mrow = manifest.get(tid) or {}
        status = mrow.get("status")
        if status != "done":
            words_col.append(None)
            lines_col.append(None)
            qa_col.append({
                "status": status or "missing",
                "error": mrow.get("error"),
            })
            uris_col.append(None)
            failed += 1
            failed_ids.append(tid)
            continue
        artifacts = mrow.get("artifacts") or {}
        if is_gcs(derived_root):
            paths = {
                key: Path(a1_dir) / tid / name
                for key, name in A1_ARTIFACT_FILES.items()
            }
        else:
            paths = {
                key: Path((artifacts.get(key) or {}).get("uri") or "")
                for key in A1_ARTIFACT_FILES
            }
        for key, path in paths.items():
            art = artifacts.get(key) or {}
            if not path.is_file() or path.stat().st_size == 0:
                raise ValueError(f"missing A1 artifact {key} for {tid}")
            if art.get("bytes") is not None and (
                path.stat().st_size != art["bytes"]
            ):
                raise ValueError(f"A1 {key} size mismatch for {tid}")
            if art.get("sha256") and sha256_file(path) != art["sha256"]:
                raise ValueError(f"A1 {key} sha256 mismatch for {tid}")
        try:
            record = json.loads(
                paths["words_json"].read_text(encoding="utf-8")
            )
            rec_words, rec_lines, qa, uris = alignment_fields_from_record(
                record, artifacts, float(row["duration_s"])
            )
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"A1 export failed for {tid}: {exc}") from exc
        words_col.append(rec_words)
        lines_col.append(rec_lines)
        qa_col.append(qa)
        uris_col.append(uris)
        done += 1
        words_total += len(rec_words)
        lines_total += len(rec_lines)
        if (qa.get("suspected_extra_rendition") or 0) > 0:
            repeat_tracks += 1
        if qa.get("coverage") is not None:
            coverage_values.append(float(qa["coverage"]))

    out_df = df[base_columns].copy(deep=True)
    out_df["alignment_words"] = words_col
    out_df["alignment_lines"] = lines_col
    out_df["alignment_qa"] = qa_col
    out_df["alignment_uris"] = uris_col
    want = base_columns + list(ALIGNMENT_COLUMNS)
    if list(out_df.columns) != want:
        raise RuntimeError("alignment columns were not appended correctly")
    for col in base_columns:
        if not out_df[col].reset_index(drop=True).equals(
            df[col].reset_index(drop=True)
        ):
            raise ValueError(f"base column changed: {col}")

    input_sha = sha256_file(src)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        out_df.to_pickle(tmp, protocol=4)
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    check = pd.read_pickle(dest)
    if list(check.columns) != want:
        raise RuntimeError("written pickle columns do not match schema")
    if len(check) != len(df):
        raise RuntimeError("written pickle row count changed")
    return {
        "input": str(src),
        "input_sha256": input_sha,
        "output": str(dest),
        "output_sha256": sha256_file(dest),
        "output_bytes": dest.stat().st_size,
        "protocol": dest.read_bytes()[:2].hex(),
        "rows": len(check),
        "done": done,
        "failed": failed,
        "failed_track_ids": failed_ids,
        "columns": list(check.columns),
        "alignment_columns": list(ALIGNMENT_COLUMNS),
        "words_total": words_total,
        "lines_total": lines_total,
        "coverage_min": min(coverage_values) if coverage_values else None,
        "coverage_mean": (
            round(sum(coverage_values) / len(coverage_values), 4)
            if coverage_values else None
        ),
        "repeat_tracks": repeat_tracks,
    }


# --- optional one-way scratch sweep, detached launcher, status -------------

SEALED_REL_RE = re.compile(
    r"^(?:scratch_stems_delete_after_alignment/htdemucs-v1/[^/]+/vocals\.flac"
    r"|a1/[^/]+/(?:words\.json|song\.srt|song\.vtt))$"
)


def sync_scratch_once(local_root: Path, derived_root: str,
                      *, dry_run: bool = False) -> dict:
    """One-way local -> GCS sweep of sealed artifacts; never deletes/manifests."""
    root = Path(local_root)
    result = {
        "local_root": str(root),
        "derived_root": str(derived_root),
        "copied": [],
        "skipped": [],
        "ignored": [],
    }
    if not root.is_dir():
        return result
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        name = path.name
        if (name.endswith(".tmp") or name.endswith(".part")
                or name.endswith(".log") or ".tmp." in name
                or ".part." in name):
            result["ignored"].append(rel)
            continue
        if not SEALED_REL_RE.match(rel):
            result["ignored"].append(rel)
            continue
        target = derived_path(str(derived_root), rel)
        local_md5 = md5_b64_file(path)
        info = object_metadata(target)
        if info and info["size"] == path.stat().st_size and (
            info.get("md5") == local_md5
        ):
            result["skipped"].append(rel)
            continue
        if dry_run:
            result["copied"].append({"rel": rel, "uri": target, "dry_run": True})
            continue
        meta = publish_file_verified(path, target)
        result["copied"].append({
            "rel": rel, "uri": target, "bytes": meta["bytes"],
            "sha256": meta["sha256"],
        })
    return result


def launch_detached(
    stage: str, command: list[str], *,
    run_dir: Path = Path("work/run"),
    log_dir: Path = Path("work/logs"),
    repo_root: Path | None = None,
) -> dict:
    """Start a command in its own session; write PID/log/exit files."""
    run_dir = Path(run_dir)
    log_dir = Path(log_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    log_path = log_dir / f"{stage}-{stamp}.log"
    pid_path = run_dir / f"{stage}.pid"
    exit_path = run_dir / f"{stage}.exit"
    exit_path.unlink(missing_ok=True)
    inner = shlex.join(command)
    wrapper = (
        f"trap '' HUP; {inner}; __code=$?; echo EXIT=$__code; "
        f"printf '%s\\n' \"$__code\" > {shlex.quote(str(exit_path))}; "
        "exit $__code"
    )
    log_fh = open(log_path, "wb")
    try:
        proc = subprocess.Popen(
            ["/bin/bash", "-u", "-c", wrapper],
            stdin=subprocess.DEVNULL, stdout=log_fh, stderr=subprocess.STDOUT,
            cwd=str(repo_root) if repo_root else None,
            start_new_session=True, close_fds=True,
        )
    finally:
        log_fh.close()
    write_atomic_text(pid_path, f"{proc.pid}\n")
    return {
        "stage": stage,
        "pid": proc.pid,
        "pid_file": str(pid_path),
        "log": str(log_path),
        "exit_file": str(exit_path),
        "command": command,
    }


def _pid_active(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _tail_lines(path: Path, count: int) -> list[str]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return lines[-count:] if count else []


def _read_manifest_for_status(derived_root: str, stage: str,
                              work_dir: Path) -> dict[str, dict] | None:
    target = stage_manifest_target(derived_root, stage)
    try:
        if is_gcs(target):
            if not gcs_exists(target):
                return None
            rows = [json.loads(line) for line in gcs_read_bytes(target)
                    .decode("utf-8").splitlines() if line.strip()]
        else:
            path = Path(target)
            if not path.is_file():
                return None
            rows = load_manifest_rows(path)
        return {row["track_id"]: row for row in rows}
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError):
        return None


def pipeline_status(
    derived_root: str = DEFAULT_DERIVED_ROOT,
    *,
    work_dir: Path = DEFAULT_WORK_DIR,
    run_dir: Path = Path("work/run"),
    log_dir: Path = Path("work/logs"),
    log_lines: int = 10,
) -> dict:
    stages = {}
    for stage in ("separate", "align", "sync-scratch", "export"):
        pid = None
        pid_path = Path(run_dir) / f"{stage}.pid"
        if pid_path.is_file():
            try:
                pid = int(pid_path.read_text(encoding="utf-8").strip())
            except ValueError:
                pid = None
        exit_path = Path(run_dir) / f"{stage}.exit"
        exit_code = None
        if exit_path.is_file():
            try:
                exit_code = int(exit_path.read_text(encoding="utf-8").strip())
            except ValueError:
                exit_code = None
        logs = sorted(
            Path(log_dir).glob(f"{stage}-*.log"),
            key=lambda p: p.stat().st_mtime,
        ) if Path(log_dir).is_dir() else []
        latest = logs[-1] if logs else None
        stages[stage] = {
            "pid": pid,
            "active": bool(pid and _pid_active(pid)),
            "exit": exit_code,
            "log": str(latest) if latest else None,
            "log_tail": _tail_lines(latest, log_lines) if latest else [],
        }
    manifests = {}
    for stage, name in (("stems", "stems"), ("a1", "a1")):
        rows = _read_manifest_for_status(derived_root, stage, work_dir)
        if rows is None:
            manifests[name] = {"present": False, "total": 0, "pending": 0,
                               "running": 0, "done": 0, "failed": 0}
        else:
            counts = manifest_status_counts(rows)
            counts["present"] = True
            manifests[name] = counts
    return {
        "derived_root": str(derived_root),
        "stages": stages,
        "manifests": manifests,
    }


def _print_json(payload: dict) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def cmd_fetch_assets(args) -> int:
    summary = fetch_assets(Path(args.assets_root), args.gcs_base, args.force)
    _print_json(summary)
    return 0


def cmd_unpack_assets(args) -> int:
    summary = unpack_assets(Path(args.assets_root))
    _print_json(summary)
    return 0


def cmd_verify_assets(args) -> int:
    manifest_path = Path(args.manifest) if args.manifest else None
    expected = None if args.expected_tracks < 0 else args.expected_tracks
    errors, summary = verify_assets(
        Path(args.assets_root),
        Path(args.pickle),
        manifest_path=manifest_path,
        expected_tracks=expected,
    )
    summary["ok"] = not errors
    summary["errors"] = errors
    _print_json(summary)
    if errors:
        print(f"\n{len(errors)} verification error(s)", file=sys.stderr)
        for err in errors[:50]:
            print(f"  - {err}", file=sys.stderr)
        if len(errors) > 50:
            print(f"  ... and {len(errors) - 50} more", file=sys.stderr)
        return 1
    return 0


def cmd_init_derived(args) -> int:
    manifest = Path(args.manifest) if args.manifest else (
        Path(args.assets_root) / "corpus" / "manifest.jsonl"
    )
    summary = init_derived(
        manifest,
        args.derived_root,
        args.gcs_base,
        staging_dir=Path(args.staging_dir),
        force=args.force,
    )
    _print_json(summary)
    return 0


def cmd_attach_symbolic(args) -> int:
    manifest = Path(args.manifest) if args.manifest else None
    expected = None if args.expected_tracks < 0 else args.expected_tracks
    try:
        summary = build_enriched(
            Path(args.pickle),
            Path(args.out),
            Path(args.assets_root),
            args.gcs_base,
            manifest_path=manifest,
            expected_tracks=expected,
            tolerance=args.tolerance,
        )
    except (OSError, ValueError) as exc:
        print(f"attach-symbolic failed: {exc}", file=sys.stderr)
        return 1
    _print_json(summary)
    return 0


def cmd_separate(args) -> int:
    summary = run_separation_queue(
        args.derived_root,
        device=args.device,
        limit=args.limit,
        max_minutes=args.max_minutes,
        max_failures=args.max_failures,
        force=args.force,
        dry_run=args.dry_run,
        work_dir=Path(args.work_dir),
        assets_root=Path(args.assets_root),
    )
    _print_json(summary)
    return summary.get("exit_code", 1)


def cmd_align(args) -> int:
    summary = run_alignment_queue(
        args.derived_root,
        pickle_path=Path(args.pickle),
        device=args.device,
        limit=args.limit,
        max_minutes=args.max_minutes,
        max_failures=args.max_failures,
        force=args.force,
        dry_run=args.dry_run,
        work_dir=Path(args.work_dir),
        model=args.model,
        lock_path=Path(args.lock) if args.lock else None,
        repo_root=Path(args.repo_root) if args.repo_root else None,
    )
    _print_json(summary)
    return summary.get("exit_code", 1)


def cmd_export(args) -> int:
    try:
        summary = export_alignment(
            Path(args.pickle),
            args.derived_root,
            out=Path(args.out) if args.out else None,
            work_dir=Path(args.work_dir),
            a1_dir=Path(args.a1_dir) if args.a1_dir else None,
            expected_tracks=args.expected_tracks,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"export failed: {exc}", file=sys.stderr)
        return 1
    _print_json(summary)
    return 0 if summary["failed"] == 0 else 1


def cmd_sync_scratch(args) -> int:
    iterations = 0
    while True:
        summary = sync_scratch_once(
            Path(args.local_root), args.derived_root, dry_run=args.dry_run
        )
        _print_json(summary)
        iterations += 1
        if not args.watch or (args.max_iterations and
                              iterations >= args.max_iterations):
            return 0
        try:
            time.sleep(args.interval)
        except KeyboardInterrupt:
            return 0


def cmd_status(args) -> int:
    summary = pipeline_status(
        args.derived_root,
        work_dir=Path(args.work_dir),
        run_dir=Path(args.run_dir),
        log_dir=Path(args.log_dir),
        log_lines=args.log_lines,
    )
    if args.json:
        _print_json(summary)
        return 0
    print(f"derived: {summary['derived_root']}")
    for stage, info in summary["stages"].items():
        state = "active" if info["active"] else "inactive"
        print(f"\n== {stage} ==")
        print(f"PID: {info['pid']} ({state})")
        print(f"Exit: {info['exit']}")
        print(f"Log: {info['log']}")
        for line in info["log_tail"]:
            print(f"  {line}")
    print("\n== manifests ==")
    for name, counts in summary["manifests"].items():
        print(
            f"{name}: total={counts['total']} pending={counts['pending']} "
            f"running={counts['running']} done={counts['done']} "
            f"failed={counts['failed']}"
        )
    return 0


def cmd_launch(args) -> int:
    repo = Path(__file__).resolve().parents[1]
    pipeline_args = list(args.pipeline_args or [])
    if pipeline_args and pipeline_args[0] == "--":
        pipeline_args = pipeline_args[1:]
    command = [
        sys.executable, "-u", str(Path(__file__).resolve()), args.stage,
    ] + pipeline_args
    run_dir = Path(args.run_dir)
    log_dir = Path(args.log_dir)
    if not run_dir.is_absolute():
        run_dir = repo / run_dir
    if not log_dir.is_absolute():
        log_dir = repo / log_dir
    summary = launch_detached(
        args.stage, command, run_dir=run_dir, log_dir=log_dir,
        repo_root=repo,
    )
    _print_json(summary)
    return 0


def cmd_bootstrap(args) -> int:
    fetch = fetch_assets(Path(args.assets_root), args.gcs_base, args.force)
    unpack = unpack_assets(Path(args.assets_root))
    manifest_path = Path(args.manifest) if args.manifest else (
        Path(args.assets_root) / "corpus" / "manifest.jsonl"
    )
    expected = None if args.expected_tracks < 0 else args.expected_tracks
    errors, verify = verify_assets(
        Path(args.assets_root),
        Path(args.pickle),
        manifest_path=manifest_path,
        expected_tracks=expected,
    )
    verify["ok"] = not errors
    verify["errors"] = errors
    if errors:
        _print_json({
            "fetch": fetch,
            "unpack": unpack,
            "verify": verify,
        })
        for err in errors[:50]:
            print(f"  - {err}", file=sys.stderr)
        return 1
    init = init_derived(
        manifest_path,
        args.derived_root,
        args.gcs_base,
        staging_dir=Path(args.staging_dir),
        force=args.force,
    )
    _print_json({
        "fetch": fetch,
        "unpack": unpack,
        "verify": verify,
        "derived": init,
    })
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("fetch-assets", help="download source assets from GCS")
    p.add_argument("--assets-root", default=str(DEFAULT_ASSETS_ROOT))
    p.add_argument("--gcs-base", default=DEFAULT_GCS_BASE)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_fetch_assets)

    p = sub.add_parser("unpack-assets", help="unpack audio tars and transcripts")
    p.add_argument("--assets-root", default=str(DEFAULT_ASSETS_ROOT))
    p.set_defaults(func=cmd_unpack_assets)

    p = sub.add_parser("verify-assets", help="verify local source assets")
    p.add_argument("--assets-root", default=str(DEFAULT_ASSETS_ROOT))
    p.add_argument("--pickle", default=str(DEFAULT_PICKLE))
    p.add_argument("--manifest", help="override corpus/manifest.jsonl")
    p.add_argument(
        "--expected-tracks", type=int, default=DEFAULT_EXPECTED_TRACKS,
        help="expected row count (use -1 to disable, mainly for tests)",
    )
    p.set_defaults(func=cmd_verify_assets)

    p = sub.add_parser(
        "init-derived", help="create derived README and pending manifests"
    )
    p.add_argument("--assets-root", default=str(DEFAULT_ASSETS_ROOT))
    p.add_argument("--manifest", help="override corpus/manifest.jsonl")
    p.add_argument("--gcs-base", default=DEFAULT_GCS_BASE)
    p.add_argument(
        "--derived-root", default=f"{DEFAULT_GCS_BASE.rstrip('/')}/derived"
    )
    p.add_argument("--local-only", action="store_true",
                   help="accepted for clarity; pass a filesystem --derived-root")
    p.add_argument("--staging-dir", default=str(DEFAULT_STAGING_DIR))
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init_derived)

    p = sub.add_parser(
        "attach-symbolic", help="write enriched pickle with timing columns"
    )
    p.add_argument("--assets-root", default=str(DEFAULT_ASSETS_ROOT))
    p.add_argument("--pickle", default=str(DEFAULT_PICKLE))
    p.add_argument(
        "--out", default="/content/177_abc_lyrics_dataset_enriched.pkl"
    )
    p.add_argument("--manifest", help="override corpus/manifest.jsonl")
    p.add_argument("--gcs-base", default=DEFAULT_GCS_BASE)
    p.add_argument(
        "--expected-tracks", type=int, default=DEFAULT_EXPECTED_TRACKS
    )
    p.add_argument("--tolerance", type=float, default=0.05)
    p.set_defaults(func=cmd_attach_symbolic)

    p = sub.add_parser("separate", help="run the resumable Demucs queue")
    p.add_argument("--derived-root", default=DEFAULT_DERIVED_ROOT)
    p.add_argument("--work-dir", default=str(DEFAULT_WORK_DIR))
    p.add_argument("--assets-root", default=str(DEFAULT_ASSETS_ROOT))
    p.add_argument("--device", default=None, help="Demucs device (default auto)")
    p.add_argument("--limit", type=int)
    p.add_argument("--max-minutes", type=float, default=0)
    p.add_argument("--max-failures", type=int, default=5)
    p.add_argument("--force", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_separate)

    p = sub.add_parser("align", help="run the resumable A1 alignment queue")
    p.add_argument("--derived-root", default=DEFAULT_DERIVED_ROOT)
    p.add_argument("--work-dir", default=str(DEFAULT_WORK_DIR))
    p.add_argument("--pickle", default=str(DEFAULT_ENRICHED_PICKLE))
    p.add_argument("--device", default=None, help="aligner device (default auto)")
    p.add_argument("--limit", type=int)
    p.add_argument("--max-minutes", type=float, default=0)
    p.add_argument("--max-failures", type=int, default=5)
    p.add_argument("--force", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--model", default=None)
    p.add_argument("--lock", default=None)
    p.add_argument("--repo-root", default=None)
    p.set_defaults(func=cmd_align)

    p = sub.add_parser(
        "export", help="merge verified A1 outputs into the enriched pickle"
    )
    p.add_argument("--pickle", default=str(DEFAULT_ENRICHED_PICKLE))
    p.add_argument("--out", default=None,
                   help="output pickle (default: same file, rewritten)")
    p.add_argument("--derived-root", default=DEFAULT_DERIVED_ROOT)
    p.add_argument("--work-dir", default=str(DEFAULT_WORK_DIR))
    p.add_argument("--a1-dir", default=None,
                   help="local cache of the GCS a1/ prefix")
    p.add_argument(
        "--expected-tracks", type=int, default=DEFAULT_EXPECTED_TRACKS
    )
    p.set_defaults(func=cmd_export)

    p = sub.add_parser(
        "sync-scratch", help="one-way sweep of sealed local files to GCS"
    )
    p.add_argument("--local-root", default="work/five_stars/sealed")
    p.add_argument("--derived-root", default=DEFAULT_DERIVED_ROOT)
    p.add_argument("--watch", action="store_true")
    p.add_argument("--interval", type=float, default=120.0)
    p.add_argument("--max-iterations", type=int, default=0)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_sync_scratch)

    p = sub.add_parser("status", help="show PIDs, logs and manifest counts")
    p.add_argument("--derived-root", default=DEFAULT_DERIVED_ROOT)
    p.add_argument("--work-dir", default=str(DEFAULT_WORK_DIR))
    p.add_argument("--run-dir", default="work/run")
    p.add_argument("--log-dir", default="work/logs")
    p.add_argument("--log-lines", type=int, default=10)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("launch", help="start a queue detached with PID/log/exit")
    p.add_argument("stage", help="pipeline subcommand to launch")
    p.add_argument("pipeline_args", nargs=argparse.REMAINDER)
    p.add_argument("--run-dir", default="work/run")
    p.add_argument("--log-dir", default="work/logs")
    p.set_defaults(func=cmd_launch)

    p = sub.add_parser(
        "bootstrap", help="fetch, unpack, verify, and initialize derived/"
    )
    p.add_argument("--assets-root", default=str(DEFAULT_ASSETS_ROOT))
    p.add_argument("--pickle", default=str(DEFAULT_PICKLE))
    p.add_argument("--manifest", help="override corpus/manifest.jsonl")
    p.add_argument("--gcs-base", default=DEFAULT_GCS_BASE)
    p.add_argument(
        "--derived-root", default=f"{DEFAULT_GCS_BASE.rstrip('/')}/derived"
    )
    p.add_argument("--staging-dir", default=str(DEFAULT_STAGING_DIR))
    p.add_argument(
        "--expected-tracks", type=int, default=DEFAULT_EXPECTED_TRACKS
    )
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_bootstrap)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
