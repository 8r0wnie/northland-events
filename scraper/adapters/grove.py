"""Grove (NPR's Brightspot CMS) community calendars: public radio stations.

The North 103.3 (WDSE) and KAXE run their sites on Grove, whose
`/community-calendar` is a server-rendered list, 10 per page, `?p=N`
("1 of 15"). It has no feed, no JSON-LD and no RSS. Each list item is one
occurrence (a daily run lists once per day; collapse.py merges those):

    <li class="EventSearchResultsModule-results-item"> <ps-promo class="PromoEvent">
      <a class="PromoEvent-link-link" href=".../community-calendar/event/<slug>-<dd-mm-yyyy-hh-mm-ss>">
        <p class="PromoEvent-date-date">Dec 10 <span class="PromoEvent-date-day">Thursday</span></p>
      <h3 class="PromoEvent-title"><a>Title</a></h3>
      <div class="PromoEvent-venue">Johnson Heritage Post Art Gallery</div>
      <div class="PromoEvent-price">Free</div>
      <div class="PromoEvent-time">05:00 PM - 08:00 PM, every day through Dec 27, 2026.</div>
          (or, for a weekly schedule: "Every 4 weeks through ...<br>Thursday: 10:00 AM - 04:00 PM<br>...")
      <div class="PromoEvent-description">...</div>

The list date has no year: it's this year unless that is more than 60 days
past, then next year. A date the time text spells out ("... on Sat, 12 Feb
2022": KAXE still lists that trip) wins, and a listing dated after its own
"through <date>" is stale and skipped. The list has no city, so each distinct event page is
read once (capped at MAX_DETAILS) for its `VenueInformation` street, city,
state and ZIP and the full description; venues outside the DMA are dropped.
The slug's trailing timestamp is when the listing was created, not the event.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

from selectolax.parser import HTMLParser

from models import Event, clean_description, clean_text
from registry import Source
from adapters.base import AdapterResult, in_dma, state_code, tag_from_source
import fetch

MAX_PAGES = 25
MAX_DETAILS = 80
PAST_GRACE_DAYS = 60
_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_RANGE = re.compile(r"(\d{1,2}):(\d\d)\s*([AP])\.?M\.?(?:\s*[-–]\s*(\d{1,2}):(\d\d)\s*([AP])\.?M\.?)?", re.I)
_DAY_LINE = re.compile(r"^\s*(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\s*:\s*(.+)$", re.I)
_PAGES = re.compile(r"(\d+)\s+of\s+(\d+)\s*</div>")


def _t(h: str, m: str, ap: str) -> time:
    return time(int(h) % 12 + (12 if ap.upper() == "P" else 0), int(m))


def listing_date(text: str, today: date) -> date | None:
    """'Dec 10' -> the next such date (this year unless long past)."""
    m = re.match(r"\s*([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})\b", text or "")
    if not m or m[1].lower() not in _MONTHS:
        return None
    mon, day = _MONTHS[m[1].lower()], int(m[2])
    for year in (today.year, today.year + 1):
        try:
            d = date(year, mon, day)
        except ValueError:      # Feb 29 in a common year
            continue
        if d >= today - timedelta(days=PAST_GRACE_DAYS):
            return d
    return None


_ON_DATE = re.compile(r"\bon\s+[A-Za-z]{3},?\s+(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s+(\d{4})")
_THROUGH = re.compile(r"\bthrough\s+([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})")


def text_dates(text: str) -> tuple[date | None, date | None]:
    """Dates the time text spells out with a year: a one-off's own date
    ("01:00 AM - 01:05 AM on Sat, 12 Feb 2022") and a run's last day
    ("every day through Dec 27, 2026")."""
    def _d(y, mon, d):
        try:
            return date(int(y), _MONTHS[mon.lower()], int(d))
        except (KeyError, ValueError):
            return None
    on = _ON_DATE.search(text or "")
    thru = _THROUGH.search(text or "")
    return (_d(on[3], on[2], on[1]) if on else None,
            _d(thru[3], thru[1], thru[2]) if thru else None)


def times_for(text: str, weekday: str = "") -> tuple[time | None, time | None]:
    """Start/end clock times from the item's time text. A weekly schedule
    ("Thursday: 10:00 AM - 04:00 PM" lines) uses the listed day's line."""
    lines = [ln.strip() for ln in (text or "").split("\n") if ln.strip()]
    pick = None
    for ln in lines:
        dm = _DAY_LINE.match(ln)
        if dm and weekday and dm[1].lower() == weekday.strip().lower():
            pick = dm[2]
            break
    if pick is None:
        pick = next((ln for ln in lines if not _DAY_LINE.match(ln) and _RANGE.search(ln)), None)
    if pick is None:
        return None, None
    m = _RANGE.search(pick)
    if not m:
        return None, None
    start = _t(m[1], m[2], m[3])
    end = _t(m[4], m[5], m[6]) if m[4] else None
    return start, (end if end and end > start else None)


def _text_with_breaks(node) -> str:
    if node is None:
        return ""
    raw = re.sub(r"<br\s*/?>", "\n", node.html or "", flags=re.I)
    return "\n".join(clean_text(x) for x in HTMLParser(raw).text(separator=" ").split("\n"))


def parse_list(html: str, today: date) -> tuple[list[dict], int]:
    """List items on one page, and the page count ('1 of 15' -> 15)."""
    tree = HTMLParser(html)
    items = []
    for li in tree.css("li.EventSearchResultsModule-results-item"):
        link = li.css_first("a.PromoEvent-link-link") or li.css_first(".PromoEvent-title a")
        title = li.css_first(".PromoEvent-title")
        dnode = li.css_first(".PromoEvent-date-date")
        if not (link and title and dnode):
            continue
        day = li.css_first(".PromoEvent-date-day")
        d = listing_date(dnode.text(deep=False), today)
        if not d:
            continue
        def _txt(sel):
            n = li.css_first(sel)
            return clean_text(n.text(separator=" ")) if n else ""
        desc = li.css_first(".PromoEvent-description")
        items.append({
            "url": link.attributes.get("href") or "",
            "title": clean_text(title.text(separator=" ")),
            "date": d,
            "weekday": clean_text(day.text()) if day else "",
            "venue": _txt(".PromoEvent-venue"),
            "price": _txt(".PromoEvent-price"),
            "time": _text_with_breaks(li.css_first(".PromoEvent-time")),
            "description": desc.html if desc else "",
        })
    m = _PAGES.search(html)
    return items, (int(m[2]) if m else 1)


def parse_detail(html: str) -> dict:
    tree = HTMLParser(html)

    def _txt(sel):
        n = tree.css_first(sel)
        return clean_text(n.text(separator=" ")) if n else ""
    desc = tree.css_first(".EventPage-description")
    return {
        "address": _txt(".VenueInformation-address-streetAddress"),
        "city": _txt(".VenueInformation-address-city"),
        "state": state_code(_txt(".VenueInformation-address-state")),
        "zip": _txt(".VenueInformation-address-zip"),
        "description": desc.html if desc else "",
    }


class GroveAdapter:
    name = "grove"

    def scrape(self, source: Source) -> AdapterResult:
        base = (source.events_url or source.url).split("?")[0]
        today = date.today()
        items: list[dict] = []
        pages = 1
        n = 1
        while n <= min(pages, MAX_PAGES):
            r = fetch.get(base if n == 1 else f"{base}?p={n}")
            if r is None:
                break
            batch, pages = parse_list(r.text, today)
            if not batch:
                break
            items.extend(batch)
            n += 1
        details: dict[str, dict] = {}
        for url in dict.fromkeys(i["url"] for i in items if i["url"]):
            if len(details) >= MAX_DETAILS:
                break
            r = fetch.get(url)
            details[url] = parse_detail(r.text) if r is not None else {}
        events: list[Event] = []
        dropped = stale = 0
        for it in items:
            det = details.get(it["url"]) or {}
            if not in_dma(det.get("city", ""), det.get("state", ""), det.get("zip", "")):
                dropped += 1
                continue
            on, thru = text_dates(it["time"])
            day = on or it["date"]
            if thru and day > thru:
                stale += 1      # Grove keeps listing some runs after their last day
                continue
            st, et = times_for(it["time"], it["weekday"])
            start = datetime.combine(day, st or time.min)
            events.append(Event(
                source_id="", title=it["title"], start=start,
                end=datetime.combine(day, et) if et else None,
                all_day=st is None,
                venue=it["venue"], address=det.get("address", ""),
                city=det.get("city", ""), state=det.get("state", ""),
                url=it["url"] or source.url,
                description=clean_description(det.get("description") or it["description"], it["title"]),
                price=it["price"], category="other",
            ))
        events = tag_from_source(events, source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} events ({len(items)} listings on {n - 1} pages, "
                                    f"{len(details)} detail pages, {dropped} outside the DMA, "
                                    f"{stale} past their run)")
