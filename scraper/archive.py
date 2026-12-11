"""The long-term archive: everything a scrape saw, kept so it can be studied later.

`events.json` is a rolling window and `event_history.json` keeps one date per
series per year. This keeps the rest (Rule 5: append and update, never trim):

archive/events/<YYYY-MM>.jsonl
    One line per event (by fingerprint), filed by the month it starts, sorted
    by start then fingerprint so daily diffs stay small. Each record is the
    event's latest full listing plus what we learned watching it:
      first_seen, last_seen   dates (Central) the scrape first / last saw it
      days_seen               how many runs saw it
      status                  "published" or "queued" (the latest run's)
      ever_published          true once any run published it
      source_ids              every registry id that ever carried it
      sources                 every {name, url} that ever carried it
      changes                 [{date, field, from, to}] for start, end, venue,
                              category and status, newest last, capped at 20
    An event that stops being seen before it starts was withdrawn, moved to
    another date (a new fingerprint) or lost its source: last_seen < start.

archive/source_runs/<YYYY>.csv
    One row per source per full run: date, source, events, queued, carried,
    detail (the adapter's report, cut to 160 characters). A re-run on the
    same day replaces that day's rows.

Only a full `scrape` writes here, never `scrape --only` (Rule 6).
`insights.py` reads both.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from models import fingerprint_of

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE_DIR = ROOT / "archive"
EVENTS_DIR = ARCHIVE_DIR / "events"
RUNS_DIR = ARCHIVE_DIR / "source_runs"

# the listing fields kept from each run (the latest run wins)
FIELDS = ("title", "start", "end", "all_day", "times", "venue", "address", "city", "state",
          "area", "category", "price", "url", "image", "description", "verification",
          "source_count", "inferred", "corrected", "tabling", "tabling_priority",
          "tabling_fit", "tabling_reasons", "reason")
TRACKED = ("start", "end", "venue", "category", "status")
MAX_CHANGES = 20
RUN_COLUMNS = ("date", "source", "events", "queued", "carried", "detail")


def _fp(e: dict) -> str:
    return e.get("fingerprint") or fingerprint_of(
        e.get("title", ""), (e.get("start") or "")[:10], e.get("city", ""))


def _month_path(month: str) -> Path:
    return EVENTS_DIR / f"{month}.jsonl"


def _load_month(month: str) -> dict[str, dict]:
    path = _month_path(month)
    out: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                out[rec["fp"]] = rec
    return out


def _write_month(month: str, records: dict[str, dict]) -> None:
    lines = [json.dumps(r, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
             for r in sorted(records.values(), key=lambda r: (r.get("start", ""), r["fp"]))]
    text = "\n".join(lines) + "\n"
    path = _month_path(month)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def record_events(published: list[dict], queued: list[dict], day: str,
                  name_to_id: dict[str, str] | None = None) -> dict:
    """File this run's events into the ledger. `day` is the run's Central date.
    Returns {"new": n, "updated": n, "changed": n}."""
    name_to_id = name_to_id or {}
    seen: dict[str, tuple[dict, str]] = {}
    for status, events in (("queued", queued), ("published", published)):
        for e in events:  # published last: it wins when one event is in both
            if e.get("title") and e.get("start"):
                seen[_fp(e)] = (e, status)

    by_month: dict[str, list[tuple[str, dict, str]]] = {}
    for fp, (e, status) in seen.items():
        by_month.setdefault(e["start"][:7], []).append((fp, e, status))

    counts = {"new": 0, "updated": 0, "changed": 0}
    for month, items in by_month.items():
        records = _load_month(month)
        # an event moved to another month keeps its old line there; that's the
        # record of where it used to be (and the new line notes nothing).
        for fp, e, status in items:
            rec = records.get(fp)
            listing = {k: e[k] for k in FIELDS if e.get(k) not in (None, "", [], False)}
            listing["status"] = status
            ids = set(e.get("source_ids") or [])
            if e.get("source_id"):
                ids.add(e["source_id"])
            ids |= {name_to_id[s["name"]] for s in e.get("sources") or []
                    if s.get("name") in name_to_id}
            if rec is None:
                rec = {"fp": fp, "first_seen": day, "last_seen": day, "days_seen": 1,
                       "ever_published": status == "published",
                       "source_ids": sorted(ids), "sources": e.get("sources") or [],
                       "changes": [], **listing}
                records[fp] = rec
                counts["new"] += 1
                continue
            if rec["last_seen"] == day:   # a re-run on the same day
                pass
            else:
                rec["days_seen"] = rec.get("days_seen", 0) + 1
                rec["last_seen"] = day
            for f in TRACKED:
                old, new = rec.get(f, ""), listing.get(f, "")
                if old != new:
                    rec.setdefault("changes", []).append(
                        {"date": day, "field": f, "from": old, "to": new})
                    counts["changed"] += 1
            rec["changes"] = rec.get("changes", [])[-MAX_CHANGES:]
            for k in FIELDS:              # drop fields the latest listing no longer has
                rec.pop(k, None)
            rec.update(listing)
            rec["ever_published"] = rec.get("ever_published", False) or status == "published"
            rec["source_ids"] = sorted(set(rec.get("source_ids", [])) | ids)
            known = {(s.get("name"), s.get("url")) for s in rec.get("sources", [])}
            rec["sources"] = rec.get("sources", []) + [
                s for s in e.get("sources") or [] if (s.get("name"), s.get("url")) not in known]
            counts["updated"] += 1
        _write_month(month, records)
    return counts


def record_source_runs(report: list[dict], queued: dict[str, int], day: str) -> int:
    """Append this run's per-source results to archive/source_runs/<year>.csv."""
    path = RUNS_DIR / f"{day[:4]}.csv"
    rows: list[dict] = []
    if path.exists():
        rows = [r for r in csv.DictReader(io.StringIO(path.read_text(encoding="utf-8")))
                if r.get("date") != day]
    for r in report:
        detail = " ".join((r.get("detail") or "").split())[:160]
        rows.append({"date": day, "source": r["source"], "events": r["events"],
                     "queued": queued.get(r["source"], 0),
                     "carried": "1" if "carried forward" in (r.get("detail") or "") else "",
                     "detail": detail})
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=RUN_COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(sorted(rows, key=lambda r: (r["date"], r["source"])))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(buf.getvalue(), encoding="utf-8")
    return len(report)


def seed_from_git() -> None:
    """One-off: replay every committed events.json / review_queue.json /
    last_run.json, oldest first, so the ledger starts with real first-seen
    dates (the data goes back to 2026-09-02). Refuses if the ledger exists."""
    import subprocess
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from registry import load_sources

    if EVENTS_DIR.exists() and any(EVENTS_DIR.glob("*.jsonl")):
        raise SystemExit("archive/events already has data; seeding would replay over it")

    def git(*a: str) -> str:
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True,
                              encoding="utf-8", check=False).stdout

    def show(commit: str, path: str):
        text = git("show", f"{commit}:{path}")
        try:
            return json.loads(text) if text else None
        except ValueError:
            return None

    central = ZoneInfo("America/Chicago")
    commits = []
    for line in git("log", "--format=%H %aI", "--", "site/data/events.json",
                    "scraper/output/last_run.json").splitlines():
        h, when = line.split()
        commits.append((datetime.fromisoformat(when).astimezone(central), h))
    commits.sort()
    name_to_id = {s.name: s.id for s in load_sources()}
    for when, h in commits:
        day = when.date().isoformat()
        ev = show(h, "site/data/events.json")
        q = show(h, "site/data/review_queue.json") or {}
        if ev:
            c = record_events(ev.get("events", []), q.get("events", []), day, name_to_id)
            print(day, h[:7], c)
        run = show(h, "scraper/output/last_run.json")
        if run and run.get("sources"):
            record_source_runs(run["sources"], {}, day)


def load_events(months: list[str] | None = None) -> list[dict]:
    """Every ledger record, or those of the given YYYY-MM months."""
    if not EVENTS_DIR.exists():
        return []
    paths = sorted(EVENTS_DIR.glob("*.jsonl"))
    if months:
        paths = [p for p in paths if p.stem in months]
    out = []
    for p in paths:
        out.extend(_load_month(p.stem).values())
    return out


def load_source_runs() -> list[dict]:
    if not RUNS_DIR.exists():
        return []
    rows = []
    for p in sorted(RUNS_DIR.glob("*.csv")):
        rows.extend(csv.DictReader(io.StringIO(p.read_text(encoding="utf-8"))))
    return rows


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--seed-from-git"]:
        seed_from_git()
    else:
        print("usage: python archive.py --seed-from-git   (one-off; see the module docstring)")
