---
name: sync-agents-md
description: "Use when synchronizing the global ~/AGENTS.md guidelines file from GitHub across this machine and remote devices or servers reachable via Rex, or when auditing whether local and Rex-managed hosts match GitHub's AGENTS.md checksum and harness symlinks."
---

# Sync `AGENTS.md` Across Local and Rex Hosts

Synchronize the canonical global `~/AGENTS.md` (home directory root, never
filesystem `/`) from GitHub (`bajor/agents`, branch `main`, path
`agents/AGENTS.md`) to this machine and every reachable remote host known to
Rex, with SHA-256 verification and atomic replacement.

## Usage

Always invoke the bundled Python script through `python3`:

```sh
python3 <skill-dir>/scripts/sync_agents_md.py
```

Preview changes and audit checksums/symlinks without writing:

```sh
python3 <skill-dir>/scripts/sync_agents_md.py --dry-run
```

Override source repository, branch, or file path, or emit JSON output:

```sh
python3 <skill-dir>/scripts/sync_agents_md.py \
  --repo bajor/agents \
  --branch main \
  --path agents/AGENTS.md \
  --json
```

## What It Guarantees

1. **Pinned GitHub commit SHA:** Resolves the exact commit SHA via `gh api`
   (fallback: `git ls-remote`) before downloading so GitHub's raw CDN cache on
   branch URLs never serves stale content right after a merge.
2. **Verified atomic writes:** Downloads the authoritative bytes once locally,
   rejects empty or non-Markdown responses, computes SHA-256, and writes each
   host's `$HOME/AGENTS.md` via a temp file in `$HOME` + SHA-256 check + atomic
   replace. Unchanged hosts perform zero writes.
3. **Full Rex fleet coverage:** Enumerates hosts via `rex hosts check --json`.
   Updates this machine and every `reachable` host, continues past
   `unreachable` or failing hosts, and prints a per-host status summary
   (`updated`, `unchanged`, `would_update`, `unreachable`, `failed`).
4. **Works on Rex servers without `fs` blocks:** Uses `rex -S <host> run` to
   fetch by pinned SHA on the remote (`curl` with `gh api` fallback), avoiding
   `rex cp` failures (`block flavor not found: "com.superlogical.fs.fs"`) on
   older or `--no-fs` servers. Always closes temporary Rex windows and
   temporary sessions even on failure.
5. **Non-destructive harness symlink audit:** Reports whether
   `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`,
   `~/.config/opencode/AGENTS.md`, `~/.gemini/config/AGENTS.md`,
   `~/.gemini/config/GEMINI.md`, and `~/.gemini/GEMINI.md` resolve to
   `$HOME/AGENTS.md`, flagging regular files or mismatched links without
   overwriting them.

## Common Mistakes

| Mistake | Why it fails / Fix |
| --- | --- |
| Fetching `raw.githubusercontent.com/.../main/...` | CDN caches branch URLs for minutes after merge. Always pin the commit SHA first. |
| Writing to `/AGENTS.md` | Target is `$HOME/AGENTS.md`, never filesystem root `/`. |
| Assuming `rex cp` works on every host | Older or `--no-fs` Rex servers lack `com.superlogical.fs`. Run the verified download via `rex -S <host> run`. |
| Aborting on the first unreachable host | Offline hosts (e.g., sleeping laptops/homelabs) are normal; sync all reachable hosts and report skipped ones. |
| Leaving temporary Rex tabs open | Close the temporary window (and temporary session if created) in a cleanup block. |

## Exit Status

- `0`: Sync completed with no failures (local and all reachable Rex hosts match
  GitHub's SHA-256; in `--dry-run`, audit completed cleanly — check
  `would_update` and `unreachable` entries in the report).
- `1`: Fetching from GitHub failed, `rex hosts check` failed, or local / any
  reachable Rex host failed to sync or failed SHA-256 verification.
