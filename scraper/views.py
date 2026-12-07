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
- `highlights` inside `events_public.json`: up to 6 "Regional highlights" for
  the calendar's slideshow, each with the event's own image (see
  `pick_highlights`). The owner can pin or hide picks in `site/featured.json`.

`events.json` is still written, unchanged, as the source of truth and the
fallback: every page drops back to it if a view is missing, and rolling back
this change is a plain revert (docs/DEPLOY.md §3, "Rolling back the data split").
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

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


# ── Regional highlights ─────────────────────────────────────────────────
HIGHLIGHTS = 6
HIGHLIGHT_DAYS = 14                         # today and the next 13 days
_BROWSE_CATS = {"music", "arts", "family", "holiday", "food-drink", "sports-rec"}
_NOT_HIGHLIGHT = re.compile(r"\b(?:meeting|board|committee|council|commission|hearing|closed|cancel+ed|postponed)\b", re.I)


def _norm_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def _days(e: dict) -> tuple[date, date]:
    first = datetime.fromisoformat(e["start"]).date()
    last = datetime.fromisoformat(e["end"]).date() if e.get("end") else first
    return first, max(first, last)


def pick_highlights(published: list[dict], featured: dict | None = None, today: date | None = None) -> list[dict]:
    """Up to HIGHLIGHTS events for the slideshow, neutral by rule (Rule 3):
    happening in the next two weeks, with an https image from the posting,
    not a meeting, ranked by how many independent sites list it, then by
    browsable category, a description, and soonness. One per source, two per
    area and one per title (Bentleyville's nightly copies count once).
    `featured` (site/featured.json): "pin" [{fingerprint, image?}] go first;
    "hide" fingerprints and "hide_titles" substrings are left out."""
    featured = featured or {}
    today = today or datetime.now(ZoneInfo("America/Chicago")).date()
    horizon = today + timedelta(days=HIGHLIGHT_DAYS - 1)
    hide = set(featured.get("hide") or [])
    hide_titles = [h.lower() for h in featured.get("hide_titles") or [] if h]
    by_fp = {e.get("fingerprint"): e for e in published}

    def usable(e: dict) -> bool:
        first, last = _days(e)
        return (last >= today and first <= horizon and e.get("fingerprint") not in hide
                and not any(h in e["title"].lower() for h in hide_titles))

    out, seen_titles = [], set()
    for pin in featured.get("pin") or []:
        e = by_fp.get(pin.get("fingerprint") if isinstance(pin, dict) else pin)
        img = (pin.get("image") if isinstance(pin, dict) else None) or (e or {}).get("image") or ""
        if e and usable(e) and img.startswith(("https://", "img/")):
            out.append({"fingerprint": e["fingerprint"], "image": img, "pinned": True})
            seen_titles.add(_norm_title(e["title"]))

    def score(e: dict) -> float:
        first, _ = _days(e)
        return (3 * min(e.get("source_count") or 1, 4) + (2 if e.get("category") in _BROWSE_CATS else 0)
                + (1 if e.get("description") else 0) - 0.15 * max(0, (first - today).days))

    pool = [e for e in published
            if usable(e) and (e.get("image") or "").startswith("https://") and not e.get("inferred")
            and e.get("category") != "other" and not _NOT_HIGHLIGHT.search(e["title"])]
    per_source, per_area = {}, {}
    for e in sorted(pool, key=lambda e: (-score(e), e["start"])):
        if len(out) >= HIGHLIGHTS:
            break
        t, src, area = _norm_title(e["title"]), e.get("source_id"), e.get("area") or ""
        if t in seen_titles or per_source.get(src, 0) >= 1 or per_area.get(area, 0) >= 2:
            continue
        seen_titles.add(t)
        per_source[src] = per_source.get(src, 0) + 1
        per_area[area] = per_area.get(area, 0) + 1
        out.append({"fingerprint": e["fingerprint"], "image": e["image"]})
    return out


def write_views(data_dir: Path, published: list[dict], generated: str) -> None:
    compact = {"separators": (",", ":"), "ensure_ascii": False}
    meta = {
        "generated": generated,
        "count": len(published),
        "areas": sorted({e["area"] for e in published if e.get("area")}),
        "categories": sorted({e["category"] for e in published if e.get("category")}),
    }
    featured_file = data_dir.parent / "featured.json"      # site/featured.json, owner-edited
    try:
        featured = json.loads(featured_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        featured = {}
    highlights = pick_highlights(published, featured)
    (data_dir / "events_public.json").write_text(
        json.dumps({**meta, "shards": SHARD_DIR, "highlights": highlights,
                    "events": [public_event(e) for e in published]}, **compact),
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
