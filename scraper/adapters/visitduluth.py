"""Visit Duluth's own events API (custom WordPress theme, since ~2026-12-02).

The site dropped The Events Calendar (Tribe REST 404s) for a theme widget
backed by two public JSON endpoints. Both return rendered HTML:

    GET /wp-json/visit/v1/events?pg=N        -> {html, total, page, pages, count}
        12 event cards a page, one card per event, soonest first. A card has
        <time datetime="YYYY-MM-DD[THH:MM]">, a time text ("9:00 am – 1:00 pm",
        "2:00 – 4:30 pm", "All day"), title + link, venue, price, and a meta
        line: "Through Sat, Dec 26" for a span, "+ 12 more dates" for a series.
        A span that already started shows today's date.
    GET /wp-json/visit/v1/calendar?month=YYYY-MM -> {html, month, count}
        a month grid listing every date of every event, linked as
        /event/<slug>/<YYYY-MM-DD>/, with that date's time text. Spans repeat
        on every day, so only series ("+ N more dates") are read from here.

Detail pages (/event/<slug>/) carry schema.org Event JSON-LD with the
description, street address and city. It has the first date only, so dates
come from the API. One detail fetch per event (~145, ~5 min at the 2 s crawl
delay). Spans longer than 6 days with daily hours ("GLOW, 5–9 pm") become
one all-day span with the hours in the description, never a weeks-long timed
bar. Pin-only (`platform: visitduluth`).
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta
from html import unescape

from selectolax.parser import HTMLParser

from models import Event, clean_text
from registry import Source
from adapters.base import AdapterResult, tag_from_source
from adapters.jsonld import _walk, _location, _price, _text
import fetch

BASE = "https://visitduluth.com"
LIST_API = BASE + "/wp-json/visit/v1/events?pg={pg}"
CAL_API = BASE + "/wp-json/visit/v1/calendar?month={month}"
HORIZON_DAYS = 200
MAX_PAGES = 40
LONG_SPAN_DAYS = 6

_CLOCK = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\.?|(\d{1,2})(?::(\d{2}))?|\b(noon)\b", re.I)
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_time_range(text: str) -> tuple[time | None, time | None]:
    """"9:00 am – 1:00 pm", "2:00 – 4:30 pm" (start takes the end's am/pm),
    "7:00 pm", "All day" -> (start, end); None for no clock time."""
    text = (text or "").strip()
    if not text or "all day" in text.lower():
        return None, None
    parts = []
    for m in _CLOCK.finditer(text):
        if m.group(6):
            parts.append((12, 0, "p"))
        elif m.group(1):
            parts.append((int(m.group(1)), int(m.group(2) or 0), m.group(3).lower()))
        else:
            parts.append((int(m.group(4)), int(m.group(5) or 0), None))
    parts = [p for p in parts if 1 <= p[0] <= 12 and p[1] < 60][:2]
    if not parts:
        return None, None

    def to_time(h, mi, ap):
        h = h % 12 + (12 if ap == "p" else 0)
        return time(h, mi)

    if len(parts) == 1:
        h, mi, ap = parts[0]
        return (to_time(h, mi, ap), None) if ap else (None, None)
    (h1, m1, a1), (h2, m2, a2) = parts
    if not a2:
        return None, None
    end = to_time(h2, m2, a2)
    start = to_time(h1, m1, a1 or a2)
    if not a1 and start > end:          # "11:00 – 1:00 pm" is 11 am
        start = to_time(h1, m1, "a")
    if start == time(0, 0):
        return None, None               # "12:00 am – 4:00 pm": no start given (expos)
    return start, (end if end > start else None)


def parse_through(text: str, ref: date) -> date | None:
    """"Through Mon, Jan 25, 2027" / "Through Sat, Dec 26" -> date (a missing
    year is the first one that isn't before `ref`)."""
    m = re.search(r"through\s+(?:\w+,\s*)?([a-z]{3})[a-z]*\.?\s+(\d{1,2})(?:,\s*(\d{4}))?", text or "", re.I)
    if not m or m.group(1).lower() not in _MONTHS:
        return None
    mon, day = _MONTHS[m.group(1).lower()], int(m.group(2))
    try:
        if m.group(3):
            return date(int(m.group(3)), mon, day)
        d = date(ref.year, mon, day)
        return d if d >= ref else date(ref.year + 1, mon, day)
    except ValueError:
        return None


def _base(url: str) -> str:
    """/event/<slug>/2026-12-12/ -> /event/<slug>/"""
    return re.sub(r"\d{4}-\d{2}-\d{2}/?$", "", url or "")


def parse_cards(html: str) -> list[dict]:
    cards = []
    for art in HTMLParser(html or "").css("article.event-card"):
        link = art.css_first(".event-card__title a")
        when = art.css_first(".event-card__when time")
        if not link or not when:
            continue
        stamp = when.attributes.get("datetime") or ""
        try:
            day = date.fromisoformat(stamp[:10])
        except ValueError:
            continue
        tnode = art.css_first(".event-card__time")
        ttext = tnode.text(strip=True) if tnode else ""
        start_t, end_t = parse_time_range(ttext)
        if len(stamp) >= 16 and stamp[11:16] != "00:00":   # exact; the text only adds the end
            start_t = time(int(stamp[11:13]), int(stamp[14:16]))
            if end_t and end_t <= start_t:
                end_t = None
        meta = [s.text(strip=True) for s in art.css(".event-card__meta span")]
        through = next((m for m in meta if m.lower().startswith("through")), "")
        more = next((m for m in meta if m.startswith("+")), "")
        price = next((m for m in meta if m and m not in (through, more)), "")
        venue = art.css_first(".event-card__venue")
        img = art.css_first(".event-card__media img")
        src = img.attributes.get("src", "") if img else ""
        cards.append({
            "url": link.attributes.get("href", ""),
            "title": unescape(link.text(strip=True)),
            "day": day, "start": start_t, "end": end_t,
            "venue": venue.text(strip=True) if venue else "",
            "through": parse_through(through, day) if through else None,
            "more": bool(more), "price": price,
            "image": "" if "listings-fallback" in src else src,
            "hours": ttext if start_t else "",
        })
    return cards


def parse_calendar(html: str) -> dict[str, list[tuple[date, time | None, time | None]]]:
    """base event URL -> [(date, start, end)] for every date in the month grid."""
    out: dict[str, list] = {}
    for a in HTMLParser(html or "").css(".events-calendar__events a"):
        href = a.attributes.get("href", "")
        m = re.search(r"/(\d{4}-\d{2}-\d{2})/?$", href)
        if not m:
            continue
        tnode = a.css_first(".events-calendar__time")
        start, end = parse_time_range(tnode.text(strip=True) if tnode else "")
        occ = (date.fromisoformat(m.group(1)), start, end)
        lst = out.setdefault(_base(href), [])
        if occ not in lst:
            lst.append(occ)
    return out


def parse_detail(html: str) -> dict:
    """description / venue / address / city / price from a detail page's JSON-LD."""
    for node in HTMLParser(html or "").css('script[type="application/ld+json"]'):
        try:
            data = json.loads(node.text())
        except ValueError:
            continue
        for ev in _walk(data):
            venue, address, city = _location(ev)
            return {"description": _text(ev.get("description")), "venue": venue,
                    "address": address, "city": city, "price": _price(ev)}
    return {}


def _at(d: date, t: time | None) -> datetime:
    return datetime.combine(d, t or time.min)


def build_events(cards: list[dict], calendar: dict, details: dict, today: date) -> list[Event]:
    events = []
    for c in cards:
        det = details.get(c["url"], {})
        base = dict(source_id="", title=c["title"], venue=det.get("venue") or c["venue"],
                    address=det.get("address", ""), city=det.get("city", ""), url=c["url"],
                    description=det.get("description", ""), price=c["price"] or det.get("price", ""),
                    image=c["image"])
        if c["through"] and c["through"] > c["day"]:
            span_days = (c["through"] - c["day"]).days
            if c["start"] and span_days <= LONG_SPAN_DAYS:
                # a festival weekend: first day's start to last day's end
                end = _at(c["through"], c["end"]) if c["end"] else _at(c["through"], time(23, 59, 59))
                events.append(Event(start=_at(c["day"], c["start"]), end=end, **base))
            else:
                if c["start"] and c["hours"]:
                    base["description"] = f"Hours: {c['hours']}. {base['description']}".strip()
                events.append(Event(start=_at(c["day"], None), end=_at(c["through"], time(23, 59, 59)),
                                    all_day=True, **base))
            continue
        occs = calendar.get(c["url"]) if c["more"] else None
        if not occs:
            occs = [(c["day"], c["start"], c["end"])]
        for d, s, e in sorted(occs, key=lambda o: (o[0], o[1] or time.min)):
            if d < today - timedelta(days=1):
                continue
            events.append(Event(start=_at(d, s), end=_at(d, e) if s and e else None,
                                all_day=s is None, **base))
    return events


def _json(url: str) -> dict | None:
    r = fetch.get(url, headers={"Accept": "application/json"})
    if r is None:
        return None
    try:
        return r.json()
    except ValueError:
        return None


class VisitDuluthAdapter:
    name = "visitduluth"

    def scrape(self, source: Source) -> AdapterResult:
        today = date.today()
        cards, pages = [], 1
        pg = 1
        while pg <= min(pages, MAX_PAGES):
            data = _json(LIST_API.format(pg=pg))
            if not data:
                break
            pages = int(data.get("pages") or 1)
            cards.extend(parse_cards(data.get("html", "")))
            pg += 1
        horizon = today + timedelta(days=HORIZON_DAYS)
        cards = [c for c in cards if c["day"] <= horizon]
        if not cards:
            return AdapterResult(self.name, ok=False, detail="events API returned no cards")

        calendar: dict = {}
        if any(c["more"] for c in cards):
            month = today.replace(day=1)
            while month <= horizon:
                data = _json(CAL_API.format(month=month.strftime("%Y-%m")))
                for url, occs in parse_calendar((data or {}).get("html", "")).items():
                    calendar.setdefault(url, []).extend(o for o in occs if o not in calendar.get(url, []))
                month = (month + timedelta(days=32)).replace(day=1)

        details = {}
        for url in dict.fromkeys(c["url"] for c in cards):
            html = fetch.get_text(url)
            if html:
                details[url] = parse_detail(html)

        events = [e for e in build_events(cards, calendar, details, today) if _at(today, None) - timedelta(days=1) <= e.start]
        events = tag_from_source(events, source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(cards)} events → {len(events)} dates "
                                    f"({len(details)} detail pages)")
