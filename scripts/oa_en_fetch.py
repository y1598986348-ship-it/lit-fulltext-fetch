#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fetch English Open-Access paper full text via OpenAlex PDF or Europe PMC XML.

Usage:
    python oa_en_fetch.py dois.json [--out en_out] [--email you@example.org]

Input format (dois.json):
    ["10.1038/s41598-021-90869-1", {"doi": "10.1186/...", "name": "Author2024-Short"}]
"""

from __future__ import annotations

import argparse
import html as H
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any

import requests

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
}


def strip_tags(s: str) -> str:
    s = re.sub(r"<script.*?</script>|<style.*?</style>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = H.unescape(s)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"[ \t]+", " ", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def pdf_to_text(data: bytes) -> str:
    import pymupdf

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(data)
        tmp_path = tmp.name
    try:
        with pymupdf.open(tmp_path) as doc:
            return "\n".join(page.get_text() for page in doc)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def safe_name(s: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]', "", s)
    return re.sub(r"\s+", " ", s).strip()[:70]


def query_openalex(doi: str, email: str, verify_tls: bool = True) -> dict[str, Any] | None:
    try:
        r = requests.get(
            f"https://api.openalex.org/works/doi:{doi}",
            timeout=20,
            headers={"User-Agent": f"lit-fulltext-fetch (mailto:{email})"},
            verify=verify_tls,
        )
        if r.status_code != 200:
            return None
        j = r.json()
        return {
            "is_oa": (j.get("open_access") or {}).get("is_oa"),
            "oa_url": (j.get("open_access") or {}).get("oa_url") or "",
            "pdf_url": (j.get("best_oa_location") or {}).get("pdf_url") or "",
        }
    except Exception:
        return None


def try_download_pdf(url: str | None, verify_tls: bool = True) -> bytes | None:
    if not url:
        return None
    try:
        r = requests.get(
            url, headers=DEFAULT_HEADERS, timeout=40, allow_redirects=True, verify=verify_tls
        )
        if r.status_code == 200 and r.content[:5] == b"%PDF-":
            return r.content
    except Exception:
        pass
    return None


def query_europepmc(doi: str, verify_tls: bool = True) -> tuple[str | None, str | None]:
    pmcid = None
    for _ in range(3):
        try:
            r = requests.get(
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                params={"query": f'DOI:"{doi}"', "format": "json"},
                timeout=15,
                verify=verify_tls,
            )
            if r.status_code == 200:
                results = (r.json().get("resultList") or {}).get("result") or []
                pmcid = next((i.get("pmcid") for i in results if i.get("pmcid")), None)
                break
        except Exception:
            pass
        time.sleep(2)
    if not pmcid:
        return None, None
    for attempt in range(3):
        try:
            r2 = requests.get(
                f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML",
                timeout=30,
                verify=verify_tls,
            )
            if r2.status_code == 200 and len(r2.text) > 8000:
                return pmcid, strip_tags(r2.text)
        except Exception:
            pass
        time.sleep(2 + attempt * 2)
    return pmcid, None


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch OA English paper full texts via OpenAlex / Europe PMC")
    ap.add_argument("dois", help="JSON file: array of DOIs or {doi, name} objects")
    ap.add_argument("--out", default="en_out", help="Output directory")
    ap.add_argument("--email", default="research@example.org", help="Contact email for OpenAlex polite pool")
    ap.add_argument("--delay", type=float, default=0.6, help="Seconds between requests")
    ap.add_argument("--min-chars", type=int, default=2000, help="Minimum text length to count as success")
    ap.add_argument("--skip-existing", action="store_true", help="Skip items with existing valid txt")
    ap.add_argument("--insecure", action="store_true", help="Disable TLS certificate verification")
    args = ap.parse_args()

    verify_tls = not args.insecure
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    items = json.loads(Path(args.dois).read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []

    for i, it in enumerate(items, 1):
        doi = it if isinstance(it, str) else it["doi"]
        raw_name = it if isinstance(it, str) else (it.get("name") or it["doi"])
        name = safe_name(raw_name)
        out_file = out_dir / f"{name}.txt"
        row: dict[str, Any] = {"doi": doi, "name": name}

        if args.skip_existing and out_file.exists() and out_file.stat().st_size > args.min_chars:
            row.update(status="SKIP")
            results.append(row)
            print(f"[{i}/{len(items)}] SKIP   {'':7} {name[:44]}", flush=True)
            continue

        text: str | None = None
        oa = query_openalex(doi, args.email, verify_tls=verify_tls)
        row["is_oa"] = (oa or {}).get("is_oa")
        row["oa_url"] = (oa or {}).get("oa_url", "")

        for url in ((oa or {}).get("pdf_url"), (oa or {}).get("oa_url")):
            data = try_download_pdf(url, verify_tls=verify_tls)
            if data:
                try:
                    text = pdf_to_text(data)
                    row["from"] = "pdf"
                    break
                except Exception:
                    pass

        if not text:
            pmcid, xml_text = query_europepmc(doi, verify_tls=verify_tls)
            row["pmcid"] = pmcid
            if xml_text:
                text = xml_text
                row["from"] = "europepmc"

        if text and len(text) > args.min_chars:
            text = text.replace("\r\n", "\n").replace("\r", "\n").strip() + "\n"
            out_file.write_text(text, encoding="utf-8", newline="\n")
            row.update(status="OK", chars=len(text))
        else:
            row.update(
                status="NO_OA" if not (oa or {}).get("is_oa") else "FAIL",
                hint="Requires institutional access or manual download",
            )
        results.append(row)
        print(
            f"[{i}/{len(items)}] {row['status']:6} {row.get('chars', 0):7} {name[:44]} {row.get('from', '')}",
            flush=True,
        )
        if i < len(items):
            time.sleep(max(0.0, args.delay))

    (out_dir / "result.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    ok = sum(1 for r in results if r["status"] in {"OK", "SKIP"})
    print(f"\nDone: {ok}/{len(items)} available")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
