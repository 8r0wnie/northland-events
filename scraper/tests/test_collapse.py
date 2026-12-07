"""One source's repeated listings collapse into one entry (collapse.py).
Cases are real published listings from 2026-12-05.

    cd scraper && python tests/test_collapse.py
"""
from __future__ import annotations

import sys
from datetime import datetime as dt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models import Event  # noqa: E402
from collapse import collapse_repeats  # noqa: E402


def ev(src, title, start, end=None, all_day=False, city="Duluth", **kw):
    return Event(source_id=src, title=title, start=start, end=end, all_day=all_day, city=city, **kw)


def test_red_light_rally_daily_copies_become_one_run():
    # hurley-area-chamber: 23 daily copies, every one ending Jan 18
    end = dt(2027, 1, 18)
    evs = [ev("hurley-area-chamber", "Red Light Rally Poker Run", dt(2026, 12, d, 12), end,
              city="Hurley", venue="Downtown Hurley" if d == 11 else "")
           for d in range(11, 32)]
    evs += [ev("hurley-area-chamber", "Red Light Rally Poker Run", dt(2027, 1, d, 12), end, city="Hurley")
            for d in (1, 2)]
    out, stats = collapse_repeats(evs)
    assert len(out) == 1, out
    assert (out[0].start, out[0].end) == (dt(2026, 12, 11, 12), end), out[0]
    assert out[0].venue == "Downtown Hurley" and out[0].times == []
    assert stats["runs"] == 1 and stats["dropped"] == 22


def test_two_day_snocross_is_one_span():
    end = dt(2026, 12, 19, 22)
    out, _ = collapse_repeats([
        ev("hurley-area-chamber", "Mt. Zion Snocross National", dt(2026, 12, 18, 10), end, city="Hurley"),
        ev("hurley-area-chamber", "Mt. Zion Snocross National", dt(2026, 12, 19, 10), end, city="Hurley")])
    assert [(e.start, e.end) for e in out] == [(dt(2026, 12, 18, 10), end)], out


def test_glensheen_30_day_spans_trim_to_their_own_night():
    # visit-duluth: each tour night came with a span ending 30 days later
    out, stats = collapse_repeats([
        ev("visit-duluth", "Glensheen Candlelight Tours", dt(2026, 12, 4), dt(2027, 1, 3, 23, 59, 59), True),
        ev("visit-duluth", "Glensheen Candlelight Tours", dt(2026, 12, 5), dt(2027, 1, 4, 23, 59, 59), True),
        ev("visit-duluth", "Glensheen Candlelight Tours", dt(2026, 12, 11), dt(2027, 1, 10, 23, 59, 59), True)])
    assert [(e.start, e.end, e.all_day) for e in out] == [
        (dt(2026, 12, 4), None, True), (dt(2026, 12, 5), None, True), (dt(2026, 12, 11), None, True)], out
    assert stats["trimmed"] == 3


def test_teen_center_friday_ends_friday_night():
    # babbitt-mn: Fri 7 PM ran to Sat 10 PM, overlapping Saturday's 5-10 PM,
    # every weekend (so the ends differ: not one run). A lone Fri+Sat pair
    # with one shared end reads as a two-day event, like the snocross above.
    out, _ = collapse_repeats([
        ev("babbitt-mn", "Teen Center Hours", dt(2026, 12, d, h), dt(2026, 12, d2, 22), city="Babbitt")
        for d, h, d2 in ((4, 19, 5), (5, 17, 5), (11, 19, 12), (12, 17, 12))])
    assert [(e.start, e.end) for e in out] == [
        (dt(2026, 12, 4, 19), dt(2026, 12, 4, 22)), (dt(2026, 12, 5, 17), dt(2026, 12, 5, 22)),
        (dt(2026, 12, 11, 19), dt(2026, 12, 11, 22)), (dt(2026, 12, 12, 17), dt(2026, 12, 12, 22))], out


def test_open_gym_two_times_a_day_is_one_entry_per_day():
    out, stats = collapse_repeats([
        ev("babbitt-mn", "Open Gym", dt(2026, 12, 7, 7, 30), dt(2026, 12, 7, 9), city="Babbitt"),
        ev("babbitt-mn", "Open Gym", dt(2026, 12, 7, 11, 15), dt(2026, 12, 7, 13), city="Babbitt"),
        ev("babbitt-mn", "Open Gym", dt(2026, 12, 8, 7, 30), dt(2026, 12, 8, 9), city="Babbitt"),
        ev("babbitt-mn", "Open Gym", dt(2026, 12, 8, 11, 15), dt(2026, 12, 8, 13), city="Babbitt")])
    assert [(e.start, e.end, e.times) for e in out] == [
        (dt(2026, 12, 7, 7, 30), dt(2026, 12, 7, 13), ["7:30 AM", "11:15 AM"]),
        (dt(2026, 12, 8, 7, 30), dt(2026, 12, 8, 13), ["7:30 AM", "11:15 AM"])], out
    assert stats["multi_time"] == 2


def test_nutcracker_matinee_and_evening_with_bogus_spans():
    # visit-duluth: the 7 PM shows "ended" two days later at 3 PM
    out, _ = collapse_repeats([
        ev("visit-duluth", "THE NUTCRACKER: A DULUTH TALE", dt(2026, 12, 12, 15), dt(2026, 12, 12, 17)),
        ev("visit-duluth", "THE NUTCRACKER: A DULUTH TALE", dt(2026, 12, 12, 19), dt(2026, 12, 14, 15)),
        ev("visit-duluth", "THE NUTCRACKER: A DULUTH TALE", dt(2026, 12, 13, 15), dt(2026, 12, 13, 17))])
    assert [(e.start, e.end, e.times) for e in out] == [
        (dt(2026, 12, 12, 15), dt(2026, 12, 12, 17), ["3:00 PM", "7:00 PM"]),
        (dt(2026, 12, 13, 15), dt(2026, 12, 13, 17), [])], out


def test_exact_duplicates_drop_and_theater_run_days_stay_apart():
    out, stats = collapse_repeats([
        ev("reif-center", "Urinetown", dt(2026, 11, 13, 19, 30)),
        ev("reif-center", "Urinetown", dt(2026, 11, 13, 19, 30)),
        ev("reif-center", "Urinetown", dt(2026, 11, 14, 19, 30)),
        ev("reif-center", "Urinetown", dt(2026, 11, 15, 14))])
    assert [e.start for e in out] == [dt(2026, 11, 13, 19, 30), dt(2026, 11, 14, 19, 30),
                                      dt(2026, 11, 15, 14)], out
    assert all(e.times == [] for e in out) and stats["dropped"] == 1


def test_other_sources_and_cities_are_never_merged():
    out, _ = collapse_repeats([
        ev("a", "Open Gym", dt(2026, 12, 7, 7, 30), city="Babbitt"),
        ev("b", "Open Gym", dt(2026, 12, 7, 11, 15), city="Babbitt"),
        ev("a", "Open Gym", dt(2026, 12, 7, 11, 15), city="Ely")])
    assert len(out) == 3 and all(e.times == [] for e in out), out


def test_genuine_multi_day_event_keeps_its_span():
    end = dt(2026, 12, 31, 21)
    out, _ = collapse_repeats([ev("x", "Bentleyville", dt(2026, 11, 21, 17), end),
                               ev("x", "Bentleyville Fireworks", dt(2026, 12, 31, 20))])
    assert out[0].end == end, out


def test_times_round_trip_through_cache():
    e = ev("a", "Open Gym", dt(2026, 12, 7, 7, 30), times=["7:30 AM", "11:15 AM"])
    assert Event.from_dict(e.to_dict()).times == ["7:30 AM", "11:15 AM"]


# --- placeholder times and borrowed spans (quality scan, 2026-12-07) ---

def test_borrowed_span_does_not_stack_on_the_same_sources_next_day():
    # Visit Duluth lists Grandma's Marathon on Jun 17 and Jun 18; Mesabi's
    # Jun 17-18 span merged into the first and drew a bar over the second.
    from verify import group_events
    vd = ev("visit-duluth", "Grandma's Marathon", dt(2027, 6, 17), all_day=True)
    vd2 = ev("visit-duluth", "Grandma's Marathon", dt(2027, 6, 18), all_day=True)
    mt = ev("mesabi-tribune-events", "Grandma's Marathon", dt(2027, 6, 17), dt(2027, 6, 18, 17), all_day=True)
    merged = group_events([vd, vd2, mt], {})
    assert len(merged) == 2, merged
    first = min(merged, key=lambda m: m.event.start).event
    assert first.end is None, first
    # a lone source's real two-day span is kept
    solo = group_events([ev("x", "Snocross", dt(2026, 12, 18, 10), dt(2026, 12, 19, 22))], {})
    assert solo[0].event.end == dt(2026, 12, 19, 22)


def test_midnight_and_small_hours_games_become_date_only():
    # Arbiter (MIB) and Bound store a TBA game time as midnight + 1-2 h
    g = ev("mib-isd712", "Girls Varsity Softball vs Hibbing High School", dt(2027, 4, 9), dt(2027, 4, 9, 2),
           category="sports-rec").normalize()
    assert g.all_day and g.end is None and g.start == dt(2027, 4, 9), g
    # Bound: a school entered a 4:30 PM game as 4:30 AM
    g = ev("moose-lake-isd97-athletics", "Baseball: Moose Lake vs Greenway (Varsity)",
           dt(2027, 5, 18, 4, 30), dt(2027, 5, 18, 18), category="sports-rec").normalize()
    assert g.all_day and g.start == dt(2027, 5, 18), g
    # a real late-night non-game keeps its time
    n = ev("x", "Northern Lights Night Ski", dt(2027, 1, 9, 0), dt(2027, 1, 9, 2), category="sports-rec").normalize()
    assert not n.all_day and n.start == dt(2027, 1, 9, 0)


def test_multi_day_listing_starting_in_small_hours_is_a_date_range():
    # Visit Ashland: "Dec 20 3:00 am - Dec 25 3:00 am" roundup page
    a = ev("visit-ashland", "All Things Christmas", dt(2026, 12, 20, 3), dt(2026, 12, 25, 3)).normalize()
    assert a.all_day and a.start == dt(2026, 12, 20) and a.end == dt(2026, 12, 24, 23, 59, 59), a
    # Bayfield County (CivicPlus): date-only start written as 00:00, end Sunday 5 PM
    b = ev("bayfield-county-wi", "Gitchi Gami Games", dt(2026, 12, 19), dt(2026, 12, 20, 17)).normalize()
    assert b.all_day and b.end == dt(2026, 12, 20, 23, 59, 59), b


def test_end_a_year_late_is_a_typo():
    # Mercer's feed: DTSTART 20261218T091500, DTEND 20271218T101500
    t = ev("mercer-schools-wi", "Yellowstone Talk at Methodist Church/Science Club",
           dt(2026, 12, 18, 9, 15), dt(2027, 12, 18, 10, 15)).normalize()
    assert t.end == dt(2026, 12, 18, 10, 15), t
    # a genuine multi-month run is untouched
    r = ev("x", "Nordic North Stars - Winter 2027", dt(2027, 1, 11, 16), dt(2027, 3, 10, 17, 30)).normalize()
    assert r.end == dt(2027, 3, 10, 17, 30)


def test_am_pm_slip_fixed_from_the_events_own_text():
    # AllEvents Ashland, 2026-12-07: listed 5:30 AM, text "5:30–9:00 PM"
    b = ev("allevents-ashland", "Big Band Ball 2026", dt(2026, 12, 11, 5, 30), city="Ashland",
           description="Join us for the AHS Big Band Ball on December 11th from 5:30–9:00 PM in the Commons!").normalize()
    assert b.start == dt(2026, 12, 11, 17, 30), b
    # Wild State Cider: listed 6 AM - 10 PM, text "Game 1: 6–8 PM Game 2: 8–10 PM"
    p = ev("wild-state-cider", "Holiday Plant Bingo!", dt(2026, 12, 23, 6), dt(2026, 12, 23, 22),
           description="We'll be hosting two games: Game 1: 6–8 PM Game 2: 8–10 PM").normalize()
    assert p.start == dt(2026, 12, 23, 18) and p.end == dt(2026, 12, 23, 22), p
    # a PM listing whose end slipped too: 7 AM - 9 AM, text "7-9 pm"
    q = ev("x", "Trivia Night", dt(2027, 1, 5, 7), dt(2027, 1, 5, 9), description="Trivia 7-9 pm.").normalize()
    assert q.start == dt(2027, 1, 5, 19) and q.end == dt(2027, 1, 5, 21), q
    # correct times are left alone, including same-hour ranges ("4 - 4:30 PM", "10:15 - 10:45 am")
    for start, text in ((dt(2026, 12, 13, 16), "See us Sundays from 4 - 4:30 PM in the Tap Room."),
                        (dt(2026, 12, 8, 10, 15), "Tuesday mornings from 10:15 - 10:45 am."),
                        (dt(2027, 1, 13, 15, 15), "Wellness Committee meeting, 3:15-3:45pm in the library."),
                        (dt(2027, 2, 1, 11), "Lunch 11-1 pm"),
                        (dt(2027, 2, 2, 19), "Doors 6 PM, show 7 PM; afterparty until 1 am")):
        e = ev("x", "Something", start, description=text).normalize()
        assert e.start == start, (text, e.start)
    # text with no matching flipped time: unchanged
    k = ev("x", "Ice Fishing Derby", dt(2027, 2, 6, 6), description="Registration at 5 PM the night before.").normalize()
    assert k.start == dt(2027, 2, 6, 6), k


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
