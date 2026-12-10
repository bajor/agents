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

NESTED_DEF_PY_FIXTURE = (
    "def outer(flag):\n"
    "    if flag:\n"
    "        def inner(a, b):\n"
    "            if a:\n"
    "                if b:\n"
    "                    return 1\n"
    "            return 0\n"
    "        return inner\n"
    "    return None\n"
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

TRY_CATCH_TS_FIXTURE = (
    "export function handle(): void {\n"
    "  try {\n"
    "    doWork();\n"
    "  } catch (err) {\n"
    "    recover(err);\n"
    "  }\n"
    "}\n"
)

FLAT_ELSE_CHAIN_TS_FIXTURE = (
    "export function classify(n: number): string {\n"
    "  if (n < 0) {\n"
    "    return 'neg';\n"
    "  } else if (n === 0) {\n"
    "    return 'zero';\n"
    "  } else {\n"
    "    return 'pos';\n"
    "  }\n"
    "}\n"
)

NESTED_ELSE_IF_TS_FIXTURE = (
    "export function pick(a: boolean, b: boolean, items: number[], flag: boolean): number {\n"
    "  if (a) {\n"
    "    return 1;\n"
    "  } else if (b) {\n"
    "    for (const item of items) {\n"
    "      if (flag && item > 0) {\n"
    "        return item;\n"
    "      }\n"
    "    }\n"
    "  }\n"
    "  return 0;\n"
    "}\n"
)

NESTED_ELSE_TS_FIXTURE = (
    "export function fallback(a: boolean, items: number[], flag: boolean): number {\n"
    "  if (a) {\n"
    "    return 1;\n"
    "  } else {\n"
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
    git(repo, "config", "user.email", "fixture@example.com")
    (repo / "AGENTS.md").write_text("# Limits\nFunctions under 30 lines, nesting under 3.\n", encoding="utf-8")
    (repo / "pyproject.toml").write_text("[project]\nname = 'fixture'\n", encoding="utf-8")
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("def ok(x: int) -> int:\n    return x + 1\n", encoding="utf-8")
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


def run_scope_json(repo: Path, proof_dir: Path, *extra_args: str) -> dict[str, object]:
    res = run_inspector(
        "scope", "--repo", str(repo), "--base", "main", "--evidence-dir", str(proof_dir), *extra_args
    )
    if res.returncode != 0:
        raise AssertionError(f"scope failed: {res.stderr}")
    return json.loads((proof_dir / "scope.json").read_text(encoding="utf-8"))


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

    def test_skill_frontmatter_defines_expected_name(self) -> None:
        """@task-P00 A1: Given SKILL.md, then YAML frontmatter declares simplicity-and-reuse."""
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nname: simplicity-and-reuse\n"))

    def test_skill_document_contains_verification_sections(self) -> None:
        """@task-P00 A1: Given SKILL.md, then all create-verification-skill headings exist."""
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        for heading in REQUIRED_SKILL_HEADINGS:
            self.assertIn(heading, text)

    def test_skill_layout_provides_executable_helper_and_feature_map(self) -> None:
        """@task-P00 A1: Given skills/simplicity-and-reuse, then helper is executable and feature map exists."""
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


class InspectDiffScopeTest(unittest.TestCase):
    """@task-P00: public CLI behavior of scripts/inspect_diff.py scope."""

    def test_scope_records_exact_base_and_source_commits(self) -> None:
        """@task-P00 B5: Given a committed branch, when scope runs, then exact commit SHAs are recorded."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            base_sha = git(repo, "rev-parse", "main")
            git(repo, "checkout", "-b", "feature")
            (repo / "src" / "app.py").write_text("def ok(x: int) -> int:\n    return x + 2\n", encoding="utf-8")
            git(repo, "commit", "-am", "Update ok")
            head_sha = git(repo, "rev-parse", "HEAD")

            payload = run_scope_json(repo, root / "proof")
            self.assertEqual(payload["base_commit"], base_sha)
            self.assertEqual(payload["source_commit"], head_sha)
            self.assertTrue(payload["working_tree_clean"])

    def test_scope_discovers_root_and_nested_agents_md_and_manifests(self) -> None:
        """@task-P00 B5: Given nested AGENTS.md and a manifest, when scope runs, then both are discovered."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "nested-agents")
            (repo / "src" / "AGENTS.md").write_text("# Src limits\n", encoding="utf-8")
            (repo / "src" / "app.py").write_text("def ok(x: int) -> int:\n    return x + 3\n", encoding="utf-8")
            git(repo, "add", ".")
            git(repo, "commit", "-m", "Add nested AGENTS.md")

            payload = run_scope_json(repo, root / "proof")
            self.assertEqual(payload["agents_md_files"], ["AGENTS.md", "src/AGENTS.md"])
            self.assertEqual(payload["dependency_manifests"], ["pyproject.toml"])

    def test_scope_preserves_full_path_and_line_stats_for_subdirectory_rename(self) -> None:
        """@task-P00: Given a file renamed inside a subdirectory with edits, when scope runs, then full path and stats match."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "rename")
            (repo / "src" / "sub").mkdir()
            git(repo, "mv", "src/app.py", "src/sub/renamed.py")
            (repo / "src" / "sub" / "renamed.py").write_text(
                "def ok(x: int) -> int:\n    return x + 1\n\ndef extra() -> int:\n    return 2\n",
                encoding="utf-8",
            )
            git(repo, "commit", "-am", "Rename and extend app")

            payload = run_scope_json(repo, root / "proof")
            files = payload["changed_files"]
            self.assertEqual(len(files), 1)
            self.assertEqual(files[0]["path"], "src/sub/renamed.py")
            self.assertEqual(files[0]["status"], "R")
            self.assertEqual(files[0]["added_lines"], 3)

    def test_scope_marks_deleted_files_with_deleted_state(self) -> None:
        """@task-P00: Given a deleted file, when scope runs, then content_state is deleted."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "delete")
            git(repo, "rm", "src/app.py")
            git(repo, "commit", "-m", "Remove app.py")

            payload = run_scope_json(repo, root / "proof")
            self.assertEqual(payload["changed_files"][0]["content_state"], "deleted")
            self.assertEqual(payload["unreadable_files"], [])

    def test_scope_includes_untracked_files_with_working_tree_flag(self) -> None:
        """@task-P00: Given an untracked file, when --include-working-tree is passed, then it appears in changed_files."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            (repo / "src" / "draft.py").write_text("x = 1\ny = 2\n", encoding="utf-8")

            payload = run_scope_json(repo, root / "proof", "--include-working-tree")
            self.assertFalse(payload["working_tree_clean"])
            self.assertEqual([item["path"] for item in payload["changed_files"]], ["src/draft.py"])
            self.assertEqual(payload["changed_files"][0]["added_lines"], 2)

    def test_scope_flags_deeply_nested_python_function(self) -> None:
        """@task-P00 B6: Given a deeply nested Python function, when scope runs, then nesting_depth fires."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "py-nested")
            (repo / "src" / "deep.py").write_text(DEEP_PY_FIXTURE, encoding="utf-8")
            git(repo, "add", "src/deep.py")
            git(repo, "commit", "-m", "Add nested Python function")

            payload = run_scope_json(repo, root / "proof")
            nesting_symbols = {
                s["symbol"] for s in payload["readability_signals"] if s["signal"] == "nesting_depth"
            }
            self.assertEqual(nesting_symbols, {"deep_py"})

    def test_scope_does_not_leak_nested_python_def_depth_into_outer_function(self) -> None:
        """@task-P00 B6: Given a nested Python def inside an if, when scope runs, then outer max_nesting stays 1."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "py-inner-def")
            (repo / "src" / "nested_def.py").write_text(NESTED_DEF_PY_FIXTURE, encoding="utf-8")
            git(repo, "add", "src/nested_def.py")
            git(repo, "commit", "-m", "Add nested def")

            payload = run_scope_json(repo, root / "proof")
            funcs = {fn["name"]: fn["max_nesting"] for fn in payload["changed_files"][0]["functions"]}
            self.assertEqual(funcs, {"outer": 1, "inner": 2})

    def test_scope_flags_deeply_nested_typescript_function(self) -> None:
        """@task-P00 B6: Given a deeply nested TypeScript function, when scope runs, then nesting_depth fires."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "ts-nested")
            (repo / "src" / "deep.ts").write_text(DEEP_TS_FIXTURE, encoding="utf-8")
            git(repo, "add", "src/deep.ts")
            git(repo, "commit", "-m", "Add nested TypeScript function")

            payload = run_scope_json(repo, root / "proof")
            nesting_symbols = {
                s["symbol"] for s in payload["readability_signals"] if s["signal"] == "nesting_depth"
            }
            self.assertEqual(nesting_symbols, {"deepTs"})

    def test_scope_counts_flat_try_catch_in_typescript_as_depth_one(self) -> None:
        """@task-P00 B6: Given a flat TypeScript try/catch block, when scope runs, then max_nesting is 1."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "ts-try-catch")
            (repo / "src" / "handler.ts").write_text(TRY_CATCH_TS_FIXTURE, encoding="utf-8")
            git(repo, "add", "src/handler.ts")
            git(repo, "commit", "-m", "Add flat try catch")

            payload = run_scope_json(repo, root / "proof")
            fn = payload["changed_files"][0]["functions"][0]
            self.assertEqual(fn["name"], "handle")
            self.assertEqual(fn["max_nesting"], 1)

    def test_scope_counts_flat_if_else_if_else_chain_as_depth_one(self) -> None:
        """@task-P00 B6: Given a flat if/else if/else chain in TypeScript, when scope runs, then max_nesting is 1."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "ts-else-chain")
            (repo / "src" / "chain.ts").write_text(FLAT_ELSE_CHAIN_TS_FIXTURE, encoding="utf-8")
            git(repo, "add", "src/chain.ts")
            git(repo, "commit", "-m", "Add flat if else chain")

            payload = run_scope_json(repo, root / "proof")
            fn = payload["changed_files"][0]["functions"][0]
            self.assertEqual(fn["name"], "classify")
            self.assertEqual(fn["max_nesting"], 1)

    def test_scope_flags_deep_nesting_inside_else_if_branch(self) -> None:
        """@task-P00 B6: Given nested for+if inside an else-if branch, when scope runs, then nesting_depth fires."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "ts-nested-else-if")
            (repo / "src" / "pick.ts").write_text(NESTED_ELSE_IF_TS_FIXTURE, encoding="utf-8")
            git(repo, "add", "src/pick.ts")
            git(repo, "commit", "-m", "Add nested else-if branch")

            payload = run_scope_json(repo, root / "proof")
            fn = payload["changed_files"][0]["functions"][0]
            self.assertEqual(fn["max_nesting"], 3)

    def test_scope_flags_deep_nesting_inside_else_branch(self) -> None:
        """@task-P00 B6: Given nested for+if inside an else branch, when scope runs, then nesting_depth fires."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "ts-nested-else")
            (repo / "src" / "fallback.ts").write_text(NESTED_ELSE_TS_FIXTURE, encoding="utf-8")
            git(repo, "add", "src/fallback.ts")
            git(repo, "commit", "-m", "Add nested else branch")

            payload = run_scope_json(repo, root / "proof")
            fn = payload["changed_files"][0]["functions"][0]
            self.assertEqual(fn["max_nesting"], 3)

    def test_scope_flags_function_exceeding_line_signal(self) -> None:
        """@task-P00 B6: Given a 35-line Python function, when scope runs, then function_line_count fires."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "long-fn")
            body = "".join(f"    v{i} = {i}\n" for i in range(34))
            (repo / "src" / "long.py").write_text(f"def long_fn() -> int:\n{body}    return v0\n", encoding="utf-8")
            git(repo, "add", "src/long.py")
            git(repo, "commit", "-m", "Add long function")

            payload = run_scope_json(repo, root / "proof")
            line_signals = [
                s for s in payload["readability_signals"] if s["signal"] == "function_line_count"
            ]
            self.assertEqual(len(line_signals), 1)
            self.assertEqual(line_signals[0]["symbol"], "long_fn")


class InspectDiffDoctorTest(unittest.TestCase):
    """@task-P00: public CLI behavior of scripts/inspect_diff.py doctor."""

    def test_doctor_accepts_valid_binary_asset_without_blocking(self) -> None:
        """@task-P00: Given a binary asset with NUL bytes, when doctor runs, then it succeeds and marks content_state binary."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "binary-asset")
            (repo / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
            git(repo, "add", "icon.png")
            git(repo, "commit", "-m", "Add PNG icon")

            doc_res = run_inspector("doctor", "--repo", str(repo), "--base", "main")
            self.assertEqual(doc_res.returncode, 0, doc_res.stdout)
            payload = run_scope_json(repo, root / "proof")
            self.assertEqual(payload["changed_files"][0]["content_state"], "binary")
            self.assertEqual(payload["unreadable_files"], [])

    def test_doctor_fails_on_invalid_utf8_text_file(self) -> None:
        """@task-P00: Given a non-UTF-8 text file without NUL bytes, when doctor runs, then it exits non-zero."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = init_fixture_repo(root)
            git(repo, "checkout", "-b", "bad-utf8")
            (repo / "broken.txt").write_bytes(b"\xff\xfe\xfd")
            git(repo, "add", "broken.txt")
            git(repo, "commit", "-m", "Add invalid UTF-8 file")

            res = run_inspector("doctor", "--repo", str(repo), "--base", "main")
            self.assertEqual(res.returncode, 2)
            self.assertIn("[doctor] FAIL", res.stdout)
            self.assertIn("broken.txt", res.stdout)

    def test_doctor_fails_on_missing_base_ref(self) -> None:
        """@task-P00: Given a missing base ref, when doctor runs, then it exits non-zero."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_fixture_repo(Path(tmp))
            res = run_inspector("doctor", "--repo", str(repo), "--base", "nonexistent-ref")
            self.assertEqual(res.returncode, 2)
            self.assertIn("Could not resolve base ref", res.stdout)

    def test_doctor_rejects_working_tree_combined_with_non_head_ref(self) -> None:
        """@task-P00: Given --include-working-tree with --head != HEAD, when doctor runs, then it exits non-zero."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = init_fixture_repo(Path(tmp))
            res = run_inspector("doctor", "--repo", str(repo), "--base", "main", "--head", "main", "--include-working-tree")
            self.assertEqual(res.returncode, 2)
            self.assertIn("--include-working-tree requires --head HEAD", res.stdout)


if __name__ == "__main__":
    unittest.main()
