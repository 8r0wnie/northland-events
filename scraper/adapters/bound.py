"""Bound (gobound.com) school athletics, pin-only (`platform: bound`).

Most Minnesota districts (and many in NW Wisconsin) keep their game
schedules on Bound. Bound's robots.txt disallows `/api/` and `/*/calendar*`
for crawlers (Crawl-delay 10). The owner put Bound inside the school
exception to Rule 1 on 2026-12-06 (CLAUDE.md Rule 13): one request per school
per run, at Bound's own crawl delay (fetch honours it).

`events_url` is the school's events endpoint, the same call Bound's own
school page makes:

    https://www.gobound.com/api/schools/<school hash>/events

The hash is in the school page's data (gobound.com/<st>/schools/<slug>);
`find_school_hash` reads it. The response lists one item per contest with:
  Entities[]   schools involved, `HomeFlag` true for the host
  Events[]     one per level (Varsity, Junior Varsity, C-Squad...), each with
               ActName ("Basketball, Girls"), LevelDisplay, Status,
               StartDateTime / EndDateTime (UTC), TimeIsTba, DateIsTbd,
               VenueLocationsDisplay

Kept, per the owner's school rules: active HOME competitions
(`RecordType: comp`), varsity level only (a contest with no level stated is
kept). "noncomp" entries are facility bookings (practices, set-ups, Community
Ed) and are dropped. Times are UTC in the API and become
Central wall time through models.parse_dt.

Bound sits behind CloudFront/AWS WAF, which answers datacenter IPs (GitHub
Actions) with a JavaScript challenge page instead of JSON. Owner decision
2026-12-06: the school exception covers fetching Bound through the plain
shared headless Chromium (`fetch.browser()`, no stealth), which passes the
challenge the way any browser does. The adapter tries plain HTTP first; once
a run sees the challenge, the remaining schools go straight through one
browser context (its WAF token cookie is reused). Same one request per school
at Bound's Crawl-delay 10, which is enforced here even when robots.txt itself
comes back as a challenge.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta

from models import Event, parse_dt, clean_text
from registry import Source
from adapters.base import AdapterResult, tag_from_source
import fetch

HORIZON_DAYS = 200
BOUND_HOST = "www.gobound.com"
BOUND_DELAY = 10.0                       # Bound's robots.txt Crawl-delay
_state = {"browser": False, "ctx": None}
_HASH = re.compile(r"/api/schools/(h[0-9a-fA-F]{31})/events")


def find_school_hash(page_html: str) -> str | None:
    """The school hash from a gobound.com school page's own data."""
    m = _HASH.search((page_html or "").replace("\\u002F", "/"))
    return m.group(1) if m else None


def _is_varsity(level: str) -> bool:
    lv = (level or "").lower()
    return "varsity" in lv and "junior" not in lv and "jv" not in lv


def build_events(items: list[dict], school_hash: str, page_url: str) -> list[Event]:
    out: list[Event] = []
    for item in items or []:
        if (item.get("Status") or "active") != "active":
            continue
        ours = [en for en in item.get("Entities") or [] if en.get("EntityID") == school_hash]
        if not ours or not ours[0].get("HomeFlag"):
            continue                                   # away (or not ours at all)
        # RecordType "comp" = a game/meet. Bound doubles as many districts'
        # facility scheduler: "noncomp" entries are practices, set-ups,
        # Community Ed bookings ("Concert Stage set up", "Hoops Practice").
        subs = [s for s in item.get("Events") or [] if (s.get("Status") or "active") == "active"
                and not s.get("DateIsTbd") and (s.get("RecordType") or "comp") == "comp"]
        if not subs:
            continue
        levels = [s for s in subs if _is_varsity(s.get("LevelDisplay", ""))]
        if levels:
            sub = levels[0]
        elif all(not (s.get("LevelDisplay") or "").strip() for s in subs):
            sub = subs[0]                              # no level stated: keep
        else:
            continue                                   # JV / C-squad / middle school only
        start = parse_dt(sub.get("StartDateTime") or item.get("StartDateTime"))
        if not start:
            continue
        end = parse_dt(sub.get("EndDateTime") or "") or None
        tba = bool(sub.get("TimeIsTba"))
        if tba:
            start = datetime(start.year, start.month, start.day)
            end = None
        act = clean_text(sub.get("ActName") or "")
        title = clean_text(item.get("Title") or sub.get("Title") or "")
        level = clean_text(sub.get("LevelDisplay") or "")
        full = f"{act}: {title}" if act and title else (title or act)
        if level:
            full += f" ({level})"
        venue = clean_text(sub.get("VenueLocationsDisplay") or "")
        desc = " · ".join(p for p in (level + " " + act if level else act,
                                      clean_text(sub.get("FacilityLocationsDisplay") or "")) if p.strip())
        out.append(Event(source_id="", title=full, start=start, end=end, all_day=tba,
                         venue=venue, url=page_url, description=desc, category="sports-rec"))
    return out


def _parse_json(text: str):
    try:
        return json.loads(text)
    except ValueError:
        return None


def _context():
    """One shared browser context for Bound, warmed on the home page so the
    WAF challenge is solved once and its token cookie reused."""
    if _state["ctx"] is None:
        ctx = fetch.browser().new_context(user_agent=fetch.USER_AGENT, locale="en-US")
        page = ctx.new_page()
        home = f"https://{BOUND_HOST}/"
        _throttle(home)
        page.goto(home, wait_until="networkidle", timeout=45000)
        page.close()
        _state["ctx"] = ctx
    return _state["ctx"]


def _throttle(url: str) -> None:
    fetch.crawl_delay(url)                         # read robots.txt once
    host = fetch._host(url)
    fetch._robots_delay[host] = max(fetch._robots_delay.get(host, 0.0), BOUND_DELAY)
    fetch._throttle(url)


def _browser_get(url: str):
    """(items or None, detail) through the shared Chromium."""
    try:
        ctx = _context()
        _throttle(url)
        r = ctx.request.get(url, timeout=45000)
        items = _parse_json(r.text())
        if items is None:                          # token not set yet: let a page solve it
            page = ctx.new_page()
            try:
                _throttle(url)
                page.goto(url, wait_until="networkidle", timeout=45000)
                items = _parse_json(page.inner_text("body"))
            finally:
                page.close()
        return items, ("" if items is not None else f"browser: not JSON (HTTP {r.status})")
    except Exception as exc:  # noqa: BLE001 - a failed browser fetch is a failed source
        return None, f"browser failed: {type(exc).__name__}: {str(exc)[:80]}"


class BoundAdapter:
    name = "bound"

    def scrape(self, source: Source) -> AdapterResult:
        m = _HASH.search(source.target)
        if not m:
            return AdapterResult(self.name, ok=False, detail="events_url is not a Bound /api/schools/<hash>/events URL")
        today = date.today()
        params = {"startDate": today.isoformat(),
                  "endDate": (today + timedelta(days=HORIZON_DAYS)).isoformat(),
                  "includePractices": "false", "ticket": "false"}
        url = source.target.split("?")[0]
        items, how = None, ""
        if not _state["browser"]:
            _throttle(url)
            r = fetch.get(url, params=params)
            if r is None:
                return AdapterResult(self.name, ok=False, detail="fetch failed")
            items = _parse_json(r.text)
            if items is None:                      # WAF challenge (datacenter IP)
                print(f"    · {BOUND_HOST}: challenge (HTTP {r.status_code}); "
                      "using the shared browser for Bound this run")
                _state["browser"] = True
        if items is None:
            full = url + "?" + "&".join(f"{k}={v}" for k, v in params.items())
            items, err = _browser_get(full)
            if items is None:
                return AdapterResult(self.name, ok=False, detail=err)
            how = " (browser)"
        if not isinstance(items, list):
            return AdapterResult(self.name, ok=False, detail="unexpected response")
        events = tag_from_source(build_events(items, m.group(1), source.url or source.target), source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} home varsity events of {len(items)} contests{how}")
