"""GeoDirectory events (WordPress plugin) via its REST API.

Hometown Focus (Iron Range weekly) runs its reader-submitted event calendar on
GeoDirectory, which publishes every upcoming occurrence in one call:

    GET <site>/wp-json/geodir/v2/events?per_page=100&orderby=event_dates_asc&page=N
    -> [{title {raw, rendered "<title> - December 11, 2026"},
         start_datetime {raw "2026-12-11T15:30:00"}, end_datetime {raw},
         all_day "0"/"1", street, city, region "Minnesota", zip,
         content {raw}, link, featured_image {src}, post_category [...]}]
    headers: X-WP-Total, X-WP-TotalPages

`orderby` must be one of event_dates_asc, post_title_asc, post_date_desc or
distance (anything else is a 400). Each recurring date is its own item, and
the raw title has no date suffix. Times are local wall time with no offset.
The site answers fast repeat requests with HTTP 429, so the run is one call
per 100 events. `events_url` is the site's events page; the API sits at the
site root. The theme's placeholder image (logo-background) is skipped.
"""
from __future__ import annotations

from urllib.parse import urlparse

from models import Event, clean_description, clean_text, parse_dt
from registry import Source
from adapters.base import AdapterResult, in_dma, state_code, tag_from_source
import fetch

PER_PAGE = 100
MAX_PAGES = 5


def _raw(v) -> str:
    return (v.get("raw") if isinstance(v, dict) else v) or ""


def to_event(x: dict) -> Event | None:
    start = parse_dt(_raw(x.get("start_datetime")) or _raw(x.get("start_date")))
    if not start:
        return None
    all_day = str(x.get("all_day")) == "1"
    end = parse_dt(_raw(x.get("end_datetime")))
    title = clean_text(_raw(x.get("title")))
    img = (x.get("featured_image") or {}).get("src") or ""
    return Event(
        source_id="", title=title, start=start,
        end=end if end and end > start else None, all_day=all_day,
        venue=clean_text(x.get("venue") or ""), address=clean_text(x.get("street") or ""),
        city=clean_text(x.get("city") or ""), state=state_code(x.get("region") or ""),
        url=x.get("link") or "",
        description=clean_description(_raw(x.get("content")), title),
        image="" if "logo-background" in img else img, category="other",
    )


class GeoDirAdapter:
    name = "geodir"

    def scrape(self, source: Source) -> AdapterResult:
        u = urlparse(source.events_url or source.url)
        api = f"{u.scheme}://{u.netloc}/wp-json/geodir/v2/events"
        rows: list[dict] = []
        for page in range(1, MAX_PAGES + 1):
            r = fetch.get(f"{api}?per_page={PER_PAGE}&orderby=event_dates_asc&page={page}",
                          headers={"Accept": "application/json"})
            try:
                batch = r.json() if r is not None else []
            except ValueError:
                break
            if not isinstance(batch, list):
                break
            rows.extend(batch)
            if page >= int((r.headers.get("x-wp-totalpages") or 1)):
                break
        events, dropped = [], 0
        for x in rows:
            ev = to_event(x)
            if ev is None:
                continue
            if not in_dma(ev.city, ev.state, str(x.get("zip") or "")):
                dropped += 1
                continue
            events.append(ev)
        events = tag_from_source(events, source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} events ({len(rows)} listings, {dropped} outside the DMA)")
