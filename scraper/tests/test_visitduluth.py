"""Visit Duluth's theme API (adapters/visitduluth.py). Markup trimmed from
real responses, 2026-12-05.

    cd scraper && python tests/test_visitduluth.py
"""
from __future__ import annotations

import sys
from datetime import date, datetime as dt, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from adapters.visitduluth import (build_events, parse_calendar, parse_cards,  # noqa: E402
                                  parse_detail, parse_through, parse_time_range)

TODAY = date(2026, 12, 5)


def card(stamp, ttext, title, slug, venue="", meta=()):
    spans = "".join(f"<span>{m}</span>" for m in meta)
    return (f'<li><article class="event-card"><div class="event-card__media">'
            f'<img src="https://visitduluth.com/wp-content/uploads/{slug}.jpg"></div>'
            f'<div class="event-card__body"><p class="event-card__when"><time datetime="{stamp}">x</time>'
            f'<span class="event-card__time">{ttext}</span></p>'
            f'<h3 class="event-card__title"><a href="https://visitduluth.com/event/{slug}/">{title}</a></h3>'
            + (f'<p class="event-card__venue">{venue}</p>' if venue else "")
            + (f'<p class="event-card__meta">{spans}</p>' if spans else "")
            + "</div></article></li>")


CARDS = "".join([
    card("2026-12-05", "All day", "Bentleyville Tour of Lights", "bentleyville-tour-of-lights",
         "Bayfront Festival Park", ["Through Sat, Dec 26"]),
    card("2026-12-05T09:00", "9:00 am – 3:00 pm", "Julebyen 2026", "julebyen-2026",
         "199 Alger Smith Rd, Knife River, MN 55609", ["Through Sun, Dec 6", "Free"]),
    card("2026-12-05T17:00", "5:00 – 9:00 pm", "GLOW Holiday Festival 2026", "glow-holiday-festival-2026",
         "", ["Through Sun, Jan 3, 2027", "$22.75"]),
    card("2026-12-05T09:00", "9:00 am – 1:00 pm", "Breakfast with Santa", "breakfast-with-santa-dec-5th",
         "Lake Superior Zoo", ["+ 2 more dates", "$10–$25"]),
    card("2026-12-05T19:30", "7:30 – 9:30 pm", "A Christmas Story &#8211; Duluth", "a-christmas-story-duluth"),
    card("2027-01-02T00:00", "12:00 am – 4:00 pm", "Wild Rose Family Expo 2027", "wild-rose-family-expo-2027"),
])

CAL = """<ul class="events-calendar__events">
<li><a href="https://visitduluth.com/event/breakfast-with-santa-dec-5th/2026-12-05/"><span class="events-calendar__time">9:00 am – 1:00 pm</span></a></li>
<li><a href="https://visitduluth.com/event/bentleyville-tour-of-lights/2026-12-05/"><span class="events-calendar__time">All day</span></a></li>
<li><a href="https://visitduluth.com/event/breakfast-with-santa-dec-5th/2026-12-12/"><span class="events-calendar__time">9:00 am – 1:00 pm</span></a></li>
<li><a href="https://visitduluth.com/event/breakfast-with-santa-dec-5th/2026-12-19/"><span class="events-calendar__time">9:00 am – 1:00 pm</span></a></li>
</ul>"""

DETAIL = """<script type="application/ld+json">{"@context":"https://schema.org","@type":"Event",
"name":"Acrylic Paint Class","description":"Explore your creativity!","startDate":"2026-12-05T10:00:00-06:00",
"location":{"@type":"Place","name":"Northern Exposure Art","address":{"@type":"PostalAddress",
"streetAddress":"1832 W. Superior St. #105","addressLocality":"Duluth","addressRegion":"MN"}},
"offers":{"@type":"Offer","priceCurrency":"USD","price":40}}</script>"""


def test_time_ranges():
    assert parse_time_range("9:00 am – 1:00 pm") == (time(9), time(13))
    assert parse_time_range("2:00 – 4:30 pm") == (time(14), time(16, 30))
    assert parse_time_range("11:00 – 1:00 pm") == (time(11), time(13))
    assert parse_time_range("7:00 – 7:00 pm") == (time(19), None)
    assert parse_time_range("7:00 pm") == (time(19), None)
    assert parse_time_range("All day") == (None, None)
    assert parse_time_range("12:00 am – 4:00 pm") == (None, None)


def test_through_dates():
    assert parse_through("Through Sat, Dec 26", TODAY) == date(2026, 12, 26)
    assert parse_through("Through Mon, Jan 25, 2027", TODAY) == date(2027, 1, 25)
    assert parse_through("Through Sun, Jan 3", TODAY) == date(2027, 1, 3)


def test_cards_calendar_and_detail_build_events():
    cards = parse_cards(CARDS)
    evs = build_events(cards, parse_calendar(CAL), {}, TODAY)
    got = {(e.title, e.start, e.end, e.all_day) for e in evs}
    assert ("Bentleyville Tour of Lights", dt(2026, 12, 5), dt(2026, 12, 26, 23, 59, 59), True) in got
    # a two-day festival: one span with real hours
    assert ("Julebyen 2026", dt(2026, 12, 5, 9), dt(2026, 12, 6, 15), False) in got
    # a month of nightly hours: an all-day span, hours in the text, no timed bar
    glow = next(e for e in evs if e.title.startswith("GLOW"))
    assert (glow.start, glow.end, glow.all_day) == (dt(2026, 12, 5), dt(2027, 1, 3, 23, 59, 59), True)
    assert glow.description.startswith("Hours: 5:00 – 9:00 pm"), glow.description
    # "+ 2 more dates": every date from the calendar grid
    assert sorted(e.start for e in evs if e.title == "Breakfast with Santa") == [
        dt(2026, 12, 5, 9), dt(2026, 12, 12, 9), dt(2026, 12, 19, 9)]
    assert ("A Christmas Story – Duluth", dt(2026, 12, 5, 19, 30), dt(2026, 12, 5, 21, 30), False) in got
    # the site's 12:00 am placeholder start is a date, not a midnight event
    assert ("Wild Rose Family Expo 2027", dt(2027, 1, 2), None, True) in got
    assert next(e for e in evs if e.title == "Breakfast with Santa").price == "$10–$25"


def test_detail_json_ld():
    d = parse_detail(DETAIL)
    assert d == {"description": "Explore your creativity!", "venue": "Northern Exposure Art",
                 "address": "1832 W. Superior St. #105, Duluth, MN", "city": "Duluth", "price": "$40"}, d


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
