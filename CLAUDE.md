# Northland Events — project context

Public community events calendar for the **Duluth DMA**: Northern Minnesota,
Northwest Wisconsin, and Ironwood MI. Neutral content, **not** tied to any
business; styled to the PBS style guide (no logos) because it will live on the
PBS North website.

This is a standalone project. It shares nothing with any other project. Run
Claude Code from this directory (`o:\Projects\Regional Event Scraper`) so it gets
its own session, memory, and history.

Repo: https://github.com/8r0wnie/northland-events (public)

## Documentation map — read the relevant doc before changing that area

| doc | holds |
|-----|-------|
| `CLAUDE.md` (this file) | rules, invariants, commands, doc-sync checklist, known issues |
| `docs/ARCHITECTURE.md` | pipeline, every data file (writer, reader, committed?), event schema, verification, recurrence, tabling, site pages |
| `docs/ADAPTERS.md` | every adapter: endpoint, parsing details, gotchas, how to add one |
| `docs/SOURCES.md` | `sources.yaml` fields + statuses, triage workflow, revisit list, CI-flaky sources |
| `docs/DEPLOY.md` | GitHub Actions, Cloudflare Workers, Google Site, private pages + passphrases, backups (§12) |
| `moderation/README.md` | owner decision files (review, annual, corrections, category rules), written by `/admin` |
| `worker/index.js` | the admin API (Cloudflare Worker) — its header comment is the endpoint reference |
| `docs/sources-appendix.md` | the original seed list, as received (frozen — don't edit) |
| `README.md` | public-facing overview — keep it short, link to `docs/` |

`sources/sources.yaml` is the source of truth for sources. Per-source triage
findings go in that entry's `notes:` field, not in docs.

## Rules (agreed with the owner — do not relax without asking)

1. **Public data only.** No credentialed logins (incl. Facebook/Instagram), no
   API keys that need an account unless the owner approves, no IP or
   fingerprint rotation to defeat blocks. 2s per-domain crawl delay
   (`fetch.CRAWL_DELAY`), or longer when the site's robots.txt asks
   (`Crawl-delay`, capped at 30 s, since 2026-12-06). A site that blocks us gets `status: blocked`, not a
   workaround. Three narrow exceptions, all owner-approved:
   - Rotating the User-Agent on a *retry*.
   - **Relay, owner decision 2026-10-12.** Sources marked `refresh: relay`
     refuse GitHub's datacenter IPs, so CI fetches them through the site's
     own Cloudflare Worker (`/api/relay`). That's one fixed origin, the same
     2 s crawl delay, and only hosts the registry lists.
   - **Schools, owner decision 2026-12-06:** see Rule 13 for its bounds.
   Never extend this to proxies, IP pools, stealth browsers or
   challenge-solving. Never add a source to the relay without the owner.
2. **All free tier.** GitHub Actions (public repo), Cloudflare Workers static
   assets, Google Sites. No paid services, no build step for the site.
3. **Neutral public calendar.** Nothing on `index.html` names or favors a
   business. The *look* follows the PBS style guide (colours and type in
   `site/theme.css`, owner decision 2026-10-12: the calendar will live on
   the PBS North website). Logos stay out until the owner says otherwise. Owner-specific tools (PBS North tabling list, trends dashboard,
   review queue) live on separate `noindex` pages behind the **Staff login**
   and never leak into public filters or UI. **Owner decision 2026-12-11:** a
   discreet "Staff login" link at the foot of `index.html` is the way in, so
   the tools work inside the embedded site (Google Sites, later PBS North).
   It's the only staff element on the public page (`site/staff.js`).
4. **Source tiers decide what publishes** (owner-set on `/admin`):
   - *trusted* publishes alone.
   - *source* needs a second independent website, or the owner's approval.
   - *potential* always goes to review, and never counts as a witness.
   Social and aggregator sources default to *source*, so a lone
   social/aggregator event is never published unverified. Never change a
   tier in code without the owner.
5. **Don't destroy accumulated state.** `site/data/event_history.json`,
   `archive/` (the event ledger and source run log, `scraper/archive.py`) and
   `site/data/scrape_stats_history.json` only ever grow (never trim them,
   never regenerate them from scratch).
   `scraper/output/source_cache.json` and `scraper/output/source_history.json`
   are hand-off state, and `moderation/*.csv` is owner-only (the admin page
   writes it, and CI never does). Change them only through the code paths
   that own them.
6. **`scrape --only` never writes `site/data/`.** Partial runs must not
   overwrite published data. Keep it that way.
7. **Data is committed by CI.** Local full scrapes are for testing. If you do
   commit one, `git pull` first — CI pushes a data commit every day, so local
   `main` goes stale fast.
8. **Sequencing:** coverage and data quality first, UI polish second.
9. **Docs ship with the change — every commit, every push.** Keeping these
   docs current is part of the process, not a follow-up. Run the doc-sync
   checklist below before every commit, and put the doc updates in the
   *same* commit as the code. A commit that changes code with no doc change
   needs a stated reason. The hook `.claude/hooks/doc_sync_reminder.py`
   (registered in `.claude/settings.json`) re-surfaces this on every
   `git commit` / `git push` and warns when code changed without docs.
10. **Times are Central wall time.** Use `models.parse_dt` / `from_epoch`.
    Never strip an offset or call a bare `datetime.fromtimestamp()`, because CI
    runs in UTC. See "Time handling" in `docs/ARCHITECTURE.md`.
11. **Inferred events are reviewed.** Events the `posts` adapter reads out of
    prose carry `inferred: true`. A lone inferred event goes to the review
    queue. Independence is counted by website, not registry entry.
    **Exception, owner decision 2026-12-05:** a prose source the owner sets to
    "Text-read: publish" on `/admin` (`inferred_ok: "yes"`) publishes its own
    text-read events alone if it isn't *potential* and the event passes
    `verify.inferred_quality_ok`. Only the owner sets `inferred_ok`; never in code.
12. **Community reports change nothing until the owner resolves them.**
    Public reports go to the private KV inbox. Only owner verdicts
    (`moderation/corrections.csv`) change events or teach the categorizer.
    Reporters' notes and emails never go in the repo.
13. **School calendars, owner decision 2026-12-06.** Sources with
    `category: school` (public, private, charter and tribal schools) are
    `tier: trusted`. From them, only arts and community events, school board
    (and committee) meetings, and **home** varsity games publish.
    `schools.py` drops internal days (no school, breaks, staff days,
    grading, conferences, testing), practices, cancellations, meal menus
    (owner, 2026-12-07), away games and
    sub-varsity games when the level is stated. Don't widen that without
    the owner.
    **School exception to Rule 1 (owner, 2026-12-06): "schools are going to
    be important; work around the road blocks."** Within these bounds only:
    - A school's calendar may be *discovered* with the plain shared
      headless Chromium (`fetch.browser()`, no stealth), which passes the
      Fastly "Client Challenge" the way any browser does. Scraping then reads
      the school's published subscription feed (Apptegy `generate_ical`,
      Finalsite `/calendar/calendar_<id>.ics`, Edlio `/apps/events/ical/`,
      eCatholic `icalendar.ics`, public Google Calendars) with plain HTTP.
      Those feeds are outside every robots.txt `Disallow` seen.
    - A school's own public Google Calendar may be used even when it imports
      a robots-disallowed platform (Arbiter, Bound).
    - Still never: proxies or IP rotation, CAPTCHA services, stealth or
      fingerprint-faking browsers. `Crawl-delay` is still honoured.
    - **Bound** (gobound.com) athletics: robots.txt disallows `/api/` and
      `/*/calendar*`; the owner explicitly covered Bound with this exception
      on 2026-12-06. The `bound` adapter makes one API call per school per
      run at Bound's `Crawl-delay: 10`. Bound's AWS WAF challenges GitHub's
      IPs, so (owner, 2026-12-06) once a run sees the challenge the
      adapter *fetches* Bound through the plain shared Chromium. That is the
      one place the browser is used for fetching, not just discovery.

14. **No court cases, owner decision 2026-12-07.** Hearings, trials,
    foreclosure and sheriff's sales never publish, from any source: they name
    private people and aren't community events. `models.is_court_case` drops
    them in `main.py`, before the cache, the archive and the review queue.
    It matches "v." / "vs" paired with a legal party marker (LLC, Inc., N.A.,
    AKA, et al, Estate of, State of <state>) or a named court proceeding, so
    games ("Esko vs Proctor") stay.

15. **No 12-step meetings or support groups, owner decisions 2026-12-11.**
    Al-Anon, Alateen, AA, NA and other "... Anonymous" or 12-step meetings,
    and every support group (SMART Recovery, grief, caregiver, DOVE), never
    publish, from any source. `main.NOT_PUBLIC` drops them by title.

## Working on the scraper

```bash
python -m venv .venv && .venv/Scripts/activate
pip install -r scraper/requirements.txt
python -m playwright install chromium
git pull --ff-only                       # CI commits data daily
cd scraper
python main.py list
python main.py triage --only <id,id>     # probe sources, see what yields events
python main.py scrape --only <id,id>     # summary only, does NOT write site/data/
python main.py scrape                    # all status: active sources -> ../site/data/
python main.py refresh-local             # `refresh: local` sources -> cache only (owner's PC)
python main.py backfill [--years 2]      # past years -> event_history.json only (normally via CI, see docs/DEPLOY.md §7)
python srcedit.py <id> key=value ...     # edit one sources.yaml entry, keeps comments
python quality.py                        # scan published events for known data-quality bugs
python insights.py [lead|withdrawn|sources|areas|reliability]   # what the archive/ ledger shows
python tests/test_posts.py && python tests/test_tiers.py && python tests/test_descriptions.py && python tests/test_series.py && python tests/test_feedback.py && python tests/test_collapse.py && python tests/test_visitduluth.py && python tests/test_recurrence.py && python tests/test_schools.py && python tests/test_fetch.py && python tests/test_bound.py && python tests/test_categories.py && python tests/test_tabling.py && python tests/test_views.py && python tests/test_colleges.py && python tests/test_media.py && python tests/test_inbox.py && python tests/test_search_terms.py && python tests/test_archive.py && python tests/test_seo.py && python tests/test_vanished.py   # regression tests (also run in CI)
cd ../site && python -m http.server 8000 # preview http://localhost:8000
```

Windows note: the scraper reconfigures stdout to UTF-8; run child processes with
`PYTHONIOENCODING=utf-8` when calling pieces directly.

Edit `sources.yaml` by hand or with `srcedit.py`. `triage --write` uses
`srcedit` too, so comments and every field survive. Never yaml-dump the whole
file.

## Architecture in one paragraph

`scraper/main.py scrape` loads active sources from `sources/sources.yaml`, runs
each through its pinned adapter chain (or the generic chain), trims
high-frequency series to 60 days, carries a source's cached events forward
if it comes back empty (6 days, or 10 for `refresh: local`), normalizes and
infers categories (`models.py`), collapses one source's repeated listings
(daily copies of one run, several showtimes a day → one entry with `times`;
`collapse.py`), groups duplicates and applies trust rules
(`verify.py`), tags tabling candidates (`tabling.py`), files events into the
year-over-year archive (`recurrence.py`) and the full event ledger
(`archive.py`, `archive/`), and writes `site/data/*.json`.
GitHub Actions runs this daily at 03:20 America/Chicago, started by the
Worker's Cron Trigger (GitHub's own schedule is only a guarded backup,
`docs/DEPLOY.md` §2), plus `workflow_dispatch`, which the admin page's
"Rebuild now" calls, and commits the data. Cloudflare Workers serves `site/` and redeploys on every push. The
same Worker runs `worker/index.js` for `/api/*`: the admin backend, which
commits owner decisions to the repo (`docs/DEPLOY.md` §9). A Google Site iframes it as the stable public
address. Details: `docs/ARCHITECTURE.md`.

**Live URLs:** calendar https://northland-events.cbrown21.workers.dev ·
public front door https://sites.google.com/view/northland-regional-events/home
(it's `workers.dev`, not `pages.dev` — see `docs/DEPLOY.md`).

## Adapters (`scraper/adapters/`)

Generic chain, in order (first with events wins): `tribe`, `weblink`,
`civicplus`, `revize`, `mycalendar`, `webcalendar`, `govoffice`, `heygov`,
`jsonld`, `microdata`, `simplecalendar`, `ics`, `chamberorganizer`,
`chambermaster`.

Pin-only (set `platform:` in `sources.yaml`): `simpleview`, `tribehtml`,
`allevents`, `sidearm`, `ovationtix`, `decc`, `eventscalendar`, `spektrix`,
`birkie`, `northhouse`, `eventbrite`, `dpcalendar`, `exploremn`,
`squarespace`, `nps`, `evvnt`, `agile`, `visitduluth`, `bound`, `watersmeet`, `presto`, `lsc`, `grove`,
`socast`, `duluthreader`, `geodir`, `dailyglobe`, `calstory`, `datehead`, `mnhs`, `inbox`, `posts`. Adapters that drive a headless browser, and
the `posts` text-inference fallback, must stay pin-only. `platform:` can
chain adapters, e.g. `govoffice,posts`. Every active source is pinned.

Per-adapter endpoints, parsing details and gotchas: `docs/ADAPTERS.md`.

## Before you finish any change — doc-sync checklist

- New or removed adapter → `adapters/__init__.py`, the lists above, a section
  in `docs/ADAPTERS.md`, and the adapter table in `README.md`.
- New data file, new event field, or change to what CI commits →
  `docs/ARCHITECTURE.md` and the `git add` list in `.github/workflows/scrape.yml`.
- New page, passphrase, deploy change, or new `/api` endpoint → `docs/DEPLOY.md`
  (§9 for the admin API) and the header comment of `worker/index.js`.
- Source triaged → its `notes:` in `sources.yaml`; reusable patterns →
  `docs/SOURCES.md`.
- New owner rule or scope decision → the Rules section above.
- Finished a planned item or fixed a known issue → update the lists below.
- Touched parsing or time handling → add a case to `scraper/tests/` and run
  the tests, with `TZ=UTC` too.
- Verify before calling it done: `scrape --only` on the affected sources,
  and compare a few event times with the site's own page. For site changes,
  preview locally and check the browser console for errors.

## Health check (start of a session)

**Session notes (owner rule, 2026-12-11).** Claude's project memory holds the
running status and open items (`project_status.md`). It's outside the repo
and never holds secrets.
- **Start of every session:** read the notes first, then run the commands
  below, and tell the owner about any open item that's due.
- **Update the notes** at every major milestone (shipped feature, source
  batch, owner decision, fixed incident), whenever the owner asks, and when
  the session ends.
- Technical detail still goes in these docs (Rule 9), not in the notes.

```bash
git pull --ff-only
cd scraper && python -c "import json;r=json.load(open('output/last_run.json'));print(r['when'],r['published'],r['queued']);print([s['source'] for s in r['sources'] if s['events']==0])"
```

Compare `published` with the trend in `site/data/scrape_stats_history.json`.
A source that used to produce and now shows 0 is a regression to investigate.

```bash
python quality.py                 # encoded text, CSS/HTML left, 12:00 AM times, 1-5 AM times, AM/PM slips, series bars, stacked copies
                                  # (time-vs-text is a hand-review list, not a bug count)
python quality.py --show midnight # the events behind one count
```

Every check in `quality.py` is a bug that reached the live calendar once.
After adding or changing an adapter, its source should show 0 everywhere.
The exception is a few `midnight` events that really start at 12 AM.

## Planned

- **Emailed press releases: pick the address.** The code shipped 2026-12-11.
  Submissions and emails go through the KV inbox, the `community-inbox` source
  (tier *potential*) and the review queue, and publish only when the owner
  approves them (`docs/DEPLOY.md` §5, §13). Still to do: the owner chooses
  Gmail + Apps Script or Cloudflare Email Routing, sets it up, and the address
  goes on the calendar page.
- **Meta Graph API organizer opt-in** for Facebook-only Pages: an
  owner-approved Meta developer app plus app review. See `docs/SOURCES.md`
  (Facebook). Not started; needs the owner's account.
- **Blocked, broken and dead sources:** the owner wants these addressed, with
  the list in `docs/SOURCES.md`. Use only legitimate routes (Rule 1).

## Known issues

- **Coverage history:** published events fell from ~2,650 (2026-09-05) to
  ~1,870 (2026-10-11), then recovered to ~2,870 in CI and ~3,600 on
  2026-10-12. Causes of the drop, found on 2026-10-11:
  - 7 sources 403 GitHub IPs. They're now `refresh: relay` (Rule 1
    exception), and 3 more were added 2026-10-12 with the owner's OK
    (explore-minnesota, hayward-chamber, washburn-wi).
  - Several sites moved their calendars (Ely Chamber went to MEC, GovOffice
    cities to Google Calendar, Spirit Mountain to /events/).
  - The iCal adapter ignored RRULE, so recurring meetings vanished.
  - The rest is seasonal.
- **CI runtime:** ~151 active sources, several of them browser-driven, plus
  posts link-following, one detail page per Simpleview event, and ~165
  Visit Duluth requests (~5 min, since 2026-12-05). A full
  local run took 21 minutes on 2026-10-11. A CI run took about 60 minutes on
  2026-12-10, and over 70 once the 2026-12-11 nonprofit and media sources
  were added (several at Crawl-delay 10). The CI timeout went from 90 to 150
  minutes that day. A run that times out commits nothing: no data is lost,
  but that day is skipped. Check run times; if they get close to the limit,
  parallelize across domains.
- **Data-quality bugs found 2026-10-12, all fixed with tests:**
  - CSS in descriptions (Reif).
  - Weekly series drawn as week-long bars (Simpleview).
  - URL-encoded Revize descriptions.
  - Revize repeat rules moved to midnight.
  - `INTERVAL=0` hanging dateutil (Cook County).
  - Fake 12:00 AM times, now date-only.
  - One source's consecutive performances merged (~600 lost).
  - Carried-forward cache events skipped normalize.
  - Modern Events Calendar sites publishing local time as UTC (Ely, Ashland
    fair → `timefix: utc-wall`).
  - Found 2026-12-05: one source listing an event many times. Red Light
    Rally was 23 stacked bars, Glensheen tours had 30-day spans, and Open
    Gym ran twice a day. Now handled by `collapse.py`.
  - Found 2026-12-07: placeholder starts at 3 AM or midnight, and two end-date bugs:
    - Spirit Mountain labels local times as UTC; it now has `timefix: utc-wall`.
    - Visit Ashland's "3:00 am" roundup page.
    - Arbiter and Bound store "time TBA" games as midnight.
    - Mercer's feed ends a talk a year late (a typo in the year).
    - A span borrowed from another source stacked Grandma's Marathon.
    - Found later on 2026-12-07: AM/PM slips. Big Band Ball (AllEvents)
      was listed at 5:30 AM, and its text says 5:30–9:00 PM.

    Fixed in `models.py` and `verify.py` (`docs/ARCHITECTURE.md`, "Time
    handling"). The `series-bar` scan still lists about 10 events that
    really run for weeks (the poker run, ski-lesson sessions, Catholic
    Schools Week). Their sources publish them as runs, so they're correct.

  New adapters tend to repeat these, so run the quality scan in the health
  check after adding one.
- `posts` events are heuristic. Expect some noise in the review queue, and
  add regression cases when you fix one.
- **TV news sources** (WDIO community page + WDIO and Northern News Now
  feeds, added 2026-12-05) are mostly there to corroborate. Each run fetches
  up to ~40 recent articles per feed. FOX21 is `status: blocked` (2026-12-06):
  its robots.txt disallows the whole site (`docs/SOURCES.md`).
  `fetch.py` doesn't read robots.txt, so check it by hand when adding a source.
- **CI push race, fixed 2026-12-05:** two scrape runs finishing close together
  used to rebase with `-X ours` and mix their `events.json` line by line. The
  retry now re-applies the run's files whole (`docs/DEPLOY.md` §2).
- `allevents`: times and descriptions come from each listing page's embedded
  event data (since 2026-12-07). Events the organiser gave no time stay all-day,
  and descriptions are AllEvents' 255-character summary.
- **Schools (2026-12-06):** 107 entries in `sources.yaml` (`category:
  school`): 99 active (54 iCal / Google feeds, 43 Bound athletics,
  Watersmeet's PHP calendar, Birch Grove's Events Calendar), 5 `no-calendar` (Wrenshall,
  Marquette, Great Expectations, Northome, St. Louis County's PDF-only
  district calendar), 2 `broken` (Fond du Lac Ojibwe and St. Joseph's
  domains lapsed), 1 `blocked` (North Shore Community School: a browser check
  only stealth tooling would pass). 43 Bound sources share one host at
  Crawl-delay 10, adding ~8 minutes to each CI run. Details in
  `docs/SOURCES.md`.
- **Colleges (2026-12-08):** 20 entries (`category: college`, `colleges.py`):
  - 15 active: 6 campus calendars plus 9 athletics feeds (3 Sidearm, 6
    PrestoSports, one call each at Crawl-delay 10).
  - 2 `no-calendar`: Minnesota North campus events, LCO.
  - 1 `todo`: Gogebic campus events.
  - 1 `blocked`: Northwood Tech, Cloudflare challenge. The Rule 13 exception
    is K-12 only.
  - 1 `dead`: Northland College closed in 2025.

  About 400 events. The tier is derived (trusted), as for venues. Table in
  `docs/SOURCES.md` ("Colleges").
- **Nonprofits and local media (2026-12-11):** 45 nonprofits checked, 14
  active, filed as `category: venue` (owner: no nonprofit category; dated
  events only, no volunteer listings). Local media added: The North 103.3
  and KAXE (`grove`), Midwest radio (`socast`, one source for all
  stations), Duluth Reader (`duluthreader`), Hometown Focus (`geodir`),
  WVCB, WTIP and the Ironwood Daily Globe (`dailyglobe`). Details and the left-out list:
  `docs/SOURCES.md`. `adapters.base.in_dma` drops out-of-area venues for
  regional media. WTIP and the Daily Globe list Al-Anon/AA meetings, and
  Rule 15 drops them. Batch 2 (same day, 28 more checked): ARAC, Sax-Zim
  Bog, Red Cliff, WPR (`coverage: wide`), plus the Superior Telegram, Pine
  Journal and Ely Echo calendar stories (`calstory`) and Pine Knot News
  (`dailyglobe`). About 100 events in the window.
- **Explore Minnesota is `status: blocked` (2026-12-11).** It never produced
  in CI. Its page and search API answer every non-browser client with a
  Cloudflare challenge, and the relay gets the same. Passing it would be
  challenge-solving (Rule 1). On 2026-12-11 it had 60 DMA listings; we
  already had 23. Most of the other 37 came from organizers now read directly:
  `sax-zim-bog` (`datehead`) and `mnhs-forest-history` / `mnhs-split-rock`
  (`mnhs`), 65 events with times. The rest (Cook County winter festivals,
  Icebox Days, Ely Winter Festival...) are annual events their own sources
  usually post closer to the date. MN DNR's state-park calendar is
  robots-disallowed (`mn-dnr-state-parks`, blocked). The route back for both
  is the owner asking for feed access.
- **Long-term archive (2026-12-11):** `archive/` keeps every event ever
  published or queued, with its full record, first/last-seen dates, every
  source and its changes, plus every source's result on every run. It was
  seeded from git history back to 2026-09-02. Read it with `insights.py`. It
  grows about 7 MB a month uncompressed; check the repo size once a year
  (`git count-objects -vH`; GitHub's soft limit is 1 GB). `insights.py
  reliability` listed 41 sources with no event in any run on 2026-12-11.
  Most are summer fairs and sites read only by `posts`. `explore-minnesota`
  was the exception; it's now blocked (below). See `docs/ARCHITECTURE.md`, "Long-term
  archive".
- **Search engines and the newsletter (2026-12-11, owner: "Google not finding
  this is the biggest problem").**
  - Every event has its own page, `/event/<fingerprint>/<slug>`. The Worker
    renders it from the event's shard, with schema.org Event JSON-LD and Open
    Graph tags (`worker/pages.js`).
  - `scraper/seo.py` writes a page per town (`site/events/<town>.html`) and
    `site/data/sitemap.txt`. The Worker serves `/sitemap.xml` and `/robots.txt`.
  - The public page has "Events by email" (sign-ups go to KV `nl:*`, never the
    repo), a "Share this event" link in each pop-up, and "Browse events by
    town" in the footer.
  - **The "Events by email" buttons are hidden (owner, 2026-12-12)** until the
    newsletter launches: one CSS line in `index.html` (`.open-email`). The form,
    `/api/subscribe` and the staff side all still work. Delete that line to launch.
  - `newsletter.html` (staff) builds a region's newsletter (copy as formatted
    text, HTML or plain text) and exports the sign-ups as CSV.
  - Regions: `site/regions.js`. A new area belongs in a region there;
    `test_seo.py` prints any area left out.
  - IndexNow (`scraper/indexnow.py`, a CI step) tells Bing, DuckDuckGo and
    Yahoo about new pages each day. No account; the key file is
    `site/<key>.txt`.
  - Owner to do: verify the site in Google Search Console and submit the
    sitemap (`docs/DEPLOY.md` §14, which also covers moving to a PBS North
    address).
  - The slug rule exists three times: `seo.py`, `pages.js` and the pages. The
    test checks Python against the Worker.
- **Vanished and expected events (2026-12-11, `scraper/vanished.py`).**
  - When a source stops listing an upcoming event, it stays on the calendar
    marked "No longer listed: check before you go", naming the source and the
    last day it was listed. It's never fed back into the archive, highlights,
    tabling, the newsletter, the sitemap or Google's event data.
  - To limit false alarms (backtest on 2026-12-11: 233 raw candidates down
    to about 40), an event counts only if:
    - it starts tomorrow or later;
    - it was listed steadily, on 3+ runs and without gaps;
    - a primary (non-aggregator) source carried it;
    - nothing seen this run matches it, before our filters, with a similar
      title within a day in any area or the same title within 45 days;
    - its source ran fresh;
    - the source didn't lose 30%+ of its upcoming events at once.
  - Expected annual events ("Expected · date not announced yet") come from
    `site/data/expected.json`. They're shown only for series the owner
    confirmed on the Annual events page, or auto-confirmed series whose title
    marks a yearly event. Approximate, Easter-type and already-listed series
    are skipped. Reject a series on the Annual events page to hide it.
- **Data split (2026-12-07):** the calendar loads `events_public.json` and one
  `ev/<xx>.json` shard per opened event, and the Worker reads one shard per
  report (`scraper/views.py`). `events.json` is still the full record and the
  fallback. Every page and the Worker drop back to it when a view is missing.
- **Calendar redesign (2026-12-07):** the public page is a date-grouped list
  (default) plus FullCalendar day-grid Week/Month showing every event; a
  sticky search/filter bar; a Regional highlights slideshow picked by
  `views.pick_highlights` (owner pins/hides in `site/featured.json`). Rollback: tag `pre-redesign` (`docs/DEPLOY.md` §3).
  Rollback steps and the `pre-data-split` tag: `docs/DEPLOY.md` §3. If you add
  a field the calendar grid needs, add it to `views.PUBLIC_FIELDS`.
  Since 2026-12-10, descriptions and addresses are searchable again through
  `search.json`, fetched on the first search. Each event pop-up has "Add to
  calendar": Google and Outlook links, plus an `.ics` file from the Worker
  (`GET /api/ics`).
- **Community search terms (owner, 2026-12-11).** A search for "diversity"
  (diverse, multicultural, inclusion, BIPOC...) also finds Native/Indigenous,
  Black, Latine, Asian and LGBTQI2S+ events. A search for one community
  ("native", "latino", "queer"...) finds that community's events under their
  other names. This is search only: no category, no tag. The term lists live
  in `site/search_terms.js`. Keep them specific ("native" alone would match
  native plants) and add a case to `scraper/tests/test_search_terms.py`.
  Sports matchups don't count, and a typed community word must match a whole
  word ("trans" isn't "transit").
- **Staff login (2026-12-11):** `admin.html` is the login screen for every
  staff page, and `site/staff.js` holds the roles and the shared menu.
  - The admin password (Worker secret, checked by `/api/login`) opens Review &
    sources, Annual events & trends, Tabling and Newsletter.
  - The PBS North team's tabling passphrase opens Tabling and Newsletter. The
    newsletter's sign-up list is admin-only, and the Worker checks that.
  - A staff page opened without a login goes to `admin.html?next=<page>`.
  - The old `recurring.html` passphrase is retired.
  - The tabling passphrase's hash is in `staff.js` (`TEAM_HASH`) **and**
    `worker/index.js` (`TABLING_PASS_HASH`); change both together. The team's
    👍/👎 feedback is accepted with either the team passphrase or the admin
    password.
  - This is casual-view privacy for the tabling and trends pages: their JSON
    (and the repo) are public. The admin API is checked on the server.
- Community reports live in the KV namespace `northland-reports`, bound as
  `REPORTS` in `wrangler.toml` since 2026-10-12 (`docs/DEPLOY.md` §11).
- **Backups:** git history plus a weekly snapshot release (`backup.yml`, last 26
  kept). Restore steps and what isn't backed up: `docs/DEPLOY.md` §12.
- The admin backend uses two Cloudflare secrets, `GITHUB_TOKEN` (a
  fine-grained PAT, "northland-events-admin") and `ADMIN_PASSWORD`, both set
  2026-10-12 (`docs/DEPLOY.md` §9). **The PAT expires 2027-10-01.** Renew it
  in September 2027, or every admin save and the "Rebuild" button stop
  working, and the 03:20 scrape falls back to GitHub's late backup schedule.
