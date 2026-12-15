#!/usr/bin/env python3
"""Check the repository documentation.

Three checks, all local and dependency-free:

1. every relative Markdown link points at a file or folder that exists;
2. every current document has a dated status line, and every archived snapshot
   has a freeze banner;
3. every file named in THIRD_PARTY_NOTICES.md exists.

Links that leave the repository (for example the sibling training repo) are
skipped. Links inside fenced code blocks are examples, not links, and are
skipped too.

Usage
-----
    python3 scripts/check_docs.py
    python3 scripts/check_docs.py --root /path/to/repo

Exit status is 0 when clean, 1 when a problem is found.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

LINK_RE = re.compile(r"\]\(([^)]+)\)")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
STATUS_RE = re.compile(r"^\s*(?:>\s*)?(?:\*\*)?Status(?:\*\*)?\s*:", re.I | re.M)
ARCHIVE_RE = re.compile(r"Archived\s+20\d\d-\d\d-\d\d", re.I)
BACKTICK_PATH_RE = re.compile(r"`([^`\s]+)`")

ROOT_STATUS_FILES = {"README.md", "PLAN.md", "CHANGELOG.md"}


def markdown_files(root: Path) -> list[Path]:
    """Tracked Markdown files, plus new ones not committed yet."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        names = [name for name in out.split("\0") if name]
    except (OSError, subprocess.CalledProcessError):
        names = [str(p.relative_to(root)) for p in root.rglob("*.md")]
    files = [root / name for name in names if name.endswith(".md")]
    return sorted(p for p in files if p.exists())


def strip_fences(text: str) -> str:
    lines = []
    in_fence = False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            lines.append("")
            continue
        lines.append("" if in_fence else line)
    return "\n".join(lines)


def check_links(root: Path) -> tuple[list[str], int]:
    problems: list[str] = []
    checked = 0
    for path in markdown_files(root):
        text = strip_fences(path.read_text(encoding="utf-8"))
        for lineno, line in enumerate(text.splitlines(), 1):
            for match in LINK_RE.finditer(line):
                target = match.group(1).strip()
                if not target or target.startswith(
                    ("http://", "https://", "mailto:", "#", "/")
                ):
                    continue
                core = target.split()[0].strip("<>")
                core = core.split("#", 1)[0]
                if not core:
                    continue
                core = urllib.parse.unquote(core)
                resolved = (path.parent / core).resolve()
                if root not in resolved.parents and resolved != root:
                    continue  # outside the repo: e.g. the sibling project
                checked += 1
                if not resolved.exists():
                    rel = path.relative_to(root).as_posix()
                    problems.append(
                        f"{rel}:{lineno}: link target does not exist: {target}"
                    )
    return problems, checked


def status_candidates(root: Path) -> list[Path]:
    docs = [p for p in (root / "docs").rglob("*.md") if p.is_file()]
    roots = [root / name for name in ROOT_STATUS_FILES if (root / name).exists()]
    results = [p for p in (root / "results").glob("*.md") if p.is_file()]
    prototypes = [p for p in (root / "prototypes").glob("*.md") if p.is_file()]
    index = root / "index" / "lyrics" / "README.md"
    extra = prototypes + ([index] if index.exists() else [])
    return sorted(set(docs + roots + results + extra))


def check_status(root: Path) -> list[str]:
    problems: list[str] = []
    for path in status_candidates(root):
        rel = path.relative_to(root).as_posix()
        head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:15])
        if rel.startswith("docs/archive/") and not rel.endswith("README.md"):
            if not ARCHIVE_RE.search(head):
                problems.append(f"{rel}: archived snapshot has no freeze banner")
        elif not STATUS_RE.search(head):
            problems.append(f"{rel}: current document has no status line")
    return problems


def check_progress(root: Path) -> list[str]:
    path = root / "PROGRESS.md"
    if not path.exists():
        return ["PROGRESS.md: missing"]
    text = path.read_text(encoding="utf-8")
    required = ("**Last item:**", "**Next item:**", "**Test:**", "## Resume")
    return [
        f"PROGRESS.md: missing {field}"
        for field in required
        if field not in text
    ]


def check_notices(root: Path) -> list[str]:
    path = root / "THIRD_PARTY_NOTICES.md"
    if not path.exists():
        return ["THIRD_PARTY_NOTICES.md: missing"]
    if not (root / "LICENSE").exists():
        return ["LICENSE: missing"]
    problems = []
    for token in BACKTICK_PATH_RE.findall(path.read_text(encoding="utf-8")):
        if token.startswith(("http://", "https://", "mailto:", "/", ".")):
            continue
        if "/" not in token or " " in token or "://" in token:
            continue
        if not (root / token).exists():
            problems.append(
                f"THIRD_PARTY_NOTICES.md: named file does not exist: {token}"
            )
    return problems


def check(root: Path) -> list[str]:
    root = root.resolve()
    link_problems, _ = check_links(root)
    return (
        link_problems
        + check_status(root)
        + check_progress(root)
        + check_notices(root)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="repository root (default: the parent of this script)",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    problems = check(root)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        print(f"docs check: {len(problems)} problem(s)", file=sys.stderr)
        return 1
    _, links = check_links(root)
    print(f"docs check: ok ({links} local links)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
