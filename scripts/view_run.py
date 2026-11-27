#!/usr/bin/env python3
"""Build a score + karaoke viewer for every take in a run, plus an index.

This is the batch wrapper ported from `akbargherbal/score-lab` (MIT), adapted
to this repo's two input shapes:

  * **A1 output** — a dir of `<song>.words.json` (plus the audio, and an
    optional `<song>.musicxml` for score pages);
  * **SheetSage2 transcripts** — a tree of `<take>/score.abc` + `*.lab` files
    (the score-lab contract), with optional `.musicxml` pages.

Both can be mixed in one run. Audio comes from the take's own directory, from
the paths recorded in the words JSON, or from `--audio-dir` (a local dir or a
`gs://` prefix fetched with `gcloud storage cp`). Transcript archives
(`.tar.gz`, `.tgz`, `.tar`, `.zip`) are unpacked under `<out>/.transcripts/`,
so the run directory is never written to.

Per take it writes `<out>/<take>/{viewer.html,audio.*,pages/}` and one
`<out>/index.html` gallery. `--no-pages` never touches MuseScore or MusicXML:
the viewer is the waveform, chords, sections, piano roll and karaoke lane.

Usage
-----
    # A1 results dir, audio already next to the words JSON
    python scripts/view_run.py --run results/a1/yue2-real --out /tmp/view

    # YuE2 run dir: <name>_<seed>.wav + prompts/, with A1 words alongside
    python scripts/view_run.py --run /path/to/out/<run> \
        --audio-dir gs://<bucket>/.../<run> --out /path/to/out/<run>/score

    # score-lab transcript tree, no MuseScore
    python scripts/view_run.py --run ~/score-view/<run> \
        --transcripts transcripts --audio-dir gs://<bucket>/.../<run> \
        --out ~/score-view/<run> --no-pages
"""
from __future__ import annotations

import argparse
import html
import json
import shutil
import subprocess
import sys
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from score_viewer import (  # noqa: E402
    AUDIO_SUFFIXES, copy_pages, render_pages, sorted_pages)

VIEWER = HERE / "score_viewer.py"
ARCHIVE_SUFFIXES = (".tar.gz", ".tgz", ".tar", ".zip")


@dataclass
class Take:
    name: str
    root: Path
    words: Path | None = None
    lab: Path | None = None
    musicxml: Path | None = None
    pages: Path | None = None
    audio: Path | None = None
    error: str | None = None


def is_archive(path: Path) -> bool:
    return path.is_file() and path.name.lower().endswith(ARCHIVE_SUFFIXES)


def archive_stem(archive: Path) -> str:
    for suffix in ARCHIVE_SUFFIXES:
        if archive.name.lower().endswith(suffix):
            return archive.name[:-len(suffix)]
    return archive.stem


def is_take_dir(directory: Path) -> bool:
    return ((directory / "score.abc").is_file()
            or (directory / "words.json").is_file()
            or any(directory.glob("*.words.json")))


def take_dirs(root: Path, depth: int = 3):
    """Yield dirs holding `score.abc` or a `*.words.json`, at most `depth` deep."""
    if is_take_dir(root):
        yield root
        return
    if depth <= 0 or not root.is_dir():
        return
    for child in sorted(root.iterdir()):
        if child.is_dir() and not child.name.startswith("."):
            yield from take_dirs(child, depth - 1)


def archives_under(root: Path, depth: int = 3) -> list[Path]:
    if is_archive(root):
        return [root]
    if not root.is_dir() or depth <= 0:
        return []
    found: list[Path] = []
    for child in sorted(root.iterdir()):
        if is_archive(child):
            found.append(child)
        elif child.is_dir() and not child.name.startswith("."):
            found.extend(archives_under(child, depth - 1))
    return found


def member_names(archive: Path) -> list[str]:
    if archive.suffix.lower() == ".zip":
        with zipfile.ZipFile(archive) as zf:
            return zf.namelist()
    with tarfile.open(archive) as tar:
        return tar.getnames()


def unpack(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    if archive.suffix.lower() == ".zip":
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(dest)
        return
    with tarfile.open(archive) as tar:
        try:
            tar.extractall(dest, filter="data")
        except TypeError:  # Python < 3.12 has no extraction filters
            tar.extractall(dest)


def archive_take_names(names: list[str], archive: Path) -> set[str]:
    """Take names an archive claims to contain (top-level files included)."""
    found: set[str] = set()
    for name in names:
        path = PurePosixPath(name)
        if path.name in ("score.abc", "words.json"):
            found.add(path.parent.name or archive_stem(archive))
        elif path.name.endswith(".words.json"):
            found.add(path.parent.name
                      or path.name[:-len(".words.json")])
    return found


def words_name(path: Path, directory: Path) -> str:
    if path.name == "words.json":
        return directory.name
    if path.name.endswith(".words.json"):
        return path.name[:-len(".words.json")]
    return path.stem


def musicxml_for(directory: Path, name: str) -> Path | None:
    for candidate in (directory / f"{name}.musicxml",
                      directory.parent / f"{name}.musicxml",
                      directory / "score.musicxml"):
        if candidate.is_file():
            return candidate
    return None


def takes_from_dir(directory: Path) -> list[Take]:
    lab = directory if (directory / "score.abc").is_file() else None
    pages = directory / "pages" if sorted_pages(directory / "pages") else None

    words_files: list[Path] = []
    if (directory / "words.json").is_file():
        words_files.append(directory / "words.json")
    words_files.extend(sorted(directory.glob("*.words.json")))

    if not words_files:
        name = directory.name
        return [Take(name=name, root=directory, lab=lab,
                     musicxml=musicxml_for(directory, name), pages=pages)]

    takes = []
    seen: set[str] = set()
    for words in words_files:
        name = words_name(words, directory)
        if name in seen:
            continue
        seen.add(name)
        takes.append(Take(name=name, root=directory, words=words, lab=lab,
                          musicxml=musicxml_for(directory, name), pages=pages))
    return takes


def discover_takes(roots: list[Path], cache: Path) -> list[Take]:
    """Every take reachable from `roots`, unpacking archives as needed.

    Expanded takes win over archived copies of the same name. Archives are
    unpacked under `cache`, never next to themselves, so the run is not written.
    """
    takes: dict[str, Take] = {}

    def add(take: Take) -> None:
        takes.setdefault(take.name, take)

    for root in roots:
        for directory in take_dirs(root):
            for take in takes_from_dir(directory):
                add(take)

    for root in roots:
        for archive in archives_under(root):
            try:
                names = member_names(archive)
            except (OSError, tarfile.TarError, zipfile.BadZipFile) as exc:
                print(f"skip {archive}: {exc}", file=sys.stderr)
                continue
            inside = archive_take_names(names, archive)
            if not inside:
                print(f"skip {archive.name}: no take inside", file=sys.stderr)
                continue
            missing = inside - takes.keys()
            if not missing:
                continue
            dest = cache / archive_stem(archive)
            have = {t.name for t in take_dirs(dest)} if dest.is_dir() else set()
            if missing - have:
                unpack(archive, dest)
                print(f"unpacked {archive.name}", flush=True)
            for directory in take_dirs(dest):
                for take in takes_from_dir(directory):
                    add(take)

    return sorted(takes.values(), key=lambda t: t.name)


# --- audio -----------------------------------------------------------------

def resolve_audio(take: Take, audio_dir: str | None, out_track: Path,
                  words_data: dict | None) -> Path | None:
    out_track.mkdir(parents=True, exist_ok=True)
    for ext in AUDIO_SUFFIXES:
        cached = out_track / f"audio{ext}"
        if cached.is_file() and cached.stat().st_size > 0:
            return cached

    def copy_from(src: Path) -> Path | None:
        if not src.is_absolute() and not src.is_file():
            # words JSON often records a path relative to where A1 ran, not to
            # this checkout. Try the take dir and the words file's dir too.
            for base in (take.root, take.words.parent if take.words else None,
                         Path.cwd()):
                if base is not None and (base / src).is_file():
                    src = base / src
                    break
        if not src.is_file():
            return None
        dest = out_track / f"audio{src.suffix.lower()}"
        shutil.copy2(src, dest)
        return dest

    if audio_dir:
        if str(audio_dir).startswith("gs://"):
            base = str(audio_dir).rstrip("/")
            # One listing is cheaper than six failed `cp` probes. Fall back to
            # per-extension probes if listing is not permitted.
            try:
                listing = subprocess.run(
                    ["gcloud", "storage", "ls", f"{base}/{take.name}.*"],
                    capture_output=True, text=True)
            except OSError as exc:
                print(f"warn: cannot run gcloud: {exc}", file=sys.stderr)
                return None
            uris = [line.strip() for line in listing.stdout.splitlines()
                    if line.strip()]
            if not uris:
                uris = [f"{base}/{take.name}{ext}" for ext in AUDIO_SUFFIXES]
            for uri in uris:
                ext = Path(uri).suffix.lower()
                if ext not in AUDIO_SUFFIXES:
                    continue
                dest = out_track / f"audio{ext}"
                proc = subprocess.run(
                    ["gcloud", "storage", "cp", uri, str(dest)],
                    capture_output=True, text=True)
                if (proc.returncode == 0 and dest.is_file()
                        and dest.stat().st_size > 0):
                    return dest
                if dest.exists():
                    dest.unlink()
        else:
            for ext in AUDIO_SUFFIXES:
                found = copy_from(Path(audio_dir) / f"{take.name}{ext}")
                if found:
                    return found

    for ext in AUDIO_SUFFIXES:
        found = copy_from(take.root / f"{take.name}{ext}")
        if found:
            return found

    # Some archives/take dirs store the audio as `audio.<ext>` rather than
    # `<take>.<ext>`.
    for ext in AUDIO_SUFFIXES:
        found = copy_from(take.root / f"audio{ext}")
        if found:
            return found

    for key in ("audio", "stem"):
        value = (words_data or {}).get(key)
        if value:
            found = copy_from(Path(value))
            if found:
                return found
    return None


# --- index -----------------------------------------------------------------

INDEX = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<title>Score + karaoke viewers — {run}</title>
<style>
 :root{{
   color-scheme:dark;
   --bg:#12100e; --surface:#1b1713; --surface-2:#241f19; --surface-3:#2c251e;
   --ink:#f2ece2; --dim:#b3a89a; --faint:#8d8377;
   --line:#3b332a; --line-strong:#55493c;
   --accent:#e8b45a; --accent-ink:#1a1206;
   --danger:#ff9b90; --focus:#9ecbff;
   --r:10px; --r-sm:6px;
   --font-ui:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
 }}
 *{{box-sizing:border-box}}
 body{{margin:0;min-height:100vh;background:var(--bg);color:var(--ink);
       font:15px/1.5 var(--font-ui);}}
 :where(a):focus-visible{{outline:2px solid var(--focus);outline-offset:3px}}
 .wrap{{max-width:1900px;margin:0 auto;padding:0 clamp(16px,2vw,24px)}}
 header{{border-bottom:1px solid var(--line);background:var(--surface)}}
 .head{{padding:26px 0 22px}}
 h1{{margin:0;font-size:clamp(22px,2vw,30px);font-weight:650;letter-spacing:-.02em}}
 .sub{{color:var(--dim);font-size:13.5px;margin-top:6px;
       font-variant-numeric:tabular-nums;overflow-wrap:anywhere}}
 main{{padding:24px 0 48px}}
 .cards{{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));
         gap:16px;align-items:start}}
 .card{{display:flex;flex-direction:column;gap:14px;min-width:0;
        background:var(--surface);border:1px solid var(--line);
        border-radius:var(--r);padding:18px 18px 16px;}}
 .card:hover{{border-color:var(--line-strong)}}
 .card-head{{display:flex;align-items:baseline;justify-content:space-between;
             gap:12px;min-width:0}}
 .card h2{{margin:0;font-size:17px;font-weight:650;line-height:1.3;
           overflow-wrap:anywhere}}
 .card h2 a{{color:var(--ink);text-decoration:none}}
 .card h2 a:hover{{color:var(--accent)}}
 .dur{{color:var(--dim);font-size:13px;font-variant-numeric:tabular-nums;
       white-space:nowrap}}
 .stats{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));
         gap:10px 12px;margin:0}}
 .stats div{{min-width:0}}
 dt{{color:var(--faint);font-size:10.5px;letter-spacing:.02em;margin:0}}
 dd{{margin:1px 0 0;font-size:15px;font-weight:600;font-variant-numeric:tabular-nums;
     overflow:hidden;text-overflow:ellipsis}}
 .meter{{height:4px;border-radius:999px;background:var(--surface-3);overflow:hidden}}
 .meter span{{display:block;height:100%;background:var(--accent);border-radius:999px}}
 .meter--empty{{background:var(--surface-2)}}
 .open{{align-self:flex-start;color:var(--accent);font-size:13.5px;font-weight:600;
        text-decoration:none;margin-top:auto}}
 .open:hover{{text-decoration:underline}}
 .badge{{color:var(--danger);border:1px solid var(--danger);border-radius:var(--r-sm);
         padding:1px 6px;font-size:11px;font-weight:600;white-space:nowrap}}
 .card--error{{border-color:rgba(255,155,144,.45)}}
 .err{{margin:0;color:var(--danger);font-size:13.5px;overflow-wrap:anywhere}}
 .empty{{color:var(--dim);font-size:15px}}
 @media (max-width:900px){{
   .cards{{grid-template-columns:repeat(auto-fill,minmax(300px,1fr))}}
 }}
 @media (max-width:520px){{
   .cards{{grid-template-columns:minmax(0,1fr);gap:12px}}
   .card{{padding:16px}}
 }}
</style></head><body>
<header><div class="wrap head"><h1>Score + karaoke viewers</h1>
<div class="sub">{run} · {n} take(s)</div></div></header>
<main><div class="wrap"><div class="cards">
{cards}
</div></div></main></body></html>
"""


def count_lines(path: Path | None) -> int:
    if not path or not path.is_file():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8",
                                            errors="replace").splitlines()
               if line.strip())


def duration_of(audio: Path | None) -> float:
    if not audio:
        return 0.0
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nk=1:nw=1", str(audio)],
            capture_output=True, text=True)
        return float(proc.stdout.strip())
    except (OSError, ValueError):
        return 0.0


def mmss(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def coverage_pct(value) -> int | None:
    """Coverage as 0–100, accepting either a ratio or a percentage."""
    if value is None:
        return None
    try:
        pct = float(value)
    except (TypeError, ValueError):
        return None
    if pct <= 1:
        pct *= 100
    return max(0, min(100, round(pct)))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, required=True,
                    help="run dir, A1 results dir, or transcript root")
    ap.add_argument("--out", type=Path, default=None,
                    help="where <take>/viewer.html + index.html go "
                         "(default: <run>/score)")
    ap.add_argument("--audio-dir", default=None,
                    help="local dir or gs:// prefix holding <take>.mp3/.wav")
    ap.add_argument("--musicxml-dir", type=Path, default=None,
                    help="extra dir holding <take>.musicxml score files")
    ap.add_argument("--transcripts", default=None, metavar="PATH",
                    help="takes to render, relative to --run (default: "
                         "transcripts/ if it exists, else the run dir)")
    ap.add_argument("--limit", type=int, default=0, help="0 = all")
    ap.add_argument("--force", action="store_true", help="rebuild viewers")
    ap.add_argument("--no-pages", action="store_true",
                    help="karaoke/timeline only: no MuseScore, no MusicXML, "
                         "no page images")
    args = ap.parse_args(argv)

    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        print("error: ffmpeg and ffprobe are required for the waveform and "
              "duration", file=sys.stderr)
        return 2
    run = args.run.expanduser().resolve()
    if not run.is_dir():
        print(f"--run is not a directory: {run}", file=sys.stderr)
        return 2
    out_root = (args.out or run / "score").expanduser().resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    cache = out_root / ".transcripts"

    roots: list[Path] = []
    if args.transcripts:
        roots.append((run / args.transcripts).resolve())
    else:
        if (run / "transcripts").is_dir():
            roots.append(run / "transcripts")
        roots.append(run)
    takes = discover_takes(roots, cache)
    if not takes and args.transcripts:
        # A wrong/missing --transcripts should not hide a run that has the
        # takes elsewhere (score-lab falls back the same way).
        extra = [run / "abc_transcript", run]
        takes = discover_takes(extra, cache)
        roots += extra
    if not takes:
        print("no takes found: looked for <take>/score.abc or *.words.json in\n  "
              + "\n  ".join(str(r) for r in roots), file=sys.stderr)
        print("run scripts/a1_align_run.py first to produce <song>.words.json",
              file=sys.stderr)
        return 2
    if args.limit:
        takes = takes[:args.limit]

    cards = []
    ok_names: set[str] = set()
    built = 0
    for i, take in enumerate(takes, 1):
        if args.musicxml_dir and not take.musicxml:
            candidate = args.musicxml_dir.expanduser() / f"{take.name}.musicxml"
            if candidate.is_file():
                take.musicxml = candidate
        track_out = out_root / take.name
        viewer = track_out / "viewer.html"
        words_data = None
        if take.words and take.words.is_file():
            try:
                words_data = json.loads(take.words.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                take.error = f"bad words JSON: {exc}"
                print(f"warn: {take.name}: {take.error}", file=sys.stderr)

        audio = resolve_audio(take, args.audio_dir, track_out, words_data)
        if not audio:
            take.error = "audio not found"
            print(f"[{i}/{len(takes)}] skip {take.name}: audio not found",
                  file=sys.stderr)
            continue

        pages: list[Path] = []
        if not args.no_pages:
            if take.pages:
                pages = copy_pages(take.pages, track_out / "pages")
            elif take.musicxml:
                pages = render_pages(take.musicxml, track_out / "pages")
            else:
                pages = sorted_pages(track_out / "pages")

        if args.force or not viewer.is_file():
            track_out.mkdir(parents=True, exist_ok=True)
            cmd = [sys.executable, str(VIEWER), "--audio", str(audio),
                   "--out", str(viewer), "--title", take.name]
            if take.words:
                cmd += ["--words", str(take.words)]
            if take.lab:
                cmd += ["--lab", str(take.lab)]
            if pages:
                cmd += ["--pages", str(track_out / "pages")]
            if args.no_pages:
                cmd += ["--no-pages"]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                take.error = proc.stderr.strip().splitlines()[-1] if proc.stderr else "viewer failed"
                print(f"[{i}/{len(takes)}] FAILED {take.name}: {take.error}",
                      file=sys.stderr)
                continue
            built += 1
        else:
            pages = sorted_pages(track_out / "pages")

        duration = duration_of(audio)
        n_words = len((words_data or {}).get("words") or [])
        n_lines = len((words_data or {}).get("lines") or [])
        coverage = ((words_data or {}).get("qa") or {}).get("coverage")
        cov_text = "—" if coverage is None else f"{coverage:.2f}"
        pct = coverage_pct(coverage)
        bars = count_lines(take.lab / "downbeat.lab") if take.lab else 0
        chords = count_lines(take.lab / "chord.lab") if take.lab else 0

        href = html.escape(f"{take.name}/viewer.html", quote=True)
        name = html.escape(take.name)
        stats = [
            ("words", n_words),
            ("lines", n_lines),
            ("coverage", cov_text),
            ("bars", bars),
            ("chords", chords),
        ]
        if not args.no_pages:
            stats.append(("pages", len(pages)))
        stats_html = "".join(
            f"<div><dt>{label}</dt><dd>{html.escape(str(value))}</dd></div>"
            for label, value in stats)
        if pct is None:
            meter = '<div class="meter meter--empty" aria-hidden="true"><span></span></div>'
        else:
            meter = (f'<div class="meter" role="img" '
                     f'aria-label="Word coverage {pct}%">'
                     f'<span style="width:{pct}%"></span></div>')
        cards.append(
            '<article class="card">'
            f'<div class="card-head"><h2><a href="{href}">{name}</a></h2>'
            f'<span class="dur">{mmss(duration)}</span></div>'
            f'<dl class="stats">{stats_html}</dl>'
            f'{meter}'
            f'<a class="open" href="{href}">Open viewer</a>'
            '</article>')
        ok_names.add(take.name)
        print(f"[{i}/{len(takes)}] {take.name}  {duration:.0f}s  "
              f"{n_words} words  {len(pages)} pages", flush=True)

    for take in takes:
        if take.error and take.name not in ok_names:
            cards.append(
                '<article class="card card--error">'
                f'<div class="card-head"><h2>{html.escape(take.name)}</h2>'
                '<span class="badge">error</span></div>'
                f'<p class="err">{html.escape(take.error)}</p>'
                '</article>')

    index = out_root / "index.html"
    index.write_text(
        INDEX.format(run=html.escape(run.name), n=len(takes),
                     cards="\n".join(cards) or
                     '<p class="empty">No takes found.</p>'),
        encoding="utf-8")
    print(f"\nbuilt {built} viewer(s); index: {index}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
