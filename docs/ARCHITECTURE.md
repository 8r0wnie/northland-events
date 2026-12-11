# Architecture

How a daily run turns ~135 active sources into the published calendar, and
every file that pipeline reads or writes. Keep this in sync with
`scraper/main.py` and `.github/workflows/scrape.yml`.

## Pipeline (`python main.py scrape`)

```
sources/sources.yaml (status: active)
  └─ per source: adapters (pinned `platform:` chain "a,b" or the generic chain)
       ├─ keep events in [now − 1 day, now + 200 days]       HORIZON_DAYS
       ├─ coverage: wide → drop events in towns outside the DMA (adapters.base.in_dma)
       ├─ category: school → schools.filter_school (internal days, practices, away games out)
       ├─ category: college → colleges.filter_college (deadlines, recruiting, staff business, elsewhere out)
       ├─ models.is_court_case → court cases dropped, every source (Rule 14)
       ├─ trim_frequent: a title listed 20+ times → next 60 days only
       ├─ NOT_PUBLIC: drop closures, staff-only entries ("NWLS Closed") and placeholders ("DO NOT USE (internal only)"), 12-step meetings and support groups (Al-Anon, AA, NA, SMART Recovery, caregiver groups; Rule 15), and parking rules ("Odd December 27", "Calendar parking regulations"; owner 2026-12-11)
       ├─ non-empty → store in source_cache.json
       ├─ empty     → reuse cached events if ≤ 6 days old     CACHE_MAX_AGE_DAYS
       │              (≤ 10 days for `refresh: local`)        LOCAL_CACHE_MAX_AGE_DAYS
       └─ empty_is_real (the inbox answered with nothing) → drop the cache, carry nothing
  └─ Event.normalize()          models.py   clean text, refine category (all sources)
  └─ collapse_repeats           collapse.py one source's repeated listings → one entry
  └─ group_events + classify    verify.py   fuzzy dedup, tier rules, decisions.csv
  └─ source history + promote   main.py     potential -> source after 5/7 producing runs
  └─ classify_tabling           tabling.py  PBS North tabling flag (title only)
  └─ recurrence                 recurrence.py  archive + annual view (+ owner decisions) + stats
  └─ write site/data/*.json, scraper/output/last_run.json
```

`--only id,id` runs the same scrape and prints a summary, but returns before
writing anything under `site/data/` (it does still update `source_cache.json`).

Robustness: each adapter call is wrapped (`scrape_source`), so an exception
in one adapter falls through to the next and never ends the run. Fetch
errors such as redirect loops, bad schemes and broken HTTP/2 are absorbed in
`fetch._request`. A host that resets HTTP/2 streams is retried over HTTP/1.1
and remembered.

Carried-forward events (a source came back empty, so its cached events are
reused) are cleaned with today's rules before they publish:
- `normalize()` runs again;
- the window, not-public and court-case filters apply;
- for `category: school`, so does `schools.filter_school`, and for
  `category: college`, `colleges.filter_college` (both via
  `main.audience_filter`).

That last one was added on 2026-12-07, after Esko's cached meal menus would
otherwise have come back.

**Relay (`refresh: relay`, owner decision 2026-10-12):** in CI, requests to those
sources' hosts go through the site's Cloudflare Worker (`/api/relay`), both
`fetch._request` and the Playwright page route (`fetch._install_relay_route`).
See `docs/DEPLOY.md` §10. Cached events carry forward 10 days for them.

`refresh-local` (legacy, unused since 2026-10-12) is `--only` for every `refresh: local` source. Those sites 403
GitHub's datacenter IPs. The owner's machine runs it
(`scripts/refresh_local.ps1`) and pushes `source_cache.json`, and the daily CI
run then carries those events forward. That is ordinary access from a home
connection, not IP rotation (Rule 1). In CI (`CI` env var set) those sources
aren't requested at all, only carried forward, so we don't keep knocking on
sites that refuse datacenter IPs.

## Recurring series (project rule)

A weekly walking club expanded over 200 days would bury one-off events, so
**high-frequency series show only their next 60 days**, rolling forward each
run. Two places enforce it:

- `ics` knows the RRULE: DAILY/WEEKLY series stop at `FREQUENT_SERIES_DAYS`
  (60), MONTHLY/YEARLY run the full window, and each series has at most 60
  occurrences.
- `main.trim_frequent` covers every other adapter, including platforms that
  pre-expand recurrence (DPCalendar, Revize, My Calendar, WebCalendar). If one
  source lists a title 20+ times (`FREQUENT_MIN_COUNT`), only occurrences in
  the next 60 days are kept.

Change both together. The recurrence tracker's weekly-meetup guard is
separate (see below).

**A series is never one long block.** Some platforms give a series' whole
span (first class to last class) as start and end, and the calendar drew a
weekly class as a week-long bar (Chair Yoga, Bayfield, 2026-10-12). So:

- Adapters expand the recurrence into dated occurrences. `simpleview` parses
  its recurrence text (daily, weekly or every N weeks on given days, monthly
  on the Nth weekday, monthly on a day) and otherwise uses only the dates the
  site lists.
- `Event.normalize` is the backstop for every adapter. A timed event that
  spans more than 6 days (`SERIES_SPAN`) and whose title or description says
  it repeats (`_SERIES_TEXT`: recurring, weekly, every Monday…) keeps only its
  first occurrence. Genuine multi-day runs (Bentleyville, exhibits, festival
  weeks) don't carry repeat wording and keep their span.

Cases are in `tests/test_series.py`.

## Repeated listings (`collapse.py`)

Some sources list one event many times. On 2026-12-05 Hurley Chamber's
Red Light Rally Poker Run was 23 daily copies, each ending Jan 18, so the
month view drew 23 stacked bars. `collapse_repeats` runs on every event
before cross-source grouping. It only touches listings from **one source
with the same title and city**:

1. **One run.** The copies overlap (a span reaches past a later copy's start)
   and every copy has the same end. The result is one entry, from the first
   start to that end (Red Light Rally, a two-day snocross).
2. **Bogus spans.** The copies overlap but their ends differ. Each multi-day
   copy is trimmed back to its own day. Visit Duluth gave every Glensheen
   tour night a 30-day span, and Babbitt's Friday teen night ran into Saturday.
3. **Same day, several times.** The result is one entry per day: start = the
   earliest, end = the latest, and `times` lists every start ("7:30 AM",
   "11:15 AM"). `index.html` shows "(N times)" on the calendar and the
   list in the detail panel. Exact duplicates (same day, same time) are
   dropped.

Different days with no overlapping span stay separate, so a theater run is
still one entry per date. The collapsed entry keeps the richest copy's
details and its date's fingerprint. `raw` in the run stats is counted
before collapsing, so the trend stays comparable. Tests:
`tests/test_collapse.py`. Scan: `python quality.py` (`stacked`).

## Data files

| file | written by | read by | committed by CI | notes |
|------|-----------|---------|-----------------|-------|
| `sources/sources.yaml` | hand, `srcedit.py`, `triage --write` (both line-level, keep comments) | scraper | no (hand commits) | source of truth for sources |
| `site/data/events.json` | `scrape` | fallback for `index.html`, `tabling.html` and the Worker; `quality.py`, `recurrence` | yes | the full record: rolling window, overwritten each run |
| `site/data/events_public.json` | `scrape` (`views.py`) | `index.html` | yes | compact calendar view: title, times, place (venue, city, state), area, category, source names (no description, link or tabling fields); `highlights`: the slideshow's picks (fingerprint + image) |
| `site/data/search.json` | `scrape` (`views.py`) | `index.html` (on the first search) | yes | `{texts, ev}`: each event's description + address, lowercased, deduplicated; `ev` maps fingerprint → index in `texts`. `events_public.json` names it in `search` |
| `site/data/ev/<xx>.json` | `scrape` (`views.py`) | `index.html` (on click), Worker (`findEvent`) | yes | 256 shards of full event records, keyed by the fingerprint's first 2 hex characters; all 256 rewritten each run |
| `site/data/tabling.json` | `scrape` (`views.py`) | `tabling.html` | yes | full records of the tabling candidates only |
| `site/data/highlights_seen.json` | `scrape` (`views.py`) | `scrape` (next run) | yes | Regional highlights rotation memory: normalized title → last day shown, kept 14 days. Deleting it only resets the rotation |
| `site/data/review_queue.json` | `scrape` | `review.html` | yes | pending low-trust items |
| `moderation/decisions.csv` | admin page (Worker API), owner only | `verify.py` | no (Worker commits) | `key,decision,title,date,source,note,decided_at` |
| `moderation/annual_decisions.csv` | admin page (Worker API), owner only | `recurrence.py` | no (Worker commits) | `key,decision(confirm/reject),title,decided_at` |
| `site/data/sources.json` | `scrape` | `admin.html` | yes | every registry entry + tier + last 7 runs |
| `moderation/corrections.csv` | admin page (Worker API), owner only | `feedback.py` | no (Worker commits) | resolved community reports, one row per field (see below) |
| `moderation/category_rules.csv` | admin page (Worker API), owner only | `feedback.py` | no (Worker commits) | `key,decision(off),decided_at`: learned rules the owner switched off |
| `site/data/category_learning.json` | `scrape` (`feedback.build_learning`) | `admin.html` | yes | learned rules, near-misses, most common mistakes; regenerated |
| KV `REPORTS` (Cloudflare) | `POST /api/report` | `admin.html` via `/api/reports` | never in git | open reports `open:<id>`; resolved `done:<id>` expire after 180 days |
| KV `REPORTS`, `sub:*` keys | `POST /api/submit` (`index.html`, "Don't see your event?"), `POST /api/inbound` and the Worker's `email()` handler (emailed press releases, `kind: "email"`) | `admin.html` via `/api/submissions`; the scrape via `GET /api/inbox/feed` (`community-inbox` source, adapter `inbox`) | never in git | `sub:open:<id>`; filed (`added` / `declined`) `sub:done:<id>` expire after 365 days. The scrape turns open and `added` items into review-queue events (tier *potential*); `declined` ones drop out. The feed has no names or addresses (`docs/DEPLOY.md` §5, §13) |
| KV `REPORTS`, `nl:*` keys | `POST /api/subscribe` / `/api/unsubscribe` (`index.html`, "Events by email") | `newsletter.html` via `GET /api/subscribers` (admin) | never in git, not in backups | one key per address, `nl:<sha256(lowercased address)>`; address, regions and dates in the key's metadata. The owner exports a CSV into the newsletter software (`docs/DEPLOY.md` §14) |
| `site/events/<town>.html`, `site/events/index.html` | `scrape` (`seo.py`) | search engines, people (`/events/<town>`) | yes | one plain HTML page per town with events in the next 60 days; regenerated, pages for towns with nothing coming up are removed |
| `site/data/expected.json` | `scrape` (`vanished.build_expected`) | `index.html` ("Expected" entries) | yes | annual series predicted in the window that nothing lists yet: key, title (year and edition number removed), date, rule, years, area, state, category, last_url |
| `site/data/sitemap.txt` | `scrape` (`seo.py`) | Worker → `/sitemap.xml` | yes | one site path per line: the calendar, town pages, every upcoming event page |
| KV `REPORTS`, `tfb:*` keys | `POST /api/tabling-feedback` (`tabling.html`) | `admin.html` via `/api/tabling-feedback` | never in git | team ratings of tabling picks: `tfb:open:<id>`; marked read `tfb:read:<id>` kept for good (no expiry, since 2026-12-11): the training data for the tabling ranking |
| `scraper/output/source_history.json` | `scrape` | `scrape` (auto-promotion) | yes | per source, last 14 runs: events, queued, carried. The full run log is `archive/source_runs/` |
| `archive/events/<YYYY-MM>.jsonl` | `scrape` (`archive.record_events`) | `insights.py` | yes | **never trimmed**: every event ever published or queued, one line each, with first/last seen and changes ("Long-term archive" below) |
| `archive/source_runs/<YYYY>.csv` | `scrape` (`archive.record_source_runs`) | `insights.py` | yes | **never trimmed**: one row per source per full run |
| `site/data/decisions.csv` | `scrape` (copy of the above) | `review.html` | yes | read-only published copy |
| `site/data/event_history.json` | `recurrence.update_history`, `add_backfill` | `recurrence` | yes | **never trimmed**, the only long-term memory |
| `site/data/recurring_events.json` | `recurrence.build_recurring_view` | `recurring.html` | yes | `confirmed` / `likely` / `watch` series, regenerated |
| `site/data/scrape_stats_history.json` | `recurrence.append_stats_snapshot` | `recurring.html` | yes | one row per day, **never trimmed** (the 730-day cap was lifted 2026-12-11) |
| `scraper/output/source_cache.json` | `scrape`, `refresh-local` (owner's machine) | `scrape` | yes | last-good events per source; how `refresh: local` sources reach CI |
| `scraper/output/last_run.json` | `scrape` | humans / health check | yes | counts + per-source detail (a 0-event source lists each adapter's failure reason) |

If you add a file CI should keep, add it to the `git add` line in
`.github/workflows/scrape.yml` — otherwise it's lost after every run.

## Event schema (`events.json` → `events[]`)

From `models.Event.to_dict()` plus fields added downstream:

| field | meaning |
|-------|---------|
| `source_id` | primary source id |
| `title`, `description` | cleaned text |
| `start`, `end` | ISO local (America/Chicago) datetimes, no offset |
| `all_day` | bool |
| `venue`, `address`, `city`, `state` (MN/WI/MI), `area` | `area` is the filter label, inherited from the source unless the adapter overrides |
| `url`, `image`, `price` | `price` is free-form |
| `category` | one of `community`, `sports-rec`, `arts`, `family`, `food-drink`, `music`, `holiday`, `education`, `other` |
| `scraped_at` | UTC ISO timestamp |
| `fingerprint` | sha1 of normalized title + start date + city, 16 hex chars |
| `verification` | `multi-source`, `trusted-single`, or `reviewed` |
| `sources`, `source_count` | `[{name,url}]` of every source in the merged group |
| `tabling`, `tabling_reasons` | PBS North tabling candidate + event-type tags. Only `tabling.html` uses these |
| `tabling_evidence`, `tabling_quote` | only on candidates: `signup` / `vendors` / `type`, and the sentence that showed it |
| `tabling_fit`, `tabling_initiatives`, `tabling_why`, `tabling_priority`, `tabling_summary` | only on candidates: mission fit 0-10, the core initiatives it hits, the scoring lines with points, `top` / `good` / `possible`, and a plain-English paragraph explaining the rank |
| `inferred` | `true` when the `posts` adapter read the event out of prose; drives review (below) |
| `times` | start times ("7:30 AM", …) when one source listed the event several times that day; empty otherwise (`collapse.py`). Also in `review_queue.json` |
| `corrected` | `true` when an owner-approved community correction changed the event |
| `vanished`, `last_listed` | `true` when the event's source stopped listing it before its date (`vanished.py`); the calendar shows it with a "No longer listed" notice. `last_listed` = the last day a source listed it. Vanished events come from `archive/`, not a source, and are never written back to it |

Top level: `generated`, `count`, `areas`, `categories`, `events`.

## Community reports and category learning (`feedback.py`)

1. A visitor uses **Report a problem** on an event. `POST /api/report`
   checks the event's `fingerprint` is published and stores the report, with
   a snapshot of the event, in KV (`docs/DEPLOY.md` §11).
2. On `/admin` → Reports, reports are grouped by event and problem. The
   owner chooses **Apply fix** (a prefilled, editable fix), **Can't verify**,
   or **Reject** (the calendar was right). The Worker commits one row per
   field to `moderation/corrections.csv`, with `key` = `<report id>:<field>`.
   - Fields: `category`, `when`, `venue`, `city`, `state`, `title`, `url`,
     `hide`.
   - `when` is `2026-10-14T10:00/2026-10-14T11:00`. A bare date means all
     day, and `date/date` is a multi-day all-day event.
3. Every scrape: `load_corrections` collects the `apply` rows by fingerprint,
   and `apply_corrections` changes the published dict. `hide` drops the
   event, and `corrected: true` marks it. The fingerprint is kept, so the fix
   sticks until the source changes the event's title, day or city. Undo on
   `/admin` deletes the row.
4. **Learning.** `build_learning` treats each applied category fix as a
   mistake (`was` → `value`), counted once per event, and each rejected
   category report as a confirmation.
   - Features are the title's words (minus stopwords) and `source:<id>`.
   - A rule `<feature>: <from> → <to>` switches on when at least
     `LEARN_MIN_SUPPORT` (3) events agree and at least 75% of the evidence
     for that feature and category points the same way.
   - `apply_learned` runs on every merged event before the owner's own
     fixes. It only changes events currently in `from`, and the strongest
     rule wins.
   - The owner can switch a rule off (`category_rules.csv`).
   - `site/data/category_learning.json` feeds the admin panel: rules (with
     how many events each changed), near-misses, the most common mistakes,
     and mistakes by source.

Learning only uses owner verdicts, never raw reports, so a flood of bad
reports can't retrain the categorizer. Cases are in `tests/test_feedback.py`.

## Description cleanup (`models.clean_description`)

Every adapter's description goes through it, from `Event.normalize`, so the
fix lives in one place:
- URL-encoded text (`The%20RBC%20…`) is decoded. That needs 3+ `%XX`
  sequences and almost no spaces, so "50% off" stays as it is.
- HTML becomes text with `<style>`/`<script>` *contents* dropped. Reif
  Center's page builder embeds CSS in the description, and stripping tags
  alone used to keep it.
- Leftover CSS rule blobs and entities are removed.
- Page boilerplate *labels* are removed: SPONSORED BY, KNOW BEFORE YOU GO,
  TICKETS, Read More, Add to Calendar, "See the flyer below", and similar.
  Lowercase forms only count with an arrow or at the very end, so sentences
  like "buy tickets at the door" or "sponsored by the League of Women Voters"
  stay.
- A clear copy of the title at the start is dropped ("Title - …", "Title:
  …", "Title Title is …").
- Text ends at a sentence break, or a word break plus "…", within `DESC_MAX`
  (1200). The queue's short form uses `truncate_desc(…, 600)`.

Cases are in `tests/test_descriptions.py`. Add one whenever a new kind of
junk shows up. On the 2026-10-12 data, CSS dropped from 19 events to 0,
leftover HTML from 57 to 0, mid-word endings from 569 to 0, and boilerplate
from 71 to 16. The remaining 16 are real "sponsored by …" sentences.

## Categorization (`models.py`)

Adapters set a category when the platform gives one; `Event.normalize`
then checks it against the event's own words for **every** source with
`refine_category` (since 2026-12-07). Add keywords to `_CATEGORY_RULES`, not
to adapters.

- **Scoring, not first hit** (`category_scores`):
  - Every category collects evidence. A keyword in the title is worth 3
    (+0.75 for each further title keyword of that category). In the
    description, the first 600 characters count, 1 per keyword, capped at
    2. In the venue it's worth 1, but never for education, community,
    holiday or family ("Golf Course", "Community Center").
  - What an event *is* beats its theme or the catch-all: holiday evidence
    counts ×0.75 and community ×0.7. So a Halloween band show is music, a
    Christmas market is holiday, and a Santa 5K is sports-rec.
  - In "Act @ Venue" / "Act at the Venue" / "Act plays The Venue" titles, the
    part after @ counts as the venue. A named act (no category word) at a
    bar, lounge, brewery, taproom or club is live music (owner corrections
    2026-10-12).
  - Music emoji in a title count as music.
  - "musical" is theater (arts). Bingo, trivia and game night are
    community. Ties fall to list order.
- **When a category is replaced** (`refine_category`):
  - `other` gives way to any evidence.
  - `community` and `holiday` give way to title evidence or a description
    that says it more than once. Holiday only gives way to something more
    specific than community.
  - Any other site category is kept unless the title has no word for it
    and clearly names another (a brewery tagging everything food-drink:
    "Monday Music @ Voyageur Brewing" → music).
- Owner-learned rules (`feedback.py`) still apply after this.
- Cases: `tests/test_categories.py`.

## Verification & review queue (`verify.py`)

- **Same event:** rapidfuzz `token_set_ratio` ≥ 78 on normalized titles
  (`TITLE_RATIO`), start dates within ±1 day, and venues not clearly different
  (venue ratio ≥ 45 when both are present).
  - The ±1 day slack is only for two *different* sources disagreeing.
  - One source listing the same title at a different start is a separate
    performance and is never merged (`MergedEvent.listings`). Only an exact
    repeat (same source, same start) merges.
  - Until 2026-10-12 consecutive nights were merged, which swallowed ~600
    listings: daily open gym, Fri/Sat hockey series, theater runs.
  - A merged event fills its blanks from the others, including an end it
    lacks. If that borrowed end spans days and one of the group's sources
    lists the same title again inside it, the end is cut back to the first
    day (`_trim_borrowed_spans`). Without that, Visit Duluth's Grandma's
    Marathon on Jun 17 and Jun 18 drew Mesabi's Jun 17-18 bar over the
    second copy (2026-12-07).
- **Tier** (`registry.Source.effective_tier`, set from the admin page):
  - **trusted**: its own structured events publish on their own.
  - **source**: needs a second, independent website (or your approval).
  - **potential**: every event goes to review, and it never counts as a
    witness.
  Without an explicit `tier:`, the legacy rule applies: `trust:` if set, else
  `source` for `category: social`/`aggregator`, and `trusted` for the rest.
- **Auto-promotion** (`main.promote_sources`): a potential source with
  `autopromote: yes` (every source added from the admin page) becomes a
  *source* once it has produced events on 5 of its last 7 runs (runs where
  events were only carried forward don't count). A manual tier change on the
  admin page clears `autopromote`, so your choice is never overridden.
- **Inferred events:** the `posts` adapter sets `inferred: true` on events it
  read out of prose. A source vouches only for what it published as
  structured data, so `MergedEvent.inferred_sources` tracks sources whose
  only contribution to a cluster was inferred.
- **Confirmed (published):** a trusted source whose contribution was not
  inferred, an **opted-in prose source** (below), or 2+ distinct *websites*
  among trusted/source tiers. Two registry entries on one domain,
  such as a fair page and a festival page on hurleywi.com, count as one
  witness (`verify._site`).
- **Held:** everything else, with a reason shown on the admin page: "potential
  source", "read from page text", or "single source, not yet corroborated". Written to `review_queue.json` and a blank row added to
  `moderation/decisions.csv`, keyed by fingerprint.
- **Prose opt-in (owner decision 2026-12-05, Rule 11 exception).** The owner
  can set a `posts` source to "Text-read: publish" on `/admin`
  (`inferred_ok: "yes"` in `sources.yaml`). Its text-read events then publish
  alone, but only if the source isn't *potential* and the event passes
  `verify.inferred_quality_ok`: a capitalized title of 4–80 characters and at
  most 12 words that doesn't read like a sentence (no is/are/will/returns
  to/it's/you…), a town, and a description of 20+ characters. Everything else
  still queues. `last_run.json` → `verification.text_only` counts published
  events that rest on page text alone.
- `decision=approve` → published with `verification: "reviewed"`;
  `reject` → dropped permanently; blank → stays queued.

Decisions are made on `/admin` (see `docs/DEPLOY.md` §9 and
`moderation/README.md`). The queue file carries every contributing source and
the reason.

## Recurrence & trends (`recurrence.py`)

`events.json` forgets everything outside its window. Each run, every published
event is filed into `event_history.json` under a **series key** (normalized
title with years stripped, plus area). Occurrences whose dates fall within 21
days of each other count as one edition.

- **Confirmed annual:** seen in 2+ editions spaced 300–400 days apart. Weekly
  or monthly meetups can't qualify regardless of title.
- **Likely annual:** a single edition whose title says so ("45th Annual…").
- `recurring_events.json` is the UI-ready view: `confirmed`, `likely`,
  `rejected`, and `watch`. Each row carries `predicted_next`,
  `predicted_rule` ("2nd Saturday of October") and `evidence` (the
  `origin`s behind its years).
- **Predictions** (`recurrence.predict`) keep the weekday by default: the
  nth (or last) weekday of the month, using a rule every exact year agrees
  with. A fixed calendar date is used for an event on a fixed-date holiday
  (July 4, Dec 25, ...), or when two exact
  years fell on the same month/day. The result rolls forward to the first
  date on or after today. Approximate years are used only when there are no
  exact ones, and then the rule reads "around …".
- **Watch list** (`watch`): confirmed or likely series predicted within 45
  days whose series key matches nothing published or queued this run. It's
  shown on `recurring.html` as "Expected soon, not listed yet". Titles
  that are closures or cancellations ("City Hall Closed") never make any
  annual list. That usually
  means a source we lack, or a listing that hasn't gone up yet.
- **Backfill** (`main.py backfill`, `backfill.py`). The archive only starts
  in September 2026, so this looks back `--years` (default 2) calendar years:
  - Every active `tribe` source answers the same REST query for past dates,
    giving exact dates (`origin: backfill-tribe`).
  - News archives in `backfill.NEWS_SEARCH` are searched for each confirmed
    or likely series. **The list is empty**: FOX21's robots.txt disallows its
    whole site (`docs/SOURCES.md`). A headline carrying the whole series name (plus its town unless
    the name already says it) adds that year, dated by the story
    (`origin: backfill-news`, `approx: true`). Searches are 6 s apart, and
    the first refused search ends the pass for that run (Rule 1). WDIO and
    Northern News Now have no usable public archive search.
  - It only fills years a series lacks and only adds to the archive (Rule 5),
    via `recurrence.add_backfill`. A past year with two or more separate
    editions marks the series `too_frequent`, the same as a live snapshot.
  - Run it in CI: Actions → Scrape events → Run workflow → tick "backfill".
    That run does the backfill *instead of* the scrape: together they ran
    past the 90-minute limit on 2026-12-06. It also rebuilds
    `recurring_events.json`, with the watch list's "already listed" set taken
    from `events.json` and `review_queue.json` on disk. The normal commit step
    commits both.
    The daily schedule and the admin "Rebuild now" never backfill.
- Occurrence fields: `date`, `title`, `source_count`, `url`, and for backfill
  `origin` and `approx`. Scraped occurrences have no `origin` and count as
  `scrape`.
- `scrape_stats_history.json` holds one daily snapshot (raw, merged,
  published, queued, active sources, category mix; since 2026-12-11 also
  `areas`, `verification`, `multi_source` and `new_events`) for the trend
  charts. Never trimmed.

The long comment block in `recurrence.py` is the authoritative description of
the clustering logic — update it with any change.

## Long-term archive (`archive.py`, since 2026-12-11)

`events.json` forgets an event once it leaves the window, and
`event_history.json` keeps only one date per series per year. `archive/` keeps
the rest, so the data can be studied later. It only grows (Rule 5), and only a
full `scrape` writes it (Rule 6).

- **Event ledger**, `archive/events/<YYYY-MM>.jsonl`, filed by start month.
  - One line per fingerprint, sorted by start, so a day's diff is small.
  - Each line holds the latest full listing (title, times, place, category,
    price, link, image, description, verification, tabling flags; `reason`
    for queued items).
  - It also records what we saw over time:
    - `first_seen` and `last_seen`: Central dates. The lead time is
      `start − first_seen`.
    - `days_seen`.
    - `status`: `published` or `queued`, plus `ever_published`.
    - `source_ids` and `sources`: every source that ever carried the event.
      Published events name their sources only, so ids come from the
      registry's names.
    - `changes`: start, end, venue, category and status edits, the last 20.
  - A new date or title gives a new fingerprint, so an event that moved
    leaves its old line behind with `last_seen` before its start. That's how
    withdrawn or re-dated events show up.
- **Source run log**, `archive/source_runs/<YYYY>.csv`: `date, source,
  events, queued, carried, detail`. A same-day re-run replaces that day.
- **Seeded** on 2026-12-11 from every committed `events.json`,
  `review_queue.json` and `last_run.json` back to 2026-09-02
  (`python archive.py --seed-from-git`, one-off; it refuses to run over an
  existing ledger). Queued counts per source before that date are 0, and an
  event already listed on 2026-09-02 has no real lead time.
- **Size:** about 7 MB of JSONL a month (about 1.5 MB gzipped, which is
  roughly how git stores it).
- **`python insights.py [section] [--since YYYY-MM-DD]`** reads it. It
  reports:
  - `lead`: lead time by category.
  - `withdrawn`: events that vanished before their date, by source.
  - `sources`: events per source and how many no other source had.
  - `areas`: area × month.
  - `reliability`: per source, the share of fresh non-empty runs, plus every
    source that has never produced.

## School calendars (`schools.py`)

Owner decision 2026-12-06 (CLAUDE.md Rule 13). For `category: school`
sources, `filter_school(events, area)` runs right after the window filter:

- **Dropped:** internal days (`INTERNAL`: no school, breaks, early release,
  in-service, end of quarter, report cards, conferences, testing, pictures,
  practices, rehearsals, cancellations, trips, "Unnamed Event", and daily
  meal menus such as Esko's "Breakfast: … Lunch: …" (owner, 2026-12-07);
  community meals like "Family Breakfast" stay). Also
  meetings that aren't public: a "meeting" stays only with board, committee,
  budget, Truth in Taxation, policy, finance or personnel in the title.
- **Athletics** (`SPORT` word, or "A vs B"): a sub-varsity level (JV, MS,
  "(Middle School)", "3rd Gr GBB", "[JV]") drops the game unless the entry
  also lists varsity ("JH 5:45/JV 5:45/V 7:15"). Then only home games stay:
  - "(Home)" / "(Away)" (SharpSchool feeds); "vs Mellen @ Home" (Finalsite).
  - "@ Ely" means away; "@ 6:30pm" is a time.
  - Co-op teams count as the school's own: "Hibbing/Chisholm vs Wayzata" is
    a Chisholm away game.
  - rSchoolToday's "A vs B" is AWAY vs HOME. The calendar's own team is
    its town when that's a team name, else the team in most titles. A
    LOCATION naming the own school decides it.
  - A LOCATION at another school, or another host's tournament / invite /
    triangular, means away.
  - A synced copy with no opponent ("Basketball: Boys Varsity Game") goes
    when a named game is on the same day (Mellen).
- Non-sport entries "@ <place>" (held elsewhere) are dropped.

For Bound sources (`platform: bound`) the adapter has already kept only home
varsity games from structured data, so `filter_school(..., home_known=True)`
skips the title-based home/away guess.

Tests: `tests/test_schools.py` (real titles from the 2026-12-06 feeds).

## College calendars (`colleges.py`)

Added 2026-12-08. Campus calendars mix community events with student
deadlines, admissions recruiting and staff business. Two layers keep only
the public part:

1. **At the feed**, where the calendar tags its audience, the source asks
   for the public events only:
   - UMD: the LiveWhale category feed `/live/ical/events/category/Open%20to%20the%20Public`.
   - UW-Superior: the Tribe query `?categories=open-to-the-public&exclude=athletic-event`.
     Athletics are excluded there because `uws-yellowjackets` already has them, home games only.
   - Lake Superior College: the `lsc` adapter keeps the "Community" audience.
   - St. Scholastica: the `ics` adapter drops events whose Trumba field
     "Is this event open to the public?" says No.
2. **`filter_college`** runs for every `category: college` source, right
   after the window filter. It is also applied to carried-forward cache
   events and to `backfill`. It drops:
   - **Academic dates:** classes begin/end, last day to add/drop/withdraw,
     registration, breaks, exams, campus closed.
   - **Recruiting:** info sessions, virtual or campus open houses, campus
     visits and tours, transfer-centre and employer visits, PSEO /
     concurrent-enrollment nights.
   - **Internal:** meetings, senates, training, room reservations, pinning
     ceremonies, commencement, appreciation days, study sessions.
   - **Elsewhere:** anything whose text names another US state (", FL",
     "Kansas") or a venue abroad.
   - Cancelled entries.

   A game ("… vs …") keeps its promo-night title ("Staff & Faculty
   Appreciation"). Games drop only when cancelled, elsewhere, or a "trip"
   or "vs. TBA" placeholder.

Athletics come from `sidearm` (UMD, UWS, St. Scholastica) and `presto` (the
five Minnesota North campuses and Gogebic). Both keep home games only
(`docs/ADAPTERS.md`). Tests: `tests/test_colleges.py`.

## Tabling (`tabling.py`)

Scope set by PBS North: fairs/festivals/community celebrations,
expos/health fairs/resource days, parades/large public gatherings. Farmers
markets are excluded on purpose. It only annotates events. It never filters
or changes the public calendar. `main.py` calls `tabling.assess` for every
published event, and only candidates get the full set of fields. Ranking
added 2026-12-07 (owner request):

1. **Candidate.** One of these:
   - The *title* names a fair, festival, expo or show, a community
     celebration (powwow, carnival, Juneteenth) or a parade. The title is
     what counts, because descriptions mention "Bayfront Festival Park" in
     passing.
   - The *description* says vendors, exhibitors or booths are part of the
     event. This never applies to school-calendar sources.

   Never candidates:
   - school music festivals (WSMA, choir festivals, and band or jazz
     festivals when a school runs them)
   - book fairs
   - touring film screenings (Banff)
   - worship services and meetings
   - "Observed" holiday markers
2. **Evidence** (`tabling_evidence`):
   - `signup`: the listing invites vendors ("if you are a vendor… contact
     us", "vendor applications").
   - `vendors`: the listing says vendors or booths are there ("20+ vendors").
   - `type`: only the event type suggests tables.

   Only the organizer can confirm. `tabling_quote` keeps the sentence, so the
   owner can check it.
3. **Mission fit** (`tabling_fit`, 0-10):
   - Scores the four core initiatives ("Kids & young people", "Curious
     adults", "Community partnerships", "Technology"). A title word counts 2,
     a description word 1, capped at 3 per initiative. Only the first 800
     characters of the description are read.
   - Community gatherings, and partner-type expos (health, resource, career),
     start at 2 for partnerships.
   - Reach adds up to 2: annual, free, all ages, "40+ vendors".
   - Alcohol-centred, 21+, B2B and wedding shows subtract 3.
   - `tabling_why` lists each scoring line with its points and the words
     behind it ("Kids & young people +3: kids, family", "Weaker fit −3: beer").
4. **Priority** (`tabling_priority`):
   - `top`: fit 7+, or fit 5+ with sign-up or vendor evidence.
   - `good`: fit plus evidence weight (sign-up 3, vendors 2) is 4 or more.
   - `possible`: everything else.
5. **Explanation** (`tabling_summary`, since 2026-12-07, for the PBS North
   team): one plain-English paragraph per event built by `tabling.summary`.
   It gives the rank, the fit in words, the evidence, and what would move it
   up a tier.

**Team feedback.** `tabling.html` has 👍 / 👎 on every card, with a short
list of reasons and an optional "why" sentence. It posts to `POST /api/tabling-feedback`, which
checks the page's passphrase and stores the rating in KV `REPORTS` as
`tfb:open:<id>`, with a snapshot of the rank the person saw. The owner reads
it on `/admin` → Reports → "PBS North tabling feedback". Nothing is committed
and nothing changes automatically. The feedback is for retuning the word lists.

Tests: `tests/test_tabling.py`. To see the ranking of current data, compare
it with `tabling.html` ("Best match first").

## Site (`site/`, static, no build)

| page | audience | data | gate |
|------|----------|------|------|
| `index.html` | public | `events_public.json`, one `ev/<xx>.json` per opened event, `search.json` on the first search (fallback `events.json`) | none — own date-grouped list (default) with a Regional highlights slideshow + FullCalendar 6.1.15 day grids for Week/Month (jsDelivr, loaded on first click), sticky search + area + category bar (search expands community terms through `search_terms.js`: "diversity" also finds Native, Black, Latine, Asian and LGBTQI2S+ events); each event's pop-up has **Add to calendar** (Google and Outlook links built in the page; Apple/other gets an `.ics` from `GET /api/ics`) |
| `admin.html` | owner (+ staff login screen) | `review_queue.json`, `recurring_events.json`, `sources.json` + `/api/*` | server-side password (Worker secret); reached from the calendar's **Staff login** link |
| `review.html` | — | redirect to `admin` | — |
| `tabling.html` | owner + PBS North team | `tabling.json` (fallback `events.json`) | staff login (admin or team passphrase), `noindex` |
| `recurring.html` | owner | `recurring_events.json`, `scrape_stats_history.json` | staff login (admin), `noindex` |
| `newsletter.html` | owner + PBS North team | `events_public.json`, shards for the picked events; sign-ups via `GET /api/subscribers` | staff login (admin or team); the sign-up list is admin-only (checked by the Worker), `noindex` |
| `/event/<fp>/<slug>` | public, search engines | the event's shard (Worker, `worker/pages.js`) | none |
| `events/<town>.html`, `events/index.html` | public, search engines | written by `seo.py` | none |

**Search engines (2026-12-11).** The calendar is a JavaScript app inside a
Google Sites frame, so search engines saw no events. Three things fix that:
- Event pages. `GET /event/<fingerprint>/<slug>` is rendered by the Worker
  from the event's shard. It's plain HTML with schema.org `Event` JSON-LD
  (start/end with the Central offset, place, image, free offers) and Open
  Graph tags for link previews. A wrong or missing slug gets a 301 to the
  canonical address; a past or unknown event gets a `noindex` 404. About 8,000
  static files would come too close to the 20,000-asset free limit, so these
  aren't files.
- Town pages, written by `seo.py` each scrape.
- `/sitemap.xml` (from `data/sitemap.txt`, with the request's origin) and
  `/robots.txt` (which keeps out `/api/` and the staff pages).

`index.html` links to the town pages ("Browse events by town"), and each
pop-up has "Share this event". The daily scrape tells Bing, DuckDuckGo and
Yahoo about new pages through IndexNow (`scraper/indexnow.py`; key file
`site/<key>.txt`). Google reads the sitemap through Search Console
(`docs/DEPLOY.md` §14). The slug rule (`seo.slug`, `pages.js slug`,
`pageSlug` in the pages) must stay the same; `test_seo.py` checks it.

**Vanished and expected events (2026-12-11, `vanished.py`).**
- `main.py` collects every raw listing's title and date before any filter
  (`seen_keys`). After verification it reads the archive ledger (before
  recording today) and runs `find_vanished`; the rules are in that module's
  docstring. The vanished events join the published ones only in
  `events.json` and the views. The archive, `event_history`, stats and
  `last_run.published` count published events only; `last_run.vanished` and
  the stats' `vanished` count the rest.
- The calendar shows a "No longer listed: check before you go" badge and a
  notice naming the source and date, with no "Add to calendar". The event's
  page shows the notice, has `noindex` and no JSON-LD, and stays out of the
  sitemap, town pages, highlights, tabling and the newsletter builder.
- `build_expected` writes `expected.json`. `index.html` adds those as
  "Expected" entries (dashed in Week/Month), and their pop-up explains the
  estimate and links last year's listing.

**Newsletter (2026-12-11).**
- `newsletter.html` picks events for a region (`site/regions.js`, ten regions
  over the areas) and a date range.
  - "Pick for me" ranks by how many sites list the event, highlights, start
    time and category; it skips meetings and daily repeats, and spreads picks
    across categories and towns.
  - Starred events show large, with their picture.
- Output is email-safe HTML (tables, inline styles): copy it as formatted text
  or as HTML code, copy plain text, or download it. Links go to the event
  pages with `utm_source=newsletter`.
- Sign-ups come from "Events by email" on the calendar (`/api/subscribe`) and
  are exported as CSV for the newsletter software, which sends the emails.


**Staff login (2026-12-11).** `site/staff.js` gives the staff pages one
login (on `admin.html`), a shared menu and logout. The admin password, checked
by the Worker's `/api/login`, opens all of them. The tabling team's passphrase
(a client-side SHA-256, `TEAM_HASH`) opens `tabling.html` and `newsletter.html`. A page opened
without a login goes to `admin.html?next=<page>`. Logins last for the
browser tab (`sessionStorage`). The tabling and trends pages keep casual
viewers out, not determined ones: their JSON files are public. Passphrases
and how to change them: `docs/DEPLOY.md` §6, §9.

**Look (owner decision 2026-10-12).** The site is meant to live on the PBS
North website, so every page follows the PBS style guide's colours and type,
with no PBS logo or name. `site/theme.css` holds all of it:

- The palette tokens: PBS Blue `#2638C4`, Navy `#0A145A` (header band),
  Medium Blue `#0F1E8C`, and the sparing accents teal, yellow (focus ring)
  and coral.
- The light and dark values, and FullCalendar's button and today colours.
- The font stack. PBS Sans is licensed, so it's listed first (used if
  installed) and Inter from Google Fonts stands in.

Pages link `theme.css` and keep only layout CSS, using `var(--…)` tokens and
never hard-coded colours. The exception is the calendar's category colours
(`CAT_COLORS` in `index.html`). Since 2026-12-07 every category has its own
colour, from Paul Tol's colour-blind-safe rainbow. They run red to violet
in alphabetical order of the labels:

| category | colour | hex |
|----------|--------|-----|
| Arts & Theater | red | #DC050C |
| Classes & Talks | orange | #E8601C |
| Community | amber | #F6C141 |
| Family | yellow | #F7F056 |
| Food & Drink | green | #4EB265 |
| Holiday | light blue | #7BAFDE |
| Music | blue | #1965B0 |
| Other | purple | #882E72 |
| Sports & Rec | violet | #D1BBD7 |

- Text on each colour is white or black, chosen for at least 4.5:1 contrast.
- Swatches have a thin outline so yellow and violet show on white.
- The category name always appears next to its colour.
- The legend and the category menu list categories alphabetically.

**Public calendar layout (redesign 2026-12-07, rollback tag `pre-redesign`).**
- Always light (white page, navy titles, blue controls), whatever the
  visitor's dark-mode setting, because it sits inside white host pages.
  `html:root` in `index.html` overrides `theme.css`'s dark values.
- Masthead: navy band with soft hill shapes. An approved photo can go behind
  it: put it in `site/img/` and set `--mast-photo` in `index.html`. No logo
  (Rule 3); the host page (Google Sites, later PBS North) supplies its own header.
- **List** (default) is "Upcoming events" from today in America/Chicago,
  grouped by day. Dates are read from the wall-time strings as text, never
  through the browser's time zone. A run that started earlier shows once,
  on the first day in view, as "Ongoing · through …". An all-day end at
  midnight is iCal's exclusive end, so the day before is the last day. A
  late show ending before 5 AM stays on its start day. Single-day all-day
  events say "Time not listed". Days with more than 25 events show 20, then
  "Show all N". The list renders about 60 events at a time ("Show more").
- **Today / This weekend / Choose dates** set the list's range. This
  weekend is Friday to Sunday, or the days left if it's already the weekend.
  A date button is shown as selected only while the list is using it. In
  Week or Month none is, and pressing one switches back to the list.
- **Week / Month** are FullCalendar day grids (`dayGridWeek`,
  `dayGridMonth`), loaded the first time they're opened. Owner,
  2026-12-07:
  - Every event shows with its whole title, with no "+ more" links. The
    filters narrow them down.
  - There's no hour-by-hour grid.
  - On phones Week is `listWeek`, because seven columns are too narrow for
    titles.

  The calendar is given only the dates on screen (`calSource`), and refetches
  only when the filters change. That takes about 0.3 s for Week and 1 s for
  Month on a desktop.
- **Filters always visible:** search, area, category and the colour key of
  categories (clicking one filters to it) sit in a sticky bar at the top.
  This holds at every width, in every view and date range. On phones the
  key is one row that scrolls sideways. Phones get a
  second "Don't see your event?" link below the controls, since the bar has
  no room for it. The bar's height is published as `--stick`, so the
  list's date blocks, the slideshow and FullCalendar's sticky header sit
  below it. Search, area and category carry across all three views. An empty
  result anywhere shows "Clear search and filters".
  - **Short windows (under 600 px tall):** the bar isn't pinned there
    (`--stick` is 0) and the banner shrinks. One example is a phone held
    upright inside the Google Sites embed, which shrinks to about 300 px
    tall; pinned, the bar left no room for events.
  - **Tall frames:** an embed taller than the screen (Google Sites, sized
    tall so phones get room) makes the frame the "window". There, pop-ups
    (`showNear`) open beside the tapped event instead of centring in the
    whole frame, where they could land off-screen.
  - **No link to the workers.dev address:** the page never links to it, so
    visitors only ever see the Google Sites address (owner, 2026-12-07).
    The "Open the full calendar" link was tried and then removed.
- **Regional highlights** (slideshow, List view only):
  - **Picks:** up to 6 events, chosen by the scrape (`views.pick_highlights`)
    and written as `highlights` in `events_public.json`. They're neutral by
    rule, so no business is favoured (Rule 3):
    - happening in the next 14 days (Central time);
    - an `https` image from the event's own posting;
    - not inferred, not "other", and no meeting, board, council, hearing or
      cancelled-style titles;
    - ranked by how many independent sites list it, then by browsable
      category, then whether it has a description, then how soon it is;
    - at most one per source, two per area and one per title, so nightly
      copies count once.
  - **Daily rotation (owner, 2026-12-07):** an event shown on any of the 3
    days before today sits out (`REST_DAYS`), so each day brings a new set.
    - The rested ones fill in only if fewer than 6 others qualify.
    - A second run on the same day keeps that day's picks.
    - Pinned events are always shown.
    - The memory is `site/data/highlights_seen.json`.
  - **Owner overrides:** `site/featured.json`. `pin` entries go first (with
    an optional `image` override, `https://` or `img/`). Fingerprints in
    `hide`, and titles containing a `hide_titles` word, are never shown.
    Changes apply at the next scrape.
  - **Behaviour:**
    - It advances every 7 s, and holds while the pointer or keyboard focus
      is on it.
    - Prev/next or a dot stops it, and a pause/play button toggles it. It
      doesn't move at all with "reduce motion".
    - A slide whose image won't load is dropped. With none left, the list
      takes the full width.
    - Desktop shows it in a right column, and phones after the first day's
      events.
    - The `events.json` fallback has no highlights.

## Time handling (project rule)

Every `Event.start`/`end` is a **naive America/Chicago wall time**.

- `models.parse_dt` converts any offset or `Z` to Central before dropping
  tzinfo. Until 2026-10-11 it only dropped it, which put every UTC-stamped
  event 5-6 hours late (ChamberMaster microdata, JSON-LD).
- `models.from_epoch` converts Unix time. A bare `datetime.fromtimestamp()`
  uses the machine zone: Central on the owner's PC, UTC in CI.
- `ics._dt` converts aware iCal values the same way.
- A site that publishes wrong offsets gets a per-source `timefix:` (only
  `utc-wall` so far), never a global hack.
- `tests/test_posts.py::test_time_zones` pins this behavior. Run the tests
  with `TZ=UTC` to imitate CI.
- **Midnight placeholders** (`Event._fix_midnight_placeholder`, every
  adapter). Many sources write "no time" as 00:00; Visit Duluth uses start =
  end = midnight. Shown as-is, that's a fake "12:00 AM".
  - A midnight start with no end, or end = start, is date-only. The start
    time comes from the text when it's unambiguous (`time_from_text`: the
    only clock time, or the one after "show"/"starts"/"begins"). Otherwise
    the event is all-day.
  - 00:00 → 23:59, and midnight → midnight across days, are all-day (with an
    end date if they span days).
  - A midnight start with a real end (00:00–02:00) is kept.
  - On 2026-10-12 this cut 12:00 AM events from 77 to 2.
  - Tests: `tests/test_series.py`. Scan: `python quality.py`.
- **Small-hours placeholders** (`Event._fix_small_hours_placeholder`, after
  the midnight fix, since 2026-12-07). No community event starts between
  midnight and 5 AM (`PLACEHOLDER_HOURS`), so a start then is a stand-in:
  - On a listing that spans days, it's a date range and becomes all-day.
    An end before 5 AM counts the day before as the last one. Examples:
    Visit Ashland "Dec 20 3:00 am - Dec 25 3:00 am" → Dec 20-24; CivicPlus
    "00:00 - Sunday 5 PM" → the weekend.
  - On a game (sports-rec, title with "vs", "@" or "Varsity"), it's "time
    TBA": Arbiter and Bound store that as midnight (00:00-02:00, 00:01), and a
    school once entered a 4:30 PM game as 4:30 AM. The game becomes date-only
    unless its text names a daytime start.
- **End a year late** (`Event._fix_year_typo`). A timed event whose end is
  300+ days later on the same month and day is a typo in the year: Mercer's
  feed had a 1-hour talk ending Dec 18 2027. It ends the same day instead.
- **AM/PM slips** (`Event._fix_ampm_against_text`, last step of
  `normalize`, since 2026-12-07). The time is checked against the event's
  own title and description (`clock_times`). Ranges like "5:30–9:00 PM" give
  the first time the second's AM/PM, or the other one when it would fall
  after the second ("11-1 pm" is 11 AM).
  - The start moves 12 hours only when three things hold: the listed time
    appears nowhere in the text, the flipped time does, and the flipped time
    is 5 AM or later.
  - If that leaves the end before the start, the end flips too when the text
    names it, and is dropped otherwise.
  - Examples: AllEvents' Big Band Ball, 5:30 AM → 5:30 PM; Wild State's
    Plant Bingo, 6 AM → 6 PM.
  - On the 2026-12-07 data it changed exactly those 2 of 7,372 events.
  - `quality.py` scans: `ampm` (should stay 0) and `time-vs-text`. The
    second is a hand-review list of about 55 events whose text names one
    other time. Most are doors vs show, closing times or JV vs varsity
    starts, so they aren't changed automatically.
- Tests for all of these and for `_trim_borrowed_spans`: `tests/test_collapse.py`.

## Fetching (`fetch.py`)

- 2s minimum between requests to the same host (`CRAWL_DELAY`), or the
  host's robots.txt `Crawl-delay` for `User-agent: *` when longer, capped at
  `MAX_CRAWL_DELAY` (30 s). robots.txt is read once per host per run
  (`crawl_delay`, `parse_crawl_delay`), and a longer delay is printed in the
  run log. About 30 source hosts ask for 10 s, the Sidearm athletics sites
  for 30 s. `NO_ROBOTS_DELAY=1` skips the lookup (local experiments only).
- Retries `403/429/500/502/503/504` and connection errors twice, with backoff,
  jitter and a different User-Agent on retry. Other statuses fail fast.
- One shared headless Chromium per run (`fetch.browser()` /
  `fetch.playwright_session()`). Playwright's sync API allows a single
  instance per process. Adapters that use it are pin-only.
- A host that tears down HTTP/2 streams is retried over HTTP/1.1
  (`_h1_hosts`). Redirect loops fail fast instead of raising.
