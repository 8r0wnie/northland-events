"""PBS North tabling: candidates, evidence of tables, mission fit (tabling.py).
Cases are real published listings from 2026-12-07.

    cd scraper && python tests/test_tabling.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tabling import assess, event_types  # noqa: E402


def test_events_that_never_take_tables_are_dropped():
    for title in ("WSMA Solo and Ensemble Festival at HSD", "Choral Concert Festival",
                  "MS Band - Large Group Festival at Northwestern High School, Maple WI",
                  "ISD 318 Jazz Festival", "Book Fair Begins", "Book Fair Ends",
                  "Banff Centre Mountain Film Festival World Tour", "Festive Family worship",
                  "Fair Board Meeting-September", "Duluth Farmers Market", "Juneteenth Observed",
                  "Holiday: Juneteenth"):
        assert not assess(title)["tabling"], title
    # a school's "Festival Concert" is a concert; a school calendar's jazz fest too
    assert not assess("Festival Concert", school=True)["tabling"]
    assert not assess("Jazz Fest", school=True)["tabling"]


def test_title_types_still_qualify():
    assert event_types("Oktoberfest") == ["Fair / festival"]
    assert event_types("Winter's Lighted Christmas Parade") == ["Parade / large public gathering"]
    assert event_types("Duluth Sport Show") == ["Expo / show / resource day"]
    assert event_types("LCO New Year's Eve Sobriety Powwow") == ["Community celebration"]
    assert event_types("Black Parade - My Chemical Romance Tribute") == []


def test_signup_evidence_and_quote():
    a = assess("Small Business Education Day",
               "Join us for a day of learning. If you are a vendor providing business resources – "
               "contact us to participate! Lunch provided.", category="education")
    assert a["tabling"] and a["tabling_evidence"] == "signup", a
    assert a["tabling_quote"].startswith("If you are a vendor"), a["tabling_quote"]
    assert a["tabling_reasons"] == ["Vendors / booths listed"]
    b = assess("Christmas Craft Market", "Shop local makers. All vendors can contact Bethany Gordon!")
    assert b["tabling_evidence"] == "signup", b


def test_vendor_evidence_finds_untitled_candidates():
    a = assess("Home Business & Sport Show",
               "Explore local businesses, discover new products and services, shop with local vendors, "
               "and enjoy a weekend of family-friendly fun. The region's largest show.")
    assert a["tabling_evidence"] == "vendors" and a["tabling_priority"] in ("top", "good"), a
    # "photo booth" and craft classes are not vendor evidence
    assert not assess("Treeland New Years Eve Celebration", "Dinner specials. Photo booth. Champagne toast.")["tabling"]
    assert not assess("Makers Evening", "Join other makers and crafters weekly at the Ely Folk School.")["tabling"]
    # a school calendar's vendor mention isn't a public tabling event
    assert not assess("PTO Meeting", "Vendors welcome", school=True)["tabling"]


def test_mission_fit_ranks_learning_over_drinks():
    dark_sky = assess("Dark Sky Festival",
                      "A family festival for all ages: planetarium shows, talks on astronomy and dark sky "
                      "preservation, and stargazing. Free and open to the public.")
    assert dark_sky["tabling_priority"] == "top", dark_sky
    assert {"Kids & young people", "Curious adults"} <= set(dark_sky["tabling_initiatives"])
    bar = assess("🎄 Jingle & Mingle Holiday Vendor Event @ Silver Bay Lounge",
                 "Finish your last-minute holiday shopping with your local vendors, while enjoying a "
                 "Bloody Mary Bar.")
    assert bar["tabling_priority"] == "possible" and any("Weaker fit" in w for w in bar["tabling_why"]), bar
    assert dark_sky["tabling_fit"] > bar["tabling_fit"]


def test_community_gatherings_start_with_partnership_points():
    a = assess("Red Light Rally Parade")
    assert a["tabling_evidence"] == "type" and "Community partnerships" in a["tabling_initiatives"], a
    k = assess("Duluth Area Kindergarten Fair",
               "Meet Duluth-area schools and programs for children starting kindergarten.")
    assert k["tabling_priority"] in ("top", "good"), k
    assert "Kids & young people" in k["tabling_initiatives"]


def test_technology_initiative():
    a = assess("Science Olympiad State Tournament Expo", "STEM, robotics and engineering demos by students.")
    assert "Technology" in a["tabling_initiatives"] and a["tabling_priority"] == "top", a


def test_every_rank_is_explained():
    dark_sky = assess("Dark Sky Festival",
                      "A family festival for all ages: planetarium shows, talks on astronomy. Free and open.")
    s = dark_sky["tabling_summary"]
    assert s.startswith("Top pick: a strong mission fit for kids and young people") and "ask the organizer" in s, s
    # each scoring line shows its points
    assert all(("+" in w or "−" in w) for w in dark_sky["tabling_why"]), dark_sky["tabling_why"]
    good = assess("Duluth Sport Show")       # fit from partnership/gathering only, no tables mentioned
    assert good["tabling_summary"].startswith(("Good:", "Possible:")), good
    assert "doesn't mention" in good["tabling_summary"], good
    bar = assess("🎄 Jingle & Mingle Holiday Vendor Event @ Silver Bay Lounge",
                 "Shop your local vendors while enjoying a Bloody Mary Bar.")
    assert bar["tabling_summary"].startswith("Possible:") and "Scored down for bloody mary" in bar["tabling_summary"], bar
    # the education category's bump says where it came from
    e = assess("Resource Fair", "", category="education")
    assert any(w.startswith("Curious adults +1: listed as a class or talk") for w in e["tabling_why"]), e


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
