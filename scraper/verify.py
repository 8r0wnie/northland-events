"""Cross-source confirmation + the admin review queue.

After every active source is scraped, events are grouped by "same real-world
event" (fuzzy title + date + place). A merged event is **confirmed** when it has
two or more independent sources, or one source from a trusted origin. A merged
event with a single low-trust source (aggregators, hard-to-verify sites) is held
for admin review — it stays out of the public calendar until a decision in
`moderation/decisions.csv` green-lights or drops it.
"""
from __future__ import annotations

import csv
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from rapidfuzz import fuzz

from models import Event
from registry import Source

DECISIONS_PATH = Path(__file__).resolve().parent.parent / "moderation" / "decisions.csv"

TITLE_RATIO = 78          # rapidfuzz token_set_ratio threshold for "same event"
DAY_SLACK = 1             # events up to this many days apart can still be the same


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (s or "").lower()).strip()


def _same_event(a: Event, b: Event) -> bool:
    if abs((a.start.date() - b.start.date()).days) > DAY_SLACK:
        return False
    if fuzz.token_set_ratio(_norm(a.title), _norm(b.title)) < TITLE_RATIO:
        return False
    ca, cb = _norm(a.city), _norm(b.city)
    va, vb = _norm(a.venue), _norm(b.venue)
    if ca and cb and ca != cb:
        # different cities is only OK when venues clearly match
        return bool(va and vb and fuzz.partial_ratio(va, vb) >= 85)
    if va and vb and fuzz.token_set_ratio(va, vb) < 45:
        return False
    return True


@dataclass
class MergedEvent:
    event: Event
    source_ids: list[str] = field(default_factory=list)
    source_links: list[dict] = field(default_factory=list)  # [{name, url}]
    # sources whose only contribution to this cluster was text-inferred
    inferred_sources: set = field(default_factory=set)
    # (source_id, start) of every listing merged in: one source listing the
    # same title at two different times is two performances, never one event
    listings: set = field(default_factory=set)

    @property
    def key(self) -> str:
        return self.event.fingerprint


def _merge_into(base: Event, other: Event) -> None:
    """Fill blanks on `base` from `other` (base is the higher-trust representative)."""
    for fld in ("venue", "address", "city", "description", "image", "price", "url"):
        if not getattr(base, fld) and getattr(other, fld):
            setattr(base, fld, getattr(other, fld))
    if not base.end and other.end:
        base.end = other.end
    if base.category in ("other", "community") and other.category not in ("other", "community"):
        base.category = other.category


def group_events(events: list[Event], sources: dict[str, Source]) -> list[MergedEvent]:
    """Cluster events that describe the same real-world event."""
    trust_of = {sid: s.trust_tier for sid, s in sources.items()}
    name_of = {sid: s.name for sid, s in sources.items()}
    url_of = {sid: (s.events_url or s.url) for sid, s in sources.items()}

    # sort so a trusted, data-rich event is the cluster representative
    def rep_rank(e: Event) -> tuple:
        richness = sum(bool(x) for x in (e.description, e.venue, e.image, e.price, e.end))
        return (0 if trust_of.get(e.source_id) == "high" else 1, int(e.inferred), -richness)

    events = sorted(events, key=lambda e: (e.start, *rep_rank(e)))

    # index merged clusters by day so each new event only compares against the
    # handful of clusters within +/-1 day
    by_day: dict[int, list[MergedEvent]] = defaultdict(list)
    merged: list[MergedEvent] = []

    for e in events:
        ord_ = e.start.date().toordinal()
        placed = False
        for day in (ord_ - 1, ord_, ord_ + 1):
            for m in by_day.get(day, ()):
                if e.source_id in m.source_ids and (e.source_id, e.start) not in m.listings:
                    continue        # Urinetown Nov 13, 14, 15 from one theater: 3 shows
                if _same_event(m.event, e):
                    m.listings.add((e.source_id, e.start))
                    if e.source_id not in m.source_ids:
                        if e.inferred:
                            m.inferred_sources.add(e.source_id)
                        m.source_ids.append(e.source_id)
                        m.source_links.append({
                            "name": name_of.get(e.source_id, e.source_id),
                            "url": e.url or url_of.get(e.source_id, ""),
                        })
                    elif not e.inferred:
                        m.inferred_sources.discard(e.source_id)
                    _merge_into(m.event, e)
                    placed = True
                    break
            if placed:
                break
        if not placed:
            m = MergedEvent(
                event=e,
                inferred_sources={e.source_id} if e.inferred else set(),
                listings={(e.source_id, e.start)},
                source_ids=[e.source_id],
                source_links=[{"name": name_of.get(e.source_id, e.source_id),
                               "url": e.url or url_of.get(e.source_id, "")}],
            )
            merged.append(m)
            by_day[ord_].append(m)
    _trim_borrowed_spans(merged)
    return merged


def _trim_borrowed_spans(merged: list[MergedEvent]) -> None:
    """A listing can borrow a multi-day end from another source (_merge_into).
    If its own source lists the same title again inside that span (Visit
    Duluth: Grandma's Marathon on Jun 17 and on Jun 18; Mesabi: Jun 17-18),
    the bar would stack on the next copy. Those are separate dates: end the
    first one on its own day."""
    norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())
    starts: dict[tuple, list] = defaultdict(list)
    for m in merged:
        for sid in m.source_ids:
            starts[(sid, norm(m.event.title))].append(m.event.start)
    for m in merged:
        e = m.event
        if not e.end or e.end.date() <= e.start.date():
            continue
        if any(e.start.date() < s.date() and s < e.end
               for sid in m.source_ids for s in starts[(sid, norm(e.title))]):
            e.end = None if e.all_day or e.end.time() <= e.start.time() \
                else datetime.combine(e.start.date(), e.end.time())


def _site(url: str) -> str:
    from urllib.parse import urlparse
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def _tier(sources: dict[str, Source], sid: str) -> str:
    src = sources.get(sid)
    return src.effective_tier if src else "potential"


_PROSE_TITLE = re.compile(r"\b(?:is|are|was|were|will|has|have|returns? to|you|your|we|our|"
                          r"it[’']s|there)\b", re.I)


def inferred_quality_ok(e: Event) -> bool:
    """Can a text-read event from an opted-in source publish without review?
    Only when it reads like a calendar entry: a short name-like title (not a
    sentence), a town, and some description. Anything looser stays queued."""
    title = (e.title or "").strip()
    words = title.split()
    return bool(
        4 <= len(title) <= 80 and 1 <= len(words) <= 12
        and title[:1].isupper()                     # "annual Caring For..." is a fragment
        and not _PROSE_TITLE.search(title)          # "It's an Old-Fashioned Christmas at..."
        and not title.endswith((".", ",", ":", "-"))
        and e.city and e.start and len(e.description or "") >= 20
    )


def _opt_in_confirms(m: MergedEvent, sources: dict[str, Source]) -> bool:
    """Owner decision 2026-12-05 (Rule 11 exception): a source the owner opted
    in on /admin (`inferred_ok: "yes"`) publishes its own text-read events
    alone, if its tier isn't potential and the event passes the quality gate."""
    for sid in set(m.source_ids):
        src = sources.get(sid)
        if (src and src.inferred_ok == "yes" and sid in m.inferred_sources
                and _tier(sources, sid) != "potential" and inferred_quality_ok(m.event)):
            return True
    return False


def classify(m: MergedEvent, sources: dict[str, Source]) -> str:
    """'confirmed' | 'needs-review'.

    - a *trusted* source that published the event as structured data confirms it;
    - otherwise it takes 2+ independent websites among trusted/source tiers
      (two registry entries on one domain - a fair page and a festival page on
      hurleywi.com - are one witness, not two);
    - *potential* sources never confirm and never count as a witness.
    Text-inferred contributions (posts adapter) can witness but never confirm
    alone, unless the owner opted the source in (`inferred_ok`, see
    _opt_in_confirms) and the event passes `inferred_quality_ok`.
    """
    distinct = set(m.source_ids)
    if any(_tier(sources, sid) == "trusted" and sid not in m.inferred_sources for sid in distinct):
        return "confirmed"
    if _opt_in_confirms(m, sources):
        return "confirmed"
    witnesses = {_site(sources[sid].url) if sources.get(sid) else sid
                 for sid in distinct if _tier(sources, sid) in ("trusted", "source")}
    if len(witnesses) >= 2:
        return "confirmed"
    return "needs-review"


def review_reason(m: MergedEvent, sources: dict[str, Source]) -> str:
    """Why a needs-review event is held (shown on the admin page)."""
    tiers = {_tier(sources, sid) for sid in m.source_ids}
    if tiers == {"potential"}:
        return "potential source"
    if m.inferred_sources and set(m.source_ids) <= m.inferred_sources:
        return "read from page text"
    return "single source, not yet corroborated"


# ── moderation decisions ─────────────────────────────────────────────────────
def load_decisions(path: Path = DECISIONS_PATH) -> dict[str, str]:
    """key -> 'approve' | 'reject'."""
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            key = (row.get("key") or "").strip()
            dec = (row.get("decision") or "").strip().lower()
            if key and dec in ("approve", "reject"):
                out[key] = dec
    return out


def append_decisions_seen(queue: list[dict], decisions: dict[str, str],
                          path: Path = DECISIONS_PATH) -> None:
    """Make sure every currently-queued key has a blank row in decisions.csv so
    the admin can edit it in place (and so resolved items keep their record)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    existing_keys = set()
    rows: list[dict] = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                rows.append(row)
                if row.get("key"):
                    existing_keys.add(row["key"].strip())
    added = 0
    for item in queue:
        if item["key"] not in existing_keys:
            rows.append({"key": item["key"], "decision": "",
                         "title": item["title"], "date": item["start"][:10],
                         "source": item["source"]["name"], "note": ""})
            existing_keys.add(item["key"])
            added += 1
    if added or not path.exists():
        with path.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["key", "decision", "title", "date", "source", "note"])
            w.writeheader()
            w.writerows(rows)
