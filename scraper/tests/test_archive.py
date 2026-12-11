"""The long-term archive (archive.py): the event ledger and the source run log."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

import archive  # noqa: E402
from models import Event, fingerprint_of  # noqa: E402
from datetime import datetime  # noqa: E402


def _use_tmp():
    d = Path(tempfile.mkdtemp())
    archive.EVENTS_DIR = d / "events"
    archive.RUNS_DIR = d / "runs"
    return d


def ev(**kw):
    e = {"title": "Winter Fest", "start": "2027-01-16T10:00:00", "city": "Ely", "area": "Ely",
         "venue": "Whiteside Park", "category": "community", "source_id": "ely-chamber",
         "sources": [{"name": "Ely Chamber", "url": "https://ely.org/a"}],
         "description": "Snow sculptures."}
    e.update(kw)
    e["fingerprint"] = fingerprint_of(e["title"], e["start"][:10], e["city"])
    return e


def test_fingerprint_matches_event():
    e = Event(source_id="x", title="Winter Fest!", start=datetime(2027, 1, 16, 10), city="Ely")
    assert e.fingerprint == fingerprint_of("Winter Fest!", "2027-01-16", "Ely")


def test_first_seen_days_seen_and_changes():
    _use_tmp()
    archive.record_events([ev()], [], "2026-12-01", {"Ely Chamber": "ely-chamber"})
    archive.record_events([ev()], [], "2026-12-01")          # same-day re-run
    archive.record_events([ev(venue="Ely Arena", start="2027-01-16T11:00:00",
                              sources=[{"name": "Visit Ely", "url": "https://v/b"}],
                              source_id="visit-ely")], [], "2026-12-03")
    [r] = archive.load_events()
    assert r["first_seen"] == "2026-12-01" and r["last_seen"] == "2026-12-03"
    assert r["days_seen"] == 2 and r["ever_published"] and r["status"] == "published"
    assert r["venue"] == "Ely Arena" and r["description"] == "Snow sculptures."
    assert {c["field"] for c in r["changes"]} == {"venue", "start"}
    assert r["source_ids"] == ["ely-chamber", "visit-ely"]
    assert [s["name"] for s in r["sources"]] == ["Ely Chamber", "Visit Ely"]


def test_queued_then_published_and_months():
    _use_tmp()
    q = ev(title="Pop-up Market", start="2027-02-03T09:00:00")
    q.pop("fingerprint")                      # queue items carry no fingerprint
    archive.record_events([], [q], "2026-12-01")
    archive.record_events([ev(title="Pop-up Market", start="2027-02-03T09:00:00")], [], "2026-12-02")
    recs = archive.load_events(["2027-02"])
    assert len(recs) == 1 and recs[0]["status"] == "published" and recs[0]["ever_published"]
    assert recs[0]["changes"][-1] == {"date": "2026-12-02", "field": "status",
                                      "from": "queued", "to": "published"}
    assert (archive.EVENTS_DIR / "2027-02.jsonl").exists()


def test_source_runs_replace_same_day():
    _use_tmp()
    rep = [{"source": "a", "events": 3, "detail": "tribe"},
           {"source": "b", "events": 0, "detail": "x  [carried forward from 2026-12-01]"}]
    archive.record_source_runs(rep, {"a": 1}, "2026-12-02")
    archive.record_source_runs(rep, {"a": 2}, "2026-12-02")
    archive.record_source_runs(rep, {}, "2026-12-03")
    rows = archive.load_source_runs()
    assert len(rows) == 4
    a2 = [r for r in rows if r["date"] == "2026-12-02" and r["source"] == "a"][0]
    assert a2["queued"] == "2" and a2["events"] == "3"
    assert [r["carried"] for r in rows if r["source"] == "b"] == ["1", "1"]


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print("ok  ", t.__name__)
    print(f"ok: {len(tests)} archive tests")
