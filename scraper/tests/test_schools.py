"""School calendar filter (owner decision 2026-12-06). Titles are real ones
seen in district feeds that day.

Run: python tests/test_schools.py
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models import Event  # noqa: E402
import schools  # noqa: E402


def ev(title, venue=""):
    return Event(source_id="x", title=title, start=datetime(2026, 12, 10, 19), venue=venue)


def kept(titles, area="", venues=None):
    evs = [ev(t, (venues or {}).get(t, "")) for t in titles]
    out, _ = schools.filter_school(evs, area)
    return [e.title for e in out]


def test_internal_days_dropped():
    drop = ["No School - Winter Break", "K-5 STUDENTS NO SCHOOL (Staff Inservice)", "School Resumes",
            "Teacher Workshop - No School", "End of 2nd Quarter", "End of Trimester 1 (61 days)",
            "2nd Trimester Begins", "Report Cards Sent Home", "Conferences", "Early Release",
            "ACT Testing for Juniors", "School Pictures Watrin6", "HS GBB Practice", "Cheer practice",
            "Tonal Recall Rehearsal", "Busy", "School/Offices Closed", "Grade 7&8 Quarter 2 Midterm",
            "Grading day - No School for students", "NorthLakes Dental", "OST/Backcourt",
            "CANCELLED - Boys Hockey: Baldwin-Woodville vs Spooner (Junior Varsity) Cancelled",
            "Girl Scout Meeting", "P.I.E. Meeting in Annex", "Beginning Rotation 4",
            "Breakfast: Mini Waffles Lunch: Chicken Patty/Bun, Waffle Fries, Steamed Broccoli",
            "Lunch: Spaghetti in Meat Sauce", "Lunch Menu", "December Menus"]
    assert kept(drop) == [], kept(drop)


def test_public_events_kept():
    keep = ["Elementary Winter Concert", "Middle & High School Winter Band and Choir Concert",
            "Craft Fair", "School Board Meeting", "Committee of the Whole Meeting",
            "Budget Committee Meeting @ 5:30 p.m.", "Truth in Taxation meeting @ 6:30 p.m.",
            "Homecoming: Coronation @ 6:30pm", "Musical Performance", "Graduation Tower",
            "Comm Ed Pickleball", "Drum and Dance Social", "Sub-Section One Act Competition",
            "Family Literacy Night", "Gingerbread House Making - Anyone",
            "Family Breakfast", "Breakfast with Santa", "Pancake Breakfast", "School Lunch Hero Day"]
    assert kept(keep) == keep, set(keep) - set(kept(keep))


def test_explicit_home_away():
    titles = ["Basketball: Boys Varsity  vs. St. Croix Falls (Home)",
              "Basketball: Girls Varsity  vs. St. Croix Falls (Away)",
              "Basketball: Girls JV  vs. Barron (Home)"]
    assert kept(titles, "Hayward") == ["Basketball: Boys Varsity  vs. St. Croix Falls (Home)"]


def test_at_sign_is_away_unless_a_time():
    titles = ["Girls Basketball @ Ely. JH 5:00/JV 5:00/V 6:30.",
              "Boys Basketball vs Floodwood. JH 5:45/V 7:15 (NO JV)",
              "Girls Basketball vs McGregor. JH 5:45 (1 game)/JV 5:45/V 7:15",
              "Cross Country Meet @ Eagle Ridge Golf Course, Coleraine, 4:00 pm",
              "5th Grade GBB here", "JH BBB Tourney at Deer River. 8th Grade 10:00 am",
              "🏀 Boys Basketball vs. Northwood", "🏀 Girls Basketball @ Washburn",
              "All-State Junior Band @ Eau Claire"]
    assert kept(titles, "Cromwell") == ["Boys Basketball vs Floodwood. JH 5:45/V 7:15 (NO JV)",
                                        "Girls Basketball vs McGregor. JH 5:45 (1 game)/JV 5:45/V 7:15",
                                        "🏀 Boys Basketball vs. Northwood"], kept(titles, "Cromwell")


def test_rschooltoday_away_vs_home():
    # the calendar's own team is the one in most "A vs B" titles; it's home
    # when it's second, or when LOCATION names it
    titles = ["Boys Basketball: Phillips vs Bayfield (Varsity)",
              "Girls Basketball: Northwood vs Bayfield (Varsity)",
              "Boys Basketball: Bayfield vs Hurley (Varsity)",
              "Boys Basketball: Bayfield vs Solon Springs (Middle School)",
              "Girls Basketball: Ashland vs Bayfield (JV)"]
    assert kept(titles) == ["Boys Basketball: Phillips vs Bayfield (Varsity)",
                            "Girls Basketball: Northwood vs Bayfield (Varsity)"], kept(titles)
    # "Junior Varsity" is not varsity (Spooner/Shell Lake 2026-12-06)
    titles = ["Boys Basketball: Unity vs Spooner (Varsity)", "Boys Basketball: Unity vs Spooner (Junior Varsity)",
              "Boys Basketball: Unity vs Spooner (Junior Varsity 2)",
              "Girls Hockey: WI Prep Hockey Tournament [JV] (Junior Varsity)", "3rd Gr GBB",
              "Unnamed Event", "5th gd Hunt Hill Trip", "Cheer meal"]
    assert kept(titles, "Spooner") == ["Boys Basketball: Unity vs Spooner (Varsity)"], kept(titles, "Spooner")
    venues = {"Girls Basketball: Solon Springs vs Bayfield (Varsity)": "Bayfield High School",
              "Boys Basketball: South Shore vs Solon Springs (Varsity)": "Solon Springs High School Gym",
              "Basketball: Girls Varsity Game": "Washburn High School"}
    titles = list(venues)
    assert kept(titles, "Solon Springs", venues) == ["Boys Basketball: South Shore vs Solon Springs (Varsity)"]


def test_tournaments_and_synced_copies():
    titles = ["Boys Hockey: Menomonie Holiday Tournament (Varsity)", "Boys Wrestling: Spooner Quad (Varsity)",
              "Boys Wrestling: Barron Triangular (Varsity)", "🏀 MS Boys Basketball vs. Butternut"]
    assert kept(titles, "Spooner") == ["Boys Wrestling: Spooner Quad (Varsity)"], kept(titles, "Spooner")
    # Mellen: the synced "...Varsity Game" copy goes when a named game is on that day
    venues = {"Basketball: Boys Varsity Game": "Mellen High School"}
    out = kept(["🏀 Boys Basketball vs. Hurley", "Basketball: Boys Varsity Game"], "Mellen", venues)
    assert out == ["🏀 Boys Basketball vs. Hurley"], out
    assert kept(["Basketball: Boys Varsity Game"], "Mellen", venues) == ["Basketball: Boys Varsity Game"]


def test_at_home():
    """South Shore (Finalsite) 2026-12-06: '@ Home' is home, '@ Solon' is away."""
    titles = ["Varsity BBB vs Mellen @ Home", "Varsity BBB @ Solon", "Winter Concert @ 6:00pm"]
    assert kept(titles, "Port Wing") == ["Varsity BBB vs Mellen @ Home", "Winter Concert @ 6:00pm"], kept(titles, "Port Wing")


def test_coops_observances_programs():
    """Chisholm, Hurley, Ironwood, Nashwauk-Keewatin feeds, 2026-12-06."""
    titles = ["Hockey, Boys: Hibbing/Chisholm vs Wayzata (Varsity)",
              "Hockey, Girls: Osseo/Park Center vs Hibbing/Chisholm (Varsity)",
              "Basketball, Boys: International Falls vs Chisholm (Varsity)",
              "HS Boys BB Prac", "Ashland League - Elem. Basketball", "Arbor Day", "Casimir Pulaski Day",
              "Abraham Lincoln's Birthday", "Paraprofessional Recognition week", "Homework Lab",
              "EDP/Xello 8th", "Final Exams", "National Bus Driver Appreciation Day",
              "High School Choir concert"]
    assert kept(titles, "Chisholm") == ["Hockey, Girls: Osseo/Park Center vs Hibbing/Chisholm (Varsity)",
                                        "Basketball, Boys: International Falls vs Chisholm (Varsity)",
                                        "High School Choir concert"], kept(titles, "Chisholm")


def test_watersmeet_sentences():
    """Watersmeet's PHP calendar writes sentences (2026-12-06)."""
    titles = ["Varsity boys b-ball game at home vs. Chassell", "Varsity b-ball games in Ontonagon",
              "Tutoring, 3:15-4:30pm in the library", "Varsity girls b-ball game at Bessemer"]
    assert kept(titles, "Ironwood") == ["Varsity boys b-ball game at home vs. Chassell"], kept(titles, "Ironwood")


def test_watersmeet_month_parse():
    from adapters.watersmeet import parse_month
    html = ('<p class="calendar-day">1</p></td></tr><tr><td colspan="2"> <p class="calendar-text"><a href="#n">'
            'Varsity boys b-ball game at home vs. Chassell. Game starts at 4:30pm.</a></p></td></tr></table>'
            '<p class="calendar-day">2</p><p class="calendar-text">Winter Concert in the gym</p>')
    evs = parse_month(html, 2026, 12, "u")
    assert evs[0].title == "Varsity boys b-ball game at home vs. Chassell" and evs[0].start.hour == 16
    assert evs[1].all_day and evs[1].start.day == 2


def test_location_says_away_without_vs():
    venues = {"Basketball: Girls Varsity Game": "Washburn High School",
              "Basketball: Boys Varsity Game": "Mellen High School"}
    assert kept(list(venues), "Mellen", venues) == ["Basketball: Boys Varsity Game"]


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
    print(f"ok: {len(tests)} school filter tests")
