"""Tell Bing, DuckDuckGo, Yahoo, Yandex and others about new pages (IndexNow).

IndexNow is an open protocol: no account, only a key file the site serves
(site/<KEY>.txt, whose content is the key). Google doesn't take part; it reads
/sitemap.xml and Search Console instead (docs/DEPLOY.md §14).

    python indexnow.py --all        # submit every path in site/data/sitemap.txt
    python indexnow.py --new        # only paths not in the last committed sitemap.txt (CI, daily)

SITE_URL (env) is the public address, e.g. https://northland-events.cbrown21.workers.dev.
Submits only our own public page addresses: nothing else is sent.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import httpx

KEY = "3655d43a5fe2689d74f67b4a538fb0a2"
ROOT = Path(__file__).resolve().parent.parent
SITEMAP = ROOT / "site" / "data" / "sitemap.txt"
ENDPOINT = "https://api.indexnow.org/indexnow"
BATCH = 10000            # the protocol's limit per request


def committed_paths() -> set[str]:
    out = subprocess.run(["git", "show", "HEAD:site/data/sitemap.txt"], cwd=ROOT,
                         capture_output=True, text=True, encoding="utf-8")
    return set(out.stdout.split()) if out.returncode == 0 else set()


def submit(site_url: str, paths: list[str]) -> None:
    host = site_url.split("://", 1)[-1].strip("/")
    for i in range(0, len(paths), BATCH):
        urls = [site_url.rstrip("/") + p for p in paths[i:i + BATCH]]
        r = httpx.post(ENDPOINT, timeout=60, json={
            "host": host, "key": KEY, "keyLocation": f"{site_url.rstrip('/')}/{KEY}.txt",
            "urlList": urls})
        # 200 OK, 202 accepted (key check pending); anything else is reported, not fatal
        print(f"indexnow: {len(urls)} urls -> HTTP {r.status_code} {r.text[:120]}")


def main() -> None:
    site_url = os.environ.get("SITE_URL", "").strip()
    if not site_url or not SITEMAP.exists():
        print("indexnow: SITE_URL or sitemap.txt missing, nothing sent")
        return
    paths = [p for p in SITEMAP.read_text(encoding="utf-8").split() if p.startswith("/")]
    if "--new" in sys.argv:
        old = committed_paths()
        paths = [p for p in paths if p not in old]
    if not paths:
        print("indexnow: no new pages")
        return
    try:
        submit(site_url, paths)
    except httpx.HTTPError as exc:
        print(f"indexnow: failed ({exc}); the next run tries the new pages again only if still new")


if __name__ == "__main__":
    main()
