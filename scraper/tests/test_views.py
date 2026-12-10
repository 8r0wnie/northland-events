"""Slim calendar file, per-event shards and the tabling file (views.py).

    cd scraper && python tests/test_views.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from views import PUBLIC_FIELDS, shard_key, write_views  # noqa: E402


def _event(fp, title, **kw):
    e = {"fingerprint": fp, "title": title, "start": "2026-12-20T10:00:00-06:00", "end": None,
         "all_day": False, "venue": "Park", "city": "Ely", "area": "Ely", "state": "MN",
         "category": "family", "description": "A long description " * 20, "url": "https://x.org/e",
         "price": "Free", "image": "https://x.org/i.jpg", "address": "1 Main St",
         "sources": [{"name": "Ely Chamber", "url": "https://ely.org"}], "source_id": "ely",
         "verification": "trusted", "tabling": False}
    e.update(kw)
    return e


def test_views_round_trip():
    events = [_event("aefa9d48871f4214", "Harvest Fest", tabling=True, tabling_priority="top"),
              _event("ae00000000000001", "Story Time"),
              _event("0b12345678901234", "Ski Race", times=["9:00 AM", "1:00 PM"])]
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        write_views(d, events, "2026-12-07T12:00:00Z")
        pub = json.loads((d / "events_public.json").read_text(encoding="utf-8"))
        assert pub["count"] == 3 and pub["shards"] == "ev" and pub["areas"] == ["Ely"], pub
        for e in pub["events"]:
            assert set(e) <= set(PUBLIC_FIELDS) | {"sources"}, e
            assert "description" not in e and "url" not in e and "tabling" not in e
            assert e["sources"] == ["Ely Chamber"]
        assert pub["events"][2]["times"] == ["9:00 AM", "1:00 PM"]
        # every one of the 256 shards exists, and each event is whole in its own
        assert len(list((d / "ev").glob("*.json"))) == 256
        for e in events:
            shard = json.loads((d / "ev" / f"{shard_key(e['fingerprint'])}.json").read_text(encoding="utf-8"))
            assert e in shard["events"], e["title"]
        assert len(json.loads((d / "ev" / "ae.json").read_text(encoding="utf-8"))["events"]) == 2
        tab = json.loads((d / "tabling.json").read_text(encoding="utf-8"))
        assert [e["title"] for e in tab["events"]] == ["Harvest Fest"] and "tabling_priority" in tab["events"][0]
        # a rerun with fewer events leaves no stale event behind
        write_views(d, events[2:], "2026-12-08T12:00:00Z")
        assert json.loads((d / "ev" / "ae.json").read_text(encoding="utf-8"))["events"] == []


def test_highlights_are_neutral_and_overridable():
    from datetime import date
    from views import pick_highlights
    today = date(2026, 12, 7)
    ev = lambda fp, title, start, **kw: _event(fp, title, start=start, **kw)
    events = [
        ev("a1", "Bentleyville Tour of Lights", "2026-12-07T17:00:00", source_count=3, source_id="vd"),
        ev("a2", "Bentleyville Tour of Lights", "2026-12-08T17:00:00", source_count=3, source_id="pdd"),  # nightly copy
        ev("b1", "A Christmas Story", "2026-12-10T18:30:00", source_count=4, source_id="norshor", category="arts"),
        ev("c1", "City Council Meeting", "2026-12-08T18:00:00", source_count=4, source_id="city"),
        ev("d1", "No Picture Night", "2026-12-09T19:00:00", source_count=4, source_id="np", image=""),
        ev("e1", "Plain-http Picture", "2026-12-09T19:00:00", source_id="hp", image="http://x.org/i.jpg"),
        ev("f1", "Too Far Ahead", "2027-01-30T19:00:00", source_count=4, source_id="far"),
        ev("g1", "Second Vd Event", "2026-12-09T19:00:00", source_id="vd", area="Hayward"),      # one per source
        ev("h1", "Text-read", "2026-12-09T19:00:00", source_id="posts", inferred=True),
        ev("i1", "Ongoing Exhibit", "2026-11-01T00:00:00", end="2027-01-10T23:59:59", all_day=True,
           source_id="museum", area="Duluth", category="arts"),
    ]
    got = [h["fingerprint"] for h in pick_highlights(events, {}, today)]
    assert got[:2] == ["b1", "a1"] and "i1" in got, got
    for fp in ("a2", "c1", "d1", "e1", "f1", "g1", "h1"):
        assert fp not in got, (fp, got)
    assert all(h["image"].startswith("https://") for h in pick_highlights(events, {}, today))
    # the owner pins (even with its own image) and hides
    got = pick_highlights(events, {"pin": [{"fingerprint": "f1x"}, {"fingerprint": "d1", "image": "img/d.jpg"}],
                                   "hide": ["b1"], "hide_titles": ["bentleyville"]}, today)
    assert got[0] == {"fingerprint": "d1", "image": "img/d.jpg", "pinned": True}, got
    assert not {"b1", "a1", "a2"} & {h["fingerprint"] for h in got}, got


def test_highlights_rotate_daily():
    from datetime import date, timedelta
    from views import write_views
    # 12 eligible events in 12 areas from 12 sources: room for two full days
    events = [_event(f"{i:02x}" + "0" * 14, f"Show {i}", start="2026-12-10T19:00:00", area=f"Town {i}",
                     source_id=f"src{i}", source_count=1 + (i % 3)) for i in range(12)]
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        picks = lambda: [h["fingerprint"] for h in
                         json.loads((d / "events_public.json").read_text(encoding="utf-8"))["highlights"]]
        day1 = date(2026, 12, 7)
        write_views(d, events, "g", today=day1)
        first = picks()
        write_views(d, events, "g", today=day1)                 # a second run the same day
        assert picks() == first, "same day, same picks"
        write_views(d, events, "g", today=day1 + timedelta(days=1))
        second = picks()
        assert len(second) == 6 and not set(first) & set(second), (first, second)
        # day 3: everything has been shown within 3 days, so the best ones fill in again
        write_views(d, events, "g", today=day1 + timedelta(days=2))
        assert len(picks()) == 6
        seen = json.loads((d / "highlights_seen.json").read_text(encoding="utf-8"))["shown"]
        assert len(seen) == 12 and all(v.startswith("2026-12-0") for v in seen.values()), seen


def test_search_index_holds_descriptions():
    # the slim file has no descriptions; search.json carries them, deduplicated
    events = [_event("aa00000000000001", "Story Time", description="Puppets and  SONGS\nfor kids"),
              _event("aa00000000000002", "Story Time", description="Puppets and  SONGS\nfor kids"),
              _event("aa00000000000003", "Board Meeting", description="", address=""),
              _event("aa00000000000004", "Fish Fry", description="Walleye dinner", address="")]
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        write_views(d, events, "g")
        pub = json.loads((d / "events_public.json").read_text(encoding="utf-8"))
        assert pub["search"] == "search.json"
        idx = json.loads((d / "search.json").read_text(encoding="utf-8"))
        assert idx["texts"] == ["puppets and songs for kids 1 main st", "walleye dinner"], idx["texts"]
        assert idx["ev"] == {"aa00000000000001": 0, "aa00000000000002": 0, "aa00000000000004": 1}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
