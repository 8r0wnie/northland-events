"""Events that vanished, and annual events we expect (owner, 2026-12-11).

**Vanished.** When a source stops listing an upcoming event, the calendar used
to drop it silently, and someone could drive to a cancelled event. Now such an
event stays on the calendar, marked `vanished: true` with `last_listed`, and
the calendar says "No longer listed by the organizer: check before you go".
It comes from the archive ledger (archive.py), read *before* today's run is
recorded. A ledger event counts as vanished only when all of these hold:
- it was published on its last sighting, and that was 1-21 days ago;
- it starts tomorrow or later (many sources drop an event once its day comes);
- it was listed steadily: seen on 3+ runs, and on 80%+ of the days from first
  to last sighting (AllEvents and others rotate listings in and out);
- at least one source that carried it is primary (the organizer's own kind of
  site: `PRIMARY` categories), not an aggregator, social or news calendar;
- nothing this run saw it, before any of our filters (`seen_keys`: title +
  date of every raw listing), so an event a filter drops, or one the owner
  hid or rejected, never comes back this way;
- no published or queued event in the same area has the same title within
  45 days, and no event anywhere (another source may file it under another
  town) has mostly the same words (`SIMILAR`) within a day: that's a
  re-dated, re-titled ("vs" → "@", an agenda added) or re-merged listing;
- at least one source that carried it produced fresh events this run: a
  source outage isn't the organizer's doing;
- its source didn't lose 30%+ of its upcoming events at once (and 5+): that's
  a parser or paging failure on our side.
Vanished events are shown, never recorded back into the archive, the annual
series or the stats, and never offered as highlights, tabling or newsletter picks.

**Expected.** `build_expected` lists annual series predicted in the calendar
window that nothing currently lists, for `site/data/expected.json`. The
calendar shows them as "Expected · date not announced yet". Only series the
owner confirmed on /admin, or auto-confirmed ones whose title says annual
(`ANNUAL_TITLE`), and never with an approximate ("around") rule.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

VANISH_DAYS = 21
MOVE_DAYS = 45
GLITCH_SHARE, GLITCH_MIN = 0.30, 5
MIN_DAYS_SEEN, STEADY_SHARE = 3, 0.8
SIMILAR = 0.5             # share of title words in common (Jaccard)
_STOP = {"the", "a", "an", "and", "of", "at", "in", "on", "for", "with", "to", "vs", "v", "w"}
PRIMARY = {"venue", "chamber", "tourism", "gov", "school", "college"}

ANNUAL_TITLE = re.compile(
    r"\b(annual|\d+(st|nd|rd|th) annual|fest(ival)?|\w+fest|fair|days|daze|derby|marathon|"
    r"half[- ]marathon|parade|celebration|carnival|rodeo|pow ?wow|expo|car show|regatta|"
    r"sled dog|tournament|triathlon|run for|walk for|polar plunge|winterfest|summerfest|"
    r"homecoming|festa|jamboree|picnic|social)\b", re.I)
# dates that move with a lunar or church calendar: a weekday rule can't predict them
MOVABLE = re.compile(r"\b(easter|good friday|palm sunday|passover|ramadan|eid|lunar new year|"
                     r"mardi gras|ash wednesday|pentecost|rosh hashanah|yom kippur|hanukkah|diwali)\b", re.I)
NOT_ANNUAL = re.compile(r"\b(class|camp|clinic|open mic|game night|trivia|bingo|storytime|"
                        r"meeting|practice|league|lesson|workshop|training|movie night)\b", re.I)


def words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (title or "").lower()) if w not in _STOP}


def norm(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (title or "").lower())


def seen_key(title: str, day: str) -> tuple[str, str]:
    return norm(title), (day or "")[:10]


def _steady(r: dict) -> bool:
    try:
        span = (date.fromisoformat(r["last_seen"]) - date.fromisoformat(r["first_seen"])).days + 1
    except (KeyError, ValueError):
        return False
    days = r.get("days_seen", 0)
    return days >= MIN_DAYS_SEEN and days >= STEADY_SHARE * span


def find_vanished(ledger: list[dict], published: list[dict], queue: list[dict],
                  seen_keys: set, fresh_sources: set, today: date,
                  source_category: dict | None = None) -> tuple[list[dict], dict]:
    """(vanished events as calendar records, {"suppressed_sources": {...}}).
    `source_category`: registry id -> category, for the PRIMARY rule."""
    source_category = source_category or {}
    t = today.isoformat()
    oldest = (today - timedelta(days=VANISH_DAYS)).isoformat()
    shown_fps = {e.get("fingerprint") for e in published}
    current: dict[tuple[str, str], list[date]] = {}
    near: dict[str, list[set]] = {}     # day -> title word sets, any area
    for e in published + queue:
        try:
            d = date.fromisoformat(e["start"][:10])
        except (KeyError, ValueError):
            continue
        current.setdefault((norm(e.get("title")), e.get("area", "")), []).append(d)
        near.setdefault(d.isoformat(), []).append(words(e.get("title")))

    upcoming_by_src: dict[str, int] = {}
    cands = []
    for r in ledger:
        start = (r.get("start") or "")[:10]
        if not start or start < t or not r.get("ever_published"):
            continue
        if r.get("last_seen", "") < oldest:
            continue
        for sid in r.get("source_ids", [])[:1]:
            upcoming_by_src[sid] = upcoming_by_src.get(sid, 0) + 1
        if r.get("last_seen", "") >= t or r.get("status") != "published" or start <= t:
            continue
        if not _steady(r):
            continue
        if not any(source_category.get(sid) in PRIMARY for sid in r.get("source_ids", [])):
            continue
        if r["fp"] in shown_fps or seen_key(r.get("title", ""), start) in seen_keys:
            continue
        d0 = date.fromisoformat(start)
        if any(abs((d - d0).days) <= MOVE_DAYS for d in current.get((norm(r.get("title")), r.get("area", "")), [])):
            continue
        w = words(r.get("title"))
        days = [(d0 + timedelta(days=k)).isoformat() for k in (-1, 0, 1)]
        if w and any(len(w & x) / len(w | x) >= SIMILAR
                     for day in days for x in near.get(day, []) if x):
            continue
        if not set(r.get("source_ids", [])) & fresh_sources:
            continue
        cands.append(r)

    lost: dict[str, int] = {}
    for r in cands:
        for sid in r.get("source_ids", [])[:1]:
            lost[sid] = lost.get(sid, 0) + 1
    suppressed = {sid: n for sid, n in lost.items()
                  if n >= GLITCH_MIN and n / max(1, upcoming_by_src.get(sid, n)) >= GLITCH_SHARE}

    out = []
    for r in cands:
        if set(r.get("source_ids", [])[:1]) & set(suppressed):
            continue
        d = {k: r.get(k) for k in ("title", "start", "end", "all_day", "times", "venue", "address",
                                   "city", "state", "area", "category", "price", "url", "image",
                                   "description", "verification", "source_count", "sources")}
        d.update({"fingerprint": r["fp"], "source_id": (r.get("source_ids") or [""])[0],
                  "vanished": True, "last_listed": r["last_seen"], "tabling": False,
                  "times": r.get("times") or [], "all_day": bool(r.get("all_day")),
                  "end": r.get("end"), "inferred": False})
        out.append({k: v for k, v in d.items() if v is not None})
    out.sort(key=lambda e: e["start"])
    return out, {"suppressed_sources": suppressed}


def is_annual_title(title: str) -> bool:
    return bool(ANNUAL_TITLE.search(title or "")) and not NOT_ANNUAL.search(title or "")


def build_expected(view: dict, current_keys: set, area_state: dict, today: date,
                   horizon_days: int = 200) -> list[dict]:
    """Annual series predicted within the window that nothing lists yet."""
    t, until = today.isoformat(), (today + timedelta(days=horizon_days)).isoformat()
    out = []
    for group in ("confirmed", "likely"):
        for s in view.get(group, []):
            owner = s.get("owner_decision") == "confirm"
            if s.get("owner_decision") == "reject":
                continue
            if not owner and not (group == "confirmed" and is_annual_title(s.get("title", ""))):
                continue
            if MOVABLE.search(s.get("title", "")):
                continue
            nxt = s.get("predicted_next") or ""
            rule = s.get("predicted_rule") or ""
            if not (t < nxt <= until) or rule.startswith("around") or s.get("key") in current_keys:
                continue
            # "Maplefest 2025" -> "Maplefest": last year's year would mislead
            title = re.sub(r"\s*\b(19|20)\d\d\b\s*", " ", s["title"]).strip(" -–:") or s["title"]
            # "16th Annual X" will be the 17th: keep "Annual X"
            title = re.sub(r"\b\d+(st|nd|rd|th)\s+(annual)\b", r"\2", title, flags=re.I)
            title = title[:1].upper() + title[1:]
            out.append({"key": s["key"], "title": title, "date": nxt, "rule": rule,
                        "years": s.get("years_seen", []), "area": s.get("area", ""),
                        "city": s.get("city") or s.get("area", ""),
                        "state": area_state.get(s.get("area", ""), ""),
                        "venue": s.get("venue", ""), "category": s.get("category", "other"),
                        "last_url": s.get("last_url", "")})
    out.sort(key=lambda x: (x["date"], x["title"]))
    # "Kentucky Derby Party" / "Kentucky Derby Watch Party": one event, two series
    kept: list[dict] = []
    for x in out:
        w = words(x["title"])
        if any(k["date"] == x["date"] and k["area"] == x["area"] and w
               and len(w & words(k["title"])) / len(w | words(k["title"])) >= SIMILAR for k in kept):
            continue
        kept.append(x)
    return kept
