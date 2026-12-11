"""Local media calendars (added 2026-12-11): Grove public-radio calendars
(The North 103.3, KAXE), Midwest Communications' SoCast station feeds, the
Duluth Reader, and the shared DMA venue filter. Markup, times and venues are
real ones seen on the sites that day.

Run: python tests/test_media.py   (also with TZ=UTC: SoCast times are epochs)
"""
from __future__ import annotations

import sys
from datetime import date, datetime, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from adapters import grove, socast, duluthreader, geodir  # noqa: E402
from adapters.base import in_dma  # noqa: E402

TODAY = date(2026, 12, 11)

GROVE_ITEM = """
<ul class="EventSearchResultsModule-results">
<li class="EventSearchResultsModule-results-item"> <ps-promo class="PromoEvent" data-no-media>
 <div data-href="https://www.thenorth1033.org/community-calendar/event/spirit-of-the-wilderness-16-10-2026-19-15-15" class="PromoEvent-link">
 <a href="https://www.thenorth1033.org/community-calendar/event/spirit-of-the-wilderness-16-10-2026-19-15-15" class="PromoEvent-link-link">
 <div class="PromoEvent-date"> <p class="PromoEvent-date-date">Dec 10 <span class="PromoEvent-date-day">Thursday</span></p> </div> </a>
 <div class="PromoEvent-content">
 <h3 class="PromoEvent-title"> <a href="https://www.thenorth1033.org/community-calendar/event/spirit-of-the-wilderness-16-10-2026-19-15-15" class="Link">Spirit of the Wilderness Community Art Show</a> </h3>
 <div class="PromoEvent-venue PromoEvent-content-item"> <svg class="PromoEvent-icon"></svg> Johnson Heritage Post Art Gallery </div>
 <div class="PromoEvent-price PromoEvent-content-item"> Free, with donations graciously accepted </div>
 <div class="PromoEvent-time PromoEvent-content-item" data-recurring> <svg class="PromoEvent-icon"></svg>
 Every 4 weeks through Jan 29, 2027.<br>Sunday: 01:00 PM - 04:00 PM<br>Thursday: 10:00 AM - 04:00 PM<br>Friday: 10:00 AM - 04:00 PM </div>
 <div class="PromoEvent-description-wrapper"><div class="PromoEvent-description"><p>The 15th annual show.</p></div></div>
 </div></ps-promo></li>
</ul>
<div class="EventSearchResultsModule-pageCount"> 1 of 15 </div>
"""

GROVE_DETAIL = """<div class="VenueInformation"><div class="VenueInformation-text">
<span class="VenueInformation-name">Glensheen</span><div class="VenueInformation-address">
<div class="VenueInformation-address-streetAddress">3300 London Road</div>
<span class="VenueInformation-address-city">Duluth</span>, <span class="VenueInformation-address-state">Minnesota</span>
<span class="VenueInformation-address-zip">55804</span></div></div></div>"""


def test_grove_listing_date_rolls_year():
    assert grove.listing_date("Dec 10 ", TODAY) == date(2026, 12, 10)
    assert grove.listing_date("Feb 03", TODAY) == date(2027, 2, 3)
    assert grove.listing_date("Nov 18", TODAY) == date(2026, 11, 18)   # within the 60-day grace
    assert grove.listing_date("Sep 01", TODAY) == date(2027, 9, 1)
    assert grove.listing_date("TBA", TODAY) is None


def test_grove_times():
    assert grove.times_for("05:00 PM - 08:00 PM, every day through Dec 27, 2026.") == (time(17), time(20))
    sched = "Every 4 weeks through Nov 29, 2026.\nSunday: 01:00 PM - 04:00 PM\nThursday: 10:00 AM - 04:00 PM"
    assert grove.times_for(sched, "Thursday") == (time(10), time(16))
    assert grove.times_for(sched, "Sunday") == (time(13), time(16))
    assert grove.times_for("07:00 PM") == (time(19), None)
    assert grove.times_for("") == (None, None)


def test_grove_explicit_dates():
    # KAXE still lists a 2022 trip; the year in the text must win over the list date
    on, thru = grove.text_dates("01:00 AM - 01:05 AM on Sat, 12 Feb 2022")
    assert on == date(2022, 2, 12) and thru is None
    on, thru = grove.text_dates("05:00 PM - 08:00 PM, every day through Dec 27, 2026.")
    assert on is None and thru == date(2026, 12, 27)


def test_grove_parse_list_and_detail():
    items, pages = grove.parse_list(GROVE_ITEM, TODAY)
    assert pages == 15
    assert len(items) == 1
    it = items[0]
    assert it["title"] == "Spirit of the Wilderness Community Art Show"
    assert it["date"] == date(2026, 12, 10) and it["weekday"] == "Thursday"
    assert it["venue"] == "Johnson Heritage Post Art Gallery"
    assert it["price"].startswith("Free")
    assert grove.times_for(it["time"], it["weekday"]) == (time(10), time(16))
    d = grove.parse_detail(GROVE_DETAIL)
    assert (d["address"], d["city"], d["state"], d["zip"]) == ("3300 London Road", "Duluth", "MN", "55804")


def test_socast_venue():
    v = socast.parse_venue("City Side Convention Center, Harbor Drive, Duluth, MN, USA")
    assert v == {"venue": "City Side Convention Center", "address": "Harbor Drive", "city": "Duluth", "state": "MN"}
    v = socast.parse_venue("Target Center, North 1st Avenue, Minneapolis, MN, USA")
    assert v["city"] == "Minneapolis" and not in_dma(v["city"], v["state"])
    v = socast.parse_venue("Lake of the Torches Resort Casino, Old Abe Road, Lac du Flambeau, WI, USA")
    assert not in_dma(v["city"], v["state"])
    assert socast.parse_venue("") == {"venue": "", "address": "", "city": "", "state": ""}


def test_socast_epoch_is_central():
    # "Drooling Pianos", listed Dec 17 7:00 PM on 95kqds.com
    e = socast.to_event({"id": "579205", "title": "Drooling Pianos", "start_time": "1797555600",
                         "end_time": "1797566400", "venue": "", "url": "https://95kqds.com/events/579205",
                         "description": "<p>ABOUT THE SHOW</p>", "img": "<img src='https://x/y.jpg'>"})
    assert e.start == datetime(2026, 12, 17, 19, 0), e.start
    assert e.end == datetime(2026, 12, 17, 22, 0)
    assert e.image == "https://x/y.jpg"


def test_socast_station_list():
    class S:
        events_url = "socast:95kqds.com=2458, my957.com=2459,bad.com=x"
    assert socast.stations(S) == [("95kqds.com", "2458"), ("my957.com", "2459")]


def test_reader_times():
    p = duluthreader.parse_times
    assert p("11am-4pm") == (time(11), time(16))
    assert p("5-8pm") == (time(17), time(20))
    assert p("noon-7pm") == (time(12), time(19))
    assert p("8am-noon") == (time(8), time(12))
    assert p("10-11:30am") == (time(10), time(11, 30))
    assert p("11-1pm") == (time(11), time(13))
    assert p("5:30-7pm") == (time(17, 30), time(19))
    assert p("7pm") == (time(19), None)
    assert p("3:30pm") == (time(15, 30), None)
    assert p("") == (None, None)


def test_reader_location():
    loc = duluthreader.parse_location("Edna G 2 Waterfront Dr., Two Harbors")
    assert loc == {"venue": "Edna G", "address": "2 Waterfront Dr.", "city": "Two Harbors"}
    loc = duluthreader.parse_location("Duluth Art Institute Studio 2229 W. 2nd St., Duluth")
    assert loc["venue"] == "Duluth Art Institute Studio" and loc["address"] == "2229 W. 2nd St."
    assert duluthreader.parse_location("Bayfront Festival Park")["venue"] == "Bayfront Festival Park"


def test_reader_page():
    html = """<article class="result event" id="event_168388">
      <p class="category"><a href="/events/categories/100112-food-drink">Food & Drink</a></p>
      <p class="date"><b>Fri. Dec. 11</b> <i>11am-4pm</i></p>
      <h2 class="title"><a href="/events/2026/12/11/168388-christmas-tea-on-the-edna-g">Christmas Tea on the Edna G</a></h2>
      <p class="location_text">Edna G 2 Waterfront Dr., Two Harbors</p>
      <p class="cost">Cost: $50 donation for adults</p></article>
      <article class="result event" id="event_9">
      <p class="date"><b>Sat. Dec. 12</b> <i>7pm</i></p>
      <h2 class="title"><a href="/events/2026/12/12/9-x">Out of town show</a></h2>
      <p class="location_text">Venue 1 Main St., Minneapolis</p></article>"""
    evs = duluthreader.parse_page(html, "https://duluthreader.com/events", TODAY)
    assert len(evs) == 1, [e.title for e in evs]
    e = evs[0]
    assert e.start == datetime(2026, 12, 11, 11) and e.end == datetime(2026, 12, 11, 16)
    assert e.city == "Two Harbors" and e.price == "$50 donation for adults"
    assert e.category == "food-drink"
    assert e.url == "https://duluthreader.com/events/2026/12/11/168388-christmas-tea-on-the-edna-g"


def test_geodir_item():
    # Hometown Focus, GeoDirectory REST, 2026-12-11
    x = {"title": {"raw": "Santa's Christmas Workshop", "rendered": "Santa&#8217;s Christmas Workshop - December 11, 2026"},
         "start_datetime": {"raw": "2026-12-11T15:30:00"}, "end_datetime": {"raw": "2026-12-11T18:00:00"},
         "all_day": "0", "street": "216 N State Hwy 135", "city": "Virginia", "region": "Minnesota", "zip": "55792",
         "link": "https://www.hometownfocus.us/events/united-states/minnesota/virginia/christmas/santas-christmas-workshop/",
         "content": {"raw": "Enjoy Christmas activities and write letters to Santa."},
         "featured_image": {"src": "https://www.hometownfocus.us/wp-content/uploads/2020/01/logo-background.jpg"}}
    e = geodir.to_event(x)
    assert e.title == "Santa's Christmas Workshop"
    assert e.start == datetime(2026, 12, 11, 15, 30) and e.end == datetime(2026, 12, 11, 18)
    assert (e.city, e.state, e.address) == ("Virginia", "MN", "216 N State Hwy 135")
    assert e.image == ""                               # theme placeholder skipped
    assert geodir.to_event({"title": {"raw": "x"}}) is None


def test_in_dma():
    assert in_dma()                                   # nothing to judge by: keep
    assert in_dma("Duluth", "MN") and in_dma("Superior", "WI") and in_dma("Ironwood", "Michigan")
    assert in_dma("Somewhere", "MN", "55803")         # NE Minnesota ZIP
    assert not in_dma("Minneapolis", "MN", "55403")
    assert not in_dma("Isla Mujeres", "Quintana Roo")
    assert not in_dma("Bemidji", "MN")


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
    print(f"ok: {len(tests)} media tests")
