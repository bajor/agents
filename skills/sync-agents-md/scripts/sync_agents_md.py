#!/usr/bin/env python3
"""Sync global ~/AGENTS.md from GitHub to this machine and all reachable Rex hosts."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable

DEFAULT_REPO = "bajor/agents"
DEFAULT_BRANCH = "main"
DEFAULT_PATH = "agents/AGENTS.md"
REMOTE_TARGET_DISPLAY = "$HOME/AGENTS.md"
SHA1_HEX_LENGTH = 40
COMMAND_NOT_FOUND_EXIT = 127
ERROR_SNIPPET_LIMIT = 240
MAX_PARALLEL_HOSTS = 8
REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
HEX_PATTERN = re.compile(r"^[0-9a-f]+$")
HARNESS_REL_PATHS = (
    ".claude/CLAUDE.md",
    ".codex/AGENTS.md",
    ".config/opencode/AGENTS.md",
    ".gemini/config/AGENTS.md",
    ".gemini/config/GEMINI.md",
    ".gemini/GEMINI.md",
)
REMOTE_SYNC_BODY = """\
TARGET="$HOME/AGENTS.md"
sha_of() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}
OLD_SHA=""
[ -f "$TARGET" ] && OLD_SHA="$(sha_of "$TARGET")"
if [ "$OLD_SHA" = "$EXPECTED" ]; then
  echo "SYNC_STATUS=unchanged"
  FINAL_SHA="$OLD_SHA"
elif [ "$DRY_RUN" = "1" ]; then
  echo "SYNC_STATUS=would_update"
  FINAL_SHA="${OLD_SHA:-missing}"
else
  TMP="$(mktemp "$HOME/.AGENTS.md.tmp.XXXXXX")"
  trap 'rm -f "$TMP"' EXIT
  if ! curl -fsSL "$RAW_URL" -o "$TMP" 2>/dev/null; then
    gh api -H "Accept: application/vnd.github.raw" "$GH_PATH" > "$TMP"
  fi
  ACTUAL="$(sha_of "$TMP")"
  if [ "$ACTUAL" != "$EXPECTED" ]; then
    echo "SYNC_ERROR=checksum mismatch ($ACTUAL != $EXPECTED)" >&2
    exit 11
  fi
  if [ -f "$TARGET" ] && [ ! -L "$TARGET" ]; then
    MODE="$(stat -c %a "$TARGET" 2>/dev/null || stat -f %Lp "$TARGET" 2>/dev/null || echo 644)"
    chmod "$MODE" "$TMP"
  else
    chmod 644 "$TMP"
  fi
  mv -f "$TMP" "$TARGET"
  trap - EXIT
  echo "SYNC_STATUS=updated"
  FINAL_SHA="$(sha_of "$TARGET")"
fi
echo "SYNC_TARGET=$TARGET"
echo "SYNC_SHA=$FINAL_SHA"
for rel in $LINKS_LIST; do
  p="$HOME/$rel"
  if [ -L "$p" ]; then
    t="$(readlink "$p")"
    if [ "$t" = "$TARGET" ] || [ "$p" -ef "$TARGET" ]; then
      echo "SYNC_LINK=$rel|linked|$t"
    else
      echo "SYNC_LINK=$rel|other_target|$t"
    fi
  elif [ -e "$p" ]; then
    echo "SYNC_LINK=$rel|regular_file|"
  else
    echo "SYNC_LINK=$rel|missing|"
  fi
done
"""

CommandRunner = Callable[[list[str]], subprocess.CompletedProcess[bytes]]


class SyncOutcome(Enum):
    UPDATED = "updated"
    UNCHANGED = "unchanged"
    WOULD_UPDATE = "would_update"
    UNREACHABLE = "unreachable"
    FAILED = "failed"


class HarnessLinkStatus(Enum):
    LINKED = "linked"
    MISSING = "missing"
    OTHER_TARGET = "other_target"
    REGULAR_FILE = "regular_file"


@dataclass(frozen=True)
class GitHubSource:
    repo: str
    branch: str
    path: str

    def __post_init__(self) -> None:
        if not REPO_PATTERN.fullmatch(self.repo):
            raise ValueError(f"Invalid GitHub repo '{self.repo}'; expected owner/name.")
        if not self.branch or any(ch.isspace() for ch in self.branch):
            raise ValueError(f"Invalid branch '{self.branch}'.")
        parts = Path(self.path).parts
        if not self.path or self.path.startswith("/") or ".." in parts:
            raise ValueError(f"Invalid repository path '{self.path}'.")

    def raw_url(self, commit_sha: str) -> str:
        return f"https://raw.githubusercontent.com/{self.repo}/{commit_sha}/{self.path}"

    def contents_api_path(self, commit_sha: str) -> str:
        return f"repos/{self.repo}/contents/{self.path}?ref={commit_sha}"


@dataclass(frozen=True)
class FetchedDocument:
    source: GitHubSource
    commit_sha: str
    content: bytes
    sha256: str = field(init=False)

    def __post_init__(self) -> None:
        if len(self.commit_sha) != SHA1_HEX_LENGTH or not HEX_PATTERN.fullmatch(self.commit_sha):
            raise ValueError(f"Invalid commit SHA '{self.commit_sha}'.")
        if not self.content:
            raise ValueError("Fetched AGENTS.md is empty.")
        try:
            text = self.content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Fetched AGENTS.md is not valid UTF-8.") from exc
        if text.lstrip().lower().startswith(("<!doctype html", "<html")):
            raise ValueError("Fetched content looks like HTML instead of Markdown.")
        object.__setattr__(self, "sha256", hashlib.sha256(self.content).hexdigest())


@dataclass(frozen=True)
class RexHostInfo:
    label: str
    status: str
    detail: str


@dataclass(frozen=True)
class HarnessAudit:
    rel_path: str
    status: HarnessLinkStatus
    target: str


@dataclass(frozen=True)
class HostResult:
    host: str
    outcome: SyncOutcome
    target_path: str
    sha256: str | None
    detail: str
    harness_audits: tuple[HarnessAudit, ...] = ()


def default_runner(argv: list[str]) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(args=argv, capture_output=True, check=False)
    except FileNotFoundError:
        return subprocess.CompletedProcess(
            args=argv,
            returncode=COMMAND_NOT_FOUND_EXIT,
            stdout=b"",
            stderr=f"{argv[0]}: command not found".encode("utf-8"),
        )


def _is_valid_sha1(value: str) -> bool:
    return len(value) == SHA1_HEX_LENGTH and bool(HEX_PATTERN.fullmatch(value))


def resolve_commit_sha(source: GitHubSource, runner: CommandRunner) -> str:
    gh_res = runner(["gh", "api", f"repos/{source.repo}/commits/{source.branch}", "--jq", ".sha"])
    if gh_res.returncode == 0:
        sha = gh_res.stdout.decode("utf-8", errors="replace").strip().lower()
        if _is_valid_sha1(value=sha):
            return sha

    git_res = runner(["git", "ls-remote", f"https://github.com/{source.repo}.git", f"refs/heads/{source.branch}"])
    lines = git_res.stdout.decode("utf-8", errors="replace").splitlines() if git_res.returncode == 0 else []
    if lines:
        sha = lines[0].split()[0].strip().lower()
        if _is_valid_sha1(value=sha):
            return sha

    err = (gh_res.stderr or git_res.stderr).decode("utf-8", errors="replace").strip()
    raise RuntimeError(f"Failed to resolve commit SHA for {source.repo}@{source.branch}: {err}")


def fetch_github_document(source: GitHubSource, runner: CommandRunner) -> FetchedDocument:
    commit_sha = resolve_commit_sha(source=source, runner=runner)
    gh_res = runner(["gh", "api", "-H", "Accept: application/vnd.github.raw", source.contents_api_path(commit_sha=commit_sha)])
    content = gh_res.stdout if gh_res.returncode == 0 else b""
    if not content:
        curl_res = runner(["curl", "-fsSL", source.raw_url(commit_sha=commit_sha)])
        if curl_res.returncode != 0:
            err = (curl_res.stderr or gh_res.stderr).decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"Failed to fetch {source.path} at {commit_sha}: {err}")
        content = curl_res.stdout

    return FetchedDocument(source=source, commit_sha=commit_sha, content=content)


def _audit_single_local_link(home_dir: Path, rel_path: str, resolved_target: Path) -> HarnessAudit:
    link_path = home_dir / rel_path
    if link_path.is_symlink():
        raw_target = os.readlink(link_path)
        resolved = link_path.resolve() if link_path.exists() else None
        status = HarnessLinkStatus.LINKED if resolved == resolved_target else HarnessLinkStatus.OTHER_TARGET
        return HarnessAudit(rel_path=rel_path, status=status, target=raw_target)
    if link_path.exists():
        return HarnessAudit(rel_path=rel_path, status=HarnessLinkStatus.REGULAR_FILE, target="")
    return HarnessAudit(rel_path=rel_path, status=HarnessLinkStatus.MISSING, target="")


def audit_local_harness_links(home_dir: Path, target: Path) -> tuple[HarnessAudit, ...]:
    resolved_target = target.resolve()
    return tuple(
        _audit_single_local_link(home_dir=home_dir, rel_path=rel_path, resolved_target=resolved_target)
        for rel_path in HARNESS_REL_PATHS
    )


def write_file_atomically(target: Path, content: bytes, expected_sha256: str) -> None:
    mode = stat.S_IMODE(target.stat().st_mode) if target.exists() and not target.is_symlink() else 0o644
    fd, tmp_name = tempfile.mkstemp(prefix=".AGENTS.md.tmp.", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        actual_sha = hashlib.sha256(tmp_path.read_bytes()).hexdigest()
        if actual_sha != expected_sha256:
            raise RuntimeError(f"Post-write SHA-256 mismatch: {actual_sha} != {expected_sha256}")
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def sync_local_host(doc: FetchedDocument, home_dir: Path, dry_run: bool) -> HostResult:
    target = home_dir / "AGENTS.md"
    existing_sha = hashlib.sha256(target.read_bytes()).hexdigest() if target.is_file() else None
    if existing_sha == doc.sha256:
        outcome, detail = SyncOutcome.UNCHANGED, "already up to date"
    elif dry_run:
        outcome = SyncOutcome.WOULD_UPDATE
        detail = f"would update ({(existing_sha or 'missing')[:12]} -> {doc.sha256[:12]})"
    else:
        write_file_atomically(target=target, content=doc.content, expected_sha256=doc.sha256)
        outcome = SyncOutcome.UPDATED
        detail = f"updated ({(existing_sha or 'missing')[:12]} -> {doc.sha256[:12]})"

    return HostResult(
        host="local",
        outcome=outcome,
        target_path=str(target),
        sha256=existing_sha if dry_run else doc.sha256,
        detail=detail,
        harness_audits=audit_local_harness_links(home_dir=home_dir, target=target),
    )


def parse_rex_hosts_check(raw_json: bytes) -> list[RexHostInfo]:
    payload = json.loads(raw_json.decode("utf-8"))
    return [
        RexHostInfo(
            label=str(entry["label"]),
            status=str(entry.get("status", "unknown")),
            detail=str(entry.get("detail", "")),
        )
        for entry in payload.get("hosts", [])
    ]


def build_remote_sync_script(doc: FetchedDocument, dry_run: bool) -> str:
    links_str = " ".join(HARNESS_REL_PATHS)
    header = "\n".join([
        "set -eu",
        f"EXPECTED={shlex.quote(doc.sha256)}",
        f"RAW_URL={shlex.quote(doc.source.raw_url(commit_sha=doc.commit_sha))}",
        f"GH_PATH={shlex.quote(doc.source.contents_api_path(commit_sha=doc.commit_sha))}",
        f"DRY_RUN={'1' if dry_run else '0'}",
        f"LINKS_LIST={shlex.quote(links_str)}",
    ])
    return f"{header}\n{REMOTE_SYNC_BODY}"


def _parse_link_audit(raw_value: str) -> HarnessAudit | None:
    parts = raw_value.split("|", 2)
    if len(parts) != 3:
        return None
    return HarnessAudit(rel_path=parts[0], status=HarnessLinkStatus(parts[1]), target=parts[2])


def parse_remote_output(host: str, captured: str, expected_sha: str, dry_run: bool) -> HostResult:
    fields: dict[str, str] = {}
    audits: list[HarnessAudit] = []
    for line in (raw.strip() for raw in captured.splitlines()):
        if not line.startswith("SYNC_") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        if key == "SYNC_LINK":
            parsed = _parse_link_audit(raw_value=val)
            audits.extend([parsed] if parsed is not None else [])
        else:
            fields[key] = val

    status_val = fields.get("SYNC_STATUS", "")
    target_path = fields.get("SYNC_TARGET", REMOTE_TARGET_DISPLAY)
    final_sha = fields.get("SYNC_SHA")
    if status_val not in {"updated", "unchanged", "would_update"}:
        snippet = captured.strip()[:ERROR_SNIPPET_LIMIT]
        return HostResult(host=host, outcome=SyncOutcome.FAILED, target_path=target_path, sha256=final_sha, detail=f"unexpected remote output: {snippet}", harness_audits=tuple(audits))
    if not dry_run and final_sha != expected_sha:
        return HostResult(host=host, outcome=SyncOutcome.FAILED, target_path=target_path, sha256=final_sha, detail=f"final SHA mismatch ({final_sha} != {expected_sha})", harness_audits=tuple(audits))
    return HostResult(host=host, outcome=SyncOutcome(status_val), target_path=target_path, sha256=final_sha, detail=status_val, harness_audits=tuple(audits))


def pick_or_create_rex_session(host: str, runner: CommandRunner) -> tuple[str, bool]:
    ls_res = runner(["rex", "-S", host, "ls", "--json"])
    sessions = json.loads(ls_res.stdout.decode("utf-8")).get("sessions", []) if ls_res.returncode == 0 else []
    if sessions:
        return str(sessions[0]["session_id"]), False

    new_res = runner(["rex", "-S", host, "new", "sync-agents-md", "--json"])
    if new_res.returncode != 0:
        err = new_res.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Failed to create Rex session on {host}: {err}")
    return str(json.loads(new_res.stdout.decode("utf-8"))["session_id"]), True


def _launch_remote_script(host: str, session_id: str, script: str, runner: CommandRunner) -> tuple[int, str, list[str], str]:
    run_res = runner([
        "rex", "-S", host, "run", "-s", session_id,
        "--label", "sync-agents-md", "--keep-open", "--focus=false", "--json", "--wait",
        "--", "sh", "-c", script,
    ])
    meta = json.loads(run_res.stdout.decode("utf-8")) if run_res.stdout.strip() else {}
    window_id = str(meta.get("window_id", ""))
    block_ids = [str(bid) for bid in meta.get("block_ids", [])]
    err = run_res.stderr.decode("utf-8", errors="replace").strip()
    return run_res.returncode, window_id, block_ids, err


def sync_rex_host(host_info: RexHostInfo, doc: FetchedDocument, dry_run: bool, runner: CommandRunner) -> HostResult:
    if host_info.status != "reachable":
        detail = f"{host_info.status}: {host_info.detail}".strip(": ")
        return HostResult(host=host_info.label, outcome=SyncOutcome.UNREACHABLE, target_path=REMOTE_TARGET_DISPLAY, sha256=None, detail=detail)

    session_id, created_session, window_id = "", False, ""
    try:
        session_id, created_session = pick_or_create_rex_session(host=host_info.label, runner=runner)
        script = build_remote_sync_script(doc=doc, dry_run=dry_run)
        rc, window_id, block_ids, err = _launch_remote_script(host=host_info.label, session_id=session_id, script=script, runner=runner)
        captured = ""
        if block_ids:
            cap_res = runner(["rex", "-S", host_info.label, "capture", "-s", session_id, "-b", block_ids[0], "--trim", "--unwrap"])
            captured = cap_res.stdout.decode("utf-8", errors="replace")
        if rc != 0:
            reason = err or captured.strip()[:ERROR_SNIPPET_LIMIT]
            return HostResult(host=host_info.label, outcome=SyncOutcome.FAILED, target_path=REMOTE_TARGET_DISPLAY, sha256=None, detail=f"remote exit {rc}: {reason}")
        return parse_remote_output(host=host_info.label, captured=captured, expected_sha=doc.sha256, dry_run=dry_run)
    except Exception as exc:
        return HostResult(host=host_info.label, outcome=SyncOutcome.FAILED, target_path=REMOTE_TARGET_DISPLAY, sha256=None, detail=str(exc))
    finally:
        if window_id and session_id:
            runner(["rex", "-S", host_info.label, "window", "close", "-s", session_id, window_id])
        if created_session and session_id:
            runner(["rex", "-S", host_info.label, "kill", session_id])


def sync_all(
    source: GitHubSource,
    home_dir: Path,
    dry_run: bool,
    runner: CommandRunner = default_runner,
) -> tuple[FetchedDocument, list[HostResult]]:
    doc = fetch_github_document(source=source, runner=runner)
    results = [sync_local_host(doc=doc, home_dir=home_dir, dry_run=dry_run)]
    hosts_res = runner(["rex", "hosts", "check", "--json"])
    if hosts_res.returncode != 0:
        err = hosts_res.stderr.decode("utf-8", errors="replace").strip()
        results.append(HostResult(host="rex-hosts", outcome=SyncOutcome.FAILED, target_path="", sha256=None, detail=f"rex hosts check failed: {err}"))
        return doc, results

    hosts = parse_rex_hosts_check(raw_json=hosts_res.stdout)
    if len(hosts) <= 1:
        results.extend(sync_rex_host(host_info=h, doc=doc, dry_run=dry_run, runner=runner) for h in hosts)
    else:
        with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_HOSTS, len(hosts))) as pool:
            results.extend(pool.map(lambda h: sync_rex_host(host_info=h, doc=doc, dry_run=dry_run, runner=runner), hosts))
    return doc, results


def _format_json_report(doc: FetchedDocument, results: list[HostResult]) -> str:
    payload = {
        "source": {
            "repo": doc.source.repo,
            "branch": doc.source.branch,
            "path": doc.source.path,
            "commit_sha": doc.commit_sha,
            "sha256": doc.sha256,
            "bytes": len(doc.content),
        },
        "results": [
            {
                "host": r.host,
                "outcome": r.outcome.value,
                "target_path": r.target_path,
                "sha256": r.sha256,
                "detail": r.detail,
                "harness_audits": [
                    {"path": a.rel_path, "status": a.status.value, "target": a.target}
                    for a in r.harness_audits
                    if a.status is not HarnessLinkStatus.MISSING
                ],
            }
            for r in results
        ],
    }
    return json.dumps(payload, indent=2)


def _format_text_report(doc: FetchedDocument, results: list[HostResult]) -> str:
    lines = [f"Source: {doc.source.repo}@{doc.commit_sha[:12]} ({doc.source.path}, {len(doc.content)} bytes, sha256={doc.sha256})"]
    for r in results:
        lines.append(f"- {r.host}: {r.outcome.value} [{r.target_path}] ({r.detail})")
        flagged = [a for a in r.harness_audits if a.status in {HarnessLinkStatus.REGULAR_FILE, HarnessLinkStatus.OTHER_TARGET}]
        for audit in flagged:
            lines.append(f"  ! harness {audit.rel_path}: {audit.status.value} {audit.target}".rstrip())
    return "\n".join(lines)


def format_report(doc: FetchedDocument, results: list[HostResult], as_json: bool) -> str:
    return _format_json_report(doc=doc, results=results) if as_json else _format_text_report(doc=doc, results=results)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sync ~/AGENTS.md from GitHub across local and Rex hosts.")
    parser.add_argument("--repo", default=DEFAULT_REPO, help=f"GitHub owner/repo (default: {DEFAULT_REPO})")
    parser.add_argument("--branch", default=DEFAULT_BRANCH, help=f"Branch name (default: {DEFAULT_BRANCH})")
    parser.add_argument("--path", default=DEFAULT_PATH, help=f"File path in repo (default: {DEFAULT_PATH})")
    parser.add_argument("--dry-run", action="store_true", help="Check and report without modifying files")
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    source = GitHubSource(repo=args.repo, branch=args.branch, path=args.path)
    try:
        doc, results = sync_all(source=source, home_dir=Path.home(), dry_run=args.dry_run)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(format_report(doc=doc, results=results, as_json=args.json))
    return 1 if any(r.outcome is SyncOutcome.FAILED for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
