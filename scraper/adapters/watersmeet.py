"""Watersmeet Township School's home-made PHP month calendar (one site,
pin-only `platform: watersmeet`).

watersmeetschool.org/calendar.php?cmonth=<m>&cyear=<y> draws a month grid:
each day cell holds `<p class="calendar-day">N</p>` followed by one
`<p class="calendar-text">` per entry, written as a sentence:
"Varsity boys b-ball game at home vs. Chassell. Game starts at 4:30pm."
This month and the next MONTHS_AHEAD are read. The first sentence is the
title, the whole text the description, and the time comes from the text.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from models import Event, clean_text
from registry import Source
from adapters.base import AdapterResult, tag_from_source
from adapters.posts import find_time
import fetch

MONTHS_AHEAD = 5
_CELL = re.compile(r'<p class="calendar-day">\s*(\d{1,2})\s*</p>(.*?)(?=<p class="calendar-day">|</table>\s*</td>\s*</tr>\s*</table>|$)',
                   re.S)
_TEXT = re.compile(r'<p class="calendar-text">(.*?)</p>', re.S)
_FIRST_SENTENCE = re.compile(r"^(.+?[a-z0-9)])(?<!\bvs)(?<!\bSt)\.(?:\s|$)")   # "vs. Chassell" isn't a sentence end


def parse_month(html: str, year: int, month: int, page_url: str) -> list[Event]:
    out = []
    for day, body in _CELL.findall(html or ""):
        for raw in _TEXT.findall(body):
            text = clean_text(re.sub(r"<[^>]+>", " ", raw))
            if not text:
                continue
            m = _FIRST_SENTENCE.match(text)
            title = (m.group(1) if m else text)[:120].strip()
            try:
                d = date(year, month, int(day))
            except ValueError:
                continue
            t = find_time(text)
            start = datetime(d.year, d.month, d.day, *(t or (0, 0)))
            out.append(Event(source_id="", title=title, start=start, all_day=t is None,
                             description=text, url=page_url))
    return out


class WatersmeetAdapter:
    name = "watersmeet"

    def scrape(self, source: Source) -> AdapterResult:
        base = source.target.split("?")[0]
        today = date.today()
        events: list[Event] = []
        y, m = today.year, today.month
        for _ in range(MONTHS_AHEAD + 1):
            url = f"{base}?cmonth={m}&cyear={y}"
            html = fetch.get_text(url)
            if html:
                events += parse_month(html, y, m, url)
            m += 1
            if m > 12:
                y, m = y + 1, 1
        events = tag_from_source(events, source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} events from {MONTHS_AHEAD + 1} months")
