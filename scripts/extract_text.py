#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Convert downloaded PDF / XML / HTML / TXT files into clean UTF-8 .txt files.

Usage:
    python extract_text.py <src_dir> [--out <out_dir>] [--min-chars 3000]

Priority when multiple formats share the same base name:
    .pdf > .xml > .html > .htm > .txt
"""

from __future__ import annotations

import argparse
import html as H
import re
from pathlib import Path

PREF = (".pdf", ".xml", ".html", ".htm", ".txt")


def from_pdf(path: Path) -> str:
    import pymupdf

    with pymupdf.open(str(path)) as doc:
        return "\n".join(page.get_text() for page in doc)


def strip_tags(s: str) -> str:
    s = re.sub(r"<script.*?</script>|<style.*?</style>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = H.unescape(s)
    s = re.sub(r'\s*"\s*/>\s*', "\n", s)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"[ \t]+", " ", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def base_of(path: Path) -> str:
    name = path.name
    for ext in PREF:
        if name.lower().endswith(ext):
            return name[: -len(ext)]
    return path.stem


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract clean UTF-8 text from downloaded paper files")
    ap.add_argument("src", help="Source directory containing pdf/xml/html/txt files")
    ap.add_argument("--out", default=None, help="Output directory (defaults to src)")
    ap.add_argument("--min-chars", type=int, default=3000, help="Minimum extracted characters")
    ap.add_argument("--min-bytes", type=int, default=2000, help="Minimum source file size in bytes")
    args = ap.parse_args()

    src_dir = Path(args.src)
    out_dir = Path(args.out) if args.out else src_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    groups: dict[str, list[Path]] = {}
    for p in src_dir.iterdir():
        if p.is_dir() or p.name == "result.json":
            continue
        if p.suffix.lower() not in PREF:
            continue
        groups.setdefault(base_of(p), []).append(p)

    ok = fail = 0
    for base, files in sorted(groups.items()):
        chosen: Path | None = None
        for ext in PREF:
            cands = [f for f in files if f.suffix.lower() == ext and f.stat().st_size >= args.min_bytes]
            if cands:
                chosen = max(cands, key=lambda f: f.stat().st_size)
                break
        if not chosen:
            print(f"SKIP  {base[:50]}")
            fail += 1
            continue
        try:
            ext = chosen.suffix.lower()
            if ext == ".pdf":
                text = from_pdf(chosen)
            elif ext in {".xml", ".html", ".htm"}:
                text = strip_tags(chosen.read_text(encoding="utf-8", errors="ignore"))
            else:
                text = chosen.read_text(encoding="utf-8", errors="ignore")
            text = re.sub(r"\n{3,}", "\n\n", text.replace("\r\n", "\n").replace("\r", "\n")).strip()
            if len(text) < args.min_chars:
                print(f"SHORT {len(text):6} {base[:50]}")
                fail += 1
                continue
            (out_dir / f"{base}.txt").write_text(text + "\n", encoding="utf-8", newline="\n")
            ok += 1
            print(f"OK    {len(text):7} {ext:6} {base[:46]}")
        except Exception as exc:
            print(f"ERR   {base[:50]} {str(exc)[:60]}")
            fail += 1

    print(f"\nExtracted: {ok}, Failed/Skipped: {fail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
