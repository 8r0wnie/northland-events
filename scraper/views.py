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
- `search.json`: the text the calendar's search box looks through beyond the
  slim file (description and street address), lowercased and deduplicated
  (series share one text). The calendar fetches it the first time someone
  types a search, so the first page load stays small (2026-12-10).
- `tabling.json`: the full record of the tabling candidates, for tabling.html.
- `../events/*.html` and `sitemap.txt`: town pages and the sitemap list for
  search engines (seo.py), written only when `data_dir` sits in the site folder.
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
                 "state", "area", "category", "vanished")   # vanished: "No longer listed" (vanished.py)   # state: the list shows "City, ST" (2026-12-07 redesign)
SHARD_DIR = "ev"


def shard_key(fingerprint: str) -> str:
    return (fingerprint or "00")[:2].lower()


SEARCH_FILE = "search.json"


def search_index(published: list[dict]) -> dict:
    """{"texts": [unique text], "ev": {fingerprint: index into texts}}.
    The text is the description and address, lowercased with whitespace
    collapsed; the calendar adds it to what matchesSearch looks through.
    Events with neither are left out."""
    texts, at, ev = [], {}, {}
    for e in published:
        text = re.sub(r"\s+", " ", " ".join(filter(None, (e.get("description"), e.get("address"))))).strip().lower()
        if not text or not e.get("fingerprint"):
            continue
        if text not in at:
            at[text] = len(texts)
            texts.append(text)
        ev[e["fingerprint"]] = at[text]
    return {"texts": texts, "ev": ev}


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


REST_DAYS = 3                               # a shown event sits out the next 3 days
SEEN_KEEP_DAYS = 14                         # how long the "shown on" memory is kept


def pick_highlights(published: list[dict], featured: dict | None = None, today: date | None = None,
                    seen: dict | None = None) -> list[dict]:
    """Up to HIGHLIGHTS events for the slideshow, neutral by rule (Rule 3):
    happening in the next two weeks, with an https image from the posting,
    not a meeting, ranked by how many independent sites list it, then by
    browsable category, a description, and soonness. One per source, two per
    area and one per title (Bentleyville's nightly copies count once).
    `featured` (site/featured.json): "pin" [{fingerprint, image?}] go first;
    "hide" fingerprints and "hide_titles" substrings are left out.
    `seen` ({normalized title: "YYYY-MM-DD" last shown}) makes it rotate
    (owner, 2026-12-07): a title shown on any of the REST_DAYS days before
    today sits out, unless there aren't enough others to fill the slideshow.
    A second run on the same day picks the same events again."""
    featured = featured or {}
    today = today or datetime.now(ZoneInfo("America/Chicago")).date()
    horizon = today + timedelta(days=HIGHLIGHT_DAYS - 1)
    hide = set(featured.get("hide") or [])
    hide_titles = [h.lower() for h in featured.get("hide_titles") or [] if h]
    by_fp = {e.get("fingerprint"): e for e in published}

    def usable(e: dict) -> bool:
        first, last = _days(e)
        return (last >= today and first <= horizon and e.get("fingerprint") not in hide
                and not e.get("vanished")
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
    rest_from = today - timedelta(days=REST_DAYS)

    def resting(e: dict) -> bool:
        shown = (seen or {}).get(_norm_title(e["title"]))
        return bool(shown and rest_from.isoformat() <= shown < today.isoformat())

    per_source, per_area = {}, {}
    ranked = sorted(pool, key=lambda e: (-score(e), e["start"]))
    # first the events that haven't been shown lately, then (if short) the rest
    for e in [e for e in ranked if not resting(e)] + [e for e in ranked if resting(e)]:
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


def update_seen(seen: dict | None, picks: list[dict], published: list[dict], today: date) -> dict:
    """The "last shown" memory after today's picks, trimmed to SEEN_KEEP_DAYS."""
    by_fp = {e.get("fingerprint"): e for e in published}
    keep_from = (today - timedelta(days=SEEN_KEEP_DAYS)).isoformat()
    out = {t: d for t, d in (seen or {}).items() if d >= keep_from}
    for h in picks:
        e = by_fp.get(h["fingerprint"])
        if e:
            out[_norm_title(e["title"])] = today.isoformat()
    return dict(sorted(out.items()))


SEEN_FILE = "highlights_seen.json"          # rotation memory; committed by CI, never read by pages


def write_views(data_dir: Path, published: list[dict], generated: str, today: date | None = None) -> None:
    compact = {"separators": (",", ":"), "ensure_ascii": False}
    today = today or datetime.now(ZoneInfo("America/Chicago")).date()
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
    seen_path = data_dir / SEEN_FILE
    try:
        seen = json.loads(seen_path.read_text(encoding="utf-8")).get("shown", {})
    except (OSError, ValueError, AttributeError):
        seen = {}
    highlights = pick_highlights(published, featured, today, seen)
    seen_path.write_text(json.dumps({"_help": "Regional highlights rotation: normalized title -> last day shown "
                                     "(scraper/views.py). Safe to delete; it only resets the rotation.",
                                     "shown": update_seen(seen, highlights, published, today)},
                                    indent=1, ensure_ascii=False), encoding="utf-8")
    (data_dir / "events_public.json").write_text(
        json.dumps({**meta, "shards": SHARD_DIR, "search": SEARCH_FILE, "highlights": highlights,
                    "events": [public_event(e) for e in published]}, **compact),
        encoding="utf-8")
    (data_dir / SEARCH_FILE).write_text(
        json.dumps({"generated": generated, **search_index(published)}, **compact), encoding="utf-8")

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

    # town pages + sitemap list for search engines (seo.py), only into a real
    # site folder (tests write views into a bare temp folder)
    if (data_dir.parent / "index.html").exists():
        from seo import write_seo
        write_seo(data_dir.parent, published, today)

    tabling = [e for e in published if e.get("tabling")]
    (data_dir / "tabling.json").write_text(
        json.dumps({"generated": generated, "count": len(tabling), "events": tabling}, **compact),
        encoding="utf-8")
