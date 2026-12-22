#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extract Chinese paper full text from authorized HTML reader tabs via CDP.

Usage:
    python cnki_html_reader.py titles.json [--out cnki_out] [--cdp http://127.0.0.1:9222]

Input format (titles.json):
    ["Title 1", {"title": "Title 2", "kw": "search keywords"}]

Prerequisites:
  1. Launch Chromium/Edge with --remote-debugging-port=9222 --user-data-dir=<dedicated_profile>
  2. Sign in manually once inside that browser profile.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any

import requests


class Tab:
    def __init__(self, ws_url: str) -> None:
        import websocket  # lazy: only needed for CDP paths

        self.ws = websocket.create_connection(ws_url, timeout=40)
        self.i = 0

    def send(self, method: str, **params: Any) -> dict[str, Any]:
        self.i += 1
        self.ws.send(json.dumps({"id": self.i, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.i:
                return msg.get("result", msg)

    def eval(self, expr: str) -> Any:
        r = self.send("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return (r.get("result") or {}).get("value")

    def goto(self, url: str, wait: float = 6) -> None:
        self.send("Page.navigate", url=url)
        time.sleep(wait)

    def text(self) -> str:
        return self.eval("document.body ? document.body.innerText : ''") or ""

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass


def list_pages(cdp: str) -> list[dict[str, Any]]:
    return [t for t in requests.get(f"{cdp}/json", timeout=10).json() if t.get("type") == "page"]


def safe_name(s: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]', "", s)
    return re.sub(r"\s+", " ", s).strip()[:60]


def dispatch_click(tab: Tab, rect: dict[str, float]) -> None:
    """Real mouse click sequence required for user-gesture-gated links."""
    for typ in ("mouseMoved", "mousePressed", "mouseReleased"):
        tab.send(
            "Input.dispatchMouseEvent",
            type=typ,
            x=rect["x"],
            y=rect["y"],
            button="left",
            clickCount=1,
        )


def grab(cdp: str, title: str, kw: str | None = None) -> tuple[str, str, dict[str, Any]]:
    kw = kw or title
    all_pages = list_pages(cdp)
    if not all_pages:
        return "ERROR", "", {"err": "No open browser pages found on CDP endpoint"}
    target = next((x for x in all_pages if "kns.cnki.net" in (x.get("url") or "")), all_pages[0])
    tab = Tab(target["webSocketDebuggerUrl"])
    try:
        q = urllib.parse.quote(kw)
        tab.goto(f"https://kns.cnki.net/kns8s/defaultresult/index?kw={q}&korder=TI", 7)

        href = tab.eval(
            "(() => { const a=document.querySelector('a.fz14')||document.querySelector('td.name a');"
            " return a?(a.getAttribute('href')||''):''; })()"
        )
        found = tab.eval(
            "(() => { const a=document.querySelector('a.fz14')||document.querySelector('td.name a');"
            " return a?a.innerText.trim():''; })()"
        )
        if not href:
            return "NOT_FOUND", "", {"found": found}

        tab.goto(href if str(href).startswith("http") else f"https://kns.cnki.net{href}", 7)

        before = {x["id"] for x in list_pages(cdp)}
        rect = tab.eval(
            """(() => {
                const els=[...document.querySelectorAll('a')]
                    .filter(x=>/^HTML阅读$/.test((x.innerText||'').trim()));
                if(!els.length) return null;
                els[0].scrollIntoView({block:'center'});
                const r=els[0].getBoundingClientRect();
                return {x:r.x+r.width/2, y:r.y+r.height/2};
            })()"""
        )
        if not rect:
            return "NO_HTML", "", {"found": found}

        dispatch_click(tab, rect)

        reader = None
        for _ in range(10):
            time.sleep(2)
            for x in list_pages(cdp):
                if x["id"] not in before and "reader" in (x.get("url") or ""):
                    reader = x
                    break
            if reader:
                break
        if not reader:
            return "NO_READER", "", {"found": found}

        rt = Tab(reader["webSocketDebuggerUrl"])
        try:
            time.sleep(2)
            text = rt.text().replace("\r\n", "\n")
            url = rt.eval("location.href") or ""
            return "OK", text, {"found": found, "chars": len(text), "url": str(url)[:140]}
        finally:
            rt.close()
    finally:
        tab.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract HTML reader full text via CDP")
    ap.add_argument("titles", help="JSON file: array of titles or {title, kw} objects")
    ap.add_argument("--out", default="cnki_out", help="Output directory")
    ap.add_argument("--cdp", default="http://127.0.0.1:9222", help="Browser CDP endpoint")
    ap.add_argument("--delay", type=float, default=2.0, help="Seconds to wait between papers")
    ap.add_argument("--skip-existing", action="store_true", help="Skip titles with existing >2KB txt")
    args = ap.parse_args()

    items = json.loads(Path(args.titles).read_text(encoding="utf-8"))
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    for i, it in enumerate(items, 1):
        title = it if isinstance(it, str) else it["title"]
        kw = it.get("kw") if isinstance(it, dict) else None
        out_file = out_dir / f"{safe_name(title)}.txt"

        if args.skip_existing and out_file.exists() and out_file.stat().st_size > 2000:
            print(f"[{i}/{len(items)}] SKIP       {title[:40]} (exists)", flush=True)
            results.append({"title": title, "status": "SKIP"})
            continue

        try:
            st, text, meta = grab(args.cdp, title, kw)
        except Exception as exc:
            st, text, meta = "ERROR", "", {"err": str(exc)[:140]}
        print(f"[{i}/{len(items)}] {st:10} {title[:36]} {meta.get('chars', meta.get('err', ''))}", flush=True)
        if st == "OK" and text:
            out_file.write_text(text.rstrip() + "\n", encoding="utf-8", newline="\n")
        results.append({"title": title, "status": st, **meta})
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
