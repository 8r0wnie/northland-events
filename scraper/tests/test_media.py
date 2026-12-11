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

from adapters import grove, socast, duluthreader, geodir, dailyglobe, calstory  # noqa: E402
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

GLOBE = """<div class="c-box"><P><strong>Daily </strong></P>
<P><strong>Wakefield&#8217;s Winter Wonderlights,</strong> 5 to 9 p.m. daily until Dec. 31, free drive-through lights at Sunday Lake Campground.</P>
<P><strong>Thursday, Dec. 10</strong></P>
<P><strong>Bessemer St. Vincent de Paul, financial assistance,</strong> 9 to 10 a.m .; food pantry, 10 a.m. to noon. 906-663-4436.</P>
<P><strong>Alcoholics Anonymous,</strong> noon, Salem Lutheran Church, <a href='x'>Ironwood</a>. Area74.org.</P>
<P><strong>Harbortown AA,</strong> 7:30 p.m. EST, Ontonagon United Methodist Church basement, Ontonagon.</P>
<P><strong>Mercer Food Pantry,</strong> noon to 1 p.m., Railroad Street, Mercer, Wis. Emergencies call 715-000-0000.</P>
<P><strong>Friday, Dec. 11</strong></P>
<P><strong>Red Light Rally Parade</strong>, 6 p.m., Downtown <a href='x'>Hurley</a>. Theme: Nightmare Before Christmas.</P>
<P><strong>Community food commodity distribution,</strong> Pioneer Park Apartments, Ironwood, 9 to 9:30 a.m .; Our Lady of Peace, Ironwood, 10 to 10:30 a.m.</P>
<P><strong>Food commodity distribution,</strong> Bergland Lake Gogebic Senior Center from 9:25 to 9:40 a.m. EST.</P>
<P><strong>Government</strong></P>
<P><strong>Wakefield City Council</strong>, 5:30 p.m., City Hall.</P>
<P><strong>Friday, Jan. 1</strong></P>
<P><strong>New Year Polar Plunge,</strong> 1 p.m., Sunday Lake, Wakefield.</P>
</div>"""


def test_globe_story():
    import main
    ev = dailyglobe.parse_story(GLOBE, date(2026, 12, 10), "https://x/story")
    by = {e.title: e for e in ev}
    w = by["Wakefield\u2019s Winter Wonderlights"]
    assert w.start == datetime(2026, 12, 10) and w.end == datetime(2026, 12, 31) and w.all_day
    b = by["Bessemer St. Vincent de Paul, financial assistance"]   # "a.m ." and a phone number
    assert b.start == datetime(2026, 12, 10, 9) and b.end == datetime(2026, 12, 10, 10)
    assert b.city == "Bessemer" and b.state == "MI"
    assert main.NOT_PUBLIC.search("Alcoholics Anonymous")             # Rule 15 drops it in main
    assert "Harbortown AA" not in by                                   # Ontonagon: outside the DMA
    m = by["Mercer Food Pantry"]
    assert m.start.hour == 12 and m.end.hour == 13 and m.venue == "Railroad Street" and m.state == "WI"
    r = by["Red Light Rally Parade"]
    assert r.start == datetime(2026, 12, 11, 18) and r.venue == "Downtown Hurley" and r.city == "Hurley"
    c = by["Community food commodity distribution"]                    # place before the time
    assert c.venue == "Pioneer Park Apartments" and c.start == datetime(2026, 12, 11, 9)
    assert "Food commodity distribution" not in by                     # Bergland: outside the DMA
    g = by["Wakefield City Council"]
    assert g.category == "community" and g.city == "Wakefield" and g.start.hour == 17
    assert by["New Year Polar Plunge"].start == datetime(2027, 1, 1, 13)   # rolls into next year


def test_globe_story_links():
    html = ('<a href="HTTPS://www.yourdailyglobe.com/story/2026/12/03/calendar/community-calendar/21088.html">'
            '<a href="HTTPS://www.yourdailyglobe.com/story/2026/12/10/calendar/community-calendar/21105.html">'
            '<a href="HTTPS://www.yourdailyglobe.com/story/2026/12/10/news/other/21097.html">')
    links = dailyglobe.story_links(html)
    assert [d for d, _ in links] == [date(2026, 12, 10), date(2026, 12, 3)]
    assert links[0][1].startswith("https://")


def test_twelve_step_filter():
    import main
    for t in ("Never Had It So Good AA Open Meeting", "Harbortown AA",
              "Never Had It So Good AA Open Big Book Study", "Al-Anon Family Group",
              "SMART Recovery meeting", "DOVE Support Group", "Grief Support Group",
              "Caregiver Support Meeting"):
        assert main.NOT_PUBLIC.search(t), t
    for t in ("Klassic Kruisers Car Club", "AAU Volleyball", "Banana Split Social"):
        assert not main.NOT_PUBLIC.search(t), t


def test_town_from_address():
    from adapters.base import town_from_address
    assert town_from_address("Milwaukee Art Museum, 700 N Art Museum Dr, Milwaukee, WI 53202") == ("Milwaukee", "WI", "53202")
    assert town_from_address("Thorpe Langley Auditorium, 1710 Weeks Ave, Superior, 54880, United States") == ("Superior", "", "54880")
    assert town_from_address("Rhinelander, WI") == ("Rhinelander", "WI", "")
    assert town_from_address("Duluth Depot, 506 W Michigan St, Duluth, MN 55802-1586") == ("Duluth", "MN", "55802")
    assert town_from_address("Wauwatosa Presbyterian Church") == ("", "", "")
    assert town_from_address("Virtual") == ("", "", "")


def test_wide_source_keeps_no_area_town():
    from adapters.base import tag_from_source
    from models import Event
    from registry import Source
    s = Source(id="wpr-events", name="WPR", url="", events_url="", category="news", state="WI",
               area="Superior", platform="tribe", status="active", coverage="wide")
    e = tag_from_source([Event(source_id="", title="Choral concert", start=datetime(2026, 12, 20, 19))], s)[0]
    assert e.city == ""          # not filed under Superior: main's DMA check must see no town


FORUM = """<div class="RichTextArticleBody"><h2>Saturday, Dec. 5</h2>
<p><b>Superior: </b>A craft fair is 9 a.m. to 3 p.m. at the Douglas County Historical Society, 1101 John Ave.</p>
<p><b>Superior: </b>Pianist<b> </b>Alex Sandor gives a Christmas concert at 3 p.m. at United Presbyterian Church, 229 N. 28th St.</p>
<p><span>ADVERTISEMENT</span></p>
<h2>Monday, Dec. 7</h2>
<p><b>Superior:</b> Hard Hat Happy Hour is 4-6 p.m. at Cedar Lounge. Officials talk about the bridge.</p>
<p><b>Gordon:</b> Transportation officials give an update at 9 a.m. at 1401 Tower Ave. Refreshments provided.</p>
<h2>Wednesday, Jan. 6</h2>
<p><b>Lake Nebagamon:</b> Santa and Mrs. Claus visit the auditorium from 4-6 p.m.</p>
<p><b>Amnicon:</b> The old Brule Heritage Society holds a holiday gathering at 6 p.m. at Amnicon Town Hall.</p></div>"""

PINEJOURNAL = """<div class="RichTextArticleBody"><h2>Wednesday, Dec. 9</h2>
<p><b>Adult craft,</b> 4-6 p.m., Cloquet Public Library. Make a snowflake wall-hanging.</p>
<h2>Sunday, Dec. 13</h2>
<p><b>Lake Superior Youth Chorus,</b> 2 p.m., Moose Lake Community School auditorium. Tickets $20.</p>
<p><b>Arrowhead Bookmobile,</b> 1:15-1:45 p.m. at Silver Brook Town Hall, Wrenshall; 2:30-3:15 p.m. in Kettle River.</p></div>"""

ECHO = """<p><b>Open skating </b>will start on Tuesday, Dec. 1 at the Ely Ice Arena and runs through March 2.</p>
<p><b>Ely for Ely Leadership Workshop </b>by Boundary Waters Connect will take place on Saturday, Dec. 5 at the Grand Ely Lodge from 10 a.m. to 3 p.m.</p>
<p><b>Kids Christmas Workshop </b>will be held at Grace Lutheran Church in Ely on Sunday, Dec. 6 from 1-3:30 p.m.</p>"""

PINEKNOT = """<div class="c-box"><P>FRIDAY, DEC. 11</P>
<P>Tom Cawcutt Christmas concert 7 p.m., Our Savior's Lutheran Church, <a href='x'>Cloquet</a>. Doors open 6 p.m.</P>
<P>SATURDAY, DEC. 12</P>
<P>Holiday tea 1-3 p.m. at the Historic Scott House, 1321 County Road 4, Carlton. Tickets: $30.</P>
<P>Tinker Kids 4-5 p.m. the third Wednesday of the month.</P></div>"""


def test_calstory_forum():
    ev = {e.title: e for e in calstory.parse_forum(FORUM, date(2026, 12, 5), "u")}
    c = ev["Craft fair"]
    assert c.start == datetime(2026, 12, 5, 9) and c.end == datetime(2026, 12, 5, 15)
    assert c.venue == "Douglas County Historical Society, 1101 John Ave" and c.city == "Superior" and c.state == "WI"
    p = ev["Pianist Alex Sandor gives a Christmas concert"]
    assert p.start.hour == 15 and p.venue == "United Presbyterian Church, 229 N. 28th St"
    h = ev["Hard Hat Happy Hour"]
    assert h.start == datetime(2026, 12, 7, 16) and h.end == datetime(2026, 12, 7, 18) and h.venue == "Cedar Lounge"
    t = ev["Transportation officials give an update"]
    assert t.venue == "1401 Tower Ave" and t.city == "Gordon"
    s = ev["Santa and Mrs. Claus visit the auditorium"]
    assert s.start == datetime(2027, 1, 6, 16)          # January rolls into next year
    assert ev["The old Brule Heritage Society holds a holiday gathering"].city == "Amnicon"   # a town we don't list


def test_calstory_title_labels():
    ev = {e.title: e for e in calstory.parse_forum(PINEJOURNAL, date(2026, 12, 5), "u")}
    a = ev["Adult craft"]                                # Pine Journal: the bold label is the title
    assert a.start == datetime(2026, 12, 9, 16) and a.venue == "Cloquet Public Library" and a.city == "Cloquet"
    y = ev["Lake Superior Youth Chorus"]                 # not the town of Superior
    assert y.city == "Moose Lake" and y.state == "MN"
    b = ev["Arrowhead Bookmobile"]
    assert b.venue == "Silver Brook Town Hall" and b.city == "Wrenshall" and b.end == datetime(2026, 12, 13, 13, 45)


def test_calstory_boldlead():
    ev = {e.title: e for e in calstory.parse_boldlead(ECHO, date(2026, 12, 3), "u")}
    assert "Open skating" not in ev                      # started Dec. 1: an ongoing program
    w = ev["Ely for Ely Leadership Workshop"]
    assert w.start == datetime(2026, 12, 5, 10) and w.end == datetime(2026, 12, 5, 15) and w.venue == "Grand Ely Lodge"
    k = ev["Kids Christmas Workshop"]
    assert k.start == datetime(2026, 12, 6, 13) and k.end == datetime(2026, 12, 6, 15, 30) and k.city == "Ely"


def test_pineknot_plain_paragraphs():
    ev = {e.title: e for e in dailyglobe.parse_story(PINEKNOT, date(2026, 12, 11), "u")}
    t = ev["Tom Cawcutt Christmas concert"]
    assert t.start == datetime(2026, 12, 11, 19) and t.venue == "Our Savior's Lutheran Church" and t.city == "Cloquet"
    h = ev["Holiday tea"]
    assert h.start == datetime(2026, 12, 12, 13) and h.venue.startswith("Historic Scott House") and h.city == "Carlton"
    assert ev["Tinker Kids"].venue == ""                 # a schedule, not a place


def test_datehead_saxzim_layout():
    from adapters.datehead import parse
    html = ("<body><h2>Events &amp; Trips</h2><h3>Saturday, January 9</h3>"
            "<h4>Master Naturalist Training</h4><p>Register for this program here.</p>"
            "<h3><strong>Saturday, January 23</strong></h3>"
            "<h4>A Closer Look Series: Weasels!</h4><p><em>10:00- 11:30 am</em></p>"
            "<p>Meeting in the Lois King Education Center</p><p>Activity Rating- 1</p>"
            "<p>Our series continues.</p><p>Register here:</p>"
            "<h4>A Closer Look Series: Bobcat and Lynx!</h4><p>1:30- 3:00 pm</p>"
            "<h3>Saturday, March 6</h3><h4>Northern Owls Evening Program</h4>"
            "<p>Program- 4:00- 5:00pm, with field trip until 8:00 pm</p>"
            "<h3>Saturday, January 16</h3><h4>Snowshoe Hike</h4><p>9:00- 1:00pm Meeting</p>"
            "<h2>Contact us</h2><h4>Not an event</h4><p>Call 10:00 am</p></body>")
    items = parse(html, date(2026, 12, 11))
    got = [(i["title"], i["day"].isoformat(), i["start"] and i["start"].strftime("%H:%M"),
            i["end"] and i["end"].strftime("%H:%M")) for i in items]
    assert got == [
        ("Master Naturalist Training", "2027-01-09", None, None),
        ("A Closer Look Series: Weasels!", "2027-01-23", "10:00", "11:30"),
        ("A Closer Look Series: Bobcat and Lynx!", "2027-01-23", "13:30", "15:00"),
        ("Northern Owls Evening Program", "2027-03-06", "16:00", "17:00"),
        ("Snowshoe Hike", "2027-01-16", "09:00", "13:00"),
    ], got
    weasels = items[1]["description"]
    assert "Our series continues." in weasels and "Activity Rating" not in weasels
    assert "Register" not in weasels


def test_mnhs_rows():
    from adapters.mnhs import parse, site_of
    assert site_of("https://www.mnhs.org/calendar?historicsites=Split%20Rock%20Lighthouse") == "Split Rock Lighthouse"
    html = ('<div class="events-listing-main"><div class="eventrow dis-flex" title="Winter Sleigh Rides" '
            'data-times="10:30:00" data-date="December 20, 2026"><div class="eventbtn"><p>Free with admission</p></div>'
            '<div class="eventrowlink"><a href="/events/62001995173"></a></div></div>'
            '<div class="eventrow" title="Keepers Tour" data-times="14:30:00" data-date="January 2, 2027">'
            '<div class="eventbtn"><p>Purchase</p></div><a href="/events/48296348454"></a></div>'
            '<div class="eventrow" title="Bad" data-date="soon"></div></div>')
    rows = parse(html, "Forest History Center")
    assert [(r["title"], r["start"].isoformat(), r["price"], r["url"]) for r in rows] == [
        ("Winter Sleigh Rides", "2026-12-20T10:30:00", "Free with admission",
         "https://www.mnhs.org/events/62001995173"),
        ("Keepers Tour", "2027-01-02T14:30:00", "", "https://www.mnhs.org/events/48296348454"),
    ]


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
    print(f"ok: {len(tests)} media tests")
