---
name: ipad-review-import
description: Use when the user has annotated a review PDF on their iPad with an Apple Pencil and wants those handwritten corrections read and acted on. Triggers include "get my notes from the iPad", "apply the PDF corrections", "import the marked-up PDF", "I reviewed it on the iPad", or any request to pick up tablet annotations. Counterpart of ipad-review-export, which sent the PDF.
---

# ipad-review-import

Fetch the Pencil-annotated PDF from the iCloud Drive handoff folder, read the
handwriting and drawings from page images in any ink color, then carry out
actionable findings. Read the marks visually. The bundled script locates
annotations and renders the page images.

Scope: macOS with iCloud Drive enabled and `python3` available. First run
creates a virtualenv and downloads PyMuPDF from PyPI, which needs network
access once.

## Constants

```bash
INBOX="$HOME/Library/Mobile Documents/com~apple~CloudDocs/iPad Review"
ARCHIVE="$HOME/.cache/ipad-review/sent"     # clean copies ipad-review-export kept
VENV="$HOME/.cache/ipad-review/venv"
PY="$VENV/bin/python"
SKILL_DIR="<the directory holding this SKILL.md>"   # bundled script lives here
SCRATCH="$(mktemp -d)"                              # all temporary files go here
```

## Workflow

1. **Import the PDF from the iPad.** Actor: agent, Bash. List candidates with
   `ls -t "$INBOX"/*.pdf`; take the file the user named, otherwise the newest.
   Markup annotates in place, so the newest PDF is normally the very file the
   export delivered, under its original name.
   Copy it into `$SCRATCH`; the copy forces iCloud to materialize the
   latest synced bytes. If the copy stalls or reads zero bytes, run
   `brctl download "$INBOX/<file>"`, wait a few seconds, and copy again.
   Several PDFs with none named by the user: a newer unannotated export can
   outrank the annotated one, so run step 3 on each candidate, newest first,
   and take the first that shows marks. If step 3 finds none, inspect the
   candidate using step 4 unless it is byte-for-byte identical to its clean
   copy. When no candidate shows marks, ask the user which file to process.
   Expected result: a local PDF larger than zero bytes.
   Failure: no PDFs in `$INBOX`, tell the user nothing has arrived from the
   iPad yet and stop.

2. **Bootstrap the renderer once.** Actor: agent, Bash. Only if
   `"$PY" -c 'import pymupdf'` fails (no venv yet, or a half-finished install
   whose pip step died):

   ```bash
   python3 -m venv "$VENV" && "$VENV/bin/pip" -q install pymupdf
   ```

   Failure: pip cannot reach PyPI; name the missing network access and stop.

3. **Locate the marks.** Actor: agent, Bash, script bundled with this skill:

   ```bash
   "$PY" "$SKILL_DIR/scripts/pdf_pages.py" info "$SCRATCH/<file>.pdf"
   "$PY" "$SKILL_DIR/scripts/pdf_pages.py" diff "$ARCHIVE/<matching file>.pdf" "$SCRATCH/<file>.pdf"
   ```

   `info` prints page count and per-page annotation objects (Apple Markup
   stores Pencil strokes as ink annotations). `diff` pixel-compares against the
   clean archived copy. The matching archive file is the one whose name
   without `.pdf` is the longest prefix of the annotated file's name without
   `.pdf`; comparing stems is what matches iCloud conflict copies, which get
   their suffix inserted before the extension, as in `plan 2.pdf`. Skip the
   diff when nothing matches. Use the union of `annotated_pages` and
   `changed_pages` to identify pages that need close inspection.
   Failure: the script exits nonzero; read its stderr, it names the cause.

4. **Rasterize and read.** Actor: agent, Bash then image reading:

   ```bash
   "$PY" "$SKILL_DIR/scripts/pdf_pages.py" render "$SCRATCH/<file>.pdf" "$SCRATCH/pages" --dpi 150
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

7. **Archive the processed PDF.** Actor: agent, Bash:
   `mkdir -p "$INBOX/processed" && mv "$INBOX/<file>.pdf" "$INBOX/processed/"`.
   This keeps the inbox to unprocessed documents only. Do not delete anything.
   Failure: "Operation not permitted" means an OS sandbox blocks writes under
   `~/Library/Mobile Documents`; rerun this one command outside the sandbox
   through the harness permission gate.

8. **Report.** The final message leads with what was changed, then the full
   findings list with each finding's disposition: applied, explained, or
   question for the user.

## Acceptance criteria

- Every page was inspected in color. The report includes visible notes,
  symbols, and drawings wherever the user placed them, in any ink color.
- Each finding has a page, a quote or location, a verbatim transcription of
  any handwriting, a description of any drawing, and a disposition.
- Actionable findings are applied; unclear ones are questions, not guesses.
- The processed PDF sits in `$INBOX/processed/`, not deleted.
