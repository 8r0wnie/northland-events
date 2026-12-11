"""Event pages laid out as headings: a date heading, then title heading(s), then
paragraphs (page builders such as Elementor, where there's no calendar plugin).

    <h3>Saturday, January 23</h3>
    <h4>A Closer Look Series: Weasels!</h4>
    <p><em>10:00- 11:30 am</em></p><p>Meeting in the Lois King Education Center…</p>
    <p>Our Closer Look Series continues…</p>
    <h4>A Closer Look Series: Bobcat and Lynx!</h4>     <- same date
    <p><em>1:30- 3:00 pm</em></p>…

- A heading whose text is a date ("Saturday, January 23", year optional and
  inferred like `posts`) starts a day; a non-date heading at the date's level
  or above ends it.
- A deeper heading under a day is an event title; the paragraphs after it are
  its details. The first am/pm time (or range) in them is the time
  (`dailyglobe.find_time`); none → all-day.
- Lines naming the time, "Activity Rating", or "Register here" stay out of
  the description.
- Place: the source's area (tag_from_source). Not text-read (`inferred` stays
  false): the page states each date and title outright.
Pin-only. First user: Friends of Sax-Zim Bog (2026-12-11).
"""
from __future__ import annotations

import re
from datetime import date, datetime

from selectolax.parser import HTMLParser

import fetch
from adapters.base import AdapterResult, tag_from_source
from adapters.dailyglobe import find_time
from adapters.posts import find_dates
from models import Event, clean_description, clean_text
from registry import Source

_HEAD = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_SKIP_LINE = re.compile(r"^(activity rating|register( here)?\b|click here|buy tickets)", re.I)


def _date_heading(text: str, ref: date):
    """(start, end) when the heading is just a date, else None."""
    if len(text) > 60:
        return None
    found = find_dates(text, ref)
    if not found:
        return None
    start, end, s, e = found[0]
    rest = (text[:s] + text[e:]).strip(" ,.-–—:")
    return (start, end) if len(rest) <= 3 else None


def parse(html: str, ref: date) -> list[dict]:
    """[{title, day, end_day, start, end, description}] from a heading-laid-out page."""
    body = HTMLParser(html).body
    if body is None:
        return []
    items: list[dict] = []
    day = None            # (start, end) of the current date heading
    day_level = 0
    cur = None
    for node in body.traverse():
        tag = node.tag
        if tag in _HEAD:
            text = clean_text(node.text(separator=" "))
            if not text:
                continue
            level = _HEAD[tag]
            d = _date_heading(text, ref)
            if d:
                day, day_level, cur = d, level, None
                continue
            if day and level > day_level:
                cur = {"title": text, "day": day[0], "end_day": day[1], "lines": []}
                items.append(cur)
            else:
                day, cur = None, None
        elif tag in ("p", "li") and cur is not None:
            text = clean_text(node.text(separator=" "))
            if text:
                cur["lines"].append(text)
    out = []
    for it in items:
        st = et = None
        desc = []
        for line in it["lines"]:
            if st is None:
                t0, t1, s, e = find_time(line)
                # the time opens the line, or follows a short label ("Program- 4:00")
                if t0 is not None and (s <= 3 or (s <= 16 and not re.search(r"\d", line[:s]))):
                    st, et = t0, t1
                    rest = line[e:].strip(" -–,.")
                    if rest:
                        desc.append(rest)
                    continue
            if not _SKIP_LINE.match(line):
                desc.append(line)
        out.append({"title": it["title"], "day": it["day"], "end_day": it["end_day"],
                    "start": st, "end": et, "description": "\n".join(desc)})
    return out


class DateHeadAdapter:
    name = "datehead"

    def scrape(self, source: Source) -> AdapterResult:
        url = source.events_url or source.url
        html = fetch.get_text(url)
        if not html:
            return AdapterResult(self.name, detail="page unreachable")
        today = date.today()
        events = []
        for it in parse(html, today):
            if it["day"] < today:
                continue
            timed = it["start"] is not None
            start = datetime.combine(it["day"], it["start"] or datetime.min.time())
            end = None
            if timed and it["end"]:
                end = datetime.combine(it["day"], it["end"])
            elif it["end_day"] and it["end_day"] != it["day"]:
                end = datetime.combine(it["end_day"], datetime.min.time())
            events.append(Event(source_id="", title=it["title"], start=start, end=end,
                                all_day=not timed, url=url,
                                description=clean_description(it["description"], it["title"])))
        events = tag_from_source(events, source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} upcoming events")
