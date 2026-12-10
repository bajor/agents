# bajor/skills

A portable collection of [Agent Skills](https://agentskills.io). The repository
combines maintained skills from `bajor/tools-configs`, the local agent harness
skill directories, and the MIT-licensed `backnotprop/pstack` collection.

## Install

Use the Skills CLI to choose skills and target harnesses:

```bash
npx skills add bajor/skills
```

## Layout

- `agents/AGENTS.md`: shared coding guidelines, with [global setup instructions](agents/README.md).
- Browse [`prompts/`](prompts/) for reusable prompts, including
  [Turn handwritten iPad feedback into refactoring prompts](prompts/ipad-feedback-to-refactoring-prompts.md).
- `skills/<name>/SKILL.md`: an installable agent skill and its supporting files.
- `catalog.json`: source provenance and content hashes for every retained skill.
- `LICENSES/pstack-MIT.txt`: license for imported pstack material.
- `LICENSES/dimillian-skills-MIT.txt`: license for adapted `Dimillian/Skills` Apple verification material.

When two source directories have byte-identical content, the collection stores
one copy and records every source in `catalog.json`. When content differs, both
copies are retained. Later copies use a source-qualified directory name, such
as `claude-statechart`.

Catalog SHA-256 values are grouped in blocks of four hexadecimal characters for
readability and compatibility with the repository's PII scanner. Each value is
one SHA-256 over the skill directory's files sorted by relative path, feeding
per file: the relative path, a NUL byte, the file bytes, a NUL byte.

Skills authored directly in this repository (such as `ipad-review-export` and
`ipad-review-import`) record one source whose `origin` is this repository and
whose `revision` is null.

The `agents/` directory moved from `bajor/tools-configs`. It is maintained here
separately from installable skills and is not part of the skill provenance catalog.

## Imported sources

- [`bajor/tools-configs`](https://github.com/bajor/tools-configs) at
  `b6f86623807c1d4e63a33f0f4d81f4a9a526ea93`
- [`backnotprop/pstack`](https://github.com/backnotprop/pstack) at
  `4161d4ef5051574e825ffe70e2f43a2e49e4b3db`, licensed under MIT
- [`Dimillian/Skills`](https://github.com/Dimillian/Skills) at
  `05ba982bfeb0d77d3c97d4542b0ee15034d05f84`, licensed under MIT
- Local managed skill directories: `$HOME/.agents/skills`, `$HOME/.claude/skills`, and
  `$HOME/.codex/skills`

Vendor caches and system-provided plugin directories are intentionally excluded.
They are not user-managed sources and may have separate distribution terms.
