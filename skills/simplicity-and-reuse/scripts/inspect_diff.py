#!/usr/bin/env python3
"""Read-only git diff and readability scope inspector for simplicity-and-reuse."""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

FALLBACK_FILE_LINE_SIGNAL = 1000
FALLBACK_FUNCTION_LINE_SIGNAL = 30
FALLBACK_NESTING_SIGNAL = 3

BRACE_EXTENSIONS = frozenset(
    {
        ".c",
        ".cc",
        ".cjs",
        ".cpp",
        ".cs",
        ".go",
        ".h",
        ".hpp",
        ".java",
        ".js",
        ".jsx",
        ".kt",
        ".mjs",
        ".rs",
        ".swift",
        ".ts",
        ".tsx",
    }
)

MANIFEST_NAMES = (
    "Cargo.toml",
    "Gemfile",
    "Package.swift",
    "go.mod",
    "package.json",
    "pyproject.toml",
    "requirements.txt",
)

PY_NESTING_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.With,
    ast.AsyncWith,
    ast.Try,
    ast.Match,
)

BRACE_FUNC_RE = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:public\s+|private\s+|internal\s+|fileprivate\s+|open\s+|protected\s+)?"
    r"(?:static\s+|final\s+|override\s+|async\s+|mutating\s+|pub(?:\([^)]*\))?\s+)*"
    r"(?:func|function|fn)\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)

CONTROL_KEYWORD_RE = re.compile(
    r"\b(?:if|for|while|switch|catch|try|do|match)\b"
)


@dataclass(frozen=True)
class FunctionMetric:
    name: str
    start_line: int
    end_line: int
    line_count: int
    max_nesting: int


@dataclass(frozen=True)
class ChangedFileRecord:
    path: str
    status: str
    added_lines: int
    deleted_lines: int
    readable: bool
    total_lines: int | None
    functions: list[FunctionMetric]


def run_git(repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def run_git_bytes(repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        check=False,
    )


def resolve_repo_root(repo: Path) -> tuple[Path | None, str | None]:
    res = run_git(repo, ["rev-parse", "--show-toplevel"])
    if res.returncode != 0:
        return None, res.stderr.strip() or f"Not a git repository: {repo}"
    return Path(res.stdout.strip()), None


def resolve_base_ref(repo: Path, requested_base: str | None) -> tuple[str | None, str | None]:
    candidates = [requested_base] if requested_base else ["origin/main", "main"]
    for ref in candidates:
        res = run_git(repo, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"])
        if res.returncode == 0:
            return ref, None
    label = requested_base or "origin/main or main"
    return None, f"Could not resolve base ref: {label}"


def resolve_commits(
    repo: Path, requested_base: str | None, head_ref: str
) -> tuple[dict[str, object] | None, str | None]:
    base_ref, err = resolve_base_ref(repo, requested_base)
    if err or base_ref is None:
        return None, err
    head_res = run_git(repo, ["rev-parse", "--verify", "--quiet", f"{head_ref}^{{commit}}"])
    if head_res.returncode != 0:
        return None, f"Could not resolve head ref: {head_ref}"
    source_commit = head_res.stdout.strip()
    mb_res = run_git(repo, ["merge-base", base_ref, source_commit])
    if mb_res.returncode != 0:
        return None, f"Could not compute merge-base for {base_ref} and {head_ref}"
    status_res = run_git(repo, ["status", "--porcelain"])
    clean = status_res.returncode == 0 and status_res.stdout.strip() == ""
    return {
        "base_ref": base_ref,
        "base_commit": mb_res.stdout.strip(),
        "head_ref": head_ref,
        "source_commit": source_commit,
        "working_tree_clean": clean,
    }, None


def _append_untracked(
    repo: Path, entries: list[tuple[str, str]], seen: set[str]
) -> None:
    untracked = run_git(repo, ["ls-files", "--others", "--exclude-standard"])
    for path in untracked.stdout.splitlines():
        if path and path not in seen:
            entries.append(("A", path))
            seen.add(path)


def collect_diff_entries(
    repo: Path, base_commit: str, source_commit: str, include_working_tree: bool
) -> tuple[list[tuple[str, str]], dict[str, tuple[int, int]]]:
    diff_target = [base_commit] if include_working_tree else [base_commit, source_commit]
    ns_res = run_git(repo, ["diff", "--name-status", *diff_target])
    num_res = run_git(repo, ["diff", "--numstat", *diff_target])
    entries: list[tuple[str, str]] = []
    seen: set[str] = set()
    for line in ns_res.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            entries.append((parts[0][0], parts[-1]))
            seen.add(parts[-1])
    if include_working_tree:
        _append_untracked(repo, entries, seen)
    return entries, parse_numstat(num_res.stdout)


def parse_numstat(output: str) -> dict[str, tuple[int, int]]:
    stats: dict[str, tuple[int, int]] = {}
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        added = int(parts[0]) if parts[0].isdigit() else 0
        deleted = int(parts[1]) if parts[1].isdigit() else 0
        path = parts[-1]
        if " => " in path:
            path = path.split(" => ")[-1].replace("}", "")
        stats[path] = (added, deleted)
    return stats


def read_target_text(
    repo: Path,
    source_commit: str,
    rel_path: str,
    include_working_tree: bool,
) -> tuple[str | None, str | None]:
    if include_working_tree:
        full_path = repo / rel_path
        try:
            raw = full_path.read_bytes()
        except OSError as exc:
            return None, f"unreadable working-tree file: {exc}"
    else:
        res = run_git_bytes(repo, ["show", f"{source_commit}:{rel_path}"])
        if res.returncode != 0:
            return None, f"missing in commit {source_commit[:12]}"
        raw = res.stdout

    if b"\x00" in raw:
        return None, "binary file (contains NUL bytes)"
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError as exc:
        return None, f"non-UTF-8 file: {exc}"


def python_nesting_depth(node: ast.AST, depth: int = 0) -> int:
    best = depth
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(child, PY_NESTING_NODES):
            child_best = measure_py_branch(child, depth + 1)
            best = max(best, child_best)
        else:
            best = max(best, python_nesting_depth(child, depth))
    return best


def measure_py_branch(node: ast.AST, depth: int) -> int:
    best = depth
    for field_name, value in ast.iter_fields(node):
        items = value if isinstance(value, list) else [value]
        best = max(best, _measure_field_items(node, field_name, items, depth))
    return best


def _measure_field_items(
    parent: ast.AST,
    field_name: str,
    items: Sequence[object],
    depth: int,
) -> int:
    best = depth
    for item in items:
        if not isinstance(item, ast.AST):
            continue
        is_elif = (
            isinstance(parent, ast.If)
            and field_name == "orelse"
            and isinstance(item, ast.If)
        )
        if is_elif:
            best = max(best, measure_py_branch(item, depth))
        elif isinstance(item, PY_NESTING_NODES):
            best = max(best, measure_py_branch(item, depth + 1))
        else:
            best = max(best, python_nesting_depth(item, depth))
    return best


def analyze_python_functions(text: str) -> list[FunctionMetric]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    metrics: list[FunctionMetric] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        end_line = getattr(node, "end_lineno", node.lineno) or node.lineno
        metrics.append(
            FunctionMetric(
                name=node.name,
                start_line=node.lineno,
                end_line=end_line,
                line_count=end_line - node.lineno + 1,
                max_nesting=python_nesting_depth(node, 0),
            )
        )
    return sorted(metrics, key=lambda item: item.start_line)


def _advance_quote(line: str, pos: int, quote: str) -> tuple[int, str | None]:
    if line[pos] == "\\":
        return pos + 2, quote
    if line[pos] == quote:
        return pos + 1, None
    return pos + 1, quote


def strip_line_noise(line: str, in_block_comment: bool) -> tuple[str, bool]:
    out: list[str] = []
    pos = 0
    quote: str | None = None
    while pos < len(line):
        two = line[pos : pos + 2]
        if in_block_comment:
            in_block_comment = two != "*/"
            pos += 2 if not in_block_comment else 1
            continue
        if quote is not None:
            pos, quote = _advance_quote(line, pos, quote)
            continue
        if two == "/*":
            in_block_comment = True
            pos += 2
            continue
        if two == "//":
            break
        if line[pos] in ('"', "'", "`"):
            quote = line[pos]
            pos += 1
            continue
        out.append(line[pos])
        pos += 1
    return "".join(out), in_block_comment


def analyze_brace_functions(text: str) -> list[FunctionMetric]:
    cleaned_lines: list[str] = []
    in_block = False
    for raw in text.splitlines():
        cleaned, in_block = strip_line_noise(raw, in_block)
        cleaned_lines.append(cleaned)

    metrics: list[FunctionMetric] = []
    idx = 0
    while idx < len(cleaned_lines):
        match = BRACE_FUNC_RE.match(cleaned_lines[idx])
        if not match:
            idx += 1
            continue
        metric, next_idx = scan_brace_body(cleaned_lines, idx, match.group(1))
        if metric is not None:
            metrics.append(metric)
        idx = next_idx
    return metrics


def _update_control_depths(
    line: str, opened: bool, depth: int, opens: int, control_depths: list[int]
) -> int:
    if opened and opens > 0 and CONTROL_KEYWORD_RE.search(line) and "else if" not in line:
        control_depths.append(depth + opens)
    return len(control_depths)


def scan_brace_body(
    lines: Sequence[str], start_idx: int, name: str
) -> tuple[FunctionMetric | None, int]:
    depth = 0
    opened = False
    max_control_depth = 0
    control_depths: list[int] = []
    for pos in range(start_idx, len(lines)):
        line = lines[pos]
        opens, closes = line.count("{"), line.count("}")
        if not opened and opens == 0 and ";" in line:
            return None, pos + 1
        current = _update_control_depths(line, opened, depth, opens, control_depths)
        max_control_depth = max(max_control_depth, current)
        depth += opens - closes
        opened = opened or opens > 0
        while control_depths and depth < control_depths[-1]:
            control_depths.pop()
        if opened and depth <= 0:
            metric = FunctionMetric(name, start_idx + 1, pos + 1, pos - start_idx + 1, max_control_depth)
            return metric, pos + 1
    return None, start_idx + 1


def analyze_source_functions(path: str, text: str) -> list[FunctionMetric]:
    suffix = Path(path).suffix.lower()
    if suffix == ".py":
        return analyze_python_functions(text)
    if suffix in BRACE_EXTENSIONS:
        return analyze_brace_functions(text)
    return []


def _parent_agents_md(repo: Path, rel_path: str) -> list[str]:
    matches: list[str] = []
    current = Path(rel_path).parent
    while str(current) not in ("", "."):
        if (repo / current / "AGENTS.md").is_file():
            matches.append((current / "AGENTS.md").as_posix())
        current = current.parent
    return matches


def discover_agents_md(repo: Path, changed_paths: Sequence[str]) -> list[str]:
    found: set[str] = set()
    if (repo / "AGENTS.md").is_file():
        found.add("AGENTS.md")
    for rel in changed_paths:
        found.update(_parent_agents_md(repo, rel))
    return sorted(found)


def discover_manifests(repo: Path) -> list[str]:
    return [name for name in MANIFEST_NAMES if (repo / name).is_file()]


def _function_signals(path: str, fn: FunctionMetric) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    if fn.line_count > FALLBACK_FUNCTION_LINE_SIGNAL:
        found.append(
            {
                "path": path,
                "line": fn.start_line,
                "symbol": fn.name,
                "signal": "function_line_count",
                "measured": fn.line_count,
                "fallback_threshold": FALLBACK_FUNCTION_LINE_SIGNAL,
            }
        )
    if fn.max_nesting >= FALLBACK_NESTING_SIGNAL:
        found.append(
            {
                "path": path,
                "line": fn.start_line,
                "symbol": fn.name,
                "signal": "nesting_depth",
                "measured": fn.max_nesting,
                "fallback_threshold": FALLBACK_NESTING_SIGNAL,
            }
        )
    return found


def collect_readability_signals(files: Sequence[ChangedFileRecord]) -> list[dict[str, object]]:
    signals: list[dict[str, object]] = []
    for item in files:
        if item.total_lines is not None and item.total_lines > FALLBACK_FILE_LINE_SIGNAL:
            signals.append(
                {
                    "path": item.path,
                    "line": 1,
                    "signal": "file_line_count",
                    "measured": item.total_lines,
                    "fallback_threshold": FALLBACK_FILE_LINE_SIGNAL,
                }
            )
        for fn in item.functions:
            signals.extend(_function_signals(item.path, fn))
    return signals


def _inspect_entry(
    root: Path,
    source_commit: str,
    status: str,
    rel_path: str,
    stats: dict[str, tuple[int, int]],
    include_working_tree: bool,
) -> tuple[ChangedFileRecord, dict[str, str] | None]:
    added, deleted = stats.get(rel_path, (0, 0))
    if status == "D":
        return ChangedFileRecord(rel_path, status, added, deleted, True, None, []), None
    text, read_err = read_target_text(root, source_commit, rel_path, include_working_tree)
    if read_err is not None or text is None:
        record = ChangedFileRecord(rel_path, status, added, deleted, False, None, [])
        return record, {"path": rel_path, "reason": read_err or "unreadable"}
    total_lines = len(text.splitlines())
    if status == "A" and rel_path not in stats:
        added = total_lines
    functions = analyze_source_functions(rel_path, text)
    return ChangedFileRecord(rel_path, status, added, deleted, True, total_lines, functions), None


def _inspect_all_entries(
    root: Path,
    source_commit: str,
    entries: Sequence[tuple[str, str]],
    stats: dict[str, tuple[int, int]],
    include_working_tree: bool,
) -> tuple[list[ChangedFileRecord], list[dict[str, str]]]:
    records: list[ChangedFileRecord] = []
    unreadable: list[dict[str, str]] = []
    for status, rel_path in entries:
        record, unreadable_item = _inspect_entry(
            root, source_commit, status, rel_path, stats, include_working_tree
        )
        records.append(record)
        if unreadable_item is not None:
            unreadable.append(unreadable_item)
    return records, unreadable


def build_scope(
    repo: Path, requested_base: str | None, head_ref: str, include_working_tree: bool
) -> tuple[dict[str, object] | None, list[str]]:
    root, err = resolve_repo_root(repo)
    if err or root is None:
        return None, [err or "Failed to locate git root"]
    commits, err = resolve_commits(root, requested_base, head_ref)
    if err or commits is None:
        return None, [err or "Failed to resolve commits"]
    source_commit = str(commits["source_commit"])
    entries, stats = collect_diff_entries(
        root, str(commits["base_commit"]), source_commit, include_working_tree
    )
    records, unreadable = _inspect_all_entries(
        root, source_commit, entries, stats, include_working_tree
    )
    return {
        **commits,
        "include_working_tree": include_working_tree,
        "agents_md_files": discover_agents_md(root, [r.path for r in records]),
        "dependency_manifests": discover_manifests(root),
        "changed_files": [asdict(r) for r in records],
        "unreadable_files": unreadable,
        "readability_signals": collect_readability_signals(records),
    }, []


def _unreadable_errors(payload: dict[str, object] | None) -> list[str]:
    if payload is None or not isinstance(payload["unreadable_files"], list):
        return []
    return [
        f"Unreadable changed file: {item['path']} ({item['reason']})"
        for item in payload["unreadable_files"]
    ]


def cmd_doctor(args: argparse.Namespace) -> int:
    payload, errors = build_scope(
        Path(args.repo), args.base, args.head, args.include_working_tree
    )
    errors.extend(_unreadable_errors(payload))
    if errors:
        print(f"[doctor] FAIL (errors={len(errors)})")
        for msg in errors:
            print(f"  - {msg}")
        return 2
    print("[doctor] OK (errors=0)")
    return 0


def cmd_scope(args: argparse.Namespace) -> int:
    payload, errors = build_scope(
        Path(args.repo), args.base, args.head, args.include_working_tree
    )
    if errors or payload is None:
        print(f"[scope] FAIL (errors={len(errors)})", file=sys.stderr)
        for msg in errors:
            print(f"  - {msg}", file=sys.stderr)
        return 2
    evidence_path = _write_evidence(args.evidence_dir, payload)
    _print_scope_summary(payload, evidence_path)
    return 0


def _write_evidence(evidence_dir: str | None, payload: dict[str, object]) -> Path | None:
    if not evidence_dir:
        return None
    out_dir = Path(evidence_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    evidence_path = out_dir / "scope.json"
    evidence_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return evidence_path


def _print_scope_summary(payload: dict[str, object], evidence_path: Path | None) -> None:
    changed = payload["changed_files"]
    unreadable = payload["unreadable_files"]
    signals = payload["readability_signals"]
    print(f"base_commit={payload['base_commit']} ({payload['base_ref']})")
    print(
        f"source_commit={payload['source_commit']} "
        f"(working_tree_clean={payload['working_tree_clean']})"
    )
    print(f"changed_files={len(changed) if isinstance(changed, list) else 0}")
    print(f"unreadable_files={len(unreadable) if isinstance(unreadable, list) else 0}")
    print(f"readability_signals={len(signals) if isinstance(signals, list) else 0}")
    if evidence_path is not None:
        print(f"evidence={evidence_path}")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inspect a git diff for simplicity-and-reuse verification."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("doctor", "scope"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--repo", default=".", help="Path inside the git repository")
        cmd.add_argument("--base", default=None, help="Base ref (default: origin/main or main)")
        cmd.add_argument("--head", default="HEAD", help="Head ref to inspect (default: HEAD)")
        cmd.add_argument(
            "--include-working-tree",
            action="store_true",
            help="Include staged, unstaged, and untracked changes from disk",
        )
        if name == "scope":
            cmd.add_argument(
                "--evidence-dir",
                default=None,
                help="Directory to write scope.json proof artifact",
            )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.command == "doctor":
        return cmd_doctor(args)
    return cmd_scope(args)


if __name__ == "__main__":
    raise SystemExit(main())
