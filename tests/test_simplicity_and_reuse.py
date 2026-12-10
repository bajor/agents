"""Behavioral and convention tests for skills/simplicity-and-reuse (@task-P00)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "simplicity-and-reuse"
INSPECT_SCRIPT = SKILL_DIR / "scripts" / "inspect_diff.py"
CATALOG_PATH = REPO_ROOT / "catalog.json"

SECRET_OR_LOCAL_PATTERNS = (
    re.compile(r"/Users/"),
    re.compile(r"/home/"),
    re.compile(r"C:\\\\Users\\\\"),
    re.compile(r"\b(?:ghp|gho|github_pat)_[A-Za-z0-9_]+\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bunpolar\b", re.IGNORECASE),
)

REQUIRED_SKILL_HEADINGS = (
    "## Launch",
    "## Doctor",
    "## Drive",
    "## Evidence",
    "## Cleanup",
    "## Helpers",
)

DEEP_PY_FIXTURE = (
    "def deep_py(a, b, c):\n"
    "    if a:\n"
    "        for x in b:\n"
    "            if c and x:\n"
    "                return x\n"
    "    return 0\n"
)

DEEP_TS_FIXTURE = (
    "export function deepTs(a: boolean, items: number[], flag: boolean): number {\n"
    "  if (a) {\n"
    "    for (const item of items) {\n"
    "      if (flag && item > 0) {\n"
    "        return item;\n"
    "      }\n"
    "    }\n"
    "  }\n"
    "  return 0;\n"
    "}\n"
)


def compute_grouped_tree_sha256(skill_dir: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in skill_dir.rglob("*") if p.is_file()):
        rel = path.relative_to(skill_dir).as_posix()
        digest.update(rel.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(path.read_bytes())
        digest.update(b"\x00")
    hex_digest = digest.hexdigest()
    return "-".join(hex_digest[i : i + 4] for i in range(0, len(hex_digest), 4))


def git(repo: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def init_fixture_repo(base_dir: Path) -> Path:
    repo = base_dir / "repo"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Fixture Author")
    git(repo, "config", "user.email", "fixture@example.invalid")
    (repo / "AGENTS.md").write_text("# Limits\nFunctions under 30 lines, nesting under 3.\n", encoding="utf-8")
    (repo / "pyproject.toml").write_text("[project]\nname = 'fixture'\n", encoding="utf-8")
    (repo / "app.py").write_text("def ok(x: int) -> int:\n    return x + 1\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "Initial base commit")
    return repo


def run_inspector(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(INSPECT_SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class SkillConventionsTest(unittest.TestCase):
    """@task-P00 A1: standard layout, manifest hash, and generic cleanliness."""

    def test_catalog_entry_matches_skill_tree_hash(self) -> None:
        """@task-P00 A1: Given catalog.json, when hashed, then simplicity-and-reuse matches."""
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        matches = [item for item in catalog["skills"] if item["name"] == "simplicity-and-reuse"]
        self.assertEqual(len(matches), 1)
        entry = matches[0]
        self.assertEqual(entry["path"], "skills/simplicity-and-reuse")
        self.assertEqual(entry["sha256"], compute_grouped_tree_sha256(SKILL_DIR))
        self.assertEqual(entry["sources"][0]["origin"], "https://github.com/bajor/skills")
        self.assertIsNone(entry["sources"][0]["revision"])

    def test_skill_frontmatter_and_required_sections_exist(self) -> None:
        """@task-P00 A1: Given SKILL.md, when inspected, then frontmatter and verification sections exist."""
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nname: simplicity-and-reuse\n"))
        for heading in REQUIRED_SKILL_HEADINGS:
            self.assertIn(heading, text)
        self.assertTrue(os.access(INSPECT_SCRIPT, os.X_OK))
        self.assertTrue((SKILL_DIR / "features" / "README.md").is_file())

    def test_skill_files_contain_no_product_paths_or_secrets(self) -> None:
        """@task-P00 A1: Given all files under skills/simplicity-and-reuse, then no private paths or product names appear."""
        for path in sorted(p for p in SKILL_DIR.rglob("*") if p.is_file()):
            content = path.read_text(encoding="utf-8")
            for pattern in SECRET_OR_LOCAL_PATTERNS:
                self.assertIsNone(
                    pattern.search(content),
                    msg=f"Disallowed pattern {pattern.pattern!r} matched in {path}",
                )


class InspectDiffBehaviorTest(unittest.TestCase):
    """@task-P00: public CLI behavior of scripts/inspect_diff.py."""

    def test_scope_reports_commits_files_agents_md_and_manifests(self) -> None:
        """@task-P00 B5: Given a feature commit, when scope runs, then evidence records commits, files, AGENTS.md, and manifests."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            base_sha = git(repo, "rev-parse", "main")
            git(repo, "checkout", "-b", "feature")
            (repo / "app.py").write_text("def ok(x: int) -> int:\n    return x + 2\n", encoding="utf-8")
            git(repo, "commit", "-am", "Update ok")
            head_sha = git(repo, "rev-parse", "HEAD")
            proof_dir = root / "proof"

            res = run_inspector("scope", "--repo", str(repo), "--base", "main", "--evidence-dir", str(proof_dir))
            self.assertEqual(res.returncode, 0, res.stderr)
            payload = json.loads((proof_dir / "scope.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["base_commit"], base_sha)
            self.assertEqual(payload["source_commit"], head_sha)
            self.assertTrue(payload["working_tree_clean"])
            self.assertEqual(payload["agents_md_files"], ["AGENTS.md"])
            self.assertEqual(payload["dependency_manifests"], ["pyproject.toml"])
            self.assertEqual([item["path"] for item in payload["changed_files"]], ["app.py"])

    def test_scope_flags_deeply_nested_python_and_brace_functions(self) -> None:
        """@task-P00 B6: Given deeply nested functions in Python and TypeScript, when scope runs, then nesting_depth signals fire."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "nested")
            (repo / "deep.py").write_text(DEEP_PY_FIXTURE, encoding="utf-8")
            (repo / "deep.ts").write_text(DEEP_TS_FIXTURE, encoding="utf-8")
            git(repo, "add", "deep.py", "deep.ts")
            git(repo, "commit", "-m", "Add nested functions")
            proof_dir = root / "proof"

            res = run_inspector("scope", "--repo", str(repo), "--base", "main", "--evidence-dir", str(proof_dir))
            self.assertEqual(res.returncode, 0, res.stderr)
            payload = json.loads((proof_dir / "scope.json").read_text(encoding="utf-8"))
            nesting_symbols = {
                s["symbol"]
                for s in payload["readability_signals"]
                if s["signal"] == "nesting_depth"
            }
            self.assertEqual(nesting_symbols, {"deep_py", "deepTs"})

    def test_doctor_fails_on_unreadable_binary_changed_file(self) -> None:
        """@task-P00: Given a binary unreadable changed file, when doctor runs, then it exits non-zero."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "binary-file")
            (repo / "blob.bin").write_bytes(b"\x00\x01\x02\xff")
            git(repo, "add", "blob.bin")
            git(repo, "commit", "-m", "Add binary file")

            res = run_inspector("doctor", "--repo", str(repo), "--base", "main")
            self.assertEqual(res.returncode, 2)
            self.assertIn("[doctor] FAIL", res.stdout)
            self.assertIn("blob.bin", res.stdout)

    def test_doctor_fails_on_missing_base_ref(self) -> None:
        """@task-P00: Given a missing base ref, when doctor runs, then it exits non-zero."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_fixture_repo(Path(tmp))
            res = run_inspector("doctor", "--repo", str(repo), "--base", "nonexistent-ref")
            self.assertEqual(res.returncode, 2)
            self.assertIn("Could not resolve base ref", res.stdout)


if __name__ == "__main__":
    unittest.main()
