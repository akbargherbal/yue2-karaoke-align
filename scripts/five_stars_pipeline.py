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

The symbolic columns are compact JSON-friendly lists.  Ranged labels use
``[start_s, end_s, label]``; beats use ``[time_s, beat_in_bar,
beats_per_bar, beat_unit]``; melody notes use ``[start_s, end_s, midi_pitch]``;
downbeats are a list of ``time_s`` floats.

Later workstreams add the resumable ``separate`` / ``align`` queues, the
one-way scratch sync helper, ``status``, and final export.

Examples
--------
    python3 scripts/five_stars_pipeline.py bootstrap

    python3 scripts/five_stars_pipeline.py verify-assets

    python3 scripts/five_stars_pipeline.py init-derived --local-only \\
        --derived-root work/five_stars/derived
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import pickle
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_GCS_BASE = (
    "gs://akbar-december-2024-backup/arabmaqamrock/datasets/five_stars/v1"
)
DEFAULT_ASSETS_ROOT = Path("/content/five_stars_assets")
DEFAULT_PICKLE = Path("/content/177_abc_lyrics_dataset.pkl")
DEFAULT_STAGING_DIR = Path("work/five_stars/derived")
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
