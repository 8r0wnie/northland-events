"""Lake Superior College (Duluth) calendar adapter.

lsc.edu/calendar/ is a custom calendar: one page holds every event from 2023
on as `<a class="LSCEvent">` links. Each link's `title` attribute is tooltip
HTML with the event title, a date line ("Tuesday, December 8, 2026 5 PM", no
time for all-day) and the event's audience tags. Only events tagged
"Community" are kept. The rest are student deadlines, transfer-centre
visits and staff training (about 1 in 6 events is tagged Community).
One page fetch per run.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from selectolax.parser import HTMLParser

from models import Event, clean_text
from registry import Source
from adapters.base import AdapterResult, tag_from_source
import fetch

PAGE = "https://www.lsc.edu/calendar/"
AUDIENCE = "Community"
_WHEN = re.compile(r"^\s*\w+,\s+(?P<date>\w+ \d{1,2}, \d{4})(?:\s+(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>[AP]M))?",
                   re.I)


def parse_when(text: str) -> tuple[datetime | None, bool]:
    """('Tuesday, December 8, 2026 5 PM') -> (2026-12-08 17:00, False);
    a date with no time is all-day."""
    m = _WHEN.match(text or "")
    if not m:
        return None, False
    try:
        day = datetime.strptime(m.group("date"), "%B %d, %Y")
    except ValueError:
        return None, False
    if not m.group("h"):
        return day, True
    h = int(m.group("h")) % 12 + (12 if m.group("ap").upper() == "PM" else 0)
    return day.replace(hour=h, minute=int(m.group("m") or 0)), False


def parse_page(html: str, base: str = PAGE) -> list[Event]:
    out: list[Event] = []
    seen: set[tuple] = set()
    for a in HTMLParser(html).css("a.LSCEvent"):
        tip = HTMLParser(a.attributes.get("title") or "")
        tags = [clean_text(t.text()) for t in tip.css(".lscCalendarTT_taxonomy")]
        if AUDIENCE not in tags:
            continue
        name = tip.css_first(".lscCalendarTT_title")
        when = tip.css_first(".lscCalendarTT_date")
        if not name or not when:
            continue
        start, all_day = parse_when(when.text())
        title = clean_text(name.text())
        if not start or not title:
            continue
        url = urljoin(base, a.attributes.get("href") or "")
        if (url, start) in seen:
            continue
        seen.add((url, start))
        out.append(Event(source_id="", title=title, start=start, all_day=all_day, url=url))
    return out


class LscAdapter:
    name = "lsc"

    def scrape(self, source: Source) -> AdapterResult:
        page = source.events_url or PAGE
        html = fetch.get_text(page)
        if not html or "LSCEvent" not in html:
            return AdapterResult(self.name, ok=False, detail="no LSC calendar on the page")
        now = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        events = [e for e in parse_page(html, page) if e.start >= now]
        events = tag_from_source(events, source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} upcoming community events")
