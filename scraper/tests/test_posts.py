"""Regression cases for the `posts` text-inference adapter (and ics helpers).

Each case came from a real site during triage (2026-10-11). Run before
changing adapters/posts.py:

    cd scraper && python -m pytest tests -q        # or: python tests/test_posts.py
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from adapters.posts import find_dates, find_time, _title_from_line, _title_ok  # noqa: E402
from adapters.ics import _gcal_id  # noqa: E402

REF = date(2026, 10, 11)  # a Sunday


def titles(text: str, ref: date = REF) -> list[tuple[str, str]]:
    out, prev = [], 0
    for start, _end, s, e in find_dates(text, ref):
        out.append((start.isoformat(), _title_from_line(text, s, e, prev)))
        prev = e
    return out


def test_title_after_separator():
    assert titles("Oct. 25 – Halloween Parade, 5 pm, Main St") == [("2026-10-25", "Halloween Parade")]
    assert titles("Oct 24: 10am-2pm Harvest Fest (City Park)") == [("2026-10-24", "Harvest Fest")]


def test_title_before_date_listing():
    # GovOffice/listing style: title, then its date (and time)
    t = ("Monthly Board Game Night @ Sandstone Library Thursday, October 29, 2026 at 6:00 PM "
         "Climbers Fest Friday, October 16, 2026")
    assert titles(t) == [("2026-10-29", "Monthly Board Game Night @ Sandstone Library"),
                         ("2026-10-16", "Climbers Fest")]


def test_weak_lead_in_and_trailing_verbs():
    assert titles("Join us Saturday, October 17 for the Harvest Fest!") == [("2026-10-17", "Harvest Fest")]
    assert titles("The Fall Fish Fry is on Friday, Oct 23. Call Kathy at 320-245-5241") == [
        ("2026-10-23", "Fall Fish Fry")]


def test_day_first_calendar_grid():
    # Drupal / CivicPlus HCMS grid text (Washburn WI)
    t = ("4:30p Personnel & Finance Committee Mon, 12 Oct 2026 4:30pm 2p Yard Waste Site "
         "Wed, 14 Oct 2026 2pm 4p Bayfield St. Beautification Thu, 15 Oct 2026 4pm")
    assert titles(t) == [("2026-10-12", "Personnel & Finance Committee"),
                         ("2026-10-14", "Yard Waste Site"),
                         ("2026-10-15", "Bayfield St. Beautification")]


def test_weekday_must_match():
    # Oct 18 2026 is a Sunday, and in 2027 a Monday: reject both
    assert find_dates("Join us Saturday, October 18 for the Harvest Fest!", REF) == []


def test_publication_and_deadline_dates_ignored():
    for t in ("Posted on October 2, 2026", "Applications due by Nov 1", "Deadline: December 5"):
        assert find_dates(t, REF) == [], t


def test_yearless_far_future_is_a_past_mention():
    # Hoops Brewing's "The final pour. February 23rd." read in October
    assert find_dates("The final pour. February 23rd.", REF) == []
    assert [d[0].isoformat() for d in find_dates("Holiday bazaar December 5", REF)] == ["2026-12-05"]


def test_ranges():
    (start, end, *_), = find_dates("Dec 31 - Jan 2 winter fest", REF)
    assert (start.isoformat(), end.isoformat()) == ("2026-12-31", "2027-01-02")


def test_times():
    assert find_time("Show at 7:30 p.m.") == (19, 30)
    assert find_time("Harvest Fest Oct 24 10a-2p") == (10, 0)
    assert find_time("apple pie at 3 a day") is None
    # ranges borrow the end's meridiem; noon is a time (KAXE roundups)
    assert find_time("giving event - 4:30-6:30 p.m. at Timberlake") == (16, 30)
    assert find_time("program - 10-11 a.m. at the Eagles Club") == (10, 0)
    assert find_time("presentation - noon-1 p.m. at Chucker Auditorium") == (12, 0)
    assert find_time("brunch 11-1 p.m.") == (11, 0)


def test_title_filters():
    for bad in ("6:00 pm - 11:00 pm", "Oct 24 | 7pm", "Events in October 2026", "Begins",
                "What’s Tappening – September", "For the most up-to-date event information follow us on social",
                "Help with the application process is available in person at"):
        assert not _title_ok(bad), bad
    for good in ("Trivia Mafia", "Bingo!", "Live Music: Little Way", "Breakfast with the Clauses"):
        assert _title_ok(good), good


def test_roundup_day_headings():
    # date-only heading over undated "Title - time at Venue" items
    from datetime import timedelta
    from registry import Source
    from adapters.posts import _from_page
    d = REF + timedelta(days=4)   # Thursday, Oct. 15
    html = (f"<h3>{d:%A}, {d:%b}. {d.day}</h3>"
            "<p>Blithe Spirit - 7 p.m. at the High School Auditorium</p>"
            "<p>Chili cook-off - 11 a.m.-1 p.m. at Northern Pacific Center</p>")
    src = Source(id="t", name="t", url="https://x", events_url="", category="news",
                 state="MN", area="X", platform="posts", status="active")
    evs = _from_page(src, html, "https://x", REF)
    assert [(e.title, e.start.hour) for e in evs] == [("Blithe Spirit", 19), ("Chili cook-off", 11)]


def test_time_zones():
    from models import parse_dt, from_epoch
    # UTC instants become Central wall time (ChamberMaster "…Z" microdata)
    assert str(parse_dt("2026-12-09T13:45:00Z")) == "2026-12-09 07:45:00"
    # local-offset and naive values are left as published
    assert str(parse_dt("2026-07-10T19:00:00-05:00")) == "2026-07-10 19:00:00"
    assert str(parse_dt("2026-10-12 19:00")) == "2026-10-12 19:00:00"
    # epoch → Central regardless of the machine's zone (CI runs in UTC)
    assert str(from_epoch(1791849600)) == "2026-10-12 19:00:00"


def test_not_public_filter():
    import main
    for t in ("NWLS Closed", "Horizon Circulation Training for Library Staff",
              "Library closed for Thanksgiving", "Staff Meeting"):
        assert main.NOT_PUBLIC.search(t), t
    for t in ("Grand Marais Al-Anon Meetings", "Cook County West End Alanon",
              "Alcoholics Anonymous", "AA Meeting", "Narcotics Anonymous - Ironwood",
              "12-Step Recovery Group"):
        assert main.NOT_PUBLIC.search(t), t
    for t in ("Odd December 27", "Even January 3", "CALENDAR PARKING REGULATIONS",
              "Calendar Parking for December & January:", "Winter parking restrictions begin",
              "Odd-side parking reminder"):
        assert main.NOT_PUBLIC.search(t), t
    for t in ("J Streitz and the Long Odds", "Oddities Bingo!", "Odd Fellows Lodge pancake breakfast",
              "Even Stevens live", "Parking lot sale", "Free holiday parking downtown"):
        assert not main.NOT_PUBLIC.search(t), t
    for t in ("Closed Captioned Movie Night", "Fall Open House", "Garage Sale",
              "AAU Basketball Tournament", "Anonymous 4 in concert"):
        assert not main.NOT_PUBLIC.search(t), t


def test_gcal_ids():
    assert _gcal_id("ely.mn.us_e8e3c2380hhmm5kgbkcv9ga7qs%40group.calendar.google.com") == \
        "ely.mn.us_e8e3c2380hhmm5kgbkcv9ga7qs%40group.calendar.google.com"
    # base64-encoded src (Grand Marais embed)
    assert _gcal_id("Z3JhbmRtYXJhaXMuY2l0eV9hYmNAZ3JvdXAuY2FsZW5kYXIuZ29vZ2xlLmNvbQ") == \
        "grandmarais.city_abc%40group.calendar.google.com"


# ── TV news sites (WDIO, Northern News Now, FOX21), 2026-12-05 ──────────────
NEWS_REF = date(2026, 12, 4)   # a Friday


def news_src(sid="wdio-community-events"):
    from registry import Source
    return Source(id=sid, name=sid, url="https://www.wdio.com", events_url="", category="news",
                  state="MN", area="Duluth", platform="posts", status="active", coverage="local")


def test_wdio_community_page_ranges_and_week_headings():
    from adapters.posts import _from_page
    html = ("<p>Sunday, December 6 – Saturday, December 12</p>"
            "<p>Friday, December 4 – Saturday, December 5 – Lights in the Pines, a drive through light "
            "exhibit at the Itasca County Fairgrounds continues Fridays and Saturdays.</p>"
            "<p>Sunday, December 6 – Chanukah at the Miller Hill Mall from 4:00 – 6:00 p.m. "
            "Celebrate Chanukah with music and a menorah lighting.</p>"
            "<p>Saturday, December 5 – The Friends of the Center Alliance Ltd. will be hosting an "
            "annual Holiday Bazaar.</p>")
    evs = _from_page(news_src(), html, "https://www.wdio.com/community-events/", NEWS_REF)
    got = [(e.title, e.start.date().isoformat(), e.end.date().isoformat() if e.end else None,
            (e.start.hour, e.start.minute)) for e in evs]
    assert ("Lights in the Pines", "2026-12-04", "2026-12-05", (0, 0)) in got, got
    assert ("Chanukah at the Miller Hill Mall", "2026-12-06", None, (16, 0)) in got, got
    assert not any(t in ("Saturday", "Sunday") for t, *_ in got), got     # week headings
    assert not any(t.endswith("Ltd") for t, *_ in got), got


def test_news_titles_rejected():
    for bad in ("and again at 7 p.m", "Saturday", "Now through", "It's",
                "City by City: Hermantown, Superior"):
        assert not _title_ok(bad), bad
    from adapters.posts import _NEG_TEXT
    assert _NEG_TEXT.search("WSAW reported that her next court appearance is on Dec. 10.")
    assert _NEG_TEXT.search("The broadcast will air at 7 p.m. Saturday, Dec. 5")
    assert not _NEG_TEXT.search("Birkie time trial, Saturday, Jan. 9")


def test_news_datelines_and_segment_prefixes():
    from adapters.posts import news_dateline, _mk_event
    assert news_dateline("DULUTH, Minn. (Northern News Now) - The Hmong community will") == ("Duluth", True)
    assert news_dateline("SUPERIOR, Wis. (KQDS-TV) -- Students at UWS") == ("Superior", True)
    assert news_dateline("WASHINGTON (Gray DC) - The Good Side Holiday Special") == ("Washington", False)
    assert news_dateline("The celebration is Saturday, December 5") is None
    e = _mk_event(news_src(), 'Coffee Conversation: Lake Superior Zoo bringing holiday fun',
                  date(2026, 12, 5), None, "", "https://x")
    assert e.title == "Lake Superior Zoo bringing holiday fun", e.title


def test_news_town_filter():
    from adapters.posts import PostsAdapter
    from models import Event
    from datetime import datetime
    def ev(title, desc):
        return Event(source_id="x", title=title, start=datetime(2026, 12, 9), description=desc, inferred=True)
    r = PostsAdapter()._finish(news_src(), [
        ev("Zoo Trivia Night returns at the Lake Superior Zoo", "Wednesday, December 9 – Zoo Trivia Night"),
        ev("Hmong New Year", "The celebration is Saturday at First United Methodist Church."),
        ev("Family forest day", "Family forest day at the Sanford Center in Bemidji."),
        ev("Old-Fashioned Christmas", "Old-Fashioned Christmas at Fairlawn Mansion in Superior.")], 1)
    got = {e.title: e.city for e in r.events}
    assert got == {"Zoo Trivia Night returns at the Lake Superior Zoo": "Duluth",   # not the city of Superior
                   "Hmong New Year": "Duluth",                                      # no place named: home area
                   "Old-Fashioned Christmas": "Superior"}, got
    # regional media (KAXE, coverage blank) must name the town: Bemidji's
    # spaghetti feed with no "in <Town>" is not assumed to be in Grand Rapids
    from registry import Source
    kaxe = Source(id="kaxe", name="kaxe", url="https://www.kaxe.org", events_url="", category="news",
                  state="MN", area="Grand Rapids", platform="posts", status="active")
    r = PostsAdapter()._finish(kaxe, [ev("Bemidji Jr. ROTC Battalion spaghetti feed", "5 p.m. at the armory.")], 1)
    assert r.events == [], r.events


def test_news_feed_urls_and_article_body():
    from adapters.posts import _is_feed_url, _article_html, _html_text
    assert _is_feed_url("https://www.fox21online.com/search/?f=rss&t=article&c%5B%5D=news/local*&l=50")
    assert _is_feed_url("https://www.northernnewsnow.com/arc/outboundfeeds/rss/?outputType=xml&size=50")
    page = ("<html><body><nav>Duluth Superior Hibbing Cloquet</nav><article><div class='entry-content'>"
            + "<p>The celebration is Saturday, December 5, from 9 a.m. to 1:30 p.m.</p>" * 5
            + "</div></article><footer>WDIO-DT FCC Public Inspection File</footer></body></html>")
    body = _html_text(_article_html(page))
    assert "December 5" in body and "Hibbing" not in body and "FCC" not in body, body


def test_news_titles_read_like_listings():
    """2026-12-06: news events showed headlines and article prose."""
    from adapters.posts import tidy_news_title as t
    cases = {
        "Treasures at Trinity returns to Trinity Lutheran Church": "Treasures at Trinity",
        "Celebrate the Hmong New Year with good people and great food": "Hmong New Year",
        "Hmong community to celebrate New Year at Duluth’s Coppertop Church": "Hmong New Year",
        "Rend Collective concert moved to DECC ballroom from Denfeld auditorium": "Rend Collective concert",
        "It’s the 10th anniversary of the Duluth Winter Village at the DECC and Harbor Drive":
            "Duluth Winter Village",
        "Step into the magic of a Nordic Christmas at Julebyen 2026": "Julebyen 2026",
        "Julebyen 2026 in Knife River": "Julebyen 2026",
        "Shutout Cancer Night at Yanmar Arena in Grand Rapids": "Shutout Cancer Night",
        "Lake Superior College Art Show in the main concourse of the college’s main campus":
            "Lake Superior College Art Show",
        # names that only look like a tail keep it
        "Lights in the Pines": "Lights in the Pines",
        "Christmas at the Caboose": "Christmas at the Caboose",
        "Chanukah at the Miller Hill Mall": "Chanukah at the Miller Hill Mall",      # 1 word left
        "It’s an Old-Fashioned Christmas at Fairlawn Mansion": "Old-Fashioned Christmas at Fairlawn Mansion",
    }
    for raw, want in cases.items():
        assert t(raw) == want, (raw, t(raw))
    # a title that is only the venue takes the event the text names
    assert t("Zion Lutheran Church", "", "Zion Lutheran Church, 1000 Washington Avenue in Cloquet will "
             "hold their Annual Holiday Bazaar from 9:00 a.m – 1:00 p.m.") == "Annual Holiday Bazaar"
    assert t("Borealis Art Guild celebrates its grand opening at 101 E Howard St. in Hibbing") \
        == "Borealis Art Guild Grand Opening"


def test_news_description_venue_time():
    from adapters.posts import news_description, find_venue, strip_date_prefix, _from_page
    nnn = ("Share Add Us On Google Add as a preferred source on Google DULUTH, Minn. (Northern News Now) "
           "- Duluth’s Hmong community will celebrate the New Year on Saturday, Dec. 5, at Coppertop "
           "Church. The free event begins with a social at 9 a.m.")
    d = news_description(nnn, nnn.index("Saturday"))
    assert d.startswith("Duluth’s Hmong community will celebrate the New Year on Saturday, Dec. 5, at "
                        "Coppertop Church."), d
    wdio = ("Celebrate the Hmong New Year with good people and great food By WDIO The local Hmong "
            "community is getting ready to celebrate their New Year, and you’re invited. “Come and "
            "try my cooking, give me feedback.” The celebration is Saturday, December 5, from 9 a.m. "
            "to 1:30 p.m. at First United Methodist Church. Vang said they expected 1,000 eggrolls.")
    d = news_description(wdio, wdio.index("Saturday"))
    assert d == ("The local Hmong community is getting ready to celebrate their New Year, and you’re "
                 "invited. The celebration is Saturday, December 5, from 9 a.m. to 1:30 p.m. at First "
                 "United Methodist Church."), d
    assert find_venue("from 9:00 a.m. – 7:00 p.m. at the Cloquet VFW. Start your shopping") == "Cloquet VFW"
    assert find_venue("Performances at 2:00 p.m. and 7:00 p.m. in DECC Symphony Hall.") == "DECC Symphony Hall"
    assert find_venue("at 7:00 p.m. in Hill City") == ""
    assert strip_date_prefix("Monday, December 7 – Wednesday, December 9 – Lake Superior College Art "
                             "Show opens.", NEWS_REF) == "Lake Superior College Art Show opens."
    # the time later in the item (past 40 chars) is this event's
    html = ("<p>Friday, December 18 – Strikepoint, Duluth’s internationally acclaimed handbell "
            "ensemble, will present a holiday concert at 7:00 p.m. at First United Methodist Church, "
            "230 E. Skyline Parkway in Duluth.</p>")
    ev = _from_page(news_src(), html, "https://www.wdio.com/community-events/", NEWS_REF)[0]
    assert (ev.title, ev.start.hour, ev.venue) == ("Strikepoint", 19, "First United Methodist Church"), ev
    assert ev.description.startswith("Strikepoint, Duluth’s"), ev.description


def test_closing_time_is_not_the_start():
    """Spirit Mountain 2026-12-06: 'runs until 11:00 p.m.' read as an 11 PM start."""
    from adapters.posts import find_time, _time_slice
    assert find_time("This free, all-day event runs until 11:00 p.m. and brings") is None
    assert find_time("Doors at 5 pm, lights out at 9:00 p.m.") == (17, 0)
    assert find_time("from 9 a.m. to 1:30 p.m.") == (9, 0)
    text = ("Sat 19 Celebrate the season at Spirit Mountain's Winter Solstice Celebration on "
            "Saturday, December 19th! This free, all-day event runs until 11:00 p.m.")
    i = text.index("Saturday")
    assert find_time(_time_slice(text, 0, i, i + 22)) is None


def test_month_words_are_whole_months():
    assert _title_ok("Julebyen 2026") and _title_ok("Marquette Mardi Gras")
    assert not _title_ok("October 2026") and not _title_ok("Dec. 12")


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok   {name}")
            except AssertionError as exc:
                failed += 1
                print(f"FAIL {name}: {exc}")
    sys.exit(1 if failed else 0)
