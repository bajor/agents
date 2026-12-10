"""Shared catalog hashing helper for skill test suites."""

from __future__ import annotations

import hashlib
from pathlib import Path


def compute_grouped_tree_sha256(skill_dir: Path) -> str:
    """Compute catalog.json grouped SHA-256 over all files under a skill directory."""
    digest = hashlib.sha256()
    for path in sorted(p for p in skill_dir.rglob("*") if p.is_file()):
        rel = path.relative_to(skill_dir).as_posix()
        digest.update(rel.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(path.read_bytes())
        digest.update(b"\x00")
    hex_digest = digest.hexdigest()
    return "-".join(hex_digest[i : i + 4] for i in range(0, len(hex_digest), 4))
