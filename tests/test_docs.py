"""Tests for the documentation check (scripts/check_docs.py).

The check is a test so the housekeeping rules fail a normal test run, not a
memory. The fixtures are tiny temporary trees; no network, no git needed.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_docs  # noqa: E402


def write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def base_tree(root: Path) -> None:
    write(root, "README.md", "# Demo\n\nStatus: **active** · 2026-12-15\n")
    write(root, "LICENSE", "MIT\n")
    write(root, "PROGRESS.md", (
        "# PROGRESS\n\n"
        "**Last item:** 1\n**Next item:** 2\n**Test:** ok\n\n"
        "## Resume\n"
    ))
    write(root, "THIRD_PARTY_NOTICES.md", "# Notices\n\nNo adapted files.\n")


class CheckDocsTest(unittest.TestCase):
    def test_repository_docs_pass(self) -> None:
        self.assertEqual(check_docs.check(ROOT), [])

    def test_broken_local_link_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_tree(root)
            write(root, "README.md", (
                "# Demo\n\nStatus: **active** · 2026-12-15\n\n"
                "[missing](nope.md)\n"
            ))
            problems = check_docs.check(root)
            self.assertTrue(any("nope.md" in p for p in problems), problems)

    def test_external_link_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_tree(root)
            write(root, "README.md", (
                "# Demo\n\nStatus: **active** · 2026-12-15\n\n"
                "[sibling](../outside.md)\n"
            ))
            self.assertEqual(check_docs.check(root), [])

    def test_current_doc_needs_status_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_tree(root)
            write(root, "docs/reference/foo.md", "# Foo\n\nNo status here.\n")
            problems = check_docs.check(root)
            self.assertTrue(
                any("docs/reference/foo.md" in p and "status" in p for p in problems),
                problems,
            )

    def test_prototypes_index_needs_status_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_tree(root)
            write(root, "prototypes/README.md", "# Prototypes\n\nNo status.\n")
            problems = check_docs.check(root)
            self.assertTrue(
                any("prototypes/README.md" in p for p in problems), problems
            )

    def test_archive_needs_freeze_banner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_tree(root)
            write(root, "docs/archive/2026-01/old.md", "# Old\n\nFrozen?\n")
            problems = check_docs.check(root)
            self.assertTrue(
                any("freeze banner" in p for p in problems),
                problems,
            )
            write(root, "docs/archive/2026-01/old.md", (
                "# Old\n\n> **Archived 2026-12-15.** Frozen. Do not update.\n"
            ))
            self.assertEqual(check_docs.check(root), [])

    def test_notice_named_file_must_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_tree(root)
            write(root, "THIRD_PARTY_NOTICES.md", (
                "# Notices\n\nAdapted: `scripts/missing.py`\n"
            ))
            problems = check_docs.check(root)
            self.assertTrue(
                any("scripts/missing.py" in p for p in problems),
                problems,
            )

    def test_progress_fields_are_required(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base_tree(root)
            write(root, "PROGRESS.md", "# PROGRESS\n")
            problems = check_docs.check(root)
            self.assertTrue(any("**Last item:**" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
