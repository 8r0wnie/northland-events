"""Past-years backfill for the recurring-events archive (`main.py backfill`).

The archive (`site/data/event_history.json`) only remembers what daily
scrapes have seen, and those started in September 2026. A series therefore
can't read as "confirmed annual" until it has come round twice. This module
looks back instead, through two public routes:

1. Tribe calendars. Sites running The Events Calendar answer the same REST
   query for past dates, so last year's exact dates come straight from the
   listing (`origin: backfill-tribe`).
2. News archives. For each candidate annual series, search a station's
   archive for its name in past years. A matching headline proves the event
   happened that year, but the date is the story's publication date, so
   those occurrences are marked `approx` (`origin: backfill-news`).

Backfill only fills years a series doesn't already have (recurrence.add_backfill)
and only ever adds to the archive (Rule 5). It never touches events.json.
"""
from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from email.utils import parsedate_to_datetime

import colleges
import fetch
import recurrence
from adapters import tribe
from adapters.base import tag_from_source
from registry import Source

# News archives with a public dated search (BLOX/TownNews `search/?f=rss`
# form) that the site's robots.txt allows. Currently none: FOX21's robots.txt
# disallows the whole site (fox21-news is status: blocked, 2026-12-06); WDIO's
# search ignores the query and its REST API needs a login; Northern News
# Now's search is client-side. Add an entry only for a site that allows it.
NEWS_SEARCH: dict[str, str] = {}
TRIBE_MAX_PAGES = 40       # a busy community calendar has ~1,400 events a year
MIN_CORE_CHARS = 8         # "fall fest" is too generic to search an archive for
NEWS_DELAY = 6.0           # seconds between archive searches (gentler than CRAWL_DELAY)
# On 2026-12-06 FOX21 answered every search from GitHub's IPs with HTTP 429.
# A refused search ends that archive's pass for the run: no retry storm,
# no workaround (Rule 1). The rest of the backfill still completes.


def tribe_sources(sources: list[Source]) -> list[Source]:
    return [s for s in sources
            if s.status == "active" and "tribe" in [p.strip() for p in (s.platform or "").split(",")]]


def tribe_backfill(sources: list[Source], years: int, today: date) -> tuple[list[dict], list[str]]:
    """Past events from every active Tribe source, `years` back to yesterday.
    Fetched one calendar year at a time to keep each query small."""
    out: list[dict] = []
    report: list[str] = []
    start = date(today.year - years, 1, 1)
    end = today - timedelta(days=1)
    for s in tribe_sources(sources):
        n = 0
        y0 = start
        while y0 <= end:
            y1 = min(date(y0.year, 12, 31), end)
            events, ok = tribe.fetch_window(s.events_url or s.url, y0, y1, TRIBE_MAX_PAGES)
            if not ok:
                break
            events = tag_from_source(events, s)
            if s.category == "college":   # past deadlines and campus tours aren't history
                events, _ = colleges.filter_college(events)
            for e in events:
                e = e.normalize()
                if e.is_valid():
                    out.append(e.to_dict())
                    n += 1
            y0 = date(y0.year + 1, 1, 1)
        report.append(f"{s.id}: {n}")
    return out, report


def _core(title: str) -> str:
    """The searchable part of a series name: the series key without its area."""
    return recurrence.series_key(title).split("|")[0]


def headline_matches(headline: str, entry: dict) -> bool:
    """A story counts only if its headline carries the whole series name and,
    unless the name already says where, the series' town or area appears in
    the headline. Generic names never reach this point (MIN_CORE_CHARS)."""
    core = _core(entry.get("title", ""))
    h = _core(headline)
    if not core or f" {core} " not in f" {h} ":
        return False
    place = [p.lower() for p in (entry.get("city"), entry.get("area")) if p]
    if any(p in core for p in place):
        return True
    return any(p in headline.lower() for p in place)


def parse_search_rss(text: str) -> list[tuple[str, date, str, str]]:
    """(headline, publication date, link, description) per item."""
    try:
        root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except ET.ParseError:
        return []
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        pub = it.findtext("pubDate") or ""
        try:
            d = parsedate_to_datetime(pub).date()
        except (TypeError, ValueError):
            continue
        items.append((title, d, (it.findtext("link") or "").strip(),
                      (it.findtext("description") or "").strip()))
    return items


def news_candidates(history: dict, decisions: dict[str, str], today: date) -> list[tuple[str, dict]]:
    """Series worth searching for: the confirmed and likely annual lists."""
    view = recurrence.build_recurring_view(history, decisions, today=today)
    series = history.get("series", {})
    out = []
    for row in view["confirmed"] + view["likely"]:
        entry = series.get(row["key"])
        if entry and len(_core(entry.get("title", ""))) >= MIN_CORE_CHARS:
            out.append((row["key"], entry))
    return out


def news_backfill(history: dict, decisions: dict[str, str], years: int,
                  today: date) -> tuple[list[dict], list[str]]:
    out: list[dict] = []
    report: list[str] = []
    d1 = date(today.year - years, 1, 1).isoformat()
    d2 = (today - timedelta(days=1)).isoformat()
    candidates = news_candidates(history, decisions, today)
    for name, base in NEWS_SEARCH.items():
        hits = searched = 0
        stopped = ""
        for key, entry in candidates:
            if searched:
                time.sleep(NEWS_DELAY)
            searched += 1
            q = '"' + re.sub(r'"', "", recurrence.series_key(entry["title"]).split("|")[0]) + '"'
            r = fetch.get(base, params={"f": "rss", "t": "article", "q": q, "d1": d1, "d2": d2,
                                        "l": "50", "s": "start_time", "sd": "desc"})
            if r is None:
                stopped = " (stopped: the site refused a search; try again another day)"
                break
            for headline, d, link, _desc in parse_search_rss(r.text):
                if headline_matches(headline, entry):
                    out.append({"series_key": key, "title": entry["title"], "area": entry.get("area", ""),
                                "city": entry.get("city", ""), "start": d.isoformat(),
                                "url": link, "category": entry.get("category", "")})
                    hits += 1
        report.append(f"{name}: {searched} of {len(candidates)} searched, {hits} matching stories{stopped}")
    return out, report
