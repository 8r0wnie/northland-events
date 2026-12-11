"""Community inbox: "Don't see your event?" submissions and emailed press releases.

Both live in the Worker's KV inbox (sub:open:<id>; docs/DEPLOY.md §5 and §13).
The daily scrape reads them from GET /api/inbox/feed, which answers only an
in-progress Actions run of this repo (the relay's auth: RELAY_RUN +
RELAY_TOKEN), and never includes names or email addresses. Outside CI the
feed isn't reachable, the adapter returns nothing and main carries the cache.

- A form submission is already structured: one Event, not inferred.
- An email is prose: the `posts` reader finds its event(s) the same way it
  reads a news post (subject = title, body = text), so they're `inferred`.

The `community-inbox` source is tier *potential*: every event goes to the
review queue and publishes only when the owner approves it there. Declined
items drop out of the feed, so they leave the queue on the next run.
"""
from __future__ import annotations

import html as htmlmod
import os
import re
from datetime import date, datetime, time

from models import Event, clean_text, parse_dt
from registry import Source
from adapters.base import AdapterResult, state_code, tag_from_source
import fetch

_LINK = re.compile(r"https?://[^\s<>()\"']+", re.I)
# "Coat drive Dec. 19" / "... - Saturday, December 19, 2026": the date is the event's, not its name
_TRAILING_DATE = re.compile(
    r"\s*[-–—,:]?\s*(?:on\s+)?(?:(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)[a-z]*\.?,?\s+)?"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?"
    r"(?:,?\s*\d{4})?\s*$", re.I)
_CATS = {"music", "arts", "family", "food-drink", "sports-rec", "community", "education", "holiday", "other"}


def feed_url() -> str:
    explicit = os.environ.get("INBOX_URL")
    if explicit:
        return explicit
    relay = os.environ.get("RELAY_URL", "")
    return relay.replace("/api/relay", "/api/inbox/feed") if relay else ""


def _hm(v: str) -> time | None:
    m = re.fullmatch(r"(\d{2}):(\d{2})", v or "")
    return time(int(m[1]), int(m[2])) if m else None


def form_event(item: dict) -> Event | None:
    try:
        d = date.fromisoformat(item.get("date") or "")
    except ValueError:
        return None
    st, et = _hm(item.get("start", "")), _hm(item.get("end", ""))
    all_day = bool(item.get("all_day")) or st is None
    end_day = None
    if item.get("end_date"):
        try:
            end_day = date.fromisoformat(item["end_date"])
        except ValueError:
            end_day = None
    if all_day:
        start = datetime.combine(d, time.min)
        end = datetime.combine(end_day, time.min) if end_day and end_day > d else None
    else:
        start = datetime.combine(d, st)
        end = datetime.combine(end_day or d, et) if et else None
        if end and end <= start:
            end = None
    return Event(
        source_id="", title=clean_text(item.get("title", "")), start=start, end=end, all_day=all_day,
        venue=clean_text(item.get("venue", "")), city=clean_text(item.get("city", "")),
        state=state_code(item.get("state", "")) or "", url=item.get("url", "") or "",
        description=clean_text(item.get("description", ""))[:1500],
        category=item.get("category") if item.get("category") in _CATS else "other",
    )


def email_events(source: Source, item: dict, today: date) -> list[Event]:
    from adapters import posts
    subject = re.sub(r"^\s*(?:(?:fwd?|re|fw)\s*:\s*)+", "", item.get("subject", ""), flags=re.I)
    subject = re.sub(r"^\s*(?:for immediate release|press release|news release)\s*[:\-–—]?\s*", "",
                     subject, flags=re.I).strip()
    text = item.get("text", "")
    body = "".join(f"<p>{htmlmod.escape(p.strip())}</p>" for p in re.split(r"\n\s*\n", text) if p.strip())
    sent = parse_dt(item.get("at"))
    link = next((u.rstrip(".,;") for u in _LINK.findall(text)), "")
    post = {"title": subject, "html": body, "url": link, "published": sent}
    found = posts._from_post(source, post, today)
    in_town, bare = posts._dma_patterns()
    from adapters.evvnt import _TOWN_STATE
    for e in found:
        e.url = e.url or link
        e.title = _TRAILING_DATE.sub("", e.title).strip() or e.title
        raw = getattr(e, "_raw", e.description)
        # "in Esko" first; a press release often only says "at the Esko Town Hall"
        m = (in_town.search(raw[:400]) or in_town.search(text[:1500])
             or bare.search(raw[:400]) or bare.search(subject))
        if m:
            e.city = m.group(1).title()
            e.state = _TOWN_STATE.get(m.group(1).lower(), "MN")
    return found


class InboxAdapter:
    name = "inbox"

    def scrape(self, source: Source) -> AdapterResult:
        url = feed_url()
        if not url or not os.environ.get("RELAY_RUN"):
            return AdapterResult(self.name, detail="inbox feed is only reachable from CI")
        r = fetch.client().get(url, headers={
            "X-Relay-Run": os.environ.get("RELAY_RUN", ""),
            "X-Relay-Token": os.environ.get("RELAY_TOKEN", ""),
            "Accept": "application/json",
        }, timeout=30)
        if r.status_code != 200:
            return AdapterResult(self.name, detail=f"inbox feed HTTP {r.status_code}")
        items = r.json().get("items", [])
        today = date.today()
        events: list[Event] = []
        forms = mails = 0
        for it in items:
            if it.get("kind") == "email":
                mails += 1
                events += email_events(source, it, today)
            else:
                forms += 1
                e = form_event(it)
                if e:
                    events.append(e)
        events = tag_from_source(events, source)
        return AdapterResult(self.name, events=events, ok=True, empty_is_real=True,
                             detail=f"{len(events)} events from {forms} submissions + {mails} emails")
