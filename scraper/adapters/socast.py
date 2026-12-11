"""SoCast station event calendars (Midwest Communications radio sites).

Midwest Communications' stations (KQ95, My 95.7, KDAL/Northland News Radio,
Kat Country, Duke Country, 98X Rocks, ...) run SoCast WordPress sites whose
/events/ page draws an `EventCalendar` widget. It loads a public JSON list:

    GET https://<station>/ajax/eventCalendar?id=all&range=current&offset=0
        &limit=100&timezone=America/Chicago&accountID=<n>
    -> {"range": "current", "events": [{id, title, start_time (epoch s),
        end_time, single_day "True"/"False", venue "DECC, Harbor Drive, Duluth,
        MN, USA", url, description (HTML), img "<img src=...>"}]}

The account id is the second argument of `new EventCalendar(...)` in the page.
Stations in one market share most entries (the same promoted concerts), so
every station of a market is ONE source, `events_url:
socast:<host>=<account>,<host>=<account>,...`, deduplicated by event id.
Separate sources would count the same listing as independent corroboration.
The feeds also promote Twin Cities and Northwoods shows; venues outside the
DMA are dropped. An empty venue is kept (the station is local).
"""
from __future__ import annotations

import re

from models import Event, clean_description, clean_text, from_epoch
from registry import Source
from adapters.base import AdapterResult, in_dma, state_code, tag_from_source
import fetch

API = ("https://{host}/ajax/eventCalendar?id=all&range=current&offset={off}&limit={lim}"
       "&timezone=America%2FChicago&accountID={acc}")
LIMIT = 100
MAX_PAGES = 5


def stations(source: Source) -> list[tuple[str, str]]:
    ev = source.events_url or ""
    if not ev.lower().startswith("socast:"):
        return []
    out = []
    for part in ev.split(":", 1)[1].split(","):
        host, _, acc = part.strip().partition("=")
        if host and acc.strip().isdigit():
            out.append((host.strip(), acc.strip()))
    return out


def parse_venue(text: str) -> dict:
    """'DECC, Harbor Drive, Duluth, MN, USA' -> name/address/city/state.
    Google Places style: name, street..., city, state, country."""
    parts = [p.strip() for p in clean_text(text).split(",") if p.strip()]
    if parts and parts[-1].upper() in ("USA", "US", "UNITED STATES"):
        parts = parts[:-1]
    state = ""
    if parts:
        m = re.match(r"^([A-Za-z]{2}|Minnesota|Wisconsin|Michigan)(?:\s+(\d{5}))?$", parts[-1])
        if m:
            state = state_code(m[1])
            parts = parts[:-1]
    if not parts:
        return {"venue": "", "address": "", "city": "", "state": state}
    city = parts[-1] if len(parts) >= 2 else ""
    return {"venue": parts[0], "address": ", ".join(parts[1:-1]) if len(parts) > 2 else "",
            "city": city, "state": state}


def to_event(e: dict) -> Event | None:
    try:
        start = from_epoch(int(e.get("start_time")))
    except (TypeError, ValueError):
        return None
    try:
        end = from_epoch(int(e.get("end_time"))) if e.get("end_time") else None
    except (TypeError, ValueError):
        end = None
    v = parse_venue(e.get("venue") or "")
    img = re.search(r"src=['\"]([^'\"]+)", e.get("img") or "")
    title = clean_text(e.get("title") or "")
    return Event(
        source_id="", title=title, start=start,
        end=end if end and end > start else None,
        venue=v["venue"], address=v["address"], city=v["city"], state=v["state"],
        url=e.get("url") or "",
        description=clean_description(e.get("description") or "", title),
        image=img[1] if img else "", category="other",
    )


class SocastAdapter:
    name = "socast"

    def scrape(self, source: Source) -> AdapterResult:
        sts = stations(source)
        if not sts:
            return AdapterResult(self.name, detail="no stations (events_url: socast:<host>=<account>,...)")
        rows: dict[str, dict] = {}
        for host, acc in sts:
            for page in range(MAX_PAGES):
                r = fetch.get(API.format(host=host, off=page * LIMIT, lim=LIMIT, acc=acc),
                              headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"})
                try:
                    batch = (r.json() if r is not None else {}).get("events") or []
                except ValueError:
                    break
                for e in batch:
                    rows.setdefault(str(e.get("id")), e)
                if len(batch) < LIMIT:
                    break
        events, dropped = [], 0
        for e in rows.values():
            ev = to_event(e)
            if ev is None:
                continue
            if not in_dma(ev.city, ev.state):
                dropped += 1
                continue
            events.append(ev)
        events = tag_from_source(events, source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} events ({len(rows)} listings from {len(sts)} stations, "
                                    f"{dropped} outside the DMA)")
