"""Behavioral and convention tests for skills/ipad-review-import."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from catalog_helpers import compute_grouped_tree_sha256

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "ipad-review-import"
SCRIPT_PATH = SKILL_DIR / "scripts" / "pdf_pages.py"
CATALOG_PATH = REPO_ROOT / "catalog.json"

SECRET_OR_LOCAL_PATTERNS = (
    re.compile(r"/Users/"),
    re.compile(r"/home/"),
    re.compile(r"C:\\\\Users\\\\"),
    re.compile(r"\.ts\.net\b"),
    re.compile(r"\b(?:ghp|gho|github_pat)_[A-Za-z0-9_]+\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
)


def _load_pdf_pages_module():
    spec = importlib.util.spec_from_file_location("pdf_pages", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    prev = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = prev
    return module


pdf_pages = _load_pdf_pages_module()


class IpadReviewImportConventionsTest(unittest.TestCase):
    def test_frontmatter_defines_name_and_trigger_description(self) -> None:
        """Given SKILL.md, when parsed, then name is ipad-review-import and description starts with Use when."""
        content = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertRegex(content, r"(?m)^name:\s*ipad-review-import\s*$")
        self.assertRegex(content, r'(?m)^description:\s*"?Use when\b')
        self.assertIn("Library/Mobile Documents/com~apple~CloudDocs/iPad Review", content)

    def test_skill_files_contain_no_local_paths_hostnames_or_secrets(self) -> None:
        """Given all files in skills/ipad-review-import, then no private paths or secrets appear."""
        for path in sorted(p for p in SKILL_DIR.rglob("*") if p.is_file()):
            text = path.read_text(encoding="utf-8")
            for pattern in SECRET_OR_LOCAL_PATTERNS:
                self.assertIsNone(pattern.search(text), f"{pattern.pattern} matched in {path}")

    def test_catalog_entry_matches_skill_tree_hash(self) -> None:
        """Given catalog.json, when hashed, then ipad-review-import matches its grouped SHA-256."""
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        entries = [entry for entry in catalog["skills"] if entry["name"] == "ipad-review-import"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["path"], "skills/ipad-review-import")
        self.assertEqual(entries[0]["sha256"], compute_grouped_tree_sha256(SKILL_DIR))

    def test_default_inbox_points_to_icloud_drive_ipad_review(self) -> None:
        """Given pdf_pages.DEFAULT_INBOX, then it targets iCloud Drive's iPad Review folder."""
        expected = (
            Path.home()
            / "Library"
            / "Mobile Documents"
            / "com~apple~CloudDocs"
            / "iPad Review"
        )
        self.assertEqual(pdf_pages.DEFAULT_INBOX, expected)


class IpadReviewImportResolvePathTest(unittest.TestCase):
    def test_resolve_omitted_target_picks_newest_pdf_in_inbox_ignoring_processed(self) -> None:
        """Given multiple PDFs in inbox and a newer one in processed/, when target is omitted, then newest top-level inbox PDF is returned."""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "iPad Review"
            processed = inbox / "processed"
            processed.mkdir(parents=True)
            older = inbox / "2026-12-20-older.pdf"
            newer = inbox / "2026-12-24-newer.pdf"
            archived = processed / "2026-12-25-archived.pdf"
            for idx, path in enumerate((older, newer, archived), start=1):
                path.write_bytes(b"%PDF-1.4\n")
                os.utime(path, (1_700_000_000 + idx * 100, 1_700_000_000 + idx * 100))

            resolved, from_inbox = pdf_pages.resolve_pdf_path(target=None, inbox=inbox)
            self.assertEqual(resolved, newer)
            self.assertTrue(from_inbox)

    def test_resolve_bare_or_partial_name_defaults_to_inbox_not_cwd(self) -> None:
        """Given a bare filename or slug without directory, when a same-named file exists in cwd, then inbox is still used."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inbox = root / "iPad Review"
            cwd = root / "cwd"
            inbox.mkdir()
            cwd.mkdir()
            inbox_pdf = inbox / "2026-12-24-0811-r2-engine-architecture-review.pdf"
            cwd_pdf = cwd / "2026-12-24-0811-r2-engine-architecture-review.pdf"
            inbox_pdf.write_bytes(b"%PDF-1.4 inbox\n")
            cwd_pdf.write_bytes(b"%PDF-1.4 cwd\n")

            prev_cwd = os.getcwd()
            try:
                os.chdir(cwd)
                exact, from_inbox = pdf_pages.resolve_pdf_path(
                    target="2026-12-24-0811-r2-engine-architecture-review.pdf",
                    inbox=inbox,
                )
                self.assertEqual(exact, inbox_pdf)
                self.assertTrue(from_inbox)

                partial, from_inbox = pdf_pages.resolve_pdf_path(
                    target="r2-engine-architecture",
                    inbox=inbox,
                )
                self.assertEqual(partial, inbox_pdf)
                self.assertTrue(from_inbox)
            finally:
                os.chdir(prev_cwd)

    def test_resolve_explicit_path_uses_exact_file_without_falling_back_to_inbox(self) -> None:
        """Given an explicit path outside inbox, when resolved, then that path is returned with from_inbox=False and missing explicit paths error."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inbox = root / "iPad Review"
            other = root / "custom"
            inbox.mkdir()
            other.mkdir()
            (inbox / "review.pdf").write_bytes(b"%PDF-1.4 inbox\n")
            custom_pdf = other / "review.pdf"
            custom_pdf.write_bytes(b"%PDF-1.4 custom\n")

            resolved, from_inbox = pdf_pages.resolve_pdf_path(target=str(custom_pdf), inbox=inbox)
            self.assertEqual(resolved, custom_pdf)
            self.assertFalse(from_inbox)

            inbox_explicit, from_inbox = pdf_pages.resolve_pdf_path(
                target=str(inbox / "review.pdf"),
                inbox=inbox,
            )
            self.assertEqual(inbox_explicit, inbox / "review.pdf")
            self.assertTrue(from_inbox)

            with self.assertRaises(FileNotFoundError):
                pdf_pages.resolve_pdf_path(target=str(other / "missing.pdf"), inbox=inbox)

    def test_resolve_reports_ambiguous_processed_and_icloud_stub_errors(self) -> None:
        """Given ambiguous matches, archived files, or .icloud stubs, when resolved, then clear errors are raised."""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "iPad Review"
            processed = inbox / "processed"
            processed.mkdir(parents=True)
            (inbox / "2026-12-23-r2-review.pdf").write_bytes(b"%PDF-1.4\n")
            (inbox / "2026-12-24-r2-review.pdf").write_bytes(b"%PDF-1.4\n")
            (inbox / ".2026-12-24-evicted.pdf.icloud").write_bytes(b"stub")
            (processed / "2026-12-21-already-done.pdf").write_bytes(b"%PDF-1.4\n")

            with self.assertRaises(ValueError) as ambiguous_ctx:
                pdf_pages.resolve_pdf_path(target="r2-review", inbox=inbox)
            self.assertIn("Multiple PDFs", str(ambiguous_ctx.exception))

            (inbox / "plan.pdf").write_bytes(b"%PDF-1.4\n")
            (inbox / "plan 2.pdf").write_bytes(b"%PDF-1.4\n")
            with self.assertRaises(ValueError) as conflict_ctx:
                pdf_pages.resolve_pdf_path(target="plan.pdf", inbox=inbox)
            self.assertIn("plan 2.pdf", str(conflict_ctx.exception))

            with self.assertRaises(FileNotFoundError) as stub_ctx:
                pdf_pages.resolve_pdf_path(target="evicted", inbox=inbox)
            self.assertIn("brctl download", str(stub_ctx.exception))

            with self.assertRaises(FileNotFoundError) as processed_ctx:
                pdf_pages.resolve_pdf_path(target="already-done", inbox=inbox)
            self.assertIn("already archived", str(processed_ctx.exception))

    def test_cli_resolve_outputs_json_without_pymupdf(self) -> None:
        """Given system python3 without pymupdf, when resolve subcommand runs, then JSON payload is returned."""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "iPad Review"
            inbox.mkdir()
            sample = inbox / "2026-12-24-plan.pdf"
            sample.write_bytes(b"%PDF-1.4\n")

            result = subprocess.run(
                args=[sys.executable, str(SCRIPT_PATH), "resolve", "plan", "--inbox", str(inbox)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(Path(payload["path"]).resolve(), sample.resolve())
            self.assertTrue(payload["from_inbox"])

    def test_cli_main_turns_permission_error_into_clean_exit(self) -> None:
        """Given an unreadable inbox directory (PermissionError), when main runs, then it exits cleanly without traceback."""
        with tempfile.TemporaryDirectory() as tmp:
            inbox = Path(tmp) / "iPad Review"
            inbox.mkdir()
            with (
                mock.patch.object(sys, "argv", ["pdf_pages.py", "resolve", "--inbox", str(inbox)]),
                mock.patch.object(Path, "iterdir", side_effect=PermissionError("Operation not permitted")),
                self.assertRaises(SystemExit) as exit_ctx,
            ):
                pdf_pages.main()
            self.assertIn("Operation not permitted", str(exit_ctx.exception))


if __name__ == "__main__":
    unittest.main()
