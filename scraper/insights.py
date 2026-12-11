"""What the archive can tell us. Reads archive/ (archive.py), writes nothing.

    python insights.py                 # every section
    python insights.py sources         # one section: lead, withdrawn, sources, areas, reliability
    python insights.py --since 2026-11-01

Sections:
  lead         how far ahead events are first listed, by category
  withdrawn    events that vanished before they started, by source
  sources      what each source adds: events, events no one else had, share confirmed
  areas        events per area per month (by start month)
  reliability  per source: share of runs with events, carried-forward runs, last zero
"""
from __future__ import annotations

import argparse
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date

import archive

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# the ledger starts 2026-09-02: events already listed then have no real lead time
LEDGER_START = "2026-09-03"


def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


def lead(events: list[dict]) -> None:
    print("\n== Lead time: days between first listed and the event ==")
    by_cat: dict[str, list[int]] = defaultdict(list)
    for e in events:
        if e["first_seen"] < LEDGER_START:
            continue
        days = (_d(e["start"]) - _d(e["first_seen"])).days
        if days >= 0:
            by_cat[e.get("category", "?")].append(days)
    print(f"{'category':14} {'events':>7} {'median':>7} {'<7 days':>8} {'>60 days':>9}")
    for cat, ds in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
        short = sum(d < 7 for d in ds) / len(ds)
        long_ = sum(d > 60 for d in ds) / len(ds)
        print(f"{cat:14} {len(ds):7} {statistics.median(ds):7.0f} {short:8.0%} {long_:9.0%}")


def withdrawn(events: list[dict], today: str) -> None:
    print("\n== Withdrawn: last seen before the event started (and the start has passed) ==")
    print("(cancelled, re-dated or retitled: a new date or title is a new fingerprint)")
    gone = [e for e in events if e["start"][:10] < today and e["last_seen"] < e["start"][:10]
            and (_d(e["start"]) - _d(e["last_seen"])).days > 1]
    print(f"{len(gone)} of {sum(e['start'][:10] < today for e in events)} past events")
    by_src = Counter(sid for e in gone for sid in e.get("source_ids", [])[:1])
    for sid, n in by_src.most_common(15):
        print(f"  {n:5}  {sid}")


def sources(events: list[dict]) -> None:
    print("\n== Sources: events carried, events only this source had, share also elsewhere ==")
    total, alone, shared = Counter(), Counter(), Counter()
    for e in events:
        ids = e.get("source_ids", [])
        for sid in ids:
            total[sid] += 1
            if len(ids) == 1:
                alone[sid] += 1
            else:
                shared[sid] += 1
    print(f"{'source':38} {'events':>7} {'only':>6} {'shared':>7}")
    for sid, n in total.most_common(40):
        print(f"{sid[:38]:38} {n:7} {alone[sid]:6} {shared[sid] / n:7.0%}")
    print(f"... {len(total)} sources in all; 'only' = no other source listed it")


def areas(events: list[dict]) -> None:
    print("\n== Events per area per start month ==")
    grid: dict[str, Counter] = defaultdict(Counter)
    months = sorted({e["start"][:7] for e in events})
    for e in events:
        grid[e.get("area") or "?"][e["start"][:7]] += 1
    print(f"{'area':22}" + "".join(f"{m[2:]:>7}" for m in months))
    for area, c in sorted(grid.items(), key=lambda kv: -sum(kv[1].values()))[:30]:
        print(f"{area[:22]:22}" + "".join(f"{c[m]:7}" for m in months))


def reliability(runs: list[dict]) -> None:
    print("\n== Source reliability over every recorded run ==")
    by: dict[str, list[dict]] = defaultdict(list)
    for r in runs:
        by[r["source"]].append(r)
    rows, never = [], []
    for sid, rs in by.items():
        if not any(int(r["events"] or 0) for r in rs):
            never.append(f"{sid} ({len(rs)})")
            continue
        ok = sum(int(r["events"] or 0) > 0 and not r["carried"] for r in rs)
        carried = sum(bool(r["carried"]) for r in rs)
        zero = [r["date"] for r in rs if int(r["events"] or 0) == 0]
        rows.append((ok / len(rs), sid, len(rs), carried, zero[-1] if zero else ""))
    print(f"{'source':38} {'runs':>5} {'fresh':>6} {'carried':>8}  last empty")
    for share, sid, n, carried, last0 in sorted(rows)[:40]:
        print(f"{sid[:38]:38} {n:5} {share:6.0%} {carried:8}  {last0}")
    print(f"... least reliable 40 of {len(rows)} that have produced events")
    print(f"\nNever produced an event in any recorded run ({len(never)}; runs in brackets):")
    print("  " + ", ".join(sorted(never)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("section", nargs="?", default="all")
    ap.add_argument("--since", default="", help="only events starting on/after YYYY-MM-DD")
    args = ap.parse_args()
    events = [e for e in archive.load_events() if e.get("start", "") >= args.since]
    today = date.today().isoformat()
    published = [e for e in events if e.get("ever_published")]
    print(f"archive: {len(events)} events ({len(published)} ever published), "
          f"first seen {min((e['first_seen'] for e in events), default='-')}")
    run = {"lead": lambda: lead(published), "withdrawn": lambda: withdrawn(published, today),
           "sources": lambda: sources(published), "areas": lambda: areas(published),
           "reliability": lambda: reliability(archive.load_source_runs())}
    for name, fn in run.items():
        if args.section in ("all", name):
            fn()


if __name__ == "__main__":
    main()
