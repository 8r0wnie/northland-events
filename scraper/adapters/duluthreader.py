"""Duluth Reader (alt-weekly) events calendar.

duluthreader.com/events lists every upcoming event in date order, ~60 a page,
`?p=N` (about 5 pages reach four months out). Each is server-rendered HTML:

    <article class="result event" id="event_168388">
      <p class="category"><a href="/events/categories/100112-food-drink">Food & Drink</a></p>
      <p class="date"><b>Fri. Dec. 11</b> <i>11am-4pm</i></p>
      <h2 class="title"><a href="/events/2026/12/11/168388-christmas-tea-on-the-edna-g">...</a></h2>
      <p class="location_text">Edna G 2 Waterfront Dr., Two Harbors</p>
      <p class="cost">Cost: $50 donation ...</p>

The date in the URL is the first day of a run; the `<b>` date is the day
listed, which has no year (this year unless long past, as in grove.py).
A run (an exhibit) is listed once per day; collapse.py merges the copies.
Times: "7pm", "5-8pm", "noon-7pm", "8am-noon", "10-11:30am" (the start
borrows the end's am/pm, or the other one when it would fall after the end).
Location: "<venue> <street number ...>, <city>". robots.txt asks for
Crawl-delay: 10 (fetch honours it), so detail pages aren't read: no
descriptions, and a run is ~5 requests.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time
from urllib.parse import urljoin

from selectolax.parser import HTMLParser

from models import Event, clean_text
from registry import Source
from adapters.base import AdapterResult, in_dma, tag_from_source
from adapters.grove import listing_date
import fetch

MAX_PAGES = 12
_ONE = r"(\d{1,2})(?::([0-5]\d))?\s*([ap]m)?"
_RANGE = re.compile(_ONE + r"\s*(?:-|–|to)\s*" + _ONE, re.I)
_SINGLE = re.compile(_ONE, re.I)
_CATEGORY = {
    "music": "music", "food & drink": "food-drink", "recreation": "sports-rec",
    "sports": "sports-rec", "stage": "arts", "arts": "arts", "visual art": "arts",
    "words": "arts", "film": "arts", "kids": "family", "fundraiser": "community",
    "education": "education", "cultural": "community",
}


def _mins(h: str, m: str | None) -> int:
    return (int(h) % 12) * 60 + int(m or 0)


def _clock(h: str, m: str | None, ap: str) -> time:
    return time(int(h) % 12 + (12 if ap.lower() == "pm" else 0), int(m or 0))


def parse_times(text: str) -> tuple[time | None, time | None]:
    """'5-8pm' -> (17:00, 20:00); 'noon-7pm'; '7pm' -> (19:00, None)."""
    t = re.sub(r"\bnoon\b", "12pm", (text or "").lower())
    t = re.sub(r"\bmidnight\b", "12am", t)
    m = _RANGE.search(t)
    if m and m[6]:
        end = _clock(m[4], m[5], m[6])
        ap = m[3]
        if not ap:
            first, second = _mins(m[1], m[2]), _mins(m[4], m[5])
            ap = m[6] if first <= second else ("am" if m[6].lower() == "pm" else "pm")
        start = _clock(m[1], m[2], ap)
        return start, (end if end > start else None)
    m = _SINGLE.search(t)
    if m and m[3]:
        return _clock(m[1], m[2], m[3]), None
    return None, None


def parse_location(text: str) -> dict:
    """'Edna G 2 Waterfront Dr., Two Harbors' -> venue/address/city."""
    text = clean_text(text)
    city = ""
    if "," in text:
        text, city = (x.strip() for x in text.rsplit(",", 1))
    m = re.match(r"^(.*?)\s+(\d+[A-Za-z]?\s.*)$", text)
    venue, address = (m[1], m[2]) if m else (text, "")
    return {"venue": venue.strip(), "address": address.strip(), "city": city}


def parse_page(html: str, base: str, today: date) -> list[Event]:
    out = []
    for art in HTMLParser(html).css("article.result.event"):
        a = art.css_first("h2.title a")
        b = art.css_first("p.date b")
        if not (a and b):
            continue
        # "Fri. Dec. 11" -> drop the weekday
        d = listing_date(re.sub(r"^\s*[A-Za-z]{3}\.?\s+", "", b.text()), today)
        if not d:
            continue
        i = art.css_first("p.date i")
        st, et = parse_times(i.text() if i else "")
        loc = art.css_first("p.location_text")
        place = parse_location(loc.text() if loc else "")
        if not in_dma(place["city"]):
            continue
        cost = art.css_first("p.cost")
        cat = art.css_first("p.category a")
        title = clean_text(a.text())
        out.append(Event(
            source_id="", title=title,
            start=datetime.combine(d, st or time.min),
            end=datetime.combine(d, et) if et else None, all_day=st is None,
            venue=place["venue"], address=place["address"], city=place["city"],
            url=urljoin(base, a.attributes.get("href") or ""),
            price=re.sub(r"^Cost:\s*", "", clean_text(cost.text())) if cost else "",
            category=_CATEGORY.get(clean_text(cat.text()).lower(), "other") if cat else "other",
        ))
    return out


class DuluthReaderAdapter:
    name = "duluthreader"

    def scrape(self, source: Source) -> AdapterResult:
        base = (source.events_url or "https://duluthreader.com/events").split("?")[0]
        today = date.today()
        events: list[Event] = []
        pages = 0
        for n in range(1, MAX_PAGES + 1):
            r = fetch.get(base if n == 1 else f"{base}?p={n}")
            if r is None:
                break
            batch = parse_page(r.text, base, today)
            pages = n
            if not batch and "result event" not in r.text:
                break
            events.extend(batch)
        events = tag_from_source(events, source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} events from {pages} pages")
