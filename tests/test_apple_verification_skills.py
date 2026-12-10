"""Behavioral and convention tests for the four generic Apple verification skills."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from catalog_helpers import compute_grouped_tree_sha256

REPO_ROOT = Path(__file__).resolve().parent.parent
APPLE_SKILLS = (
    "apple-build-verify",
    "apple-debug",
    "apple-performance",
    "apple-smoke-test",
)
UPSTREAM_ORIGIN = "https://github.com/Dimillian/Skills"
UPSTREAM_REVISION = "05ba982bfeb0d77d3c97d4542b0ee15034d05f84"
SHARED_LICENSE_PATH = REPO_ROOT / "LICENSES" / "dimillian-skills-MIT.txt"

REQUIRED_APPLE_TOOLS = ("xcodebuild", "simctl", "devicectl", "xctrace")
FORBIDDEN_UNOFFICIAL_TOOLS = (
    re.compile(r"\bXcodeBuildMCP\b", re.IGNORECASE),
    re.compile(r"\bfastlane\b", re.IGNORECASE),
    re.compile(r"\bios-deploy\b", re.IGNORECASE),
    re.compile(r"\bfb-idb\b", re.IGNORECASE),
)
GENERIC_BOUNDARY_PATTERNS = (
    re.compile(r"\b(?:features|platform/apple)/[A-Za-z0-9._-]+"),
    re.compile(r"\b(?:budgets|modules|devices)\.(?:ya?ml|json)\b"),
    re.compile(r"\b[0-9A-Fa-f]{8}-[0-9A-Fa-f]{16}\b"),
    re.compile(r"\b[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\b"),
    re.compile(r"\b(?:iPhone|iPad|Mac)\d+,\d+\b"),
)
LOCAL_OR_LEGACY_PATTERNS = (
    re.compile(r"/Users/"),
    re.compile(r"/home/"),
    re.compile(r"C:\\Users\\"),
    re.compile(r"bajor/tools-configs"),
    re.compile(r"provenance\.json"),
    re.compile(r"\b(?:ghp|gho|github_pat)_[A-Za-z0-9_]+\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
)
FENCED_SH_RE = re.compile(r"```sh\n(.*?)```", re.DOTALL)
MARKDOWN_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def parse_frontmatter(skill_md: Path) -> dict[str, str]:
    """Parse top-level YAML key/value frontmatter from a SKILL.md file."""
    text = skill_md.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}
    result: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            result[key.strip()] = value.strip()
    return result


def iter_skill_files(repo_root: Path) -> list[tuple[str, Path]]:
    """Return sorted (skill_name, file_path) pairs across all four Apple skills."""
    pairs: list[tuple[str, Path]] = []
    for name in APPLE_SKILLS:
        skill_dir = repo_root / "skills" / name
        pairs.extend((name, path) for path in sorted(p for p in skill_dir.rglob("*") if p.is_file()))
    return pairs


def audit_frontmatter(repo_root: Path) -> list[str]:
    """Verify each Apple SKILL.md declares name, description, and MIT license metadata."""
    errors: list[str] = []
    for name in APPLE_SKILLS:
        frontmatter = parse_frontmatter(repo_root / "skills" / name / "SKILL.md")
        if frontmatter.get("name") != name or not frontmatter.get("description"):
            errors.append(f"{name}: invalid frontmatter name/description")
        if "MIT" not in frontmatter.get("license", ""):
            errors.append(f"{name}: missing MIT license metadata in frontmatter")
    return errors


def audit_license_files(repo_root: Path) -> list[str]:
    """Verify each Apple skill preserves the exact upstream MIT LICENSE file."""
    shared = (repo_root / "LICENSES" / "dimillian-skills-MIT.txt").read_text(encoding="utf-8")
    errors: list[str] = []
    for name in APPLE_SKILLS:
        license_path = repo_root / "skills" / name / "LICENSE"
        if not license_path.is_file() or license_path.read_text(encoding="utf-8") != shared:
            errors.append(f"{name}: missing or mismatched LICENSE file")
    return errors


def audit_catalog_entries(repo_root: Path) -> list[str]:
    """Verify catalog.json has exact hashes and upstream provenance for each Apple skill."""
    catalog = json.loads((repo_root / "catalog.json").read_text(encoding="utf-8"))
    by_name = {item["name"]: item for item in catalog["skills"]}
    errors: list[str] = []
    for name in APPLE_SKILLS:
        errors.extend(_audit_single_catalog_entry(repo_root=repo_root, name=name, entry=by_name.get(name)))
    return errors


def _audit_single_catalog_entry(
    *,
    repo_root: Path,
    name: str,
    entry: dict[str, object] | None,
) -> list[str]:
    if entry is None:
        return [f"{name}: missing from catalog.json"]
    errors: list[str] = []
    if entry.get("path") != f"skills/{name}":
        errors.append(f"{name}: unexpected catalog path")
    if entry.get("sha256") != compute_grouped_tree_sha256(repo_root / "skills" / name):
        errors.append(f"{name}: catalog sha256 mismatch")
    sources = entry.get("sources")
    has_upstream = isinstance(sources, list) and any(
        isinstance(src, dict)
        and src.get("origin") == UPSTREAM_ORIGIN
        and src.get("revision") == UPSTREAM_REVISION
        for src in sources
    )
    if not has_upstream:
        errors.append(f"{name}: missing upstream provenance in catalog.json")
    return errors


def audit_patterns(repo_root: Path, patterns: tuple[re.Pattern[str], ...]) -> list[str]:
    """Return every violation where a skill file matches a forbidden regex pattern."""
    errors: list[str] = []
    for name, path in iter_skill_files(repo_root):
        content = path.read_text(encoding="utf-8")
        matched = [p.pattern for p in patterns if p.search(content)]
        errors.extend(f"{name}/{path.name}: matched forbidden pattern {pat}" for pat in matched)
    return errors


def audit_official_tools(repo_root: Path) -> list[str]:
    """Verify official Apple CLI tools are present and unofficial wrappers are absent."""
    errors = audit_patterns(repo_root=repo_root, patterns=FORBIDDEN_UNOFFICIAL_TOOLS)
    combined = "\n".join(path.read_text(encoding="utf-8") for _, path in iter_skill_files(repo_root))
    errors.extend(f"missing official tool reference: {tool}" for tool in REQUIRED_APPLE_TOOLS if tool not in combined)
    return errors


def audit_shell_snippets(repo_root: Path) -> list[str]:
    """Verify every fenced sh code block across the Apple skills parses cleanly with sh -n."""
    errors: list[str] = []
    for name, path in iter_skill_files(repo_root):
        if path.suffix != ".md":
            continue
        errors.extend(_check_sh_blocks(name=name, path=path))
    return errors


def _check_sh_blocks(*, name: str, path: Path) -> list[str]:
    errors: list[str] = []
    for snippet in FENCED_SH_RE.findall(path.read_text(encoding="utf-8")):
        res = subprocess.run(["sh", "-n"], input=snippet, text=True, capture_output=True, check=False)
        if res.returncode != 0:
            errors.append(f"{name}/{path.name}: shell syntax error: {res.stderr.strip()}")
    return errors


def audit_relative_links(repo_root: Path) -> list[str]:
    """Verify every relative Markdown link inside the Apple skills resolves to an existing file."""
    errors: list[str] = []
    for name, path in iter_skill_files(repo_root):
        if path.suffix != ".md":
            continue
        errors.extend(_check_links_in_file(name=name, path=path))
    return errors


def _check_links_in_file(*, name: str, path: Path) -> list[str]:
    errors: list[str] = []
    for target in MARKDOWN_LINK_RE.findall(path.read_text(encoding="utf-8")):
        if target.startswith(("http://", "https://", "#")):
            continue
        clean_target = target.split("#", 1)[0]
        if clean_target and not (path.parent / clean_target).exists():
            errors.append(f"{name}/{path.name}: broken relative link {target}")
    return errors


def stage_fixture_repo(temp_dir: Path) -> Path:
    """Copy catalog.json, shared license, and the four Apple skills into a disposable tree."""
    shutil.copy2(REPO_ROOT / "catalog.json", temp_dir / "catalog.json")
    (temp_dir / "LICENSES").mkdir()
    shutil.copy2(SHARED_LICENSE_PATH, temp_dir / "LICENSES" / "dimillian-skills-MIT.txt")
    for name in APPLE_SKILLS:
        shutil.copytree(REPO_ROOT / "skills" / name, temp_dir / "skills" / name)
    return temp_dir


class AppleVerificationSkillsTest(unittest.TestCase):
    """Single-behavior checks for catalog provenance, boundary, tooling, and cleanliness."""

    def test_b1_skill_frontmatter_declares_name_description_and_mit_license(self) -> None:
        """Given the four Apple skills, when frontmatter is audited, then required metadata passes."""
        self.assertEqual(audit_frontmatter(REPO_ROOT), [])

    def test_b1_each_skill_preserves_upstream_mit_license_file(self) -> None:
        """Given the four Apple skills, when LICENSE files are audited, then all match upstream MIT."""
        self.assertEqual(audit_license_files(REPO_ROOT), [])

    def test_b1_catalog_records_exact_tree_hash_and_upstream_provenance(self) -> None:
        """Given catalog.json, when audited, then all four Apple skills match hashes and provenance."""
        self.assertEqual(audit_catalog_entries(REPO_ROOT), [])

    def test_b1_seeded_deviation_missing_catalog_provenance_fails(self) -> None:
        """Given a skill whose catalog entry omits upstream provenance, when audited, then B1 fails."""
        with tempfile.TemporaryDirectory() as tmp:
            fixture = stage_fixture_repo(Path(tmp))
            catalog_path = fixture / "catalog.json"
            catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
            next(item for item in catalog["skills"] if item["name"] == "apple-debug")["sources"] = []
            catalog_path.write_text(json.dumps(catalog, indent=2), encoding="utf-8")

            errors = audit_catalog_entries(fixture)
            self.assertEqual(errors, ["apple-debug: missing upstream provenance in catalog.json"])

    def test_b1_seeded_deviation_missing_license_file_fails(self) -> None:
        """Given a skill missing its LICENSE file, when audited, then B1 fails."""
        with tempfile.TemporaryDirectory() as tmp:
            fixture = stage_fixture_repo(Path(tmp))
            (fixture / "skills" / "apple-performance" / "LICENSE").unlink()

            errors = audit_license_files(fixture)
            self.assertEqual(errors, ["apple-performance: missing or mismatched LICENSE file"])

    def test_b2_skills_respect_generic_boundary(self) -> None:
        """Given the four Apple skills, when checked, then no app module, budget file, or UDID appears."""
        self.assertEqual(audit_patterns(repo_root=REPO_ROOT, patterns=GENERIC_BOUNDARY_PATTERNS), [])

    def test_b2_seeded_deviation_module_path_fails(self) -> None:
        """Given a generic skill referencing an app module path, when checked, then B2 fails."""
        with tempfile.TemporaryDirectory() as tmp:
            fixture = stage_fixture_repo(Path(tmp))
            target = fixture / "skills" / "apple-smoke-test" / "SKILL.md"
            target.write_text(target.read_text(encoding="utf-8") + "\nSee features/content-filtering.\n", encoding="utf-8")

            errors = audit_patterns(repo_root=fixture, patterns=GENERIC_BOUNDARY_PATTERNS)
            self.assertEqual(len(errors), 1, errors)

    def test_b2_seeded_deviation_device_udid_fails(self) -> None:
        """Given a generic skill containing a device UDID, when checked, then B2 fails."""
        with tempfile.TemporaryDirectory() as tmp:
            fixture = stage_fixture_repo(Path(tmp))
            target = fixture / "skills" / "apple-build-verify" / "SKILL.md"
            target.write_text(target.read_text(encoding="utf-8") + "\nDevice 0000A1B2-001A2B3C4D5E6F7A.\n", encoding="utf-8")

            errors = audit_patterns(repo_root=fixture, patterns=GENERIC_BOUNDARY_PATTERNS)
            self.assertEqual(len(errors), 1, errors)

    def test_b3_skills_use_only_official_apple_tools(self) -> None:
        """Given the four Apple skills, when checked, then official Apple CLI tools are used without wrappers."""
        self.assertEqual(audit_official_tools(REPO_ROOT), [])

    def test_b3_shell_snippets_parse_with_sh(self) -> None:
        """Given fenced sh snippets in the four Apple skills, when parsed by sh -n, then all succeed."""
        self.assertEqual(audit_shell_snippets(REPO_ROOT), [])

    def test_a1_no_local_paths_secrets_or_legacy_draft_links(self) -> None:
        """Given the four Apple skills, when checked, then no local paths, tokens, or draft links appear."""
        self.assertEqual(audit_patterns(repo_root=REPO_ROOT, patterns=LOCAL_OR_LEGACY_PATTERNS), [])

    def test_a1_all_relative_markdown_links_resolve(self) -> None:
        """Given Markdown links in the four Apple skills, when checked, then all relative targets exist."""
        self.assertEqual(audit_relative_links(REPO_ROOT), [])


if __name__ == "__main__":
    unittest.main()
