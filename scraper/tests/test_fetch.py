"""robots.txt Crawl-delay parsing (fetch.parse_crawl_delay), added 2026-12-06.

Run: python tests/test_fetch.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fetch  # noqa: E402


def test_crawl_delay_for_star_group():
    txt = ("User-agent: twiceler\nDisallow: /\n\nUser-agent: *\nCrawl-delay: 5\nDisallow: /fs/\n")
    assert fetch.parse_crawl_delay(txt) == 5.0


def test_crawl_delay_other_agents_ignored():
    txt = "User-agent: Bingbot\nCrawl-delay: 30\n\nUser-agent: *\nDisallow: /api/\n"
    assert fetch.parse_crawl_delay(txt) is None


def test_crawl_delay_shared_group():
    txt = "User-agent: Googlebot\nUser-agent: *\nCrawl-Delay: 10  # be gentle\nDisallow:\n"
    assert fetch.parse_crawl_delay(txt) == 10.0


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
    print(f"ok: {len(tests)} fetch tests")
