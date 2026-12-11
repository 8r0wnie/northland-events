# Adapters

Every adapter lives in `scraper/adapters/`, implements `scrape(source) ->
AdapterResult` (`base.py`), and is registered in `adapters/__init__.py`.
This file records **what each one talks to and what bit us**. The module
docstring of each adapter is the detailed reference. Keep both in sync.

## How selection works

- `platform:` set in `sources.yaml` → those adapters only (`BY_PLATFORM`).
  It may **chain** several with commas, tried in order, first with events wins:
  `govoffice,posts` = the calendar first, news-post text if the calendar is
  empty. Use a chain whenever a site's calendar is often empty but it posts news.
- No `platform:` → the `GENERIC` chain, in order, first result with events wins.
  Order is cheap/precise first, expensive/broad last.
- Adapters that drive a headless browser, and `posts`, are **pin-only**. Never
  add them to `GENERIC`, because the chain runs on every unpinned source.
- After any adapter, `main.trim_frequent` applies the frequent-series rule (a
  title one source lists 20+ times shows only its next 60 days). See
  `docs/ARCHITECTURE.md`.

## Generic chain (in order)

### `tribe` — WordPress "The Events Calendar"
`GET /wp-json/tribe/events/v1/events`. Aliases: `wordpress-tribe`. Tribe
categories are mapped and left alone by `infer_category`. The venue's state
(`stateprovince`/`state`/`province`) is read per event, so an aggregator that
spans a state line (FeLiveLife: Ironwood MI + Hurley WI) is tagged right. Some
WP hosts rate-limit GitHub Actions IPs (see `refresh: local` in
`docs/SOURCES.md`). If wp-json is bot-walled, use `tribehtml`. Sites that
closed the REST API often still serve JSON-LD on `/events/` (chain
`tribe,jsonld`).

**Category filters (since 2026-12-08):** an `events_url` query of
`?categories=<slug>[,<slug>]&exclude=<slug>[,<slug>]` asks the API for those
category slugs and drops events tagged with an excluded one. UW-Superior uses
`?categories=open-to-the-public&exclude=athletic-event`; its full calendar
has 740+ entries, mostly staff meetings. The API's
`/wp-json/tribe/events/v1/categories` lists a site's slugs. `backfill`
applies the same filters.

### `weblink` — WebLink Connect / "Atlas" chambers
`GET api-internal.weblinkconnect.com/api/Events?PageSize=0&OrganizationEvent=true&CommunityEvent=true&MembersOnlyEvent=true&InternalEvent=false&EventClosed=false&SearchDateBegin=<iso>&SearchDateEnd=<iso>`
with header `x-tenant: <subdomain>` (case-insensitive, no auth). The tenant
comes from the `*.weblinkconnect.com` link on the homepage.

### `civicplus` — CivicPlus / CivicEngage gov sites
Combined calendar RSS at `/RSSFeed.aspx?ModID=58&CID=All-calendar.xml`.
Read the namespaced `<calendarEvent:EventDates/EventTimes/Location>` fields.
Category is forced to `community`.

### `revize` — Revize gov CMS
New sites: `/_assets_/plugins/revizeCalendar/calendar_data_handler.php?webspace=<slug>&relative_revize_url=//webgen1.revize.com&protocol=https:`
returns all events with optional iCal `rrule`. `<slug>` comes from `webspace=`
in page HTML. Legacy sites: `/calendar_app/db/calendar_1_activemonthsdata_YYYY-MM.xml`
(dates pre-expanded).

**Gotchas:**
- **Repeat rules.** `rrule` is a full iCal block (DTSTART, RDATE, RRULE,
  EXDATE), expanded with `rrulestr(forceset=True)` from the real DTSTART, so
  skipped dates stay skipped.
  - Only DAILY/WEEKLY/MONTHLY/YEARLY rules are expanded (an unbounded
    SECONDLY-type rule hung `dateutil` once), and only from DTSTARTs under
    about 10 years old.
  - `INTERVAL=0` (cook-county-mn) is rewritten to 1. dateutil loops forever
    on it.
  - Don't clamp DTSTART to the window. Until 2026-10-12 it was clamped to
    midnight today, which moved every recurring meeting to 12 AM.
- **Descriptions.** `desc` is URL-encoded HTML (`%3Cstrong%3E…`). It's
  `unquote`d, and `Event.normalize` turns it into text. Before 2026-10-12,
  ~280 events on 7 sites showed `The%20RBC%20…`.
- Category is forced to `community`.

### `mycalendar` — WordPress "My Calendar" plugin
`GET /wp-json/my-calendar/v1/events?from=&to=`. Recurrence arrives
pre-expanded in `occur_*` fields.

### `webcalendar` — DocAccess .NET calendar (City of Duluth)
`POST <root>/WebCalendar/CreateCalendarAndEvents` with form
`chosenCategories=1&...&selectedMonth=&selectedYear=&view=calendar`, one per
month. Parse `.day .calendaritem` buttons.

### `govoffice` — Vision / GovOffice (`/repository/designs/` sites)
Tries the pinned `events_url` first, then `<root>/events`, `/calendar`,
`/community-calendar`, `/meeting-calendar`, then homepage links labelled
calendar/events (the page often lives at `index.asp?SEC=<guid>`). Month
params `CM`/`CY` are ignored by the server. Three layouts: month grid with
`a.eventLink` + `.eventTip`, grid with `a.eventLink` + `.eventDates`, and list
view `article.summaryDisplay` (`h2 a` title + `<time>`). Many GovOffice cities
have moved their calendar to a **Google Calendar embed** on that page: pin
`ics` with the page as `events_url` (Ely, Grand Marais, Pine City).

### `heygov` — HeyGov
`GET https://api.heygov.com/<domain>/events?month=YYYY-MM&expand=parent&source=calendar-embed`
per month. **Gotcha:** `starts_at_local` is local wall time despite the
trailing `Z`.

### `jsonld` — schema.org Event JSON-LD
Pulls `Event` objects (direct, arrays, `@graph`) from the events page, with a
headless-render fallback, and samples a few linked detail pages. Pinned for
lsvr-events WordPress sites (visit-ashland, lake-county-mn) with
`events_url: /events/`. Does not set a category. Honors `timefix: utc-wall`
for WordPress MEC sites that publish local time as if it were UTC (Hurley:
"10 am" appears as `05:00-05:00`). Read the event page's own displayed time
before setting it. Set on hurley-area-chamber, ely-chamber and
ashland-county-fair (2026-10-12). Before the fix, every Ely class was 5 h
early (9 AM Chair Yoga at 4 AM) and the Ashland gun show was at 2 AM.
`python quality.py` flags this pattern as `small-hours`.

### `microdata` — schema.org Event microdata
Every element with `itemtype=…Event` on the listing page, plus its nested
`itemprop`s (name, startDate, endDate, url, location, description/about).
Main use is **GrowthZone "Hub" chamber calendars**
(`business.<chamber>.com/calendar` or `/communitycalendar`, cards with
`startDate "10/4/2026 10:00:00 AM"`): East Lake County, Hermantown.
**Gotcha:** selectolax returns a new Node object on each access, so compare
`mem_id`, never `is`.

### `simplecalendar` — WordPress "Simple Calendar" (google-calendar-events)
The plugin renders the Google Calendar into the page as `.simcal-event`
items with `data-event-start` / `data-event-end` Unix seconds (UTC). Skips
"Canceled:" entries. It reads only what the page renders, usually the current
list or month. Bent Paddle, Duluth Cider, Hayward Chamber. (The old triage
note "plugin renders nothing" was wrong; there was just no adapter.)

### `ics` — iCal feed
Discovers `<link rel=alternate type=text/calendar>`, `.ics` / `?ical=` /
`outlook-ical` links, the Tribe `?ical=1` convention, and the WordPress
Modern Events Calendar site feed `/?mec-ical-feed=1` (Ely Chamber). Also
follows `webcal://` and a direct feed `events_url`. Any `events_url` that
answers with `BEGIN:VCALENDAR` is parsed as a feed, whatever the address
looks like (rSchoolToday `events_ical_subscribe.cfm`, SharpSchool
`ICalendarHandler`; since 2026-12-06).

- **Not public:** Trumba feeds (St. Scholastica's `trumba.com/calendars/CSSmaster.ics`)
  carry `X-TRUMBA-CUSTOMFIELD;NAME="Is this event open to the public?"`. An
  event where that field says No is skipped (`marked_not_public`, 2026-12-08).
- **Google Calendar embeds:** every `src=` calendar in the iframe is fetched
  and **merged** (one embed often layers city, parks, library calendars). The
  id may be raw (`x%40group.calendar.google.com`) or base64-encoded
  (`Z3JhbmRt...`); `_gcal_id` handles both. Google's public-holiday overlay
  is skipped.
- **Recurrence:** `RRULE`s are expanded inside the window (DAILY/WEEKLY/
  MONTHLY/YEARLY only; UTC `UNTIL` made naive to match DTSTART), `EXDATE`s
  removed, and `RECURRENCE-ID` overrides replace their original slot. Daily
  and weekly series are cut at 60 days (`FREQUENT_SERIES_DAYS`), others run
  the full 200 days; 60 occurrences per series max. Before 2026-10-11 the
  adapter ignored RRULE entirely, so a weekly event that started in the past
  vanished.

### `chamberorganizer` — ChamberOrganizer
`POST auth.chamberwidgets.com/cn-api/org/calendar/events` with form
`searchValues=&org_id=<CODE>&year=&month=&day=`, one per month. The org code
comes from `org_id=` in page HTML.

### `chambermaster` — ChamberMaster / GrowthZone MIC
Walks `<mic>/events/calendar/<YYYY-MM-01>` to list detail URLs, then parses
schema.org microdata on `/events/details/` pages. Host discovery probes
`business.` / `members.` subdomains and homepage links to
`*.chambermaster.com` / `*.growthzoneapp.com`. Alias: `growthzone`. Slowest
generic adapter, which is why it's last. Its microdata `startDate` is UTC
(`…T13:45:00Z` = 7:45 AM). `models.parse_dt` converts that since 2026-10-11.

## Pin-only

### `simpleview` — Simpleview DTN (CVB / tourism) · browser
The REST endpoint `/includes/rest_v2/plugins_events_events_by_date/find/` is
WAF-protected, so the adapter loads `<events_url>` and `?skip=N` pages in
Chromium and captures the JSON the page fetches.

- **Dates.** The list gives the series span (`startDate`/`endDate`,
  midnight Central written as 05:00Z/06:00Z) and `date`, the occurrence being
  listed. The API doesn't expand recurrence. `expand_recurrence` parses the
  text into dates: daily, weekly or every N weeks on given days, monthly on
  the Nth weekday, monthly on a day. Custom-date series (`recurType` 99) and
  unparsed text use only the `date` values the list showed. Never publish
  the span as one event.
- **Times and details.** The list has no time of day. Each event's page (plain
  HTTP, one fetch per event, not WAF-gated) embeds `var data = {...}`
  (description, `admission`, recurrence) and `var time = "10:00 AM to 11:00
  AM"`. With no time, the event is all-day, never "12:00 AM".
- **Daily runs.** A bounded daily run with no time (an exhibit) is one
  spanning all-day event. A timed run under 14 days is one event a day, and
  an open-ended daily item (a restaurant special) is dropped.

Used by bayfield-chamber, grand-marais-mn and washburn-county-wi. Tests:
`tests/test_series.py`.

### `tribehtml` — Tribe via RSS, through a browser · browser
For Tribe sites whose wp-json and `.ics` are behind Cloudflare (Perfect
Duluth Day). Clear the challenge on the homepage, then fetch
`<events_url>/feed/?paged=N` from inside the page. `pubDate` is the event start,
converted from UTC to America/Chicago.

### `allevents` — allevents.in aggregator (Facebook events)
`GET allevents.in/<city>/all?page=N`, JSON-LD, plain httpx. Eight DMA city
sources, all `category: social`, so they are low-trust and go through review.
Each listing page carries two copies of its events, joined on the event
id (since 2026-12-07):
- **JSON-LD:** name, url, venue, image. It has a date but no time, and
  mostly no description.
- **The page's own embedded objects** (`{"event_id": ...}`), one per event:
  - `start_time_display`, e.g. "Fri Dec 11 2026 at 08:00 pm"; there is no
    "at ..." when the organiser gave no time, and those events stay all-day.
  - `end_time_display`.
  - `short_description`, the organiser's text cut at 255 characters. A cut
    copy ends at a sentence or word break with "…".
  - AllEvents' `categories`, which serve only as the fallback when the
    event's own words give the scorer nothing.

So every event gets its time and description from the listing pages
alone, with no per-event page fetches and no cap, and each day's pull is
complete. Don't use the numeric `start_time`: it is local wall time
labelled as UTC (8 PM Central reads 20:00Z), so it would shift every time.
A display time is used only when it falls on the listing's day. Tests:
`tests/test_categories.py`. Background on why Facebook isn't scraped directly is
in the project memory and summed up in `docs/SOURCES.md`.

### `sidearm` — college athletics
Public iCal at `<host>/calendar.ashx/calendar.ics`. SUMMARY tags `[H]`/`[A]`/`[N]`
(+ `[W]/[L]/[T]`). Keep home and neutral games, drop away games, strip tags,
convert to Central. Sources: umd-bulldogs, uws-yellowjackets, css-saints
(`category: college` since 2026-12-08, so `colleges.py` drops games played
out of state).

### `presto` — PrestoSports athletics (two-year colleges)
Added 2026-12-08. PrestoSports runs most NJCAA sites. Each one serves one
iCal feed of every sport at `<host>/composite?print=ical`, so a run is one
request per college at the robots.txt `Crawl-delay: 10`. SUMMARY reads
`(Sport) Visitor vs. Home` or `(Sport) Visitor at Host`. The calendar's own
team (named in the most games) is the home side when it is named second.
Times are UTC (`...Z`) and are converted by the `ics` parser.

Presto writes **neutral-site** games exactly like home games. Their LOCATION
is "Neutral", "Central Lakes College, Brainerd, Minnesota", or a bare
"Kansas". So a home-named game must also be at home. It counts as home when:
- its LOCATION names the source's `area`; or
- its venue appears in 4+ home-named games (Gogebic's bare "Lindquist
  Center", Rainy River's "Scheela Field … Int'l Falls"); or
- it has no LOCATION but has a start time.

A date-only game with no place is a tournament slot and is dropped.
Titles become "Gogebic Community College Women's Basketball vs. Central
Lakes-Brainerd" ("College-" is dropped from Minnesota North campus names).
Sources: the `mn-north-*-athletics` five (Hibbing, Itasca, Mesabi Range,
Rainy River, Vermilion) and gogebic-athletics. Tests: `tests/test_colleges.py`.

### `lsc` — Lake Superior College's calendar page (one site)
Added 2026-12-08. `lsc.edu/calendar/` is home-made. One page holds every
event since 2023 as `<a class="LSCEvent">`. Each link's `title` attribute is
tooltip HTML:
- `.lscCalendarTT_title`: the event title.
- `.lscCalendarTT_date`: the date line, "Tuesday, December 8, 2026 5 PM". A
  date with no time is all-day.
- `.lscCalendarTT_taxonomy`: the audience tags.

Only events tagged **Community** are kept (about 1 in 6). The others are
student deadlines, transfer-centre visits and staff training. Each event also
has an `.ics` at `/custom-scripts/calendar/data/lsc_calendar_import_<id>.ics`,
but there is no combined feed. One fetch per run.

### `grove` — public-radio community calendars (NPR's Grove/Brightspot)
Added 2026-12-11. The North 103.3 (WDSE) and KAXE run Grove sites. Their
`/community-calendar` is server-rendered HTML, 10 items a page, `?p=N`, with
a "1 of 15" page count. There's no feed, JSON-LD or RSS (WXPR's
`community-calendar.rss` is a 404 on these two). Each item is one occurrence:
- `.PromoEvent-date-date`: "Dec 10", no year. It's this year unless that's
  more than 60 days past.
- `.PromoEvent-time`: "05:00 PM - 08:00 PM, every day through Dec 27, 2026."
  A weekly schedule is `<br>`-separated "Thursday: 10:00 AM - 04:00 PM"
  lines, and the listed weekday's line is used.
- A date written out with its year ("... on Sat, 12 Feb 2022") wins. KAXE
  still lists a 2022 trip. A listing dated after its own "through <date>"
  is stale and skipped.

The list has no city, so each distinct event page is read once (up to 80) for
`VenueInformation` street, city, state and ZIP, plus the full description.
Venues outside the DMA are dropped (`base.in_dma`). A daily run lists once
per day, and `collapse.py` merges the copies. The North runs about 15 pages
plus 30 detail pages. Tests: `tests/test_media.py`.

### `socast` — Midwest Communications radio stations (SoCast sites)
Added 2026-12-11. Each station's `/events/` page draws a SoCast
`EventCalendar` widget that loads
`/ajax/eventCalendar?id=all&range=current&offset=0&limit=100&timezone=America/Chicago&accountID=<n>`.
The account id is the second argument of `new EventCalendar(...)` in the
page. The JSON gives `start_time`/`end_time` as epochs (`from_epoch`) and a
Google-Places venue string ("DECC, Harbor Drive, Duluth, MN, USA").

The stations of a market share most entries, so they're **one source**,
`events_url: socast:<host>=<account>,...`, deduplicated by event id.
Separate sources would count one listing as independent corroboration.
Most entries are promoted concerts, many in the Twin Cities. Venues outside
the DMA are dropped, and an empty venue is kept. One call per station.
Tests: `tests/test_media.py`.

### `duluthreader` — Duluth Reader events calendar (one site)
Added 2026-12-11. `duluthreader.com/events` lists every upcoming event in
date order, about 60 a page, `?p=N`. About 5 pages reach four months out.
Each `article.result.event` has:
- `p.date`: `<b>Fri. Dec. 11</b> <i>11am-4pm</i>`, no year. The listed day
  is used, not the URL's date (that's the first day of a run).
- `p.location_text`: "Edna G 2 Waterfront Dr., Two Harbors". The city
  follows the last comma, and the street starts at the first number.
- `p.cost`, plus `p.category`, which maps to our categories.

Times look like "7pm", "5-8pm", "noon-7pm" or "10-11:30am". The start
borrows the end's am/pm, or the other one when it would fall after the end.
robots.txt asks for `Crawl-delay: 10`, so detail pages aren't read (no
descriptions). Tests: `tests/test_media.py`.

### `geodir` — GeoDirectory events (WordPress) via REST
Added 2026-12-11 for Hometown Focus (Iron Range weekly). One call:
`<site>/wp-json/geodir/v2/events?per_page=100&orderby=event_dates_asc`
(headers `X-WP-Total`/`X-WP-TotalPages`). `orderby` must be one of
`event_dates_asc`, `post_title_asc`, `post_date_desc` or `distance`, and
anything else is a 400. Each recurring date is its own item. `title.raw`
has no date suffix (`rendered` adds " - December 11, 2026"). The
`start_datetime`/`end_datetime` raw values are local wall time without an
offset, and the address comes as `street`, `city`, `region` and `zip`. The
site answers fast repeat requests with HTTP 429, so keep it to one call. The
theme's `logo-background` placeholder image is skipped. Tests: `tests/test_media.py`.

### `calstory` — newspapers' community calendar stories
Added 2026-12-11. The adapter follows the newest 2 story links on
`events_url`. Two layouts:
- **Forum Communications** (Superior Telegram, Pine Journal: `topics/events`
  → `/news/local/community-calendar-...`). `.RichTextArticleBody` holds `<h2>`
  day headings ("Saturday, Dec. 5"; read in document order) and paragraphs
  that start with a bold label. If most labels in a story are known towns
  (Telegram), the label is the town. The title then comes from the prose: "A
  craft fair is 9 a.m. ..." → "Craft fair", or the words before the time.
  The place is "at …" up to the sentence end, a `;`, a time, or "Ave.
  Refreshments". Otherwise (Pine Journal) the label is the title and the place
  follows the time, as in `dailyglobe`.
- **Bold-lead** (Ely Echo: homepage → `/article/NNNN,...community-calendar...`).
  `<p><b>Title</b> prose</p>`, and the paragraph's first date
  (`posts.find_dates`) is the day. An item whose first date has already
  passed is an ongoing program and is skipped.

Times come from `dailyglobe.find_time`. The reference date is the story's
`article:published_time`. Forum asks for Crawl-delay 10, so a run is 3
requests. Tests: `tests/test_media.py`.

### `datehead` — event pages laid out as headings (page builders)
For sites with no calendar plugin, where each event is a date heading, then a
title heading, then paragraphs (Elementor and similar). First used for
Friends of Sax-Zim Bog (`/events/`; its Events Calendar plugin is empty).
- A heading that is only a date ("Saturday, January 23", year optional and
  inferred with `posts.find_dates`) starts a day. A non-date heading at the
  same level or higher ends it.
- Deeper headings under a day are event titles. Several titles can share one
  date.
- Time: the first am/pm time or range (`dailyglobe.find_time`) that opens a
  detail line, or follows a short label ("Program- 4:00- 5:00pm"). With no
  time, the event is all-day.
- "Activity Rating", "Register here" and the time line stay out of the
  description. The place is the source's area. Events aren't `inferred`: the
  page states each date and title outright.

### `mnhs` — Minnesota Historical Society historic sites
`GET https://www.mnhs.org/event-collection-data?startDate=<epoch ms>&historicsites=<site>&limit=200&offset=0`,
the list the MNHS calendar loads (HTML rows, `div.eventrow` with `title`,
`data-date` "December 20, 2026", `data-times` "10:30:00", the price button and
the `/events/<id>` link). Without `limit` it returns no rows. `events_url` is
the calendar link with `historicsites=`, and the adapter reads the site name
from it. One request per source per run. Each row is one showing (start
only), and same-day showings collapse into one entry with `times`. The venue
is the site name, and the price is kept only when it starts with "Free".
Sources: Forest History Center (Grand Rapids) and Split Rock Lighthouse (Two
Harbors). Other MNHS sites are outside the DMA.

### `inbox` — community inbox (submissions + emailed press releases)
Added 2026-12-11 for the `community-inbox` source (tier *potential*, so
everything goes to review). Reads `GET /api/inbox/feed` on the Worker with
the relay's Actions-run auth (`RELAY_RUN`/`RELAY_TOKEN`; the URL is
`RELAY_URL` with `/api/relay` → `/api/inbox/feed`, or `INBOX_URL`). Outside
CI it returns nothing and main carries the cache, as for any failure.
- A form submission becomes one event as given (not inferred).
- An email goes through `posts._from_post`: the subject is the title
  (without "Fwd:", "Press release:" or a trailing date) and the body is the
  text, so the events are `inferred`. The first link in the text becomes the
  event URL. The town is "in <Town>", or else any DMA town in the text.

A feed that answered with no items sets `AdapterResult.empty_is_real`, so
declined items aren't revived from the cache. Tests: `tests/test_inbox.py`.
Worker side: `docs/DEPLOY.md` §5 and §13.

### `dailyglobe` — Ironwood Daily Globe weekly Community Calendar story
Added 2026-12-11. The Globe has no calendar, only a "Community Calendar" story
each Thursday, linked from `/section/calendar` as
`/story/YYYY/MM/DD/calendar/community-calendar/NNNNN.html`. The adapter reads
the newest 2 stories (Crawl-delay 10, so 3 requests). The body is
`div.c-box`, one `<P>` per item: `<strong>Title,</strong> time, place.
details`. A paragraph that is only bold text is a heading:
- a day, "Thursday, Dec. 17", with no year (the story's year, or the next
  one when the date falls 60+ days before the story);
- "Daily": items that run "until <date>", read as one all-day span from the
  story date;
- "Government": meetings, category `community`.

The time is the first one with a.m./p.m. or noon, because a phone number can
come first. The site writes "a.m ." and "a.m ;", and these are normalised
first. The place is the text after the time up to the sentence end
(abbreviations like "St." and "E." don't end it) and the first ";". When the
place comes before the time ("Pioneer Park Apartments, Ironwood, 9 to 9:30
a.m.; ...") the text before the time is used. Towns are Gogebic County MI
and Iron County WI plus evvnt's DMA list. Ontonagon County and Vilas County
towns are dropped. EST/EDT times (Ontonagon is on Eastern time) move back an
hour. 12-step meetings and support groups are dropped by `main.NOT_PUBLIC` (Rule 15).
**Pine Knot News** (same CMS) uses it too. Its `events_url` is a standing
`/page/community-events-calendar/105.html`, read directly with today as the
reference date. Its paragraphs have no bold. A plain paragraph like "FRIDAY,
DEC. 11" is a day heading, and an item's title is the text before its time
(`plain_title`). A venue that is a schedule ("the third Wednesday of the
month") is dropped. Tests:
`tests/test_media.py`.

### `ovationtix` — OvationTix / AudienceView · browser
Captures per-production `api.ovationtix.com/public/events/client(<id>)/production(<pid>)`
JSON from the venue page (bare requests are rejected). norshor-playhouse uses
client 35679, which covers both NorShor and the Duluth Playhouse. Flaky from CI.

### `decc` — The DECC
WordPress swim-events-calendar plugin. Parse `section.event-list-item`:
`span.event-date` ("Sep04| 8:00 pm"), `span.slide-venue`, `h2.entry-title`.
There is no year, so roll the year forward when the month goes backwards. Also
covers DSSO, MN Ballet and UMD hockey at AMSOIL, so the dsso source stays `todo`.

### `eventscalendar` — Wix "Events Calendar" app (inffuse) · browser
Captures `broker.eventscalendar.co/api/{google,eventbrite}/next` responses from
the widget iframe. Sources: earth-rider, arrowhead-arts.

### `spektrix` — Spektrix ticketing
`system.spektrix.com/<client>/api/v3/events` + `/events/<id>/instances`.
`events_url: spektrix:<client>` names the client directly. big-top uses
`ashwabayalliance`.

### `birkie` — American Birkebeiner (birkie.com/calendar/)
Hand-built WordPress block markup, no plugin and no JSON-LD. One
`h2.calendar-list__month-separator` per month, then one `div.wp-block-columns`
per event (`h3 a` title, date in `<em>` in the first paragraph, description in
the next). Server-rendered.

### `northhouse` — North House Folk School (northhouse.org/events)
Old-style schema.org **Microdata** (`itemtype=http://schema.org/EducationEvent`),
which `jsonld` doesn't read. Server-rendered.

### `eventbrite` — Eventbrite organizer (all upcoming events of one organizer)
`GET www.eventbrite.com/organizer-profile/api/organizers/<id>/events-from-date/?from_date=&page=&page_size=50&order_by=start_asc&include_started=true`
— the JSON the organizer page loads, plain request, no key. Organizer id from
`events_url: eventbrite:<id>`, an `eventbrite.com/o/...` URL, or the first
such link on the venue's page. Venue/city/state come from `primary_venue`.
Other Eventbrite endpoints (`/org/<id>/showmore`, `/api/v3`) 403 or need a
key, so don't use them. Earth Rider chains `eventscalendar,eventbrite`.

### `dpcalendar` — Joomla DPCalendar (City of Babbitt)
`GET <root>/index.php?option=com_dpcalendar&view=events&limit=0&format=raw&module_id=&Itemid=&filter[calendars][]=<id>...&list[start-date]=&list[end-date]=`.
Returns nothing unless the calendar ids are passed, so ids (`g-13` = a
Google calendar wired into DPCalendar, digits = native), `Itemid` and
`module_id` are read from the page. Queried in 60-day windows. Recurrence
arrives expanded. The frequent-series rule keeps daily programs to 60 days.

### `exploremn` — Explore Minnesota (state tourism) · browser · source BLOCKED
**The only source using it, `explore-minnesota`, is `status: blocked` since
2026-12-11.** It never produced an event in CI. The page and its
`/cludosearch/api` answer non-browser clients with a Cloudflare challenge
(`cf-mitigated: challenge`), from GitHub's IPs, the relay and plain requests
alike. A browser passes the challenge only from a home connection, and we
don't solve challenges (Rule 1). A plain POST succeeded once, but only with the
`__cf_bm` cookie from a preceding page request, so we don't rely on that. Its
DMA listings come from local organizers; read them at the source (`datehead`,
`mnhs`). Kept for the day Explore Minnesota grants feed access.

Statewide Cludo search `POST /cludosearch/api`, run from inside the loaded
public page (plain requests 403). **One call per run** with `perPage: 2000`:
the site 403s repeat search calls from the same page load, and we don't
work around that. No region field, so events are kept only when
`listing_location`/`Cities` is in `DMA_TOWNS` (in the adapter; add towns
there). Runs of consecutive `allDates_iso_date` become one multi-day,
all-day event.

### `squarespace` — Squarespace events collection
`<events page>?format=json`. An events collection (`collection.typeName`
`events`, `events-stacked`, …) carries `upcoming`/`past` items with epoch-ms
UTC `startDate`/`endDate`. `events_url` must be the collection page itself.
Find it in `/sitemap.xml` (Gunflint keeps old shows at `/events-1`, and
Fitger's lives on `fitgersbarrelroom.com/events-calendar`). Booking forms and
plain pages are reported as "not an events collection".

### `nps` — National Park Service unit calendars
`home.nps.gov/common/components/nps/eventcalendar/EventCalendarService.cfc?method=getEvents&parkCode=<code>&dateStart=&dateEnd=&expandRecurring=true&pageSize=50&pageNumber=N`,
the public service behind every nps.gov calendar page. No key (the
api.nps.gov developer API needs one). `events_url: nps:<code>`: grpo, apis,
voya. Northern parks post mostly in summer.

### `evvnt` — newspaper community calendars (TownNews/BLOX "Local Events")
`GET discovery.evvnt.com/api/publisher/<id>/home_page_events?hitsPerPage=50&multipleEventInstances=true&page=N&publisher_id=<id>`,
the JSON behind the evvnt discovery plugin, with no key. Find the publisher
id with `discovery.evvnt.com/api/publisher/<domain>/publisher_settings`:
mesabitribune.com 7093, hibbingmn.com 7092 (same pool), apg-wi.com 7120.
Listings are organizer-submitted (often the same events they post on
Facebook), so sources use `category: aggregator`. The venue has no state
field, so state comes from the ZIP, or from a known WI/MI town list when the
ZIP is missing. Venues outside `DMA_BOX` (lat/lon) or outside the US (Fort
Frances, ON) are dropped.

### `agile` — Agile Ticketing show feed (venues' ticket systems)
`GET prod3.agileticketing.net/websales/feed.ashx?guid=<guid>&format=json`,
public, no key.
- **Feed.** `ArrayOfEvent` has one record per performance: `Name`,
  `StartDate`/`EndDate` (naive local wall time), `DateTBD`, `Venue{Name,
  Address1, City, State}`, `ShortDescription`, `InfoLink`, `EventImage`.
- **Finding the guid.** It's the `guid`/`epguid` in the venue's "buy
  tickets" links.
- **Pinning.** `events_url: agile:<guid>`. Add `|venue=<text>` to keep only
  venues whose name contains it.
- **Zeitgeist** uses `|venue=Teatro`: live theater only, not Zinema's film
  showtimes (owner decision 2026-10-12). Its WordPress calendar is empty.
- Category `arts`. TBD dates are skipped.

### `bound` — school athletics on gobound.com (pin-only)

Most Minnesota districts and many in NW Wisconsin keep game schedules on
Bound. Its robots.txt disallows `/api/` and `/*/calendar*`; the owner put it
inside the school exception (CLAUDE.md Rule 13, 2026-12-06).

- `events_url` = `https://www.gobound.com/api/schools/<school hash>/events`,
  the call Bound's own school page makes. The adapter adds `startDate`,
  `endDate` (today + 200 days), `includePractices=false`. One request per
  school per run, at Bound's `Crawl-delay: 10`.
- The hash is in the school page's data
  (`gobound.com/<st>/schools/<slug>`, which robots.txt allows):
  `find_school_hash` reads `/api/schools/<hash>/events` out of it. Slugs are
  the school name run together (`esko`, `cookcountyschools`,
  `nashwaukkeewatin`, `duluthdenfeld`, WI `northweste`, `laccourteo`).
- Each contest lists `Entities[]` (our school has `HomeFlag: true` when it
  hosts) and `Events[]`, one per level with `LevelDisplay`, `ActName`
  ("Basketball, Girls"), UTC `StartDateTime`, `TimeIsTba`, `DateIsTbd`,
  `VenueLocationsDisplay`, `Status`.
- Kept: active home contests at varsity level (or with no level stated).
  Title `"<ActName>: <Title> (<Level>)"`, e.g. "Basketball, Girls: Superior
  vs Esko (Varsity)". Time TBA → all-day. Only `RecordType: comp` (games and
  meets): Bound is also many districts' facility scheduler, and its "noncomp"
  entries (practices, set-ups, Community Ed) are dropped. `schools.filter_school` is told
  `home_known` for these sources and doesn't re-judge home/away from titles.
- A district whose own feed already carries its games (Chisholm, Bayfield,
  Spooner, ...) gets no Bound entry, to avoid listing a game twice. Others get
  a separate `<id>-athletics` entry.
- **CI / WAF challenge.** Bound is behind CloudFront + AWS WAF, which
  answers datacenter IPs (GitHub Actions) with a JavaScript challenge page
  (HTTP 2xx, not JSON), robots.txt included. The adapter tries plain HTTP
  first; on a challenge it prints `· www.gobound.com: challenge ...` and
  switches to the shared plain Chromium for the rest of the run. One browser
  context, warmed once on the home page so the WAF token cookie is
  reused, then `context.request.get` per school (a page load as a fallback).
  Owner-approved under the school exception (Rule 13). Crawl-delay 10 is
  enforced in the adapter, since a challenged robots.txt can't be read.
  Success details end in `(browser)`.
- Tests: `tests/test_bound.py`.

### `watersmeet` — Watersmeet Township School's PHP calendar (one site)

`watersmeetschool.org/calendar.php?cmonth=<m>&cyear=<y>` is a home-made month
grid: `<p class="calendar-day">N</p>` then one `<p class="calendar-text">`
per entry, written as a sentence ("Varsity boys b-ball game at home vs.
Chassell. Game starts at 4:30pm."). This month plus 5 are read. The title is
the first sentence ("vs." doesn't end one), the time comes from the text
(`posts.find_time`). The school filter reads "at home" / "at Bessemer" /
"games in Ontonagon". Tests: `test_watersmeet_*` in `tests/test_schools.py`.

### `visitduluth` — Visit Duluth's theme API (one site)
Visit Duluth dropped The Events Calendar around 2026-12-02 (its Tribe REST
route now 404s) for a custom WordPress theme widget. There are two public
endpoints, and both return rendered HTML inside JSON:
- **`/wp-json/visit/v1/events?pg=N`**: 12 cards a page, one per event,
  soonest first (`pages` in the reply; `per_page` is ignored). A card has
  `<time datetime="YYYY-MM-DD[THH:MM]">`, a time text ("9:00 am – 1:00 pm",
  "2:00 – 4:30 pm", "All day"), title, link, venue, price, and a meta line:
  "Through Sat, Dec 26" (a span) or "+ 12 more dates" (a series). A span
  that already started shows today's date.
- **`/wp-json/visit/v1/calendar?month=YYYY-MM`**: a month grid with every
  date of every event, linked `/event/<slug>/<YYYY-MM-DD>/`. Series dates
  come from here (one call per month to the 200-day horizon). Spans repeat
  on every day of the grid, so they're taken from the card instead.
- **Detail pages** carry schema.org Event JSON-LD: description, street
  address, city (Knife River, Two Harbors, Superior…). It has the first date
  only. That's one fetch per event, about 165 requests and 5 minutes a run.
- **Spans:** ≤ 6 days with hours (Julebyen, Sat 9 am – Sun 3 pm) → one timed
  span; longer (GLOW, 5–9 pm nightly for a month) → one all-day span with
  "Hours: …" prepended to the description, never a weeks-long timed bar.
- **Gotchas:** "12:00 am – 4:00 pm" is the site's placeholder for no start
  time (expos), so it becomes all-day. Visit Duluth sometimes lists one event
  under two slugs ("THE NUTCRACKER" / "The Nutcracker", two hockey cards);
  `collapse.py` folds those. Tests: `tests/test_visitduluth.py`.

### `posts` — text inference from news posts and pages (fallback)
For sites with no machine-readable calendar. Reads the events page (rendered
if it's a JS shell, or if the plain page yields nothing), WordPress
`/wp-json/wp/v2/posts`, advertised RSS/Atom feeds plus `/feed/`, Wix
`/blog-feed.xml`, Squarespace `?format=rss`, and up to 6 same-site links
labelled events/news/calendar. It finds explicit dates (weekday checked
against the date), then a title:

- `<h2>Title</h2><time>date</time>` → the heading, unless that heading sits
  over 3+ dated blocks (a section header like "Upcoming at the Taproom").
- One listing line → the side of the date that a separator points to:
  `Oct 18 - Harvest Fest` (after) vs `Board Game Night Thursday, Oct 29` (before).
- An announcement post → the post title and its first upcoming date. A post
  with 3+ dates is a roundup and is parsed like a listing page.

- A **date-only heading** ("Monday, Oct. 12") over undated
  `Title - 7 p.m. at Venue` items → one event per item (KAXE "Events Up
  North"). Time ranges borrow the end's meridiem, so "4:30-6:30 p.m." is
  4:30 PM. "noon" counts as a time.
- If `events_url` is itself a feed (RSS/Atom, Mailchimp
  `campaign-archive.com/feed`), each item is read as a post. On a normal page,
  Mailchimp newsletter archives linked from the site are found
  (`newsletter_feeds`) and read too.
- Links sharing the events page's own keyword are followed first, so a tag
  page's roundup posts beat site navigation.
- Sources with `category: news` (regional media) keep only items whose own
  text names a DMA town. "in Bemidji" in a title drops the item, and
  "cook-off" is not Cook.

It rejects publication or deadline dates ("posted / due / by / until ..."),
agenda, minutes and closure text, calendar-grid chrome ("no events",
"Events in October 2026"), time-only titles, roundup titles ("What's
Tappening"), social or newsletter boilerplate, and sentence-like prose
titles, titles that are only a weekday or "Now through", and sentence tails
("and again at 7 p.m").

**News sources** (`category: news`), added for the TV stations 2026-12-05:
- Feed URLs it recognizes: `/feed/`, `.rss/.xml`, `format=rss`, BLOX `f=rss`,
  Arc `/outboundfeeds/`.
- Excerpt-only items (< 800 chars) younger than 21 days get their article page
  fetched (`_expand_excerpts`, max 40 a run) and only the story body is read
  (`_article_html`: articleBody/entry-content/article), not the footer.
- A dateline outside the DMA ("WASHINGTON (Gray DC) -") drops the story; a
  DMA dateline ("DULUTH, Minn. (KQDS-TV) --") sets the town.
- Court dates, "will air" broadcasts and show-segment prefixes ("Coffee
  Conversation:") are filtered; "Lake Superior Zoo/College" is not the city of
  Superior.
- Town: an item must name a DMA town, unless the source is `coverage: local`
  (a station), where a story naming no place gets `area` and "in <elsewhere>"
  still drops it.
- Ranges with a weekday on both ends ("Friday, December 4 – Saturday,
  December 5") and time ranges up to 160 chars after the date ("from 4:00 –
  6:00 p.m.") are read. For news sources the time comes from the event's own
  stretch of text (up to the next date; 300 chars after the date in a story).
- **Listing-style output (2026-12-06).** News events used to show headlines
  and raw article text. Now:
  - *Title* (`tidy_news_title`): headline tails go ("… returns to Trinity
    Lutheran Church", "… moved to DECC ballroom", "… with good people"), as do
    "It's the 10th anniversary of the …" and "Step into … at <Name>". A
    venue or town tail ("at Yanmar Arena", "in Grand Rapids") goes only when
    3+ words remain, so "Old-Fashioned Christmas at Fairlawn Mansion" keeps it.
    A title that is only a venue takes the event the text says it holds
    ("Zion Lutheran Church … will hold their Annual Holiday Bazaar").
  - *Description*: a story gives its lead sentence plus the sentence holding
    the date (`news_description`), without quotes, share buttons, byline or
    dateline. A listing item gives its own text minus the date prefix
    (`strip_date_prefix`).
  - *Venue* (`find_venue`): "at/in <Name>" where the name has a venue word
    (church, center, VFW, arena, ...).
  - Town detection in `_finish` still reads the raw text (`Event._raw`).
  Test cases: `test_news_titles_read_like_listings`,
  `test_news_description_venue_time` in `tests/test_posts.py`. **Every event it emits has `inferred: true`, so a lone inferred event
goes to the review queue** (`docs/ARCHITECTURE.md`). Tune it with the test
strings in its module docstring before relying on a new site.

## Adding an adapter

1. Confirm the data is public and anonymous (Rules in `CLAUDE.md`). No keys or
   accounts without owner approval.
2. Prefer the endpoint the page itself calls (JSON/RSS/iCal) over HTML parsing.
   Use the headless browser only when a plain request is refused.
3. Write `adapters/<name>.py` with a module docstring covering endpoint,
   fields, and quirks. Return times as America/Chicago local, naive datetimes.
   **Time rule:** parse strings with `models.parse_dt`, which converts any
   offset or `Z` to Central. Convert Unix time with `models.from_epoch`.
   Never `.replace(tzinfo=None)` an aware value, and never call a bare
   `datetime.fromtimestamp()`, because CI runs in UTC. Both mistakes have
   put events 5-6 hours off. Compare a few results with the site's own page.
4. If it needs a browser, use `fetch.playwright_session()` or
   `fetch.browser()`, never your own `sync_playwright()`. A second instance in
   one process crashes ("Sync API inside the asyncio loop").
5. Register it in `adapters/__init__.py`: always in `BY_PLATFORM`, and in
   `GENERIC` only if it's cheap, precise and browser-free.
6. Pin the source(s) with `platform:` and test with `python main.py scrape --only <id>`.
7. Add parsing cases to `scraper/tests/test_posts.py` (or a sibling test
   file) for anything regex- or format-driven.
8. Update this file, the adapter lists in `CLAUDE.md`, and the table in `README.md`.
