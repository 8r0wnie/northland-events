"""Scan published events for the data-quality bugs we've already met once.

    cd scraper && python quality.py            # counts per problem and source
    python quality.py --show encoded           # list the events behind one problem

Every check here is a bug that reached the live calendar before (CLAUDE.md
"Known issues"). A non-zero count after adding or changing an adapter is a
regression: find the source, fix the adapter, add a test.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from pathlib import Path

EVENTS = Path(__file__).resolve().parent.parent / "site" / "data" / "events.json"

CHECKS = {
    # links in a description (registration URLs) legitimately carry %2F etc.
    "encoded": ("URL-encoded text (%20…)", lambda e, d: len(re.findall(r"%[0-9A-Fa-f]{2}", re.sub(r"https?://\S+", "", d))) >= 3),
    "css": ("CSS in the description", lambda e, d: bool(re.search(r"\{[^{}]*:[^{}]*;[^{}]*\}", d))),
    "html": ("HTML tags or entities left", lambda e, d: bool(re.search(r"</?[a-z][a-z0-9]*[\s>/]|&[a-z]+;|&#\d+;", d))),
    "midnight": ("timed event at exactly 12:00 AM", lambda e, d: not e.get("all_day") and e["start"][11:16] == "00:00"),
    "small-hours": ("timed event starting 1-5 AM (time-zone slip?)", lambda e, d: not e.get("all_day")
                    and "01:00" <= e["start"][11:16] < "05:00"),
    "series-bar": ("timed event spanning 7+ days", lambda e, d: bool(
        e.get("end") and not e.get("all_day")
        and datetime.fromisoformat(e["end"]) - datetime.fromisoformat(e["start"]) > timedelta(days=6))),
    # models._fix_ampm_against_text fixes these at scrape time, so this stays 0
    "ampm": ("start time contradicted 12 h off by its own text (AM/PM slip)", lambda e, d: _ampm(e, d)),
    # review list, not a bug count: doors vs show, closing times and JV vs
    # varsity tip-offs differ legitimately; look for times that make no sense
    "time-vs-text": ("start differs from the one time its text names (review by hand)", lambda e, d: _vs_text(e, d)),
    "no-title": ("empty or one-character title", lambda e, d: len((e.get("title") or "").strip()) < 2),
    "stacked": ("one source repeats a title on a day or over a span (collapse.py missed it)",
                lambda e, d: id(e) in STACKED),
}
STACKED: set[int] = set()


def _start_and_named(e: dict, d: str):
    if e.get("all_day") or e.get("times"):
        return None, set()
    from models import clock_times
    return time(int(e["start"][11:13]), int(e["start"][14:16])), clock_times(e.get("title", "") + "\n" + d)


def _ampm(e: dict, d: str) -> bool:
    s, named = _start_and_named(e, d)
    return bool(s and named and s not in named and time((s.hour + 12) % 24, s.minute) in named)


def _vs_text(e: dict, d: str) -> bool:
    s, named = _start_and_named(e, d)
    return bool(s and len(named) == 1 and s not in named)


def find_stacked(events: list[dict]) -> set[int]:
    """Copies collapse.py should have folded: same source, title and city,
    on the same day or with a span reaching past a later copy's start."""
    norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for e in events:
        groups[(e["source_id"], norm(e["title"]), norm(e.get("city")))].append(e)
    out: set[int] = set()
    for es in groups.values():
        es.sort(key=lambda e: e["start"])
        for i, a in enumerate(es):
            for b in es[i + 1:]:
                if b["start"][:10] == a["start"][:10] or (a.get("end") and b["start"] < a["end"]):
                    out.update((id(a), id(b)))
    return out


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", choices=sorted(CHECKS), help="list the events behind one problem")
    args = ap.parse_args()

    events = json.loads(EVENTS.read_text(encoding="utf-8"))["events"]
    STACKED.update(find_stacked(events))
    hits: dict[str, list[dict]] = defaultdict(list)
    for e in events:
        desc = e.get("description") or ""
        for key, (_, test) in CHECKS.items():
            if test(e, desc):
                hits[key].append(e)

    if args.show:
        for e in hits[args.show]:
            print(f"{e['source_id']:28} {e['start'][:16]}  {e['title'][:60]}")
            if args.show in ("ampm", "time-vs-text"):
                _, named = _start_and_named(e, e.get("description") or "")
                print(f"{'':28} text names: {', '.join(t.strftime('%I:%M %p') for t in sorted(named))}")
        return
    print(f"{len(events)} published events")
    for key, (label, _) in CHECKS.items():
        rows = hits[key]
        top = Counter(e["source_id"] for e in rows).most_common(4)
        print(f"  {key:11} {len(rows):5}  {label}" + (f"  ← {top}" if rows else ""))


if __name__ == "__main__":
    main()
