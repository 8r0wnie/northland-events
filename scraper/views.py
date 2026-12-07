"""Smaller views of the published events, so pages and the Worker load less.

`events.json` (the full record) is ~8 MB, and every calendar visitor used to
download and parse all of it. Since 2026-12-07 the scrape also writes:

- `events_public.json`: what the calendar needs to draw the grid, filter and
  search (title, times, place, category, source names), compact. About a
  third of the size.
- `ev/<xx>.json`: the full record of every event, sharded by the first two hex
  characters of its fingerprint (256 files, ~30 events each). The calendar
  fetches one shard when someone opens an event. The Worker (worker/index.js)
  reads one shard to check a report or rating, instead of parsing all of
  events.json inside the free plan's ~10 ms CPU budget.
- `tabling.json`: the full record of the tabling candidates, for tabling.html.

`events.json` is still written, unchanged, as the source of truth and the
fallback: every page drops back to it if a view is missing, and rolling back
this change is a plain revert (docs/DEPLOY.md §3, "Rolling back the data split").
"""
from __future__ import annotations

import json
from pathlib import Path

# fields events_public.json keeps; anything else (description, link, price,
# address, image, tabling fields) comes from the event's shard on click
PUBLIC_FIELDS = ("fingerprint", "title", "start", "end", "all_day", "times", "venue", "city",
                 "state", "area", "category")   # state: the list shows "City, ST" (2026-12-07 redesign)
SHARD_DIR = "ev"


def shard_key(fingerprint: str) -> str:
    return (fingerprint or "00")[:2].lower()


def public_event(e: dict) -> dict:
    out = {k: e[k] for k in PUBLIC_FIELDS if e.get(k) not in (None, "", False, [])}
    names = [s.get("name") for s in e.get("sources") or [] if s.get("name")]
    if names:
        out["sources"] = names          # names only: the calendar searches them
    return out


def write_views(data_dir: Path, published: list[dict], generated: str) -> None:
    compact = {"separators": (",", ":"), "ensure_ascii": False}
    meta = {
        "generated": generated,
        "count": len(published),
        "areas": sorted({e["area"] for e in published if e.get("area")}),
        "categories": sorted({e["category"] for e in published if e.get("category")}),
    }
    (data_dir / "events_public.json").write_text(
        json.dumps({**meta, "shards": SHARD_DIR, "events": [public_event(e) for e in published]}, **compact),
        encoding="utf-8")

    shards: dict[str, list[dict]] = {f"{i:02x}": [] for i in range(256)}
    for e in published:
        shards.setdefault(shard_key(e.get("fingerprint", "")), []).append(e)
    sd = data_dir / SHARD_DIR
    sd.mkdir(parents=True, exist_ok=True)
    for old in sd.glob("*.json"):       # every shard is rewritten; drop any stray file
        if old.stem not in shards:
            old.unlink()
    for key, evs in shards.items():
        (sd / f"{key}.json").write_text(json.dumps({"generated": generated, "events": evs}, **compact),
                                        encoding="utf-8")

    tabling = [e for e in published if e.get("tabling")]
    (data_dir / "tabling.json").write_text(
        json.dumps({"generated": generated, "count": len(tabling), "events": tabling}, **compact),
        encoding="utf-8")
