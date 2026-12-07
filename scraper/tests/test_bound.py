"""Bound adapter (adapters/bound.py). Fixture shaped like the real
gobound.com /api/schools/<hash>/events response seen 2026-12-06 (Esko).

Run: python tests/test_bound.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from adapters.bound import build_events, find_school_hash  # noqa: E402

ESKO = "h202282521337f3c58290c00e448ca38"


def contest(title, home, levels, start="2026-12-07T23:45:00.000Z", status="active", tba=False, rtype="comp"):
    return {
        "Status": status, "Title": title, "StartDateTime": start,
        "Entities": [{"EntityID": ESKO, "Name": "Esko", "HomeFlag": home},
                     {"EntityID": "hOTHER", "Name": "Other", "HomeFlag": not home}],
        "Events": [{"Status": "active", "RecordType": rtype, "ActName": "Basketball, Girls", "LevelDisplay": lv,
                    "StartDateTime": start, "EndDateTime": "2026-12-08T01:15:00.000Z",
                    "TimeIsTba": tba, "DateIsTbd": False,
                    "VenueLocationsDisplay": "Esko High School",
                    "FacilityLocationsDisplay": "Esko High School A - Varsity Gym"} for lv in levels],
    }


def test_home_varsity_only():
    items = [contest("Superior vs Esko", True, ["Junior Varsity", "Varsity"]),
             contest("Esko vs Proctor", False, ["Varsity"]),                 # away
             contest("Cloquet vs Esko", True, ["Junior Varsity", "C-Squad"]),  # no varsity
             contest("Hermantown vs Esko", True, ["Varsity"], status="canceled"),
             contest("Esko Invitational", True, [""]),                       # no level stated
             contest("Concert Stage set up", True, [""], rtype="noncomp")]   # facility booking
    evs = build_events(items, ESKO, "https://www.gobound.com/mn/schools/esko")
    assert [e.title for e in evs] == ["Basketball, Girls: Superior vs Esko (Varsity)",
                                      "Basketball, Girls: Esko Invitational"], [e.title for e in evs]
    e = evs[0]
    # 23:45 UTC on Dec 7 is 5:45 PM Central (CST)
    assert (e.start.hour, e.start.minute, e.start.day) == (17, 45, 7), e.start
    assert e.venue == "Esko High School" and not e.all_day


def test_time_tba_is_all_day():
    evs = build_events([contest("Superior vs Esko", True, ["Varsity"], tba=True)], ESKO, "u")
    assert evs[0].all_day and (evs[0].start.hour, evs[0].start.minute) == (0, 0)


def test_hash_from_school_page():
    page = 'x"GET \\u002Fapi\\u002Fschools\\u002Fh202282521337f3c58290c00e448ca38\\u002Fevents?endDate=2026'
    assert find_school_hash(page) == ESKO


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
    print(f"ok: {len(tests)} bound tests")
