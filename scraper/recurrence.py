"""Recurring-event tracking + regional trend stats.

`events.json` is a rolling ~200-day window, overwritten every run — it has no
memory. This module gives the project one: every run, each published event is
filed under a *series key* (its identity across years, ignoring the specific
date/year) into a persistent, ever-growing history store. A series becomes
"confirmed recurring" once it's been seen in 2+ distinct years; before that,
it can still be flagged "likely recurring" from context clues already present
in a single year's listing — most annual events say so themselves ("45th
Annual Scandinavian Festival" doesn't need five decades of scrape history to
believe).

Two files come out of this, both under site/data/ (fetched by the private
recurring.html dashboard the same way tabling.html reads events.json — same
"unlinked + passphrase" privacy model, not actual data secrecy):

  event_history.json     the growing archive (source of truth, never trimmed)
  recurring_events.json  precomputed, UI-ready view (regenerated each run)

A third small file, scrape_stats_history.json, is a day-by-day time series
(published/queued/category/area counts), never trimmed, for the "how is
coverage trending" half of the dashboard. The full per-event record lives
in archive/ (archive.py).
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

STATS_HISTORY_MAX_DAYS = None  # never trimmed (Rule 5): ~1 KB a day, the long-term trend line

_ORDINAL_ANNUAL = re.compile(r"\b(\d{1,3})(?:st|nd|rd|th)\s+annual\b", re.I)
_ANNUAL_WORD = re.compile(r"\bannual\b", re.I)
_YEAR_TOKEN = re.compile(r"\b(19|20)\d\d\b")
_NOISE_WORDS = re.compile(
    r"\b(the|annual|presents?|is|back|returns?|celebrat\w*|edition)\b", re.I)
_PUNCT = re.compile(r"[^a-z0-9 ]")
_WS = re.compile(r"\s+")


def series_key(title: str, area: str = "") -> str:
    """Identity for the same event across years — same title stripped of the
    parts that change year to year (a leading "Nth Annual", a trailing year,
    generic filler words), plus a coarse location. Two titles that normalize
    to the same key are treated as the same recurring series.

    The location component matters: a generic name like "Fall Festival" is
    common enough that two unrelated small towns can each run one. Without
    disambiguating by area, next year's Ashland Fall Festival and this year's
    Ironwood Fall Festival would merge into one fictitious two-year series.
    Area (not the more specific venue) is the right grain here — the same
    real event's venue occasionally changes year to year, but it doesn't
    jump to a different part of the region."""
    t = _ORDINAL_ANNUAL.sub(" ", title or "")
    t = _YEAR_TOKEN.sub(" ", t)
    t = t.lower()
    t = _PUNCT.sub(" ", t)
    t = _NOISE_WORDS.sub(" ", t)
    t = _WS.sub(" ", t).strip()
    area_key = _PUNCT.sub(" ", (area or "").lower())
    area_key = _WS.sub(" ", area_key).strip()
    return f"{t}|{area_key}"


def annual_signal(title: str) -> dict:
    """Context-clue evidence, from the title alone, that this is a recurring
    event — usable the very first time we ever see it, before any history
    has accumulated."""
    title = title or ""
    reasons: list[str] = []
    claimed_number = None
    m = _ORDINAL_ANNUAL.search(title)
    if m:
        claimed_number = int(m.group(1))
        reasons.append(f'title says "{m.group(0)}"')
    elif _ANNUAL_WORD.search(title):
        reasons.append('title says "annual"')
    return {"reasons": reasons, "claimed_annual_number": claimed_number}


_EDITION_GAP_DAYS = 21  # dates within this many days of each other count as one "edition"


def _edition_cluster_count(dates: list[date]) -> int:
    """How many separate editions these dates represent, within one snapshot.

    A multi-day fair (or a festival plus its own preview event a couple weeks
    out) produces several date entries that all belong to the *same* edition
    — clustering them prevents that from being mistaken for high frequency.
    Genuinely separate editions inside one 200-day window (monthly meetup,
    weekly class) fall in different clusters."""
    ds = sorted(set(dates))
    if not ds:
        return 0
    clusters = 1
    for a, b in zip(ds, ds[1:]):
        if (b - a).days > _EDITION_GAP_DAYS:
            clusters += 1
    return clusters


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def update_history(published: list[dict], history_path: Path) -> dict:
    """Merge this run's published events into the persistent history store.

    One occurrence is kept per (series, year) — a future event sitting in the
    200-day window gets scraped again every day until it happens, but it only
    ever records once per year here, not once per day it was visible.
    A "how often does this actually happen" guard runs first: a real annual
    event (Carlton Daze, a Blueberry Festival) can only show up as ONE
    cluster of nearby dates in any single 200-day snapshot — its next edition
    is ~a year away, outside the window. A book club or a ballet class shows
    up as MANY separate clusters spread across the same snapshot. That single
    observation is enough to tell them apart today, without waiting on
    cross-year spacing data — series that clear it are marked `too_frequent`
    and are never surfaced as a candidate annual event, no matter what their
    title claims or how their cross-year dates later happen to fall.
    """
    store = _load_json(history_path, {"series": {}})
    series_map: dict = store.setdefault("series", {})
    new_series = 0
    new_occurrences = 0

    dates_by_key: dict[str, list[date]] = {}
    for e in published:
        title, start = e.get("title") or "", e.get("start") or ""
        if not title or not start:
            continue
        key = series_key(title, e.get("area", ""))
        if not key:
            continue
        try:
            dates_by_key.setdefault(key, []).append(date.fromisoformat(start[:10]))
        except ValueError:
            continue
    frequent_keys = {key for key, ds in dates_by_key.items() if _edition_cluster_count(ds) >= 2}

    for e in published:
        title = e.get("title") or ""
        start = e.get("start") or ""
        if not title or not start:
            continue
        key = series_key(title, e.get("area", ""))
        if not key:
            continue
        year = start[:4]
        try:
            int(year)
        except ValueError:
            continue

        entry = series_map.get(key)
        if entry is None:
            entry = {"title": title, "venue": e.get("venue", ""), "city": e.get("city", ""),
                      "area": e.get("area", ""), "category": e.get("category", ""),
                      "occurrences": {}, "too_frequent": False}
            series_map[key] = entry
            new_series += 1
        # keep the freshest metadata (venue/category can be filled in later by a richer source)
        entry["title"] = title
        entry["venue"] = e.get("venue") or entry.get("venue", "")
        entry["city"] = e.get("city") or entry.get("city", "")
        entry["area"] = e.get("area") or entry.get("area", "")
        entry["category"] = e.get("category") or entry.get("category", "")
        # sticky once tripped — a series that ever showed a weekly/monthly
        # cadence doesn't get to re-qualify just because a later snapshot
        # happened to catch it during a quiet stretch
        entry["too_frequent"] = entry.get("too_frequent", False) or key in frequent_keys

        occ = entry["occurrences"].setdefault(year, {})
        if not occ:
            new_occurrences += 1
        occ.update({
            "date": start[:10],
            "title": title,
            "source_count": e.get("source_count", 1),
            "url": e.get("url", ""),
        })

    history_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text(json.dumps(store, indent=1), encoding="utf-8")
    return {"series_total": len(series_map), "new_series": new_series, "new_occurrences": new_occurrences}


# Holidays that keep a calendar date. An event ON one of these dates keeps
# the date; a "Christmas Celebration" on December 7 does not.
_FIXED_HOLIDAYS = {(1, 1), (2, 14), (3, 17), (6, 19), (7, 4), (10, 31), (11, 11),
                   (12, 24), (12, 25), (12, 31)}
# Not events: office closures and cancellations never make the annual lists.
_NOT_AN_EVENT = re.compile(r"\b(closed|closure|cancel+ed|no school)\b", re.I)
_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_ORD = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}
_MONTHS = ["January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"]


def _days_in_month(y: int, m: int) -> int:
    return ((date(y + (m == 12), m % 12 + 1, 1)) - date(y, m, 1)).days


def _nth_weekday(y: int, m: int, weekday: int, n: int) -> date:
    """n = 1..4, or -1 for the last such weekday of the month."""
    if n == -1:
        d = date(y, m, _days_in_month(y, m))
        while d.weekday() != weekday:
            d = d.fromordinal(d.toordinal() - 1)
        return d
    d = date(y, m, 1)
    while d.weekday() != weekday:
        d = d.fromordinal(d.toordinal() + 1)
    return d.fromordinal(d.toordinal() + 7 * (n - 1))


def _week_rules(d: date) -> list[int]:
    """Which 'nth weekday' rules this date satisfies (e.g. Oct 28 is both
    the 4th and the last Saturday)."""
    rules = [(d.day - 1) // 7 + 1] if d.day <= 28 else []
    if d.day + 7 > _days_in_month(d.year, d.month):
        rules.append(-1)
    return rules


def _occ_dates(occurrences: dict, exact_only: bool) -> list[date]:
    out = []
    for o in occurrences.values():
        if exact_only and o.get("approx"):
            continue
        try:
            out.append(date.fromisoformat(o["date"]))
        except (KeyError, ValueError):
            pass
    return sorted(out)


def predict(occurrences: dict, title: str = "", today: date | None = None) -> tuple[str | None, str]:
    """Next expected date, plus the rule behind it in words.

    Most annual events here keep a weekday (the 2nd Saturday of October), not
    a calendar date, so that's the default. A fixed calendar date is used for
    holidays, or when two exact years already fell on the same month/day.
    Approximate occurrences (dated by a news story, not a listing) are only
    used when there is nothing better, and the rule then says "around".
    The prediction is rolled forward to the first date on or after today."""
    today = today or date.today()
    exact = _occ_dates(occurrences, exact_only=True)
    approx = not exact
    dates = exact or _occ_dates(occurrences, exact_only=False)
    if not dates:
        return None, ""
    latest = dates[-1]
    same_md = len({(d.month, d.day) for d in dates}) == 1 and len(dates) >= 2
    fixed = (latest.month, latest.day) in _FIXED_HOLIDAYS or same_md

    if approx:
        def on(y):
            return date(y, latest.month, min(latest.day, _days_in_month(y, latest.month)))
        rule = f"around mid-{_MONTHS[latest.month - 1]}" if latest.day > 10 and latest.day < 21 \
            else f"around {_MONTHS[latest.month - 1]} {latest.day}"
    elif fixed:
        def on(y):
            return date(y, latest.month, min(latest.day, _days_in_month(y, latest.month)))
        rule = f"every {_MONTHS[latest.month - 1]} {latest.day}"
    else:
        # a rule every exact year agrees with; the latest year's own rule otherwise
        common = set(_week_rules(latest))
        for d in dates[:-1]:
            if d.month == latest.month and d.weekday() == latest.weekday():
                common &= set(_week_rules(d)) or common
        # several years all in the month's final week read as "last"
        # (Memorial Day); one year alone keeps its nth rule
        if -1 in common and len(dates) >= 2:
            n = -1
        else:
            n = sorted(common, key=lambda r: (r == -1, r))[0] if common else -1
        wd = latest.weekday()

        def on(y):
            return _nth_weekday(y, latest.month, wd, n)
        rule = f"{'last' if n == -1 else _ORD[n]} {_WEEKDAYS[wd]} of {_MONTHS[latest.month - 1]}"

    y = latest.year + 1
    nxt = on(y)
    while nxt < today:
        y += 1
        nxt = on(y)
    return nxt.isoformat(), rule


def _predict_next(occurrences: dict) -> str | None:
    return predict(occurrences)[0]


_MIN_ANNUAL_GAP_DAYS = 300   # loose enough for an event that shifts a few weeks year to year
_MAX_ANNUAL_GAP_DAYS = 400   # tight enough to exclude "just happened to cross a Dec/Jan boundary"


def _has_annual_spacing(occurrences: dict) -> bool:
    """True gap between two occurrences must actually read as 'about a year
    apart' — two distinct calendar-year *labels* aren't enough on their own.
    A weekly meetup that happens to have one instance on Dec 28 and another
    on Jan 31 carries two different year labels but is 34 days apart, not a
    year; a real annual festival a scrape window catches twice (once as it's
    approaching, once after it repeats) will be ~350-380 days apart."""
    dates = sorted(date.fromisoformat(o["date"]) for o in occurrences.values())
    return any(_MIN_ANNUAL_GAP_DAYS <= (b - a).days <= _MAX_ANNUAL_GAP_DAYS
               for a, b in zip(dates, dates[1:]))


def load_annual_decisions(path: Path) -> dict[str, str]:
    """series key -> 'confirm' | 'reject', from moderation/annual_decisions.csv
    (written by the owner through the admin page)."""
    import csv
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            key = (row.get("key") or "").strip()
            dec = (row.get("decision") or "").strip().lower()
            if key and dec in ("confirm", "reject"):
                out[key] = dec
    return out


WATCH_DAYS = 45   # "expected soon": predicted within this many days


def build_recurring_view(history: dict, decisions: dict[str, str] | None = None,
                         current_keys: set[str] | None = None,
                         today: date | None = None) -> dict:
    """Precompute the UI-ready recurring-events list from the raw history store.

    Owner decisions win: 'confirm' lists a series as confirmed annual even with
    one year seen; 'reject' hides it from both lists (kept in `rejected` so the
    admin page can undo it).

    `watch` is the "expected soon, not listed yet" list: confirmed or likely
    series predicted within WATCH_DAYS whose key isn't among `current_keys`
    (the series keys of everything published or queued this run). Without
    `current_keys` the watch list is left empty."""
    decisions = decisions or {}
    today = today or date.today()
    confirmed, likely, rejected = [], [], []
    for key, entry in history.get("series", {}).items():
        if entry.get("too_frequent"):
            continue  # a meetup/class, however titled — never an annual-event candidate
        if _NOT_AN_EVENT.search(entry.get("title", "")):
            continue  # "City Hall Closed", "Cancelled: ..."
        occurrences = entry.get("occurrences", {})
        years = sorted(occurrences)
        signal = annual_signal(entry.get("title", ""))
        nxt, rule = predict(occurrences, entry.get("title", ""), today)
        origins = sorted({o.get("origin", "scrape") for o in occurrences.values()})
        row = {
            "key": key,
            "title": entry.get("title", ""),
            "venue": entry.get("venue", ""),
            "city": entry.get("city", ""),
            "area": entry.get("area", ""),
            "category": entry.get("category", ""),
            "years_seen": years,
            "occurrence_count": len(years),
            "claimed_annual_number": signal["claimed_annual_number"],
            "signal_reasons": signal["reasons"],
            "last_date": occurrences[years[-1]]["date"] if years else None,
            "last_url": occurrences[years[-1]]["url"] if years else None,
            "predicted_next": nxt,
            "predicted_rule": rule,
            "evidence": origins,   # scrape / backfill-tribe / backfill-news
        }
        decision = decisions.get(key)
        row["owner_decision"] = decision or ""
        if decision == "reject":
            rejected.append(row)
        elif decision == "confirm" or (len(years) >= 2 and _has_annual_spacing(occurrences)):
            confirmed.append(row)
        elif signal["reasons"]:
            likely.append(row)
        # everything else (multi-year but not annually spaced, or single
        # occurrence with no context clue) -> not shown; too weak a claim

    confirmed.sort(key=lambda r: r["predicted_next"] or "")
    likely.sort(key=lambda r: r["predicted_next"] or "")
    watch = []
    if current_keys is not None:
        horizon = date.fromordinal(today.toordinal() + WATCH_DAYS).isoformat()
        for status, rows in (("confirmed", confirmed), ("likely", likely)):
            for r in rows:
                if r["predicted_next"] and today.isoformat() <= r["predicted_next"] <= horizon \
                        and r["key"] not in current_keys:
                    watch.append({**r, "status": status})
        watch.sort(key=lambda r: r["predicted_next"])
    return {
        "generated": datetime.now().isoformat(timespec="seconds"),
        "confirmed": confirmed,
        "likely": likely,
        "watch": watch,
        "rejected": rejected,
    }


def add_backfill(history: dict, events: list[dict], origin: str, approx: bool = False) -> dict:
    """File past occurrences found by `main.py backfill` into the archive.

    Only fills years a series doesn't already have, so a real scraped
    occurrence is never overwritten. Each added occurrence carries `origin`
    (backfill-tribe, backfill-news) and `approx` (True when the date is a
    news story's publication date, not the event's own date).

    The how-often guard runs per calendar year: a series showing two or more
    separate editions inside one past year is a meetup or class and gets
    `too_frequent`, exactly as a live snapshot would mark it."""
    series_map: dict = history.setdefault("series", {})
    by_key_year: dict[tuple[str, str], list[dict]] = {}
    for e in events:
        title, start = e.get("title") or "", e.get("start") or ""
        if not title or len(start) < 10:
            continue
        key = e.get("series_key") or series_key(title, e.get("area", ""))
        if not key or key.startswith("|"):
            continue
        by_key_year.setdefault((key, start[:4]), []).append(e)

    added_series = added_occ = frequent = 0
    for (key, year), evs in sorted(by_key_year.items()):
        try:
            ds = [date.fromisoformat(e["start"][:10]) for e in evs]
        except ValueError:
            continue
        entry = series_map.get(key)
        if entry is None:
            first = evs[0]
            entry = {"title": first["title"], "venue": first.get("venue", ""),
                     "city": first.get("city", ""), "area": first.get("area", ""),
                     "category": first.get("category", ""), "occurrences": {},
                     "too_frequent": False}
            series_map[key] = entry
            added_series += 1
        if not approx and _edition_cluster_count(ds) >= 2 and not entry.get("too_frequent"):
            entry["too_frequent"] = True
            frequent += 1
        if year in entry["occurrences"]:
            continue
        e = min(evs, key=lambda x: x["start"])
        entry["occurrences"][year] = {
            "date": e["start"][:10], "title": e["title"],
            "source_count": 1, "url": e.get("url", ""),
            "origin": origin, "approx": approx,
        }
        added_occ += 1
    return {"new_series": added_series, "new_occurrences": added_occ, "too_frequent": frequent}


def append_stats_snapshot(stats_path: Path, snapshot: dict) -> None:
    """Append today's run stats to the daily time series (never trimmed), replacing
    any existing entry for the same date (so a manual re-run doesn't double
    up)."""
    history = _load_json(stats_path, [])
    today = snapshot["date"]
    history = [row for row in history if row.get("date") != today]
    history.append(snapshot)
    history.sort(key=lambda r: r["date"])
    if STATS_HISTORY_MAX_DAYS and len(history) > STATS_HISTORY_MAX_DAYS:
        history = history[-STATS_HISTORY_MAX_DAYS:]
    stats_path.parent.mkdir(parents=True, exist_ok=True)
    stats_path.write_text(json.dumps(history, indent=1), encoding="utf-8")
