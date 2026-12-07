"""allevents.in adapter — a public event aggregator that ingests Facebook events.

Direct Facebook/Instagram scraping isn't viable (no events API since 2018,
login-walled event tabs, datacenter-IP blocks, ToS). allevents.in aggregates
public Facebook events (plus Eventbrite etc.) per city on
`allevents.in/<city>/all?page=N`.

Each listing page carries two copies of its events:
  - schema.org JSON-LD: name, url, venue, image, but a date with no time of
    day and usually no description;
  - the page's own embedded event objects (`{"event_id": ...}`), one per
    event, with `start_time_display` ("Fri Dec 11 2026 at 08:00 pm"; no
    "at ..." when the organiser gave no time), `end_time_display`, the
    organiser's `short_description` (first 255 characters) and AllEvents'
    `categories`.
The adapter joins them on the event id, so every event gets its time and a
description from the same listing pages. No per-event page fetches. The
numeric `start_time` is NOT used: it is local wall time labelled as UTC
(8 PM Central reads as 20:00Z), so it would shift every time.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta

from selectolax.parser import HTMLParser

from models import Event, parse_dt, clean_text, infer_category
from registry import Source
from adapters.base import AdapterResult, tag_from_source
import fetch

MAX_PAGES = 6
HORIZON_DAYS = 150
SHORT_DESC_MAX = 255                 # AllEvents cuts short_description here

_ID = re.compile(r"/(\d{6,})(?:[/?#]|$)")
_EMBEDDED = re.compile(r'\{"event_id":"(\d+)"')
_DISPLAY = re.compile(
    r"^\s*\w{3}\s+(?P<mon>\w{3})\s+(?P<day>\d{1,2})\s+(?P<year>\d{4})"
    r"(?:\s+at\s+(?P<h>\d{1,2}):(?P<m>\d{2})\s*(?P<ap>[ap]m))?", re.I)

# AllEvents' own category tags -> ours. Used only as the fallback when the
# event's words give the scorer nothing (models.category_scores decides).
_AE_CATS = [
    ("music", ("music", "concert", "concerts", "parties", "nightlife", "dj")),
    ("arts", ("art", "arts", "theatre", "theater", "comedy", "dance", "film", "literary", "books")),
    ("sports-rec", ("sports", "fitness", "trips-adventures", "outdoor", "running")),
    ("food-drink", ("food-drinks", "food", "drinks", "beer", "wine")),
    ("family", ("kids", "family")),
    ("education", ("workshops", "classes", "business", "education")),
    ("holiday", ("christmas", "christmas-lights", "halloween", "thanksgiving", "new-year", "holiday")),
]


def _ld_events(html: str) -> list[dict]:
    out: list[dict] = []
    for tag in HTMLParser(html).css('script[type="application/ld+json"]'):
        try:
            data = json.loads(tag.text() or "null")
        except (ValueError, TypeError):
            continue
        for node in (data if isinstance(data, list) else [data]):
            if isinstance(node, dict) and "Event" in str(node.get("@type", "")):
                out.append(node)
    return out


def embedded_events(html: str) -> dict[str, dict]:
    """event id -> the page's own event object."""
    dec = json.JSONDecoder()
    out: dict[str, dict] = {}
    for m in _EMBEDDED.finditer(html or ""):
        if m.group(1) in out:
            continue
        try:
            obj, _ = dec.raw_decode(html, m.start())
        except ValueError:
            continue
        if isinstance(obj, dict):
            out[m.group(1)] = obj
    return out


def parse_display(text: str) -> tuple[datetime | None, bool]:
    """("Fri Dec 11 2026 at 08:00 pm") -> (wall-clock datetime, has_time)."""
    m = _DISPLAY.match(text or "")
    if not m:
        return None, False
    try:
        day = datetime.strptime(f"{m['mon']} {m['day']} {m['year']}", "%b %d %Y")
    except ValueError:
        return None, False
    if not m["h"]:
        return day, False
    h = int(m["h"]) % 12 + (12 if m["ap"].lower() == "pm" else 0)
    return day.replace(hour=h, minute=int(m["m"])), True


def short_description(text: str) -> str:
    """The organiser's text; a copy AllEvents cut at 255 characters ends at
    the last sentence or word break with an ellipsis, never mid-word."""
    text = clean_text(HTMLParser(text or "").text(separator=" ")) if text else ""
    if len(text) < SHORT_DESC_MAX - 5:
        return text
    cut = max(text.rfind(". "), text.rfind("! "), text.rfind("? "))
    if cut >= 120:
        return text[:cut + 1] + " …"
    return text[:text.rfind(" ")].rstrip(",;:-") + " …"


def ae_category(tags) -> str:
    tags = {str(t).lower() for t in (tags or [])}
    for cat, keys in _AE_CATS:
        if tags & set(keys):
            return cat
    return "community"


def _event_id(url: str) -> str:
    m = _ID.search(url or "")
    return m.group(1) if m else ""


def _place(node: dict) -> tuple[str, str, str]:
    loc = node.get("location")
    if isinstance(loc, list):
        loc = loc[0] if loc else None
    if not isinstance(loc, dict):
        return clean_text(str(loc or "")), "", ""
    venue = clean_text(loc.get("name", ""))
    addr = loc.get("address")
    if isinstance(addr, dict):
        street = clean_text(addr.get("streetAddress", ""))
        city = clean_text(addr.get("addressLocality", ""))
        return venue, street, city
    return venue, clean_text(str(addr or "")), ""


class AllEventsAdapter:
    name = "allevents"

    def scrape(self, source: Source) -> AdapterResult:
        base = source.url.rstrip("/")
        if not base.endswith("/all"):
            base = base + "/all"

        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        horizon = today + timedelta(days=HORIZON_DAYS)
        seen: set[str] = set()
        events: list[Event] = []

        for page in range(1, MAX_PAGES + 1):
            html = fetch.get_text(base, params={"page": page} if page > 1 else None)
            if not html:
                break
            nodes = _ld_events(html)
            if not nodes:
                break
            emb = embedded_events(html)
            fresh = 0
            for node in nodes:
                url = clean_text(node.get("url") or "")
                if url in seen:
                    continue
                seen.add(url)
                fresh += 1
                start = parse_dt(node.get("startDate"))
                if not start:
                    continue
                start = start.replace(tzinfo=None)
                if not (today - timedelta(days=1) <= start <= horizon):
                    continue
                venue, addr, city = _place(node)
                title = clean_text(node.get("name") or "")
                desc = clean_text(HTMLParser(node.get("description") or "").text())
                end = parse_dt(node.get("endDate")) if node.get("endDate") else None
                all_day = True
                obj = emb.get(_event_id(url)) or {}
                if obj:
                    sd = short_description(obj.get("short_description") or "")
                    if len(sd) > len(desc):
                        desc = sd
                    when, timed = parse_display(obj.get("start_time_display") or "")
                    # trust the time only on the listing's own day
                    if when and timed and when.date() == start.date():
                        start, all_day, end = when, False, None
                        until, until_timed = parse_display(obj.get("end_time_display") or "")
                        if until and until_timed and until > start:
                            end = until
                img = node.get("image")
                if isinstance(img, list):
                    img = img[0] if img else ""
                events.append(Event(
                    source_id="",
                    title=title,
                    start=start,
                    end=end,
                    all_day=all_day,
                    venue=venue,
                    address=", ".join(p for p in (addr, city) if p),
                    city=city,
                    url=url,
                    description=desc,
                    image=clean_text(str(img or "")),
                    category=infer_category(title, desc, ae_category(obj.get("categories")), venue),
                ))
            if fresh == 0:
                break

        events = tag_from_source(events, source)
        timed = sum(1 for e in events if not e.all_day)
        described = sum(1 for e in events if e.description)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} events ({timed} timed, {described} with descriptions)")
