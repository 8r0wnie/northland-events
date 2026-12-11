"""Vanished and expected events (vanished.py)."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

import vanished as v  # noqa: E402

TODAY = date(2026, 12, 11)
CAT = {"marshall": "school", "allevents": "social", "city": "gov", "big": "venue"}


def rec(fp, title, start, src="marshall", last="2026-12-10", first="2026-12-01", days=10, **kw):
    r = {"fp": fp, "title": title, "start": start, "area": "Duluth", "city": "Duluth", "state": "MN",
         "source_ids": [src], "sources": [{"name": src.title(), "url": "https://x"}],
         "first_seen": first, "last_seen": last, "days_seen": days, "status": "published",
         "ever_published": True, "category": "sports-rec", "verification": "confirmed"}
    r.update(kw)
    return r


def run(ledger, published=(), queue=(), seen=(), fresh=("marshall", "allevents", "city", "big")):
    return v.find_vanished(list(ledger), list(published), list(queue), set(seen), set(fresh), TODAY, CAT)


def test_a_removed_game_is_flagged():
    gone, _ = run([rec("a1", "Boys Hockey vs Hudson", "2026-12-18T19:00:00")])
    assert [g["fingerprint"] for g in gone] == ["a1"]
    g = gone[0]
    assert g["vanished"] and g["last_listed"] == "2026-12-10" and g["source_id"] == "marshall"
    assert g["tabling"] is False and g["title"] == "Boys Hockey vs Hudson"


def test_rules_that_keep_an_event_off_the_list():
    cases = {
        "today": rec("b1", "Game today", "2026-12-11T19:00:00"),                 # its day has come
        "seen today": rec("b2", "Still listed", "2026-12-18T19:00:00", last="2026-12-11"),
        "too long ago": rec("b3", "Old news", "2026-12-30T19:00:00", last="2026-11-01"),
        "few days": rec("b4", "Flicker", "2026-12-18T19:00:00", days=2, first="2026-12-09"),
        "gappy": rec("b5", "Rotates in and out", "2026-12-18T19:00:00", days=5, first="2026-11-20"),
        "aggregator only": rec("b6", "AllEvents only", "2026-12-18T19:00:00", src="allevents"),
        "was queued": rec("b7", "Queued", "2026-12-18T19:00:00", status="queued"),
        "never published": rec("b8", "Never out", "2026-12-18T19:00:00", ever_published=False),
    }
    gone, _ = run(cases.values())
    assert gone == [], [g["title"] for g in gone]


def test_seen_raw_filtered_moved_or_retitled_stays_off():
    ledger = [rec("c1", "Filtered by us", "2026-12-18T19:00:00"),
              rec("c2", "Winter Concert", "2026-12-18T19:00:00"),
              rec("c3", "Boys Varsity Hockey vs Hermantown", "2026-12-15T19:00:00"),
              rec("c4", "Holiday Concert with Ed Willett", "2026-12-12T19:30:00", area="Bayfield County"),
              rec("c5", "Fair Board", "2026-12-20T10:00:00", src="city")]
    published = [{"fingerprint": "p1", "title": "Winter Concert", "start": "2027-01-08T19:00:00", "area": "Duluth"},
                 {"fingerprint": "p2", "title": "Boys Varsity Hockey @ Hermantown", "start": "2026-12-15T19:00:00", "area": "Duluth"},
                 {"fingerprint": "p3", "title": "Holiday Concert with Ed Willett", "start": "2026-12-12T19:30:00", "area": "Duluth"}]
    gone, _ = run(ledger, published, seen={v.seen_key("Filtered by us", "2026-12-18")},
                  fresh=("marshall",))     # "city" had a bad night: c5 isn't its organizer's doing
    assert gone == [], [g["title"] for g in gone]


def test_a_source_losing_many_at_once_is_a_glitch():
    ledger = [rec(f"d{i}", f"Game {i}", f"2026-12-{12 + i}T19:00:00", src="big") for i in range(6)]
    ledger += [rec(f"e{i}", f"Still there {i}", f"2026-12-{12 + i}T18:00:00", src="big", last="2026-12-11")
               for i in range(4)]
    gone, st = run(ledger)
    assert gone == [] and st["suppressed_sources"] == {"big": 6}


def test_expected_annual_events():
    view = {"confirmed": [
        {"key": "festival italiano|ironwood", "title": "Festival Italiano", "predicted_next": "2027-01-04",
         "predicted_rule": "1st Saturday of September", "years_seen": ["2025", "2026"], "area": "Ironwood",
         "category": "community", "owner_decision": "", "last_url": "https://x/fi"},
        {"key": "maplefest|ironwood", "title": "Maplefest 2025", "predicted_next": "2027-04-10",
         "predicted_rule": "2nd Saturday of April", "years_seen": ["2025", "2026"], "area": "Ironwood"},
        {"key": "light|ironwood", "title": "16th Annual Light Up the Night", "predicted_next": "2027-01-30",
         "predicted_rule": "last Saturday of January", "area": "Ironwood"},
        {"key": "derby|ironwood", "title": "Kentucky Derby Party", "predicted_next": "2027-05-01",
         "predicted_rule": "1st Saturday of May", "area": "Ironwood", "owner_decision": "confirm"},
        {"key": "derby watch|ironwood", "title": "Kentucky Derby Watch Party", "predicted_next": "2027-05-01",
         "predicted_rule": "1st Saturday of May", "area": "Ironwood", "owner_decision": "confirm"},
        {"key": "easter|chisholm", "title": "Easter Festival", "predicted_next": "2027-04-24",
         "predicted_rule": "last Saturday of April", "area": "Chisholm"},
        {"key": "open mic|ironwood", "title": "Open Mic with Liz", "predicted_next": "2027-01-08",
         "predicted_rule": "2nd Friday of January", "years_seen": ["2025", "2026"], "area": "Ironwood"},
        {"key": "game night fest|x", "title": "Game Night Fest", "predicted_next": "2027-01-08",
         "predicted_rule": "r", "years_seen": [], "area": "X"},                      # NOT_ANNUAL wins
        {"key": "listed|x", "title": "Listed Fair", "predicted_next": "2027-02-01", "predicted_rule": "r",
         "area": "X"},
        {"key": "rough|x", "title": "Rough Fest", "predicted_next": "2027-02-01",
         "predicted_rule": "around early February", "area": "X"},
        {"key": "rejected fair|x", "title": "Rejected Fair", "predicted_next": "2027-02-01",
         "predicted_rule": "r", "area": "X", "owner_decision": "reject"},
        {"key": "far fair|x", "title": "Far Fair", "predicted_next": "2027-11-01", "predicted_rule": "r", "area": "X"}],
        "likely": [
        {"key": "owner pick|duluth", "title": "Quiet Supper", "predicted_next": "2027-03-01",
         "predicted_rule": "1st Monday of March", "area": "Duluth", "owner_decision": "confirm"},
        {"key": "45th annual|duluth", "title": "45th Annual Thing", "predicted_next": "2027-03-01",
         "predicted_rule": "r", "area": "Duluth"}]}
    out = v.build_expected(view, {"listed|x"}, {"Ironwood": "MI", "Duluth": "MN"}, TODAY)
    assert [x["title"] for x in out] == ["Festival Italiano", "Annual Light Up the Night", "Quiet Supper",
                                         "Maplefest", "Kentucky Derby Party"], [x["title"] for x in out]
    assert out[0]["state"] == "MI" and out[0]["rule"] == "1st Saturday of September"
    assert out[0]["last_url"] == "https://x/fi"


if __name__ == "__main__":
    tests = [v_ for k, v_ in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print("ok  ", t.__name__)
    print(f"ok: {len(tests)} vanished tests")
