"""Collapse one source's repeated listings of the same event.

Runs on all scraped events, before cross-source grouping (`verify.py`). It
only ever merges listings from the *same* source with the same title and city,
and it never merges different days into one entry, except when every copy
already claims the same end (see 1 below).

Three patterns clogged the calendar (2026-12-05):

1. **One run, listed once per day, every copy carrying the run's end.**
   Hurley Chamber's Red Light Rally Poker Run came as 23 daily listings, each
   "Dec N 12 PM – Jan 18". They drew 23 stacked multi-week bars. When every
   copy shares one end, it is one run: a single entry from the first start to
   that end.
2. **Copies whose end runs past the next copy's start, with differing ends.**
   Visit Duluth's Glensheen Candlelight Tours gave each tour night a 30-day
   span, and Babbitt's Teen Center ran Friday into Saturday. The span is
   bogus, so each copy is trimmed back to its own day.
3. **Same day, several start times** (Babbitt Open Gym 7:30 + 11:15, two
   Nutcracker shows). One entry per day, with the start times listed in
   `Event.times`. Exact duplicates (same day, same time) are dropped.

Different days with no overlapping span stay separate entries. A theater run
on Nov 13, 14 and 15 is three dates, which `verify.group_events` keeps apart
on purpose.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, time

from models import Event


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def fmt_time(t: time) -> str:
    return datetime.combine(datetime.min, t).strftime("%I:%M %p").lstrip("0")


def _richness(e: Event) -> int:
    return sum(bool(x) for x in (e.description, e.venue, e.address, e.image, e.price, e.url))


def _fill_blanks(base: Event, others: list[Event]) -> None:
    for o in others:
        for fld in ("venue", "address", "description", "image", "price", "url"):
            if not getattr(base, fld) and getattr(o, fld):
                setattr(base, fld, getattr(o, fld))


def _overlaps(es: list[Event]) -> bool:
    """Does any listing's end reach past a later-dated listing's start?"""
    return any(a.end and b.start.date() > a.start.date() and b.start < a.end
               for i, a in enumerate(es) for b in es[i + 1:])


def _trim_to_own_day(e: Event) -> None:
    if not e.end or e.end.date() == e.start.date():
        return
    if e.all_day:
        e.end = None
    elif e.end.time() > e.start.time():
        e.end = datetime.combine(e.start.date(), e.end.time())
    else:
        e.end = None


def _merge(es: list[Event], start: datetime, end) -> Event:
    rep = max(es, key=_richness)    # ties keep the earliest (es is sorted by start)
    _fill_blanks(rep, [e for e in es if e is not rep])
    rep.start, rep.end = start, end
    rep.all_day = all(e.all_day for e in es)
    timed = sorted({e.start.time() for e in es if not e.all_day})
    rep.times = [fmt_time(t) for t in timed] if len(timed) > 1 else []
    return rep


def collapse_repeats(events: list[Event]) -> tuple[list[Event], dict]:
    groups: dict[tuple, list[Event]] = defaultdict(list)
    for e in events:
        groups[(e.source_id, _norm(e.title), _norm(e.city))].append(e)

    out: list[Event] = []
    stats = {"runs": 0, "trimmed": 0, "multi_time": 0, "dropped": 0}
    for es in groups.values():
        if len(es) == 1:
            out.extend(es)
            continue
        es.sort(key=lambda e: e.start)
        if _overlaps(es):
            ends = {e.end for e in es}
            if len(ends) == 1 and None not in ends:
                # 1. one run with every copy stamped with the run's end
                out.append(_merge(es, es[0].start, es[0].end))
                stats["runs"] += 1
                stats["dropped"] += len(es) - 1
                continue
            # 2. bogus spans: each copy back to its own day (the last copy too,
            # though nothing follows it to overlap)
            for a in es:
                if a.end and a.end.date() > a.start.date():
                    _trim_to_own_day(a)
                    stats["trimmed"] += 1
        # 3. one entry per day; several start times become Event.times
        by_day: dict = defaultdict(list)
        for e in es:
            by_day[e.start.date()].append(e)
        for day_es in by_day.values():
            if len(day_es) == 1:
                out.append(day_es[0])
                continue
            same_day_ends = [e.end for e in day_es if e.end and e.end.date() == e.start.date()]
            other_ends = [e.end for e in day_es if e.end and e.end.date() != e.start.date()]
            end = max(same_day_ends) if same_day_ends else (max(other_ends) if other_ends else None)
            m = _merge(day_es, day_es[0].start, end)
            if m.end and m.end <= m.start:
                m.end = None
            if m.times:
                stats["multi_time"] += 1
            stats["dropped"] += len(day_es) - 1
            out.append(m)
    return out, stats
