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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
