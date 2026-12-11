# Sources

`sources/sources.yaml` is the single source of truth. This file explains its
fields, how to triage, and the cross-cutting findings that don't belong to any
one entry. Per-source findings go in that entry's `notes:`.

Snapshot 2026-10-12, after the coverage push: 174 sources. 151 active,
0 todo, 5 no-calendar, 7 blocked, 2 broken, 4 dead, 4 duplicate, 1 closed.
Every active source has a pinned `platform:`. Re-count with
`python -c "from registry import load_sources; import collections; print(collections.Counter(s.status for s in load_sources()))"`
from `scraper/`.

## Fields

| field | meaning |
|-------|---------|
| `id` | stable slug, used in `--only`, the cache and the event `source_id` |
| `name`, `url` | display name and site root |
| `events_url` | calendar page (blank = start at `url`). `spektrix:<client>` for Spektrix |
| `category` | `gov`, `chamber`, `tourism`, `venue`, `news`, `school`, `college`, `social`, `aggregator`. Drives the trust tier; `school` also turns on `schools.py`, `college` turns on `colleges.py` |
| `state`, `area` | `MN`/`WI`/`MI`, and the public filter label |
| `platform` | pins an adapter (see `docs/ADAPTERS.md`). Blank = generic chain |
| `status` | see below |
| `tier` | `trusted` / `source` / `potential`, set from the admin page (blank = derived from `trust`/category) |
| `autopromote` | `yes` = this potential source may auto-promote to `source` (admin-added sources; cleared by any manual tier change) |
| `trust` | legacy `high`/`low` override, used only when `tier` is blank |
| `refresh` | `relay` = the site refuses GitHub's datacenter IPs; CI fetches it through the site's Cloudflare Worker (`docs/DEPLOY.md` §10). `local` = legacy owner-PC refresh, unused |
| `relay_hosts` | extra hosts to relay for a `refresh: relay` source, comma list (e.g. its ticketing API) |
| `coverage` | `wide` (any category, since 2026-12-11) = the calendar reaches beyond the DMA (WPR, Northern Wilds, LSS). `main.py` drops events whose town is outside it (`adapters.base.in_dma`) and keeps events that name no town (such events aren't filed under `area`, and a town in the address counts: `adapters.base.town_from_address`). For news sources read by `posts`: `local` = a TV station that covers only the DMA, so a story naming no place gets `area`. Blank = regional media (KAXE): an item must name a DMA town |
| `inferred_ok` | `yes` = the owner opted this prose source in on `/admin` ("Text-read: publish"): its clean text-read events publish without review (`docs/ARCHITECTURE.md`, Verification). Owner-only; never set it in code |
| `timefix` | per-site time correction an adapter applies. `utc-wall` = the site publishes local time as if it were UTC (jsonld) |
| `notes` | triage findings, dated (e.g. "Triaged 2026-09: …") |

## Statuses

| status | meaning |
|--------|---------|
| `todo` | not triaged, or needs a bespoke adapter |
| `active` | scraped every run |
| `paused` | kept in the list but not scraped (set from the admin page) |
| `no-calendar` | no machine-readable calendar (Weebly/Wix/Joomla, agendas only, tiny townships). Say why in `notes` |
| `blocked` | bot challenge (e.g. SiteGround `sgcaptcha`) or 403. **Do not work around it** |
| `broken` | site itself is failing (5xx, DNS, SSL). Recheck later |
| `duplicate` | same organization as another entry; kept for history, never scraped |
| `closed` | the venue/organization has closed; kept for history, never scraped |
| `dead` | the domain lapsed, is parked, or was hijacked (spam). Find the organization's new site; never scrape the old one |

## Adding sources

Usually from the admin page (**Sources → Add a potential source**). The site
is scraped from the next run with the full generic chain plus the `posts`
text fallback. Its events go to review, and it auto-promotes to `source`
after producing events on 5 of 7 runs. To give it a dedicated adapter, triage
it as below, and set `platform:`.

## Triage workflow

1. `python main.py triage --only <id>` probes the generic chain and prints what each adapter found.
2. If nothing hits, inspect the page for the endpoint it calls itself (XHR, RSS,
   iCal, JSON-LD, microdata) before reaching for HTML parsing or a browser.
3. Set `platform:`, `events_url:`, `status:`, and a dated `notes:` with the
   line-level editor, which keeps comments and every field:
   `python srcedit.py <id> platform=ics events_url=https://... "notes=Triaged 2026-10: ..."`
   (`triage --write` uses the same editor.)
4. `python main.py scrape --only <id>` to confirm counts and dates look right.
5. If the calendar is often empty but the site posts news, chain the text
   fallback: `platform=<calendar>,posts`.

What usually works, in order of preference:
1. A feed the page itself loads: iCal, Google Calendar embed, JSON API, RSS.
2. Structured markup: JSON-LD or microdata.
3. A headless render plus capture of the page's own request.
4. `posts`, which infers events from text. Those events go to review.

## Cross-cutting findings

**Nonprofits (2026-12-11).** The owner wants regional nonprofits' dated
events: drives, fundraisers, days of service, community meals. Open-ended
volunteer listings are out of scope. They're filed as `category: venue` ("Venue /
organization"); there is no nonprofit category (owner). 45 organizations
across the DMA were checked. Most nonprofit sites have no machine-readable
calendar.
- **Active (14):**
  - Duluth Folk School, Grand Marais Art Colony and KOOTASCA (`tribe`).
  - Duluth Children's Museum, Superior Hiking Trail and Duluth-Superior
    Pride (`jsonld`; Pride needs a browser render).
  - YWCA Duluth and Cook County Historical Society (`squarespace`).
  - WTIP's community calendar (`ics`, aggregator).
  - CHUM, Damiano Center, Safe Haven, Second Harvest and Northwoods Humane
    (`posts`: text-read events go to review).
- **`no-calendar` (19):** Head of the Lakes and Gogebic Range United Ways
  (Head of the Lakes uses Eventbrite and GalaBid pages), United Way of 1000
  Lakes, both community foundations, the community action agencies, the
  Salvation Army, Habitat, AICHO, Arc Northland, Animal Allies, the
  International Wolf Center and others. Each one's `notes` say why.
- **Other statuses:**
  - Mesabi Family YMCA is `closed`, and its old domain serves spam.
  - The Lake Superior YMCA (Duluth + Superior merged) has class schedules
    only (`no-calendar`; the Superior entry is a `duplicate`).
  - Harbor House is `broken` (SSL).
- **`todo` (9):** COGGS, Hartley Nature Center, Ely Folk School (NeonCRM
  portal), and six organizations whose guessed domains don't resolve (United
  Way of NE MN, Life House, Boys & Girls Clubs, Douglas County and Chequamegon
  humane societies, Itasca YMCA).

Several were renamed or moved: Duluth Superior Area Community Foundation is
now Boreal Waters (borealwaters.org), Second Harvest Northern Lakes is now
secondharvestnorthland.org, and NWCSA is northwest-csa.org (`nwcsa.org` is a
Connecticut gun club). Many nonprofits' events also reach us through Visit
Duluth, Perfect Duluth Day, the Duluth Reader and WTIP.

**Local media (2026-12-11).** Radio groups and local papers were surveyed for
calendars (owner: "if they have calendars, I want that data"). All are
`category: news`, tier derived (*trusted*, like KAXE and Perfect Duluth Day).

| outlet | source | how | events |
|---|---|---|---|
| The North 103.3 (WDSE) | `the-north-1033` | `grove`: community calendar, ~15 pages + detail pages | ~120 |
| KAXE | `kaxe-community-calendar` | `grove`, same platform | ~3 |
| Midwest Communications (KQ95, My 95.7, KDAL, Kat Country, Duke Country, 98X, WEVE, WTBX) | `midwest-radio` | `socast`: one JSON call per station, one source for all | ~5 |
| Duluth Reader | `duluth-reader` | `duluthreader`: 5 list pages at Crawl-delay 10 | ~220 |
| WVCB 97.7 (Ashland community radio) | `wvcb-ashland` | `tribe` | ~27 |
| Hometown Focus (Iron Range weekly) | `hometown-focus` | `geodir`: one REST call | ~56 |
| Ironwood Daily Globe | `ironwood-daily-globe` | `dailyglobe`: the weekly Community Calendar story | ~70 |
| WTIP (Cook County community radio) | `wtip-calendar` | `ics`: Events Manager `/events.ics` | ~50 |
| Superior Telegram | `superior-telegram-calendar` | `calstory`: the biweekly Community Calendar story | ~30 |
| Cloquet Pine Journal | `pine-journal-calendar` | `calstory`: same Forum layout, bold label = title | ~20 |
| Pine Knot News (Cloquet) | `pine-knot-news` | `dailyglobe`: the standing Community Events Calendar page | ~20 |
| Ely Echo | `ely-echo` | `calstory`: the weekly community calendar article | ~5 |
| WPR (northern + northwestern regions) | `wpr-events` | `tribe` with `?categories=`, `coverage: wide` | ~1 |

Checked and left out:
- **Townsquare Duluth** (B105, Kool 101.7, Mix 108): no calendars. `posts` on
  the B105 feed found 1 event in 35 mostly national stories.
- **Northland News Radio's feed** is wire copy.
- **R&J Broadcasting**'s news feed gave 0 events (`no-calendar`).
- **Cook County News-Herald** is `blocked`: its robots.txt disallows
  everything but the homepage.
- **WXPR** (Rhinelander) mostly covers areas outside the DMA.
- **KUMD** and **WELY** didn't answer.

**Batch 2 (2026-12-11).** The owner asked to try every organization not yet
tried. 28 more were checked:
- **Active (8):** Arrowhead Regional Arts Council (its Google Calendar),
  Friends of Sax-Zim Bog (`tribe`, nothing posted yet), Red Cliff Band
  (`posts`, to review), and the media rows above.
- **`no-calendar` (13):** Sugarloaf Cove, Men as Peacemakers, PAVSA,
  Lutheran Social Service, Rotary Club of Duluth, Bad River Band, Mentor
  North, Loaves and Fishes, Union Gospel Mission, Timberjay, International
  Falls Journal, Northeastern Minnesotans for Wilderness and Girl Scouts River
  Valleys (both mostly Twin Cities).
- **`todo` (3):** Hawk Ridge (calendar empty in winter; revisit in April),
  Northern Wilds and Lake Superior Magazine (each needs its own parser).
- **Other statuses:**
  - Ruby's Pantry is `closed`: it shut down on 2026-04-01.
  - Grand Rapids Herald-Review is a `duplicate`: its evvnt feed is mostly the
    Mesabi Tribune's.
  - The Voyageurs Area Council (Scouting) and the Iron County Miner are
    `blocked` (HTTP 403).
- **Left out:** Leech Lake and KOJB are in the Bemidji market. Moose Lake
  Star-Gazette and Lake County News-Chronicle have no findable site. Essentia
  and St. Luke's foundations have no events page.

The **Daily Globe**'s Community Calendar story is a regular day-by-day list
(about 15–20 items a day), read by `dailyglobe` since 2026-12-11, once the
owner ruled that 12-step meetings and support groups never publish
(Rule 15). Food pantry hours and lodge and VFW meetings still come through.

**Colleges (2026-12-08).** Every college and university in the DMA was
surveyed. All are `category: college` (`colleges.py`; `docs/ARCHITECTURE.md`,
"College calendars"). Rule 1 applies as usual: the Rule 13 school exception
covers K-12 only.

| college | campus events | athletics |
|---|---|---|
| UMD (Duluth) | `umd-events`: LiveWhale "Open to the Public" iCal | `umd-bulldogs` (Sidearm) |
| St. Scholastica (Duluth) | `css-events`: Trumba `CSSmaster.ics` | `css-saints` (Sidearm) |
| Lake Superior College (Duluth) | `lsc-events`: `lsc` adapter, "Community" audience | none |
| UW-Superior | `uws-events`: Tribe, `open-to-the-public` minus athletics | `uws-yellowjackets` (Sidearm) |
| Fond du Lac Tribal & CC (Cloquet) | `fdltcc-events`: Tribe | no site found |
| Pine Technical & CC (Pine City) | `pine-tech-events`: Tribe | none |
| Minnesota North (Hibbing, Itasca, Mesabi Range, Rainy River, Vermilion) | `no-calendar`: admissions open houses only | five `mn-north-*-athletics` (`presto`) |
| Gogebic CC (Ironwood) | `todo`: Modern Campus JSON, mostly room bookings | `gogebic-athletics` (`presto`) |
| LCO Ojibwe University (Hayward) | `no-calendar`: Squarespace, no event collection | none |
| Northwood Tech, ex-WITC (Superior, Ashland) | `blocked`: Cloudflare challenge | none |
| Northland College (Ashland) | `dead`: closed 2025 | none |

Campus calendars are mostly internal, so start from the calendar's own
audience tag when there is one: a LiveWhale category feed, a Tribe category
slug, or a Trumba custom field. Let `colleges.py` catch the rest.
PrestoSports sites (`*athletics.com`, `gogebicsamsons.com`) refuse curl's
default UA with a CloudFront 403, but answer `fetch.py` normally.

**Schools (2026-12-06).** 76 public, private, charter and tribal schools in
the DMA were probed (homepage, robots.txt, calendar platform). The owner made
schools an exception to Rule 1 (CLAUDE.md Rule 13). Almost every school
publishes a **subscription feed** for calendar apps, and those feeds fetch with
plain HTTP even when the school's HTML is gated. So the browser is only for
*finding* the feed once:

| platform | feed | how to find it | schools |
|---|---|---|---|
| Apptegy (sites behind a Fastly "Client Challenge") | `https://thrillshare-cmsv2.services.thrillshare.com/api/v4/o/<org>/cms/events/generate_ical?filter_ids&section_ids` | render `<site>/events` with `fetch.browser()`; the "Subscribe" link holds `<org>` | Hermantown, Proctor, Cloquet, Carlton, Barnum, Moose Lake, Chisholm, Floodwood, Cook County, Nashwauk-Keewatin, McGregor, Willow River, Pine City, Mercer, Winter, Northwood, Ironwood, Bessemer, Wakefield-Marenisco |
| Finalsite | `<site>/calendar/calendar_<id>.ics` (outside the robots-disallowed `/fs/`) | render the calendar page; `data-calendar-ids="…"` | Duluth 709 (349), Hibbing (349), Northland (350), South Shore (351), Marshall (990) |
| Edlio | `<site>/apps/events/ical/?id=0` | fixed path (`/apps/events/` itself 403s) | Harbor City, Hurley, Rush City |
| rSchoolToday "pro" CMS (`calendar.cfm`) | `/pro/events_ical_subscribe.cfm?detailid=<id>&categoryids=all&categoryids2=all&facultyflag=0` | `ShowICal<id>` on calendar.cfm | Bayfield, Mellen, Spooner, Shell Lake, Solon Springs |
| rSchoolToday (newer) | `<site>/api/v1/feed` | `webcal://` on the Calendars page | Esko |
| SharpSchool | `/ICalendarHandler?calendarId=<objectId>` | objectId in the calendar's subscribe link | Superior, Hayward, Cromwell-Wright, East Central |
| WordPress Events Manager / The Events Calendar | `?ical=1` | | Rock Ridge, Nett Lake, Birch Grove |
| public Google Calendar (SchoolBlocks and others) | `calendar.google.com/calendar/ical/<id>/public/basic.ics` | `embed?src=` / `ical/` in the page | Drummond, Vermilion Country, Butternut, Greenway, Littlefork, International Falls; plus Mountain Iron-Buhl and Maple, whose Google calendars import Arbiter / Bound |
| eCatholic / site export | `icalendar.ics` | | Queen of Peace, Assumption |

Discovery scripts: render with the shared Chromium, wait while the title is
"Client Challenge", then regex the HTML for `generate_ical`, `webcal://`,
`.ics`, `/apps/events/ical/`, `calendar_<id>.ics`, `data-calendar-ids` and
`calendar.google.com/calendar/(embed?src=|ical/)`.

**Bound** (gobound.com, owner-approved under the school exception): the
`bound` adapter reads `/api/schools/<hash>/events` for home varsity games.
Its AWS WAF challenges GitHub's IPs (the first CI run on 2026-12-06 got 0
games), so in CI it fetches through the plain shared Chromium
(`docs/ADAPTERS.md`).
Districts whose own feed carries no games got a separate `<id>-athletics`
entry; schools with no other calendar (Grand Rapids, Ashland, Washburn, Hill
City, Mesabi East, Aitkin, Stella Maris, Deer River, Hinckley-Finlayson, Ely,
Lakeview, Lake Superior/Two Harbors, LCO) use Bound as their only source.
Slug lookup: `gobound.com/<st>/schools/<slug>` (school name run together;
WI `northweste`, `laccourteo`), hash read from the page.

Other finds on the second pass: Cathedral School (Superior) through its Simple
Calendar's Google calendar; Our Lady of the Lake's "Master Calendar" (a
public Google resource calendar); Duluth Edison's public Google Calendar
(Chromium fails its HTTP/2, plain fetch works); Watersmeet's PHP calendar
(`watersmeet` adapter); Greenway, Littlefork, Esko (`/api/v1/feed`).

Not workable (statuses in `sources.yaml`): Wrenshall (Wix, empty events
page; merged into Carlton-Wrenshall), Marquette (no calendar), Great
Expectations (PDFs only), Northome (2 events ever, PDF calendar), St. Louis
County district calendar (PDF), Fond du Lac Ojibwe and St. Joseph's (lapsed
domains), North Shore Community School (browser check that only stealth
tooling passes).

Deer River's district calendar is a Google Calendar that its SchoolBlocks
site embeds through the *private-address* link
(`ical/<id>/private-<key>/basic.ics`). The district posts that link on its
own public site, and the owner approved using it on 2026-12-06
(`deer-river-isd317-calendar`). Its games still come from Bound.

**TV news sites (2026-12-05).** WDIO, Northern News Now (KBJR/KDLH) and FOX21
(KQDS) have no usable calendar: Northern News Now's Tockify calendar is empty
and FOX21 has none. WDIO's prose "Community Events" page and all three local
news feeds are read by `posts` as `category: news`, `coverage: local`, `tier:
source`. Their main value is **corroboration**: a station story about an event
another site lists is a second witness, and most of the review queue waits
only for one. Feeds: WordPress `/category/local-news/feed/`, Arc XP
`/arc/outboundfeeds/rss/?outputType=xml`, BLOX `/search/?f=rss&t=article&c[]=news/local*`.
BLOX search also takes `q=` and `d1`/`d2` date ranges (an archive search);
WordPress `?s=…&feed=rss2` ignored the query on WDIO.

**FOX21 is `status: blocked` (2026-12-06).** Its robots.txt ends with
`User-agent: *` / `Disallow: /`, which disallows the whole site for every
crawler it doesn't name. Its only feed is the `/search/` endpoint, which
answers GitHub's IPs with HTTP 429. It produced 0 events in CI. Under Rule 1
there is no relay or other workaround. The way back is the station's
permission: a feed, or an allow rule. WDIO's robots.txt blocks only named AI
crawlers, and Northern News Now's allows `/news/` and doesn't disallow its
`/arc/outboundfeeds/` feeds. **Check robots.txt by hand when adding a source:**
`fetch.py` doesn't read it.

**Explore Minnesota is `status: blocked` (2026-12-11).** Every non-browser
client (GitHub, the relay, plain requests from home) gets a Cloudflare
challenge (`cf-mitigated: challenge`). Its listings are submitted by local
organizers, so the fix was to read those organizers directly. Compare a
blocked aggregator's DMA listings with `archive/` to find which ones we lack
(37 of 60 here), then group the gaps by organizer: Friends of Sax-Zim Bog
(`datehead`), MNHS Forest History Center and Split Rock Lighthouse (`mnhs`).
**MN DNR state parks** (`mn-dnr-state-parks`, blocked) has a clean JSON
calendar, but the host's robots.txt disallows everything. The route back for
both is permission or a feed. Audubon Center of the North Woods (Sandstone)
is still to triage (robots Crawl-delay 30; `/events` is a 404).

**Government (62):** all triaged in 2026-09. 18 dead URLs from the original
appendix were corrected in `sources.yaml` (e.g. hibbingmn.gov, koochiching.gov,
ironwoodmi.gov, cityofmooselake.gov). Many small gov calendars legitimately
return 0 in some months.

**Deliberately parked:**
- `blocked`: lake-superior-zoo, great-lakes-aquarium and gogebic-county-fair
  (SiteGround `sgcaptcha`), itasca-county-fair, cloquet-mn ("Access Denied"
  even in a browser), wakefield-mi ("Robot Challenge Screen"), and
  duluth-public-library (interactive Cloudflare challenge on its events site). The owner
  wants these addressed. Use only legitimate routes: a feed hosted
  elsewhere, the venue's listings on another source, asking the site, or
  the planned manual-add form.
- `broken`: burnett-county-fair (HTTP 500), and dsso (unreachable; its
  concerts arrive via the DECC).
- `dead`: lake-vermilion-chamber and stlouis-county-fair (domains hijacked by
  spam sites), moose-lake-chamber (parked) and sandstone-chamber (no DNS).
  Searched 2026-10-12 with no replacement found. Lake Vermilion-area events
  now come from tower-soudan-history. wrenshall-mn moved to
  cityofwrenshall.com and is active again.
- `no-calendar`: iron-range (prose only), lake-superior-circle (touring blog),
  duluth-news-tribune (no calendar), knife-river-mn (URL is a gallery), and
  mcgregor-mn (cityofmcgregor.com is McGregor, **Texas**).

**Wrong-organization traps found in the seed list.** Check the page title
and location before trusting a URL:
- arrowheadarts.org is Lake Arrowhead, CA. The source now uses
  grandmaraisplayhouse.com.
- cityofmcgregor.com is a Texas city.
- kniferivermn.com is a private gallery.
- washburncounty.org is the county's tourism bureau, not the government.
- grandmaraismn.com is parked. Visit Grand Marais is now visitcookcounty.com.

**Venues that looked calendar-less but weren't (2026-10-11):** Bent Paddle
and Duluth Cider use the Simple Calendar plugin, which renders fine
(`simplecalendar`). Fitger's events live on the Barrel Room's Squarespace
events collection. Gunflint uses a Google Calendar embed, and Earth Rider uses
an Eventbrite organizer. Still text-only, through `posts`: clyde-iron,
ursa-minor, blacklist-brewing, voyageur-brewing, zeitgeist and
ironwood-theatre. hoops-brewing closed in Feb 2026.

**Blocked from GitHub Actions → `refresh: relay`** (owner decision
2026-10-12). These sites answer normally but return HTTP 403 to GitHub's
datacenter IPs: spooner-chamber, virginia-mn, hill-city-mn, norshor-playhouse
(plus `api.ovationtix.com`), duluth-art-institute, wolf-ridge,
fond-du-lac-band. Added with the owner's OK on 2026-10-12 after the health
check: explore-minnesota (0 in CI, ~95 locally; blocked 2026-12-11, see above), hayward-chamber (HTTP 401)
and washburn-wi (HTTP 403). CI fetches them through the site's Cloudflare Worker
(`docs/DEPLOY.md` §10). A new source that's blank in CI but fine locally
goes on this list only with the owner's OK. Check the CI log for `HTTP 403`
first.

**Facebook / Instagram:** not scraped directly and won't be. There has been no
public events API since 2018. Event pages are login-walled, datacenter IPs get
blocked, and it breaks the ToS. Public Facebook events come in via the
`allevents` aggregator and go through review. Since 2026-10-12 it covers 19
DMA towns: the original 9 plus Ely, Grand Marais, Hayward, Ironwood, Spooner,
Silver Bay, Moose Lake, Aitkin, Hinckley and Washburn. Slugs vary
(`ely-mn`, `ironwood`, `hayward-wi`), so check that the final URL wasn't
redirected to /events. Bayfield and Eveleth have no allevents page. Eventbrite is partly covered by
allevents. Ticketmaster Discovery has a free API, but it needs an account key,
so it needs owner approval first.

More legitimate routes to Facebook-only events, as of 2026-10-12:
- **Newspaper evvnt calendars** (`evvnt` adapter). Organizers submit the
  events they also post on Facebook. Mesabi Tribune (~500) and APG Wisconsin
  are live.
- **Newsletter archives.** `posts` reads Mailchimp archive feeds linked from a
  site. A scan of all sources found only FeLiveLife's, which is already
  structured, so this mostly matters for sources added later.
- **Regional radio roundups**, such as KAXE "Events Up North".
- **Meta's Graph API, organizer opt-in.** A Page owner can authorize an app
  to read that Page's own events. This is fully within Meta's terms, but it
  needs a Meta developer account and app review (`pages_read_engagement`,
  `pages_read_user_content`). That's an owner decision and not built yet.
  It's planned in `CLAUDE.md`.
