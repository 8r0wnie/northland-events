"""Recurring-event archive: predictions, backfill, watch list.

Run: python tests/test_recurrence.py
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import recurrence  # noqa: E402
import backfill  # noqa: E402

TODAY = date(2026, 12, 5)


def occ(*dates, approx=False):
    return {d[:4]: {"date": d, "title": "x", "url": "", "approx": approx} for d in dates}


def test_predict_nth_weekday():
    # Applefest: 1st full weekend of October, starts Friday
    nxt, rule = recurrence.predict(occ("2025-10-03"), "Bayfield Applefest", TODAY)
    assert nxt == "2027-10-01", nxt          # 1st Friday of Oct 2027
    assert rule == "1st Friday of October", rule


def test_predict_last_weekday_when_years_agree():
    # Oct 28 2023 was the 4th and the last Saturday; Oct 26 2024 the 4th and
    # last too; both rules fit, the nth rule wins. A 5th-week date -> last.
    nxt, rule = recurrence.predict(occ("2025-05-31"), "Spring Fling", TODAY)
    assert rule == "last Saturday of May", rule
    assert nxt == "2027-05-29", nxt


def test_predict_fixed_date():
    nxt, rule = recurrence.predict(occ("2026-07-04"), "Fourth of July Parade", TODAY)
    assert nxt == "2027-07-04" and rule == "every July 4", (nxt, rule)
    # a holiday word alone doesn't fix the date (Dec 7 2025 was the 1st Sunday)
    nxt, rule = recurrence.predict(occ("2025-12-07"), "Children's Christmas Celebration", TODAY)
    assert rule == "1st Sunday of December" and nxt == "2026-12-06", (nxt, rule)
    # Memorial Day moves: last Monday of May
    nxt, rule = recurrence.predict(occ("2024-05-27", "2025-05-26", "2026-05-25"), "Memorial Day", TODAY)
    assert rule == "last Monday of May" and nxt == "2027-05-31", (nxt, rule)
    # two exact years on the same month/day -> a fixed date
    nxt, rule = recurrence.predict(occ("2024-12-13", "2025-12-13"), "Lucia Fest", TODAY)
    assert nxt == "2026-12-13" and rule == "every December 13", (nxt, rule)


def test_predict_rolls_forward_and_approx():
    # last seen 2024; 2025's edition has passed, so the next is 2027's
    nxt, _ = recurrence.predict(occ("2024-03-09"), "Ice Fest", TODAY)
    assert nxt == "2027-03-13", nxt   # 2nd Saturday of March 2027
    # only a news story's date: the rule says "around"
    nxt, rule = recurrence.predict(occ("2025-10-06", approx=True), "Applefest", TODAY)
    assert rule.startswith("around"), rule
    # an exact date beats an approximate one
    o = {**occ("2024-10-07", approx=True), **occ("2025-10-03")}
    assert recurrence.predict(o, "Applefest", TODAY)[1] == "1st Friday of October"


def test_add_backfill_fills_missing_years_only():
    hist = {"series": {"applefest|bayfield": {
        "title": "Applefest", "area": "Bayfield", "occurrences": occ("2026-10-02"),
        "too_frequent": False}}}
    evs = [
        {"title": "64th Annual Applefest", "area": "Bayfield", "start": "2025-10-03T10:00"},
        {"title": "Applefest", "area": "Bayfield", "start": "2025-10-04T10:00"},
        {"title": "Applefest", "area": "Bayfield", "start": "2026-10-01T10:00"},
    ]
    st = recurrence.add_backfill(hist, evs, "backfill-tribe")
    o = hist["series"]["applefest|bayfield"]["occurrences"]
    assert st["new_occurrences"] == 1 and st["new_series"] == 0, st
    assert o["2025"]["date"] == "2025-10-03" and o["2025"]["origin"] == "backfill-tribe"
    assert o["2026"]["date"] == "2026-10-02"          # scraped occurrence kept
    assert not hist["series"]["applefest|bayfield"]["too_frequent"]


def test_add_backfill_marks_frequent():
    hist = {"series": {}}
    evs = [{"title": "Open Mic with Liz", "area": "Ironwood", "start": f"2025-{m:02d}-02T19:00"}
           for m in range(1, 13)]
    st = recurrence.add_backfill(hist, evs, "backfill-tribe")
    assert st["too_frequent"] == 1 and hist["series"]["open mic with liz|ironwood"]["too_frequent"]
    # news (approx) never trips the guard: a preview and a recap are one edition
    hist = {"series": {}}
    recurrence.add_backfill(hist, [
        {"title": "Applefest", "area": "Bayfield", "start": "2025-09-01"},
        {"title": "Applefest", "area": "Bayfield", "start": "2025-10-06"}], "backfill-news", approx=True)
    assert not hist["series"]["applefest|bayfield"]["too_frequent"]


def test_watch_list():
    hist = {"series": {
        "lucia fest|duluth": {"title": "Annual Lucia Fest", "area": "Duluth",
                              "occurrences": occ("2025-12-13"), "too_frequent": False},
        "winter frolic|ely": {"title": "Annual Winter Frolic", "area": "Ely",
                              "occurrences": occ("2025-12-20"), "too_frequent": False},
        "summer days|ely": {"title": "Annual Summer Days", "area": "Ely",
                            "occurrences": occ("2025-07-12"), "too_frequent": False},
    }}
    v = recurrence.build_recurring_view(hist, {}, {"winter frolic|ely"}, TODAY)
    assert [r["key"] for r in v["watch"]] == ["lucia fest|duluth"], v["watch"]
    assert v["watch"][0]["status"] == "likely"
    assert recurrence.build_recurring_view(hist, today=TODAY)["watch"] == []
    # office closures are not events
    hist["series"]["mlk day city hall closed|hermantown"] = {
        "title": "Martin Luther King, Jr. Day – City Hall Closed", "area": "Hermantown",
        "occurrences": occ("2025-01-20", "2026-01-19"), "too_frequent": False}
    v = recurrence.build_recurring_view(hist, {}, set(), TODAY)
    assert all("Closed" not in r["title"] for r in v["confirmed"] + v["likely"])


def test_headline_matches():
    entry = {"title": "63rd Annual Bayfield Applefest", "city": "Bayfield", "area": "Bayfield"}
    assert backfill.headline_matches(
        "Small Town Feels Brings in Big Energy for 63rd Bayfield Applefest", entry)
    assert not backfill.headline_matches("Apple orchards report a good year", entry)
    # a name without a place needs the town in the headline
    entry = {"title": "Harvest Festival", "city": "Two Harbors", "area": "Two Harbors"}
    assert not backfill.headline_matches("Harvest Festival returns to Hayward", entry)
    assert backfill.headline_matches("Two Harbors Harvest Festival draws crowds", entry)


def test_parse_search_rss():
    xml = """<?xml version="1.0"?><rss><channel><item><title>63rd Bayfield Applefest</title>
    <pubDate>Mon, 06 Oct 2025 10:58:25 -0500</pubDate><link>https://x/a.html</link>
    <description>BAYFIELD, Wis.</description></item></channel></rss>"""
    items = backfill.parse_search_rss(xml)
    assert items == [("63rd Bayfield Applefest", date(2025, 10, 6), "https://x/a.html", "BAYFIELD, Wis.")]
    assert backfill.parse_search_rss("not xml") == []


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
    print(f"ok: {len(tests)} recurrence tests")
