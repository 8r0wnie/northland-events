"""Category scoring (models.category_scores / infer_category / refine_category)
the allevents listing parser, and the court-case filter. Titles are real listings that were filed
wrong on 2026-12-07 (or that owner corrections fixed on 2026-10-12).

Run: python tests/test_categories.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models import Event, refine_category  # noqa: E402
from adapters.allevents import embedded_events, parse_display, short_description, ae_category, _event_id  # noqa: E402
from models import is_court_case  # noqa: E402
from datetime import datetime  # noqa: E402


def check(cases):
    bad = [(t, cur, want, refine_category(cur, t)) for t, cur, want in cases
           if refine_category(cur, t) != want]
    assert not bad, "\n".join(f"{t!r}: {cur} -> {got}, want {want}" for t, cur, want, got in bad)


def test_music_in_the_name_is_music():
    check([
        ("Music Then & Now with Sara Pajunen", "community", "music"),
        ("Gabriel Douglas Music", "other", "music"),
        ("Grades 2/3 Music Programs", "other", "music"),
        ("Exploring Korean Music: Samul Nori Drumming - 55+", "community", "music"),
        ("Drooling Pianos - Two Crusty Old Musicians and a Piano Whizz Kid", "other", "music"),
        ("Music Bingo", "holiday", "music"),
    ])


def test_activity_beats_theme_and_catchall():
    check([
        ("Christmas@The Park 3rd Annual Holiday Music Show", "holiday", "music"),
        ("Gatherings by Sheraton: NYE Music with Andy Hauswirth", "community", "music"),
        ("Santa Run 5K", "community", "sports-rec"),
        ("Christmas Tree Lighting", "community", "holiday"),
        ("Christmas Market", "community", "holiday"),
        ("City Council Meeting", "community", "community"),
    ])


def test_musical_is_theater():
    check([
        ("A Christmas Story: The Musical", "holiday", "arts"),
        ("NLAA's Christmas Musical: TBA", "holiday", "arts"),
        ("THE NUTCRACKER: A DULUTH TALE", "music", "arts"),
    ])


def test_act_at_a_bar_is_live_music():
    # owner corrections 2026-10-12
    check([
        ("🎵Sidestreet Detour @ Silver Bay Lounge 🎵", "community", "music"),
        ("Sidestreet Detour @ Silver Bay Lounge", "community", "music"),
        ("🎃 Swamp Donkey at the Riv for Halloween 👻", "holiday", "music"),
        ("Adam Stariha plays The Hammond Lounge.", "community", "music"),
        ("Monday Music @ Voyageur Brewing", "food-drink", "music"),
        # the head names an activity: not a band
        ("Fish Fry at the VFW", "community", "food-drink"),
        ("Trivia Night @ Bent Paddle", "community", "community"),
    ])


def test_strong_site_category_needs_clear_title_evidence():
    check([
        ("Canta Conmigo: Spanish Music for Kids and Caregivers", "family", "family"),
        ("Reif Theater Arts Presents: Trolls The Musical JR", "arts", "arts"),
        ("Nathan Frazer-Music", "arts", "music"),
        ("Boys Basketball: Mesabi East vs Deer River (Varsity)", "sports-rec", "sports-rec"),
        ("Boys Golf: Northwestern vs Barron (Varsity)", "other", "sports-rec"),
    ])


def test_one_description_word_does_not_retag():
    # a holiday light show whose description mentions a walking path
    assert refine_category("holiday", "Wakefield's Winter Wonderlights",
                           "A free, drive through Christmas light event. New this year is a decorated walking path.") == "holiday"
    # "& The Grinch" is not a band
    assert refine_category("holiday", "Breakfast with Santa & The Grinch") == "holiday"
    # a venue name is not what the event is
    assert refine_category("other", "Boys Golf: A vs B", venue="Rolling Oaks Golf Course") == "sports-rec"


def test_normalize_refines_every_source():
    e = Event(source_id="x", title="Gabriel Douglas Music", start=datetime(2026, 12, 9, 19), category="other").normalize()
    assert e.category == "music"


AE_LISTING = (
    '<script>var x = [{"event_id":"200030693465138","eventname":"Matt Mathews",'
    '"start_time":"1797019200","start_time_display":"Fri Dec 11 2026 at 08:00 pm",'
    '"end_time_display":"Fri Dec 11 2026 at 08:00 pm","timezone":"-06:00","categories":[],'
    '"short_description":"Matt Mathews\\nVenue: Black Bear Resort Casino"},'
    '{"event_id":"200030976817451","eventname":"Bell Book and Candle",'
    '"start_time_display":"Sun Dec 06 2026","categories":["Art","Theatre"],'
    '"short_description":"x"}];</script>')


def test_allevents_embedded_events():
    emb = embedded_events(AE_LISTING)
    assert set(emb) == {"200030693465138", "200030976817451"}
    assert emb["200030693465138"]["eventname"] == "Matt Mathews"


def test_allevents_display_time_is_wall_time():
    # the numeric start_time (1797019200) is 20:00Z, i.e. 2 PM Central if
    # trusted; the display text is the real wall time
    when, timed = parse_display("Fri Dec 11 2026 at 08:00 pm")
    assert timed and when == datetime(2026, 12, 11, 20, 0)
    assert parse_display("Thu Jan 14 2027 at 12:00 pm") == (datetime(2027, 1, 14, 12, 0), True)
    assert parse_display("Mon Dec 07 2026 at 12:30 am") == (datetime(2026, 12, 7, 0, 30), True)
    when, timed = parse_display("Sun Dec 06 2026")
    assert when == datetime(2026, 12, 6) and not timed


def test_allevents_short_description():
    assert short_description("Join us for Play &amp; Learn") == "Join us for Play & Learn"
    cut = ("Make something useful and beautiful for your kitchen! In this beginner class you will weave "
           "a bread basket from start to finish. All materials are provided and you take home your basket. "
           "Bring a sack lunch, a water bottle, and an old towel; dress for mess and come ready to lea")
    assert len(cut) >= 250
    out = short_description(cut)
    assert out.endswith("take home your basket. …"), out
    words = "word " * 60
    assert short_description(words).endswith("word …")


def test_allevents_category_fallback():
    assert ae_category(["Art", "Theatre"]) == "arts"
    assert ae_category([]) == "community"
    assert ae_category(["christmas-lights"]) == "holiday"


def test_allevents_event_id():
    assert _event_id("https://allevents.in/duluth/the-wild-goose-chase/200031183178105") == "200031183178105"
    assert _event_id("https://allevents.in/x/y/100002004453265676?ref=a") == "100002004453265676"


def test_court_cases_never_publish():
    # Sawyer County, 2026-12-07
    assert is_court_case("United Wholesale Mortgage, LLC vs Kathleen Allen")
    assert is_court_case("Rocket Mortgage, LLC vs. Harkins, Kim AKA Meyers, Kimberly")
    assert is_court_case("State of Wisconsin v. John Doe")
    assert is_court_case("Sheriff's Sale")
    assert is_court_case("Foreclosure Sale - 123 Main St")
    assert is_court_case("Small Claims Court")
    for ok in ("Boys Basketball: Mesabi East vs Deer River (Varsity)", "Vikings vs Lions",
               "Credit Union Night: Bulldogs vs Gophers", "High School Mock Trial Competition",
               "Zoning Committee", "Board of Appeals", "Esko vs. Proctor"):
        assert not is_court_case(ok), ok


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
    print(f"ok: {len(tests)} category tests")
