"""College calendars (added 2026-12-08): the colleges.py filter, PrestoSports
home games, Lake Superior College's calendar page, Tribe category filters and
Trumba's "open to the public" field. Titles and markup are real ones seen in
the feeds that day.

Run: python tests/test_colleges.py
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models import Event  # noqa: E402
import colleges  # noqa: E402
from adapters import presto, lsc, tribe  # noqa: E402
from adapters.ics import IcsAdapter  # noqa: E402


def ev(title, venue="", address="", start=datetime(2027, 2, 10, 19, 30), all_day=False):
    return Event(source_id="x", title=title, start=start, venue=venue, address=address, all_day=all_day)


def kept(titles):
    out, _ = colleges.filter_college([ev(t) for t in titles])
    return [e.title for e in out]


def test_academic_recruiting_and_internal_dropped():
    drop = ["Last Day to Drop with a Full Refund (Term I Classes)", "Spring Semester Classes Begin",
            "Semester Break, 12/23-1/10", "End of Course Exams, 12/18,12/21-12/22", "Registration, 3/30-4/4",
            "Applications to Graduate for Summer 2027 Opens", "Academic Advisement, 3/15-3/24",
            "Martin Luther King, Jr. Day (No Classes)", "Fall II Classes End (Accelerated)",
            "Last Day to Add/Drop Classes - Subterm A", "College Closed for Spring Break",
            "Master of Education Information Session", "B.A. Social Work Online Info Session",
            "Visit Campus: Tuesday Tours @ Noon", "Campus Visit Day – Nursing & Healthcare Expo",
            "Dec '26 LIFE@LSC Virtual Open House", "Transfer Center Visit - College of St. Scholastica",
            "Employer on Campus: Essentia Health", "PSEO Information Session",
            "Concurrent Enrollment Info Session", "Academic Staff Senate 2026-2027 Meetings",
            "MCS Dept Meeting", "Reserved for GOISD Training", "Gogebic Range Band Practice",
            "Nursing Pinning Ceremony", "Commencement", "Fall Graduation Reception", "Study Abroad 101",
            "Student Government Association Information and Complaints Table", "CANCELLED Choir Concert"]
    assert kept(drop) == [], kept(drop)


def test_community_events_kept():
    keep = ["UMD Orchestra & Choirs Concert", "Wonderstruck Wednesday: Astronomy Trivia Night",
            "Sweeney Todd, the Demon Barber of Fleet Street: A Musical Thriller", "44th Annual Messiah Singalong",
            "Rose Warner Reading Series: Li-Young Lee", "Memorial Blood Drive", "LSC Choir Concert",
            "Aviation Open House", "UWS Old Town Spring Powwow", "Native American Film Screening: Sugarcane",
            "LiveWell Beginner Pickleball", "Alumni Book Club: London Falling",
            "Rhythm Ruin Rise, based on the play \"Mary,\" by Hrotsvit of Gandersheim"]
    assert kept(keep) == keep, kept(keep)


def test_games_keep_their_promo_nights():
    keep = ["UMD Men's Basketball vs St. Cloud State University - Staff & Faculty Appreciation Night",
            "UMD Women's Basketball vs Wayne State College - Educator Appreciation Day"]
    assert kept(keep) == keep
    assert kept(["UW-Superior Men's Tennis vs Spring Break Trip"]) == []


def test_events_elsewhere_dropped():
    assert not colleges.keep(ev("Alumni & Friends Event: Punta Gorda, FL"))
    assert not colleges.keep(ev("Baseball vs. TBA", "Kino Sports Complex", "Kino Sports Complex, Tucson, AZ"))
    assert not colleges.keep(ev("Baseball vs. Rochester", "Norwalk", "Norwalk, Iowa"))
    assert not colleges.keep(ev("3rd Global Summit on Neuroscience, Neurology and Brain Disorders", "Zurich"))
    # Virginia MN and Washington Ave are home
    assert colleges.keep(ev("Basketball vs. Itasca", "Rock Ridge High School Field", "Rock Ridge HS, Virginia, MN"))
    assert colleges.keep(ev("Art Opening", "Gallery", "1 Washington Ave, Duluth, MN"))


def g(title, address="", hour=18, all_day=False):
    return ev(title, address=address, start=datetime(2027, 1, 13, 0 if all_day else hour), all_day=all_day)


def test_presto_home_games_only():
    games = [
        g("(Women's Basketball) Central Lakes College-Brainerd vs. Gogebic Community College", "Lindquist Center"),
        g("(Men's Basketball) Central Lakes College-Brainerd vs. Gogebic Community College", "Lindquist Center"),
        g("(Women's Basketball) Minnesota North College-Hibbing vs. Gogebic Community College", "Lindquist Center"),
        g("(Men's Basketball) Minnesota North College-Hibbing vs. Gogebic Community College", "Lindquist Center"),
        g("(Men's Basketball) Minnesota North College-Itasca vs. Gogebic Community College"),
        g("(Men's Basketball) Gogebic Community College at Minnesota North College-Vermilion",
          "1900 East Camp Street, Ely, MN"),
        # neutral sites Presto titles like home games
        g("(Women's Basketball) North Dakota State College of Science vs. Gogebic Community College", "Neutral"),
        g("(Men's Basketball) St. Cloud Technical & Community College vs. Gogebic Community College",
          "Central Lakes College, Brainerd, Minnesota"),
        g("(Baseball) Lake Region State College - ND vs. Gogebic Community College", "Kansas"),
        g("(Women's Basketball) Joliet Junior College vs. Gogebic Community College", all_day=True),
        g("(Women's Basketball) Ridgewater College vs. Gogebic Community College", "Ironwood, Michigan"),
    ]
    out = presto.home_games(games, "Ironwood")
    titles = [e.title for e in out]
    assert titles == [
        "Gogebic Community College Women's Basketball vs. Central Lakes-Brainerd",
        "Gogebic Community College Men's Basketball vs. Central Lakes-Brainerd",
        "Gogebic Community College Women's Basketball vs. Minnesota North-Hibbing",
        "Gogebic Community College Men's Basketball vs. Minnesota North-Hibbing",
        "Gogebic Community College Men's Basketball vs. Minnesota North-Itasca",
        "Gogebic Community College Women's Basketball vs. Ridgewater College",
    ], titles
    assert all(e.category == "sports-rec" for e in out)


def test_presto_town_spelled_differently_is_learned():
    """Rainy River's field is "Scheela Field, ..., Int'l Falls" (never
    "International Falls"): used for 4+ home games, it is home."""
    games = [g(f"(Baseball) Team {i} vs. Minnesota North College-Rainy River",
               "Scheela Field, 1515 11th Street, Int'l Falls, MN") for i in range(4)]
    games.append(g("(Baseball) Team X vs. Minnesota North College-Rainy River", "Bob Streetar Field, Grand Rapids, MN"))
    out = presto.home_games(games, "International Falls")
    assert len(out) == 4 and all("Rainy River" in e.title.split(" Baseball")[0] for e in out)


LSC_PAGE = """
<a href="/calendar/lsc-choir-concert__1906/" class="LSCEvent eventItem" data-month="2026-12"
 title="&lt;a href=&quot;/calendar/lsc-choir-concert__1906/&quot; class=&quot;lscCalendarTT_title&quot;&gt;LSC Choir Concert&lt;/a&gt;&lt;div class=&quot;lscCalendarTT_date&quot;&gt;Tuesday, December 8, 2026 6 PM&lt;/div&gt;&lt;div class=&quot;lscCalendarTT_taxonomy&quot;&gt;Community&lt;/div&gt;"><i>6 PM</i></a>
<a href="/calendar/lsc-choir-concert__1906/" class="LSCEvent eventItem" data-month="2026-12"
 title="&lt;a href=&quot;/calendar/lsc-choir-concert__1906/&quot; class=&quot;lscCalendarTT_title&quot;&gt;LSC Choir Concert&lt;/a&gt;&lt;div class=&quot;lscCalendarTT_date&quot;&gt;Tuesday, December 8, 2026 6 PM&lt;/div&gt;&lt;div class=&quot;lscCalendarTT_taxonomy&quot;&gt;Community&lt;/div&gt;"><i>6 PM</i></a>
<a href="/calendar/blood__1__/" class="LSCEvent eventItem"
 title="&lt;a class=&quot;lscCalendarTT_title&quot;&gt;Memorial Blood Drive&lt;/a&gt;&lt;div class=&quot;lscCalendarTT_date&quot;&gt;Tuesday, February 2, 2027 9:30 AM&lt;/div&gt;&lt;div class=&quot;lscCalendarTT_taxonomy&quot;&gt;Community&lt;/div&gt;"></a>
<a href="/calendar/closed__2__/" class="LSCEvent eventItem"
 title="&lt;a class=&quot;lscCalendarTT_title&quot;&gt;Main Campus Closed&lt;/a&gt;&lt;div class=&quot;lscCalendarTT_date&quot;&gt;Saturday, March 9, 2027&lt;/div&gt;&lt;div class=&quot;lscCalendarTT_taxonomy&quot;&gt;Community&lt;/div&gt;"></a>
<a href="/calendar/transfer__3__/" class="LSCEvent eventItem"
 title="&lt;a class=&quot;lscCalendarTT_title&quot;&gt;Transfer Center Visit - UMD&lt;/a&gt;&lt;div class=&quot;lscCalendarTT_date&quot;&gt;Thursday, December 10, 2026 11 AM&lt;/div&gt;&lt;div class=&quot;lscCalendarTT_taxonomy&quot;&gt;Current Students&lt;/div&gt;"></a>
"""


def test_lsc_page_keeps_community_audience():
    evs = lsc.parse_page(LSC_PAGE)
    assert [(e.title, e.start, e.all_day) for e in evs] == [
        ("LSC Choir Concert", datetime(2026, 12, 8, 18, 0), False),
        ("Memorial Blood Drive", datetime(2027, 2, 2, 9, 30), False),
        ("Main Campus Closed", datetime(2027, 3, 9), True),
    ]
    assert evs[0].url == "https://www.lsc.edu/calendar/lsc-choir-concert__1906/"
    assert lsc.parse_when("Monday, May 17, 2027 12 PM")[0] == datetime(2027, 5, 17, 12, 0)
    assert lsc.parse_when("Friday, May 14, 2027 12 AM")[0] == datetime(2027, 5, 14, 0, 0)


def test_tribe_category_filters_from_events_url():
    cats, ex = tribe.category_filters("https://uwsuper.edu/events/?categories=open-to-the-public&exclude=athletic-event")
    assert cats == "open-to-the-public" and ex == {"athletic-event"}
    assert tribe.category_filters("https://pine.edu") == ("", set())


def test_trumba_not_public_dropped():
    feed = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
            "BEGIN:VEVENT\r\nUID:1\r\nDTSTART:20991208T190000Z\r\nSUMMARY:Messiah Singalong\r\n"
            "X-TRUMBA-CUSTOMFIELD;NAME=\"Is this event open to the public?\";ID=1;TYPE=SingleLine:Yes\r\n"
            "END:VEVENT\r\n"
            "BEGIN:VEVENT\r\nUID:2\r\nDTSTART:20991209T190000Z\r\nSUMMARY:Staff Retreat\r\n"
            "X-TRUMBA-CUSTOMFIELD;NAME=\"Is this event open to the public?\";ID=1;TYPE=SingleLine:No\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n")
    import adapters.ics as ics
    old = ics.HORIZON_DAYS
    ics.HORIZON_DAYS = 40000
    try:
        titles = [e.title for e in IcsAdapter()._parse(feed, "https://x")]
    finally:
        ics.HORIZON_DAYS = old
    assert titles == ["Messiah Singalong"], titles


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
    print(f"ok: {len(tests)} college tests")
