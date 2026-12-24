---
name: ipad-review-import
description: Use when the user has annotated a review PDF on their iPad with an Apple Pencil and wants those handwritten corrections read and acted on. Triggers include "get my notes from the iPad", "apply the PDF corrections", "import the marked-up PDF", "I reviewed it on the iPad", or any request to pick up tablet annotations (with or without a file path). Counterpart of ipad-review-export, which sent the PDF.
---

# ipad-review-import

Fetch the Pencil-annotated PDF from the default iCloud Drive folder
(`$HOME/Library/Mobile Documents/com~apple~CloudDocs/iPad Review`, shown in
macOS Finder and iPadOS Files as `iCloud Drive > iPad Review`), read the
handwriting and drawings from page images in any ink color, then carry out
actionable findings. Read the marks visually. The bundled script resolves the
default inbox path, locates annotations, and renders the page images.

Scope: macOS with iCloud Drive enabled and `python3` available. First run
creates a virtualenv and downloads PyMuPDF from PyPI, which needs network
access once.

## Constants

```bash
ICLOUD_DRIVE="$HOME/Library/Mobile Documents/com~apple~CloudDocs"
INBOX="$ICLOUD_DRIVE/iPad Review"
ARCHIVE="$HOME/.cache/ipad-review/sent"     # clean copies ipad-review-export kept
VENV="$HOME/.cache/ipad-review/venv"
PY="$VENV/bin/python"
SKILL_DIR="<the directory holding this SKILL.md>"   # bundled script lives here
SCRATCH="$(mktemp -d)"                              # all temporary files go here
```

## Workflow

1. **Resolve and stage the PDF.** Actor: agent, Bash. Pick the source PDF using
   the user's input:
   - **Explicit path given** (contains `/` or starts with `~`, e.g.
     `/tmp/review.pdf`, `./plan.pdf`, `~/Downloads/plan.pdf`): use that exact
     path directly. Do not search `$INBOX`.
   - **Bare filename or partial name given (no directory)** (e.g.
     `2026-12-24-0811-r2-engine-architecture-review.pdf` or
     `r2-engine-architecture`): default to `$INBOX`
     (`$HOME/Library/Mobile Documents/com~apple~CloudDocs/iPad Review`). Do not
     search the current working directory first and do not ask the user for the
     folder path. Run:

     ```bash
     python3 "$SKILL_DIR/scripts/pdf_pages.py" resolve "<name>"
     ```

     `resolve` checks `$INBOX` for an exact filename, `<name>.pdf` (including
     iCloud conflict copies such as `<name> 2.pdf`), or a unique
     case-insensitive substring match, and flags undownloaded `.icloud` stubs or
     files already moved to `$INBOX/processed/`. If multiple files match,
     `resolve` lists them newest first on stderr; narrow down by marks (step 3)
     or ask the user which match to process.
   - **No path and no filename given**: default to `$INBOX`. First run
     `python3 "$SKILL_DIR/scripts/pdf_pages.py" resolve` to verify that
     `$ICLOUD_DRIVE` and `$INBOX` exist and locate the newest PDF (or flag
     undownloaded `.icloud` stubs without failing on an empty zsh glob). Markup
     annotates in place, so the newest PDF is normally the very file the export
     delivered. When several PDFs exist in `$INBOX` (check with
     `ls -t -- "$INBOX"`), run step 2 first so `$PY` is ready; then for each
     `.pdf` candidate newest first, stage it into `$SCRATCH/<filename>` (running
     `brctl download "$INBOX/<filename>"` first if it is an undownloaded
     `.icloud` stub or stalls), run step 3, and take the first that shows
     marks. If step 3 finds none, inspect the candidate using step 4 unless
     `cmp -s "$ARCHIVE/<matching-filename>" "$SCRATCH/<filename>"` shows it is
     byte-for-byte identical to its clean copy. When no candidate shows marks,
     ask the user which file to process.

   For a single selected file, stage it into `$SCRATCH/<filename>` (where
   `<filename>` always includes `.pdf`): `cp "<source-path>" "$SCRATCH/<filename>"`.
   Copying from `$INBOX` forces iCloud to materialize the latest synced bytes.
   If the copy stalls, reads zero bytes, or only a `.<filename>.icloud` stub
   exists, run `brctl download "$INBOX/<filename>"`, wait a few seconds, and
   copy again.
   Note: `pdf_pages.py info`, `render`, and `diff`'s `<annotated-pdf>` argument
   also default bare filenames (and omitted `<pdf>` on `info`) to `$INBOX`, but
   staging into `$SCRATCH` ensures iCloud bytes are materialized locally before
   rendering.
   Expected result: a local PDF in `$SCRATCH/<filename>` larger than zero bytes,
   and a known `from_inbox` flag (`true` when sourced from `$INBOX`).
   Failure: iCloud Drive missing, `$INBOX` has no PDFs, or the requested file
   cannot be found — report the exact path checked and stop.

2. **Bootstrap the renderer once.** Actor: agent, Bash. Only if
   `"$PY" -c 'import pymupdf'` fails (no venv yet, or a half-finished install
   whose pip step died):

   ```bash
   python3 -m venv "$VENV" && "$VENV/bin/pip" -q install pymupdf
   ```

   Failure: pip cannot reach PyPI; name the missing network access and stop.

3. **Locate the marks.** Actor: agent, Bash, script bundled with this skill:

   ```bash
   "$PY" "$SKILL_DIR/scripts/pdf_pages.py" info "$SCRATCH/<filename>"
   "$PY" "$SKILL_DIR/scripts/pdf_pages.py" diff "$ARCHIVE/<matching-filename>" "$SCRATCH/<filename>"
   ```

   `info` prints the resolved path, page count, and per-page annotation objects
   (Apple Markup stores Pencil strokes as ink annotations). `diff`
   pixel-compares against the clean archived copy. The matching archive file is
   the one whose name without `.pdf` is the longest prefix of `<filename>`
   without `.pdf`; comparing stems matches iCloud conflict copies, which get
   their suffix inserted before the extension, as in `plan 2.pdf`. Skip the
   diff when nothing matches. Use the union of `annotated_pages` and
   `changed_pages` to identify pages that need close inspection.
   Failure: the script exits nonzero; read its stderr, it names the cause.

4. **Rasterize and read.** Actor: agent, Bash then image reading:

   ```bash
   "$PY" "$SKILL_DIR/scripts/pdf_pages.py" render "$SCRATCH/<filename>" "$SCRATCH/pages" --dpi 150
   ```

   Inspect every page in color, including the last page for its legend. For a
   long PDF, use `--pages` to work through batches such as `1-10` and `11-20`.
   Scan the margins, blank spaces after paragraphs, diagrams, and printed
   text for marks. Read light ink and mixed-color marks as well as dark ink.
   Some iPad apps flatten ink into the page, where it has no annotation
   object. Check every page even when `info` or `diff` finds no marks.
   For a small, faint, or overlapping mark, render the page at `--dpi 300`
   and inspect the marked region at full size. If a clean copy is available,
   compare the same region to distinguish ink from printed content.

5. **Transcribe into findings.** Actor: agent. Produce a numbered list, one
   entry per distinct note, symbol, or drawing. Group strokes that make up
   one note even if the ink color changes. Record the page number, quote the
   nearby printed text or locate the mark on the page, transcribe the words
   verbatim, and describe any drawing or symbol and its interpretation.
   Include standalone notes in the blank space below a paragraph. For example,
   a blue arrow and yellow “dopisz limit” pointing to the same sentence form
   one finding with the quoted sentence as its anchor. The legend
   `ipad-review-export` prints on the document's own last page; read it off
   the rendered page and apply it as written. A document with no legend: ask
   the user what their marks mean instead of assuming a contract.
   Two rules sit outside the printed legend.
   A bare underline, circle, or squiggle with no words near it is emphasis:
   record it in the report, change nothing, and raise no question about it
   unless it strikes text through. Transcribe uncertain words with best effort
   and mark them `[unclear]`. Never invent a correction you cannot see.

6. **Act on the findings.** Actor: agent. Treat each actionable finding as an
   instruction from the user and carry it out in the relevant repository, plan,
   or document now, in finding order. A `?` finding produces an explanation in
   the final message, not an edit. A finding that is `[unclear]` or contradicts
   another becomes a question to the user instead of a guess.

7. **Archive the processed PDF.** Actor: agent, Bash.
   - If the source PDF came from `$INBOX` (`from_inbox: true`):
     `mkdir -p "$INBOX/processed" && mv -n "$INBOX/<filename>" "$INBOX/processed/"`.
     This keeps the inbox to unprocessed documents only without overwriting an
     existing file in `processed/`. Do not delete anything; if the source still
     exists because a same-named file is already in `processed/`, report the
     collision instead of overwriting.
     Failure: "Operation not permitted" means an OS sandbox blocks writes under
     `~/Library/Mobile Documents`; rerun this one command outside the sandbox
     through the harness permission gate.
   - If the user passed an explicit path outside `$INBOX`: leave the original
     file where it is and mention its path in the final report.

8. **Report.** The final message leads with what was changed, then the full
   findings list with each finding's disposition: applied, explained, or
   question for the user.

## Acceptance criteria

- When no directory path is provided (neither a full/relative path nor `~`),
  the PDF is looked up by default in
  `$HOME/Library/Mobile Documents/com~apple~CloudDocs/iPad Review`.
- Every page was inspected in color. The report includes visible notes,
  symbols, and drawings wherever the user placed them, in any ink color.
- Each finding has a page, a quote or location, a verbatim transcription of
  any handwriting, a description of any drawing, and a disposition.
- Actionable findings are applied; unclear ones are questions, not guesses.
- When imported from `$INBOX`, the processed PDF sits in `$INBOX/processed/`,
  not deleted (files imported from an explicit path outside `$INBOX` remain at
  their original path).
