"""Minnesota Historical Society historic sites (mnhs.org, HubSpot).

The site's calendar fills itself from a public list endpoint:

    GET https://www.mnhs.org/event-collection-data
        ?startDate=<epoch ms>&historicsites=<site name>&limit=200&offset=0
    -> HTML; each showing is
       <div class="eventrow" title="Winter Sleigh Rides" data-date="December 20, 2026"
            data-times="10:30:00"> … <div class="eventbtn"><p>Free with admission</p></div>
            … <a href="/events/62001995173">

`events_url` is the calendar link for one site, e.g.
https://www.mnhs.org/calendar?historicsites=Forest%20History%20Center; the
adapter reads the site name from it and makes one request (limit 200, more
than a site lists). Without `limit` the endpoint returns no rows.
Each row is one showing with a start time and no end; several showings a day
collapse into one entry with `times` (collapse.py). Venue = the site name.
No descriptions (one detail page per showing would be ~60 requests).
robots.txt allows everything here. Pin-only. Added 2026-12-11: the Explore
Minnesota listings we couldn't reach came from these sites.
"""
from __future__ import annotations

import time as _time
from datetime import date, datetime
from urllib.parse import parse_qs, urlparse

from selectolax.parser import HTMLParser

import fetch
from adapters.base import AdapterResult, tag_from_source
from models import Event, clean_text
from registry import Source

API = "https://www.mnhs.org/event-collection-data"
BASE = "https://www.mnhs.org"


def site_of(url: str) -> str:
    q = parse_qs(urlparse(url).query)
    return (q.get("historicsites") or [""])[0]


def parse(html: str, site: str) -> list[dict]:
    out = []
    for n in HTMLParser(html).css("div.eventrow"):
        a = n.attributes
        title = clean_text(a.get("title") or "")
        try:
            day = datetime.strptime((a.get("data-date") or "").strip(), "%B %d, %Y").date()
        except ValueError:
            continue
        t = (a.get("data-times") or "").split(",")[0].strip()
        try:
            start = datetime.combine(day, datetime.strptime(t, "%H:%M:%S").time()) if t else None
        except ValueError:
            start = None
        btn = n.css_first(".eventbtn")
        price = clean_text(btn.text()) if btn else ""
        link = n.css_first("a")
        href = (link.attributes.get("href") or "") if link else ""
        out.append({"title": title, "day": day, "start": start, "site": site,
                    "price": price if price.lower().startswith("free") else "",
                    "url": BASE + href if href.startswith("/") else href})
    return out


class MnhsAdapter:
    name = "mnhs"

    def scrape(self, source: Source) -> AdapterResult:
        site = site_of(source.events_url)
        if not site:
            return AdapterResult(self.name, detail="events_url names no historicsites=")
        html = fetch.get_text(API, params={"startDate": int(_time.time()) * 1000,
                                           "historicsites": site, "limit": 200, "offset": 0})
        if not html:
            return AdapterResult(self.name, detail="list unreachable")
        today = date.today()
        events = []
        for r in parse(html, site):
            if not r["title"] or r["day"] < today:
                continue
            events.append(Event(
                source_id="", title=r["title"],
                start=r["start"] or datetime.combine(r["day"], datetime.min.time()),
                all_day=r["start"] is None, venue=site, price=r["price"], url=r["url"]))
        events = tag_from_source(events, source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} showings at {site}")
