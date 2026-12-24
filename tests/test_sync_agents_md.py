"""Behavioral and convention tests for skills/sync-agents-md."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from catalog_helpers import compute_grouped_tree_sha256

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "sync-agents-md"
SCRIPT_PATH = SKILL_DIR / "scripts" / "sync_agents_md.py"
CATALOG_PATH = REPO_ROOT / "catalog.json"

SECRET_OR_LOCAL_PATTERNS = (
    re.compile(r"/Users/"),
    re.compile(r"/home/"),
    re.compile(r"C:\\\\Users\\\\"),
    re.compile(r"\.ts\.net\b"),
    re.compile(r"\b(?:ghp|gho|github_pat)_[A-Za-z0-9_]+\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
)

SAMPLE_COMMIT_SHA = "a" * 40
SAMPLE_CONTENT = b"# Agent Coding Guidelines\n\nSection 5: Pragmatic Type-Level Design.\n"
SAMPLE_SHA256 = hashlib.sha256(SAMPLE_CONTENT).hexdigest()


def _load_sync_module():
    spec = importlib.util.spec_from_file_location("sync_agents_md", SCRIPT_PATH)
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


sync_mod = _load_sync_module()


def _completed(argv: list[str], stdout: bytes = b"", stderr: bytes = b"", rc: int = 0) -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess(args=argv, returncode=rc, stdout=stdout, stderr=stderr)


def _fleet_runner_response(argv: list[str]) -> subprocess.CompletedProcess[bytes]:
    if argv[:2] == ["gh", "api"] and "commits/main" in argv[2]:
        return _completed(argv=argv, stdout=f"{SAMPLE_COMMIT_SHA}\n".encode())
    if argv[:2] == ["gh", "api"] and "contents/" in argv[-1]:
        return _completed(argv=argv, stdout=SAMPLE_CONTENT)
    if argv == ["rex", "hosts", "check", "--json"]:
        hosts = [
            {"label": "offline-box", "status": "unreachable_from_here", "detail": "timed out"},
            {"label": "vps-box", "status": "reachable"},
        ]
        return _completed(argv=argv, stdout=json.dumps({"hosts": hosts}).encode())
    if argv == ["rex", "-S", "vps-box", "ls", "--json"]:
        return _completed(argv=argv, stdout=b'{"sessions":[]}')
    if argv == ["rex", "-S", "vps-box", "new", "sync-agents-md", "--json"]:
        return _completed(argv=argv, stdout=b'{"session_id":"session:temp-1"}')
    if argv[:4] == ["rex", "-S", "vps-box", "run"]:
        return _completed(argv=argv, stdout=b'{"window_id":"window:w1","block_ids":["block:b1"]}')
    if argv[:4] == ["rex", "-S", "vps-box", "capture"]:
        out = f"SYNC_STATUS=updated\nSYNC_TARGET=/remote/AGENTS.md\nSYNC_SHA={SAMPLE_SHA256}\n"
        return _completed(argv=argv, stdout=out.encode())
    return _completed(argv=argv)


class SyncAgentsMdConventionsTest(unittest.TestCase):
    def test_frontmatter_defines_name_and_trigger_description(self) -> None:
        """Given SKILL.md, when parsed, then name is sync-agents-md and description starts with Use when."""
        content = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertRegex(content, r"(?m)^name:\s*sync-agents-md\s*$")
        self.assertRegex(content, r'(?m)^description:\s*"?Use when\b')

    def test_skill_files_contain_no_local_paths_hostnames_or_secrets(self) -> None:
        """Given all files in skills/sync-agents-md, then no private paths, tailnet domains, or tokens appear."""
        for path in sorted(p for p in SKILL_DIR.rglob("*") if p.is_file()):
            text = path.read_text(encoding="utf-8")
            for pattern in SECRET_OR_LOCAL_PATTERNS:
                self.assertIsNone(pattern.search(text), f"{pattern.pattern} matched in {path}")

    def test_catalog_entry_matches_skill_tree_hash(self) -> None:
        """Given catalog.json, when hashed, then sync-agents-md matches its grouped SHA-256."""
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        entries = [entry for entry in catalog["skills"] if entry["name"] == "sync-agents-md"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["path"], "skills/sync-agents-md")
        self.assertEqual(entries[0]["sha256"], compute_grouped_tree_sha256(SKILL_DIR))

    def test_generated_remote_script_parses_with_posix_sh(self) -> None:
        """Given a generated remote sync script, when checked with sh -n, then POSIX syntax is valid."""
        doc = sync_mod.FetchedDocument(
            source=sync_mod.GitHubSource(repo="bajor/agents", branch="main", path="agents/AGENTS.md"),
            commit_sha=SAMPLE_COMMIT_SHA,
            content=SAMPLE_CONTENT,
        )
        script = sync_mod.build_remote_sync_script(doc=doc, dry_run=False)
        res = subprocess.run(args=["sh", "-n"], input=script.encode("utf-8"), capture_output=True, check=False)
        self.assertEqual(res.returncode, 0, res.stderr.decode("utf-8", errors="replace"))


class SyncAgentsMdBehaviorTest(unittest.TestCase):
    def test_domain_types_reject_invalid_source_and_html_document(self) -> None:
        """Given invalid repo/path or HTML payload, when constructed, then ValueError is raised."""
        with self.assertRaises(ValueError):
            sync_mod.GitHubSource(repo="not-a-repo", branch="main", path="agents/AGENTS.md")
        with self.assertRaises(ValueError):
            sync_mod.GitHubSource(repo="bajor/agents", branch="main", path="../escape.md")
        html = b"<!DOCTYPE html><html><body>404</body></html>"
        with self.assertRaises(ValueError):
            sync_mod.FetchedDocument(
                source=sync_mod.GitHubSource(repo="bajor/agents", branch="main", path="agents/AGENTS.md"),
                commit_sha=SAMPLE_COMMIT_SHA,
                content=html,
            )

    def test_default_runner_converts_missing_binary_to_exit_127_for_fallbacks(self) -> None:
        """Given a missing gh binary, when fetching from GitHub, then git ls-remote and curl fallbacks succeed."""
        missing_res = sync_mod.default_runner(["definitely-nonexistent-binary-sync-agents-md"])
        self.assertEqual(missing_res.returncode, 127)

        def fallback_runner(argv: list[str]) -> subprocess.CompletedProcess[bytes]:
            if argv[0] == "gh":
                return _completed(argv=argv, stderr=b"gh: command not found", rc=127)
            if argv[:2] == ["git", "ls-remote"]:
                return _completed(argv=argv, stdout=f"{SAMPLE_COMMIT_SHA}\trefs/heads/main\n".encode())
            if argv[0] == "curl":
                return _completed(argv=argv, stdout=SAMPLE_CONTENT)
            return _completed(argv=argv, rc=1)

        doc = sync_mod.fetch_github_document(
            source=sync_mod.GitHubSource(repo="bajor/agents", branch="main", path="agents/AGENTS.md"),
            runner=fallback_runner,
        )
        self.assertEqual(doc.commit_sha, SAMPLE_COMMIT_SHA)
        self.assertEqual(doc.sha256, SAMPLE_SHA256)

    def test_sync_local_host_supports_dry_run_update_idempotency_and_link_audit(self) -> None:
        """Given a temporary home dir, when syncing local AGENTS.md, then dry-run/update/unchanged and link audit work."""
        doc = sync_mod.FetchedDocument(
            source=sync_mod.GitHubSource(repo="bajor/agents", branch="main", path="agents/AGENTS.md"),
            commit_sha=SAMPLE_COMMIT_SHA,
            content=SAMPLE_CONTENT,
        )
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".claude").mkdir()
            (home / ".claude" / "CLAUDE.md").symlink_to(home / "AGENTS.md")
            (home / ".codex").mkdir()
            (home / ".codex" / "AGENTS.md").write_text("stale regular file", encoding="utf-8")

            preview = sync_mod.sync_local_host(doc=doc, home_dir=home, dry_run=True)
            self.assertEqual(preview.outcome, sync_mod.SyncOutcome.WOULD_UPDATE)
            self.assertFalse((home / "AGENTS.md").exists())

            updated = sync_mod.sync_local_host(doc=doc, home_dir=home, dry_run=False)
            self.assertEqual(updated.outcome, sync_mod.SyncOutcome.UPDATED)
            self.assertEqual((home / "AGENTS.md").read_bytes(), SAMPLE_CONTENT)
            audits = {a.rel_path: a.status for a in updated.harness_audits}
            self.assertEqual(audits[".claude/CLAUDE.md"], sync_mod.HarnessLinkStatus.LINKED)
            self.assertEqual(audits[".codex/AGENTS.md"], sync_mod.HarnessLinkStatus.REGULAR_FILE)

            again = sync_mod.sync_local_host(doc=doc, home_dir=home, dry_run=False)
            self.assertEqual(again.outcome, sync_mod.SyncOutcome.UNCHANGED)

    def test_sync_all_skips_unreachable_and_cleans_up_temp_session_and_window(self) -> None:
        """Given one unreachable and one reachable Rex host with no sessions, when sync_all runs, then reachable syncs and temp resources close."""
        calls: list[list[str]] = []

        def fake_runner(argv: list[str]) -> subprocess.CompletedProcess[bytes]:
            calls.append(argv)
            return _fleet_runner_response(argv=argv)

        with tempfile.TemporaryDirectory() as tmp:
            _, results = sync_mod.sync_all(
                source=sync_mod.GitHubSource(repo="bajor/agents", branch="main", path="agents/AGENTS.md"),
                home_dir=Path(tmp),
                dry_run=False,
                runner=fake_runner,
            )

        by_host = {r.host: r for r in results}
        self.assertEqual(by_host["local"].outcome, sync_mod.SyncOutcome.UPDATED)
        self.assertEqual(by_host["offline-box"].outcome, sync_mod.SyncOutcome.UNREACHABLE)
        self.assertEqual(by_host["vps-box"].outcome, sync_mod.SyncOutcome.UPDATED)
        self.assertIn(["rex", "-S", "vps-box", "window", "close", "-s", "session:temp-1", "window:w1"], calls)
        self.assertIn(["rex", "-S", "vps-box", "kill", "session:temp-1"], calls)

    def test_sync_rex_host_closes_window_even_when_capture_raises(self) -> None:
        """Given a capture exception after rex run opens a window, when sync_rex_host runs, then outcome is FAILED and the window still closes."""
        calls: list[list[str]] = []

        def fake_runner(argv: list[str]) -> subprocess.CompletedProcess[bytes]:
            calls.append(argv)
            if argv == ["rex", "-S", "vps-box", "ls", "--json"]:
                return _completed(argv=argv, stdout=b'{"sessions":[{"session_id":"session:existing"}]}')
            if argv[:4] == ["rex", "-S", "vps-box", "run"]:
                return _completed(argv=argv, stdout=b'{"window_id":"window:w2","block_ids":["block:b2"]}')
            if argv[:4] == ["rex", "-S", "vps-box", "capture"]:
                raise RuntimeError("capture transport dropped")
            return _completed(argv=argv)

        doc = sync_mod.FetchedDocument(
            source=sync_mod.GitHubSource(repo="bajor/agents", branch="main", path="agents/AGENTS.md"),
            commit_sha=SAMPLE_COMMIT_SHA,
            content=SAMPLE_CONTENT,
        )
        result = sync_mod.sync_rex_host(
            host_info=sync_mod.RexHostInfo(label="vps-box", status="reachable", detail=""),
            doc=doc,
            dry_run=False,
            runner=fake_runner,
        )
        self.assertEqual(result.outcome, sync_mod.SyncOutcome.FAILED)
        self.assertIn(["rex", "-S", "vps-box", "window", "close", "-s", "session:existing", "window:w2"], calls)
        self.assertNotIn(["rex", "-S", "vps-box", "kill", "session:existing"], calls)


if __name__ == "__main__":
    unittest.main()
