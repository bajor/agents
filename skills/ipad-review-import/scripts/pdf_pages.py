#!/usr/bin/env python3
"""Locate and rasterize Apple Pencil marks in a PDF.

Subcommands:
  resolve [pdf] [--inbox DIR]                       resolve default iCloud inbox path as JSON
  info [pdf] [--inbox DIR]                          page count and annotation objects, as JSON
  render <pdf> <outdir> [--dpi N] [--pages 2,5-7]   write page-NN.png files
  diff <clean-pdf> <annotated-pdf> [--inbox DIR]    pages whose pixels changed

When a PDF argument is omitted or given as a bare filename (no '/' or '~'),
it resolves by default in:
  ~/Library/Mobile Documents/com~apple~CloudDocs/iPad Review

Runs inside the ipad-review venv: python3 -m venv ~/.cache/ipad-review/venv
and pip install pymupdf there first. (`resolve` uses only the Python stdlib.)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

DEFAULT_INBOX = (
    Path.home()
    / "Library"
    / "Mobile Documents"
    / "com~apple~CloudDocs"
    / "iPad Review"
)
DIFF_DPI = 72  # coarse but deterministic; same engine renders both sides


def _require_pymupdf():
    try:
        import pymupdf  # type: ignore[import-not-found]
        return pymupdf
    except ImportError:  # releases before 1.24 export the module as fitz
        try:
            import fitz as pymupdf  # type: ignore[import-not-found]
            return pymupdf
        except ImportError:
            sys.exit(
                "pymupdf is not installed in this interpreter; "
                "run: ~/.cache/ipad-review/venv/bin/pip install pymupdf"
            )


def _is_explicit_path(target: str) -> bool:
    return target.startswith("~") or "/" in target or "\\" in target


def _is_direct_child(path: Path, directory: Path) -> bool:
    try:
        return path.resolve().parent == directory.resolve()
    except OSError:
        return False


def _list_pdfs_newest_first(directory: Path) -> list[Path]:
    pdfs = [
        entry
        for entry in directory.iterdir()
        if entry.is_file()
        and not entry.name.startswith(".")
        and entry.suffix.lower() == ".pdf"
    ]
    return sorted(pdfs, key=lambda p: (p.stat().st_mtime, p.name), reverse=True)


def _list_icloud_stubs(directory: Path) -> list[str]:
    stubs = []
    for entry in directory.iterdir():
        name = entry.name
        if name.startswith(".") and name.lower().endswith(".pdf.icloud"):
            stubs.append(name[1 : -len(".icloud")])
    return sorted(stubs)


def _match_pdfs_in_dir(directory: Path, query: str) -> list[Path]:
    pdfs = _list_pdfs_newest_first(directory=directory)
    lowered = query.lower()
    stem = lowered[:-4] if lowered.endswith(".pdf") else lowered
    exact_or_conflict = re.compile(rf"^{re.escape(stem)}(?: \d+)?\.pdf$", re.IGNORECASE)
    exact = [p for p in pdfs if exact_or_conflict.match(p.name)]
    if exact:
        return exact
    return [p for p in pdfs if lowered in p.name.lower()]


def _ensure_inbox_exists(inbox: Path) -> None:
    if inbox.is_dir():
        return
    if inbox == DEFAULT_INBOX and not inbox.parent.exists():
        raise FileNotFoundError(
            f"iCloud Drive directory not found: {inbox.parent} "
            "(is iCloud Drive enabled on this Mac?)"
        )
    raise FileNotFoundError(f"iPad Review inbox directory not found: {inbox}")


def _resolve_missing_in_inbox(inbox: Path, query: str) -> FileNotFoundError:
    stubs = [s for s in _list_icloud_stubs(directory=inbox) if query.lower() in s.lower()]
    if stubs:
        joined = ", ".join(stubs)
        return FileNotFoundError(
            f"Matching PDF in {inbox} is not downloaded from iCloud yet: {joined}. "
            f'Run: brctl download "{inbox / stubs[0]}"'
        )
    processed_dir = inbox / "processed"
    if processed_dir.is_dir():
        archived = _match_pdfs_in_dir(directory=processed_dir, query=query)
        if archived:
            names = ", ".join(p.name for p in archived)
            return FileNotFoundError(
                f"No PDF matching {query!r} in {inbox} "
                f"(already archived in {processed_dir}: {names})"
            )
    return FileNotFoundError(f"No PDF matching {query!r} in {inbox}")


def resolve_pdf_path(target: str | None, inbox: Path = DEFAULT_INBOX) -> tuple[Path, bool]:
    """Resolve an explicit PDF path or default to the iCloud Drive iPad Review folder."""
    cleaned = target.strip() if target else ""
    if cleaned and _is_explicit_path(target=cleaned):
        explicit = Path(cleaned).expanduser()
        if not explicit.is_file():
            raise FileNotFoundError(f"PDF not found at explicit path: {explicit}")
        return explicit, _is_direct_child(path=explicit, directory=inbox)

    _ensure_inbox_exists(inbox=inbox)
    if not cleaned:
        pdfs = _list_pdfs_newest_first(directory=inbox)
        if pdfs:
            return pdfs[0], True
        stubs = _list_icloud_stubs(directory=inbox)
        if stubs:
            joined = ", ".join(stubs)
            raise FileNotFoundError(
                f"Only undownloaded iCloud PDFs exist in {inbox}: {joined}. "
                f'Run: brctl download "{inbox / stubs[0]}"'
            )
        raise FileNotFoundError(f"No PDFs found in {inbox}")

    matches = _match_pdfs_in_dir(directory=inbox, query=cleaned)
    if len(matches) == 1:
        return matches[0], True
    if len(matches) > 1:
        names = ", ".join(p.name for p in matches)
        raise ValueError(f"Multiple PDFs in {inbox} match {cleaned!r}: {names}")
    raise _resolve_missing_in_inbox(inbox=inbox, query=cleaned)


def cmd_resolve(args):
    inbox = Path(args.inbox).expanduser()
    pdf_path, from_inbox = resolve_pdf_path(target=args.pdf, inbox=inbox)
    print(json.dumps({"path": str(pdf_path), "from_inbox": from_inbox}, indent=1))


def cmd_info(args):
    inbox = Path(args.inbox).expanduser()
    pdf_path, _ = resolve_pdf_path(target=args.pdf, inbox=inbox)
    pymupdf = _require_pymupdf()
    doc = pymupdf.open(pdf_path)
    annotations = []
    for page in doc:
        for annot in page.annots():
            annotations.append({
                "page": page.number + 1,
                "type": annot.type[1],
                "rect": [round(v, 1) for v in annot.rect],
            })
    print(json.dumps({
        "path": str(pdf_path),
        "pages": doc.page_count,
        "annotated_pages": sorted({a["page"] for a in annotations}),
        "annotations": annotations,
    }, indent=1))


def parse_pages(spec, page_count):
    if not spec:
        return range(1, page_count + 1)
    pages = set()
    for part in spec.split(","):
        lo, dash, hi = part.partition("-")
        start = int(lo) if lo else 1
        end = int(hi) if hi else (page_count if dash else start)
        pages.update(range(start, end + 1))
    selected = sorted(p for p in pages if 1 <= p <= page_count)
    if not selected:
        sys.exit(f"--pages {spec!r} selects nothing in 1..{page_count}")
    return selected


def cmd_render(args):
    inbox = Path(args.inbox).expanduser()
    pdf_path, _ = resolve_pdf_path(target=args.pdf, inbox=inbox)
    pymupdf = _require_pymupdf()
    doc = pymupdf.open(pdf_path)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    for number in parse_pages(args.pages, doc.page_count):
        pix = doc[number - 1].get_pixmap(dpi=args.dpi)
        path = outdir / f"page-{number:02d}.png"
        pix.save(path)
        print(path)


def cmd_diff(args):
    inbox = Path(args.inbox).expanduser()
    annotated_path, _ = resolve_pdf_path(target=args.annotated, inbox=inbox)
    clean_path = Path(args.clean).expanduser()
    if not clean_path.is_file():
        raise FileNotFoundError(f"Clean PDF not found: {clean_path}")
    pymupdf = _require_pymupdf()
    clean, annotated = pymupdf.open(clean_path), pymupdf.open(annotated_path)
    shared = min(clean.page_count, annotated.page_count)
    changed = []
    for number in range(1, shared + 1):
        pixes = [d[number - 1].get_pixmap(dpi=DIFF_DPI) for d in (clean, annotated)]
        if pixes[0].samples != pixes[1].samples:
            changed.append(number)
    # pages present on only one side (added or deleted) count as changed
    changed += list(range(shared + 1, max(clean.page_count, annotated.page_count) + 1))
    print(json.dumps({
        "changed_pages": changed,
        "clean_pages": clean.page_count,
        "annotated_pages": annotated.page_count,
    }))


def _add_inbox_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--inbox",
        default=str(DEFAULT_INBOX),
        help="Default inbox directory (defaults to iCloud Drive 'iPad Review')",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("resolve")
    p.add_argument("pdf", nargs="?", default=None)
    _add_inbox_arg(parser=p)
    p.set_defaults(func=cmd_resolve)

    p = sub.add_parser("info")
    p.add_argument("pdf", nargs="?", default=None)
    _add_inbox_arg(parser=p)
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("render")
    p.add_argument("pdf")
    p.add_argument("outdir")
    p.add_argument("--dpi", type=int, default=150)
    p.add_argument("--pages", default="")
    _add_inbox_arg(parser=p)
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("diff")
    p.add_argument("clean")
    p.add_argument("annotated")
    _add_inbox_arg(parser=p)
    p.set_defaults(func=cmd_diff)

    args = parser.parse_args()
    try:
        args.func(args)
    except (FileNotFoundError, ValueError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
