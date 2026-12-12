# Deploying Northland Events (all free tier)

## 1. GitHub repo

```bash
cd "o:/Projects/Regional Event Scraper"
git init
git add -A
git commit -m "Initial scaffold"
# create a PUBLIC repo named northland-events on github.com, then:
git remote add origin https://github.com/<you>/northland-events.git
git branch -M main
git push -u origin main
```

Public repo = unlimited free GitHub Actions minutes.

## 2. GitHub Actions (the daily scraper)

Already configured in [.github/workflows/scrape.yml](../.github/workflows/scrape.yml):

- runs every day at **03:20 America/Chicago** (owner, 2026-12-08), started by
  the Cloudflare Worker's Cron Trigger (`wrangler.toml` `[triggers]`, handler
  `scheduled` in `worker/index.js`). Cron Triggers run in UTC, so both 08:20
  and 09:20 UTC fire and only the one that is 03:20 in Chicago dispatches
  the workflow; daylight saving needs no edit. The Worker uses the same
  `GITHUB_TOKEN` and dispatch call as "Rebuild now". Why not GitHub's own
  schedule: it is best-effort, and it ran 13 hours late on 2026-12-07 and
  never ran on 2026-12-08.
- GitHub's `schedule:` (11:20 UTC, ~05:20 CST / 06:20 CDT) is kept as a
  **backup**. Its `guard` job skips the scrape when a `data: refresh` commit
  landed since 03:00 Chicago that day, so a normal day has one scrape. If the
  03:20 run failed or never started, the backup scrapes.
- on demand via the **Actions → Scrape events → Run workflow** button or
  "Rebuild now" on `/admin` (those always run)
- to check the trigger: Cloudflare dashboard → Worker → Settings → Trigger
  Events lists both crons; Logs show "scheduled scrape dispatched" at 03:20
- installs deps, runs `python main.py scrape`, commits the refreshed
  `site/data/events.json` back to `main`
- if the push is rejected (another commit landed meanwhile), it resets to
  `origin/main` and puts this run's generated files back whole, then retries.
  It never merges generated JSON hunk by hunk: on 2026-12-05 a `rebase -X ours`
  mixed two runs' `events.json` line by line. Owner-written files
  (`sources.yaml`, `moderation/`) keep the remote copy; an auto-promotion is
  redone on the next run.

Nothing to configure — `GITHUB_TOKEN` is provided automatically and the workflow
has `contents: write`.

## 3. Cloudflare (the website) — DONE, live at
**https://northland-events.cbrown21.workers.dev**

Cloudflare's dashboard has folded classic "Pages" into a unified **Workers**
Git-connect flow, so this deploys as a Workers **static assets** project rather
than a Pages project — same free tier, same auto-redeploy-on-push behavior,
different URL shape (`workers.dev` instead of `pages.dev`).

What made it work: [`wrangler.toml`](../wrangler.toml) at the repo root —

```toml
name = "northland-events"
compatibility_date = "2026-09-04"

[assets]
directory = "./site"
```

Setup steps taken (for reference / redoing elsewhere):
1. dash.cloudflare.com → **Compute** → **Workers** → **Create** → connect the
   `northland-events` GitHub repo.
2. Build command: blank. Deploy command: `npx wrangler deploy` (default).
3. Deploy — Cloudflare reads `wrangler.toml` and serves `site/` as static assets.

Every push to `main` — including the daily data commit from GitHub Actions —
auto-redeploys. No CLI, no build step, nothing to re-run.

Cloudflare's static-asset server auto-redirects `/review.html` → `/review`
(307, clean-URL convention) — both paths work, it's cosmetic.

**Verify:** open the URL, confirm the calendar loads with today's event count
in the footer stamp. Open `/admin`, unlock with the admin passphrase, confirm
the queue loads. (Confirmed working 2026-09-04.)

### Traffic and the data split (2026-12-07)

**What scales.** Static files, which is every page and every `site/data/` file,
are served from Cloudflare's network without running the Worker. They're free
and unlimited on the free plan. Only `/api/*` runs the Worker, and that's limited
to 100,000 requests and 1,000 KV writes a day. A flood of form spam can stop
the forms until midnight UTC. The calendar keeps working.

**The split.** `events.json` (8.4 MB, 1.3 MB compressed) was too heavy:
- every visitor downloaded and parsed all of it, slow on old phones and weak
  rural signal;
- the Worker parsed it (~24 ms of CPU, more than the free plan's ~10 ms) to
  check each report.

The scrape now also writes smaller views (`scraper/views.py`):

| file | what | size |
|------|------|------|
| `events_public.json` | what the calendar needs to draw, filter and search | 1.9 MB, 315 KB compressed |
| `search.json` | descriptions and addresses for the search box, deduplicated (2026-12-10) | ~850 KB, ~315 KB compressed |
| `ev/<xx>.json` | 256 shards with the full record of each event, by fingerprint prefix | ~24 KB each |
| `tabling.json` | full records of the tabling candidates | ~80 KB |

How the pages and the Worker use them:
- `index.html` loads the slim file and fetches one shard when an event is
  opened, for its description, link, price and sources.
- `tabling.html` loads `tabling.json`.
- The Worker checks reports and ratings against one shard (0.08 ms).
- Each one falls back to `events.json` by itself if its view is missing.

Search: the slim file has titles, venues, towns and source names. Since
2026-12-10 the calendar also fetches `search.json` the first time someone types
a search, so descriptions and addresses are searchable again without making
the first page load bigger. Until it arrives (or if it's missing), search
covers the slim fields only.

**Rolling the data split back.** `events.json` is still written in full every
run, so a rollback needs no data rebuild:
1. `git revert <the data-split commit>` (find it with `git log --oneline -- scraper/views.py`),
   then push. The tag `pre-data-split` marks the commit before it.
2. Pages and the Worker go back to `events.json` on the next deploy (a minute
   or two). The leftover `events_public.json`, `tabling.json` and `ev/` files
   are harmless. Delete them in a later commit, if you want.

The pages also degrade on their own: if the views are missing, they load
`events.json`. That path was tested by deleting the views.

### Rolling back the calendar redesign (2026-12-07)

The redesign only touched the page and the views. `site/index.html` changed;
`site/featured.json` is new; `views.PUBLIC_FIELDS` gained `state`, and
`events_public.json` gained `highlights` (the slideshow; old pages ignore it). The tag
`pre-redesign` marks the commit before it.
- **Quick rollback, page only:**
  `git checkout pre-redesign -- site/index.html`, commit, push. The old page
  reads the same data files, so nothing else needs to change.
- **Full rollback:** `git revert <the redesign merge commit>` and push. The
  extra `state` field in `events_public.json` is harmless either way.

## 4. Google Site (the stable public address) — DONE, live at
**https://sites.google.com/view/northland-regional-events/home**

1. [sites.google.com](https://sites.google.com) → **+ Blank** (new site).
2. Name the site (top left, e.g. "Northland Events").
3. Right-hand **Insert** panel → **Embed** → **By URL** tab →
   `https://northland-events.cbrown21.workers.dev` → **Insert**.
4. Drag the embed's corner handles to fill the page — Google Sites gives it a
   small default box.
5. Top right → **Publish**. Pick a web address (e.g. `sites.google.com/view/northland-events`
   or a custom one if you have Workspace).
6. Share that Google Sites URL — that's the one to give out; it never changes
   even if the Cloudflare project ever gets rebuilt.

This is the address to hand out publicly. It just iframes the Cloudflare Worker
URL above, so every daily data refresh and every UI change (color-coding,
search bar, etc.) shows up here automatically — nothing to re-publish on this
end unless the embedded URL itself changes.

### Single-header layout (for the 2026-12-07 redesign)

The calendar draws its own "Northland Events" masthead, so the Google Site
should add nothing above it. In the Sites editor:
1. **Remove the banner.** Hover over the big header at the top of the page.
   Click **Remove header** (the trash icon at its lower left). If you want to
   keep a strip, use **Header type → Title only** instead, but two titles stack.
2. **Hide the site name and logo.** Clear the site-name box at the top left.
   In **Settings (gear) → Brand images**, remove any logo. With one page, the
   navigation bar then has nothing in it.
3. **Make the page plain white.** Use **Themes → Simple**, with the white
   background.
4. **Embed at full width, and tall.** Select the embed and drag its side
   handles to the section's full width. Then drag the bottom handle well
   down, to about 2,000 px.
   - **Why so tall:** Google Sites works out an embed's height on phones from
     its desktop box (Elfsight's notes on Sites embeds say the same). It
     shrinks with the width, so a laptop-sized box (~900 px) becomes about
     300 px tall on an upright phone. That leaves room for only the banner
     and the search bar.
   - **The cost on desktop:** there's blank space below the calendar, and
     the search bar is pinned within the frame rather than the browser
     window. The calendar opens its pop-ups next to the tapped event in tall
     frames (since 2026-12-07), so they stay on screen.
5. **Remove the site footer** if it has one: hover over it and delete it.
   Google's own small "Report abuse / info" button can't be removed.
6. **Publish.** Then open **Preview → phone** (and a real phone, upright).
   - If the phone view still shows little more than the banner and the
     search bar, drag the embed taller and check again.
   - In short windows (under 600 px tall) the page stops pinning the search
     bar and shrinks the banner, so it stays usable while you tune it.
   - **Google Sites can't fully avoid this.** The embed has one shape for
     every screen, and there's a scroll inside the scroll. A page that
     fills the whole screen at every size needs the calendar at its own
     address on a domain, or the planned move to the PBS North website.
     The page never links to the workers.dev address (owner, 2026-12-07).

**Staff pages (since 2026-12-11).** No second page is needed. The calendar
ends with a discreet **Staff login** link that opens the staff login
(`admin.html`) inside the same embed. From there a menu reaches Review &
sources, Annual events & trends, and Tabling (`site/staff.js`). "Open in a
new tab" shows the full page outside the embed. You log in again there,
because browsers keep an embedded page's login separate.

## 5. Manual events (Facebook-only, word-of-mouth) — submission form DONE, publishing via review DONE

**"Don't see your event?" (since 2026-12-07).** A button beside the filters
on the public calendar opens a form with these fields:
- name, date, last day, start and end times or all day
- venue, town, state
- description, category, link
- whether the person is the organizer, their name and their email

Name, date, town and description are required. The form posts to
`POST /api/submit`, which stores the submission in KV `REPORTS` as
`sub:open:<id>`, the same namespace as reports (§11). The owner reads it on
`/admin` → **Submitted events** (soonest first, with a reply-by-email link)
and marks it **Handled / added** or **Not a fit** (`sub:done:<id>`, kept 365
days).

**Publishing (since 2026-12-11).** The daily scrape reads the inbox through
`GET /api/inbox/feed` (scraper only: an in-progress Actions run, the same
check as the relay). The `community-inbox` source (adapter `inbox`, tier
*potential*) turns each submission into an event, and each emailed press
release (§13) into the events it describes. Every one of them goes to the
**Review** tab and publishes only when the owner approves it there.
- **Not a fit** takes an item out of the feed, so it leaves the review queue
  on the next run.
- **Handled** files the card and keeps the event in the feed. An approved
  event stays published until its date passes.
- The feed never carries names or email addresses (addresses in the text
  become "[email]"). Only the event fields reach `review_queue.json`.

The Worker's checks:
- The date must be today or later, and within 2 years.
- The last day can't be before the first.
- The link must be http(s), and the email must look valid.
- A honeypot field, and a form sent in under 4 s, are dropped silently.
- At most 5 submissions per visitor per hour (`SUBMITS_PER_HOUR`).

The original idea, before the inbox, was:

1. Google Form with fields: Title, Date, Start time, End time, Venue, City,
   Category, Description, Link.
2. Form responses → Google Sheet → **File → Share → Publish to web** as CSV.
3. Add a `manual` adapter that reads that CSV URL and a registry entry for it.

## 6. PBS North tabling list — DONE, private

**Staff login → Tabling** (`tabling.html`, `noindex, nofollow`). Since
2026-12-11 it's behind the staff login (§9). The admin password opens it, and
so does the PBS North team's passphrase **`pbsnorth-tabling`**, which opens
only this page. The team types it on the same login screen: the calendar's
**Staff login** link, or `/tabling.html`, which sends them there.

Lists upcoming events that could take a PBS North table. The candidates are fairs
and festivals, expos and health/resource fairs, community celebrations,
parades, and any listing that mentions vendors or booths. Farmers markets,
school music festivals, book fairs and worship services are excluded on purpose.

Since 2026-12-07 each event is ranked:

- **Top pick / Good / Possible**, from two scores:
  - Evidence that there are tables: the listing invites vendors, says vendors
    are there, or only the event type suggests it.
  - Mission fit, 0-10: the mission plus the four core initiatives.
- Each card explains its rank in a plain-English paragraph (`tabling_summary`)
  and what would move it up. It also shows the sentence that gave the
  evidence, and a "Score breakdown" with the points behind the fit score.
  The page's "How events are ranked" panel explains the whole scheme for the
  PBS North team (owner request 2026-12-07: the list is shared with the team).
- The page sorts by best match (Top picks, Good, Possible; date order within each) or by date, and filters by priority, evidence,
  initiative and event type. The CSV export includes every one of those fields,
  plus the explanation.
- **Team feedback (2026-12-07).** Every card has **👍 Good pick** / **👎 Not a
  good pick**, with tick-box reasons, an optional "why" sentence and an optional name.
  - It goes to `POST /api/tabling-feedback` and lands in KV (`tfb:open:<id>`),
    beside the community reports (§11). It's never committed to the repo.
  - The owner reads it on `/admin` → **Reports** → "PBS North tabling
    feedback", grouped by event with the rank the person saw. **Mark read**
    files it (`tfb:read:<id>`, kept for good, no expiry).
  - Nothing changes automatically. Use the feedback to retune `tabling.py`.
  - The Worker accepts feedback only with the team passphrase
    (`TABLING_PASS_HASH` in `worker/index.js`) or the admin password. It also needs a current tabling
    event, a honeypot left empty, and at most 40 ratings per visitor per hour.

The ranking is keyword rules, not AI (Rule 2: free, no API keys). It's
computed once per scrape in `scraper/tabling.py` and stored on each event in
`site/data/events.json`; `docs/ARCHITECTURE.md` "Tabling" lists the fields.
It never appears on the public calendar or its filters, and this page is the
only consumer. To retune it, edit the word lists at the top of `tabling.py` and
add a case to `tests/test_tabling.py`.

To change the team passphrase:
1. Compute `sha256("yournewpassphrase")`. A browser console snippet is in a
   comment at the top of `tabling.html`'s script.
2. Put the result in `TEAM_HASH` in [`site/staff.js`](../site/staff.js)
   **and** in `TABLING_PASS_HASH` in [`worker/index.js`](../worker/index.js).

If the Worker's copy is stale, the team's feedback is refused with "Please
log in again".

## 7. Annual events & trends dashboard — DONE, private

**Staff login → Annual events & trends** (`recurring.html`, `noindex,
nofollow`). Since 2026-12-11 only the admin password opens it (§9). Its old
passphrase (`northland-annual-trends`) is retired.

Tracks recurring events year-over-year and regional coverage trends over
time — `events.json` is only a rolling ~200-day window and remembers
nothing on its own, so `scraper/recurrence.py` files every published event
into a persistent archive (`site/data/event_history.json`, never trimmed)
each run. An event graduates to **confirmed** once it's been seen in two
separate years spaced ~a year apart; before that it can show as **likely**
from title context clues alone ("Nth Annual…"). A weekly/monthly meetup is
guarded against ever qualifying, however it's titled — see the long comment
in `recurrence.py` for the clustering logic. `site/data/scrape_stats_history.json`
is a capped daily snapshot (published count, category mix) feeding the
trend line and category chart; both start accumulating from the day this
shipped and get more useful over time, especially past the one-year mark.

The top table, **Expected soon, not listed yet**, lists annual events
predicted in the next 45 days that no source currently lists. Each predicted
date shows its pattern ("1st Friday of October").

**Backfilling past years.** Actions → *Scrape events* → *Run workflow*, tick
**backfill**. It runs `python main.py backfill` (past Tribe listings; news archives
when one allows it, currently none; `docs/ARCHITECTURE.md` "Recurrence & trends") *instead of* the
scrape, and the same commit step commits `event_history.json` and
`recurring_events.json`. It takes about 10 minutes. Running it
again is harmless: it only fills years a series is missing. The schedule and
the admin page's "Rebuild now" send no inputs, so they never backfill.


## 8. Local refresh for CI-blocked sources — owner's machine (superseded by §10)

No source uses this since 2026-10-12. The CI-blocked sites now go through the
Worker relay (§10). Kept for reference.

Some sites return HTTP 403 to GitHub Actions' datacenter IPs but answer
normally from home. They're marked `refresh: local` in
`sources/sources.yaml`; the list is in `docs/SOURCES.md`.
[`scripts/refresh_local.ps1`](../scripts/refresh_local.ps1) runs these steps:

1. `git pull --ff-only`
2. `python main.py refresh-local`, which scrapes only those sources and
   updates `scraper/output/source_cache.json`
3. commits and pushes that one file

The next CI run carries those events forward for up to 10 days
(`LOCAL_CACHE_MAX_AGE_DAYS`). Running it daily, or at least twice a week,
keeps them on the calendar.

Run it by hand:

```powershell
powershell -ExecutionPolicy Bypass -File "O:\Projects\Regional Event Scraper\scripts\refresh_local.ps1"
```

Schedule it daily at 02:45, before the 03:20 CI scrape. This is a one-time
setup on the owner's PC. It needs the repo's `.venv` and the Git credential
already used for pushes.

```powershell
schtasks /Create /TN "NorthlandEvents-LocalRefresh" /SC DAILY /ST 02:45 /F `
  /TR "powershell -NoProfile -ExecutionPolicy Bypass -File `"O:\Projects\Regional Event Scraper\scripts\refresh_local.ps1`""
```

Remove it with `schtasks /Delete /TN "NorthlandEvents-LocalRefresh" /F`. If the PC is off,
the run is skipped and CI keeps the last refresh for up to 10 days.


## 9. Admin backend (review queue, annual events, sources) — `/admin`

**https://northland-events.cbrown21.workers.dev/admin** (the old `/review.html` redirects here).

The same Cloudflare Worker that serves `site/` runs `worker/index.js` for
`/api/*` (`wrangler.toml`: `main = "worker/index.js"`). The admin page calls
it to:
- approve or reject queued events (`moderation/decisions.csv`),
- confirm or reject suspected annual events (`moderation/annual_decisions.csv`),
- change a source's tier or status, switch a prose source's text-read events
  between review and publish (`inferred_ok`), and add potential sources
  (`sources/sources.yaml`),
- start a scrape now (`workflow_dispatch` on `scrape.yml`),
- resolve community reports and switch learned category rules off or on
  (`moderation/corrections.csv`, `moderation/category_rules.csv`, §11),
- read the PBS North team's tabling feedback and mark it read (KV only, §6),
- read "Don't see your event?" submissions and file them (KV only, §5).

Each save is one commit to `main`, made with a GitHub token held by the
Worker. The repo stays the single source of truth and keeps a full history
of every decision. Nothing runs on the owner's PC.

**One-time setup.** The Worker refuses every admin request until both
secrets exist.
1. **GitHub token.** github.com → Settings → Developer settings →
   Fine-grained tokens → Generate new token.
   - Repository access: *Only select repositories* → `northland-events`.
   - Permissions: **Contents: Read and write**, **Actions: Read and write**.
   - Expiration: up to one year. Put a renewal reminder on your calendar.
2. **Cloudflare secrets.** dash.cloudflare.com → Compute → Workers →
   `northland-events` → Settings → Variables and Secrets → Add. Choose
   type **Secret** for both:
   - `GITHUB_TOKEN` = the token from step 1
   - `ADMIN_PASSWORD` = the admin passphrase you'll type on `/admin`
     (pick a new one; `northland-admin` is retired)
3. Deploy: secrets apply on the next deploy, and any push to `main` triggers
   one. Or use the dashboard's **Deployments → Redeploy**.
4. Open `/admin` and unlock. If it says "admin API not configured", a secret
   is missing or misnamed.

**Notes:**
- **Staff login (2026-12-11).** `/admin` is also the login screen for every
  staff page, reached from the calendar's **Staff login** link. The admin
  password opens Review & sources, Annual events & trends and Tabling. The
  tabling team's passphrase opens Tabling only (§6). A shared menu
  (`site/staff.js`) links the pages and has "Log out" and "Back to calendar".
- Saves take effect at the next scrape. "Rebuild calendar now" starts one,
  which takes about 30 minutes.
- The passphrase is checked server-side (SHA-256, constant-time compare). A
  wrong one costs a short delay. The static JSON under `site/data/` is public
  either way, as it always was.
- If a save conflicts with a running scrape, the Worker retries. The scrape's
  own commit rebases with `-X ours`, so the owner's change wins.
- **Public, read-only: `GET /api/ics?event=<fingerprint>`** (2026-12-10). The
  calendar's "Add to calendar → Apple Calendar or other" link. It returns one
  published event as an `.ics` file, read from its shard like reports are
  (no KV, no GitHub, no secrets needed). It's served by the Worker, not built
  in the page, because Google Sites embeds can block downloads started inside
  the iframe; the link opens in a new tab instead. The Google and Outlook
  choices are plain links to those sites, built in the page. With
  `python -m http.server` there's no Worker, so the `.ics` link 404s
  locally; use `npx wrangler dev` to try it.
- Local test: put `ADMIN_PASSWORD` and `GITHUB_TOKEN` in `.dev.vars`
  (git-ignored) and run `npx wrangler dev --var GITHUB_BRANCH:<test-branch>`
  against a throwaway branch, never `main`.


## 11. Community reports ("Report a problem") — DONE, KV `northland-reports` bound 2026-10-12

Every event popup on the public calendar has **Report a problem with this
event**. The visitor picks what's wrong (date or time, category, place,
title, cancelled, listed twice, not public, broken link, something else),
can suggest the right value, and can add a note and an optional email. The
report goes to `POST /api/report` and lands in a private **Cloudflare KV**
namespace, never the public repo. The owner resolves it on `/admin` →
Reports. Pipeline and learning: "Community reports" in `docs/ARCHITECTURE.md`.

**One-time setup (owner):**
1. dash.cloudflare.com → Storage & Databases → **Workers KV** → **Create
   instance** (or *Create namespace*). Name it `northland-reports`.
2. Copy its **ID** (a 32-character hex string) and give it to Claude. It's
   not a secret. It goes in `wrangler.toml`:
   ```toml
   [[kv_namespaces]]
   binding = "REPORTS"
   id = "<the id>"
   ```
3. The push redeploys the Worker with the binding. Until then the form
   answers "Reporting isn't switched on yet" and `/admin` → Reports says so too.

**Abuse limits** (all in `worker/index.js`):
- A hidden honeypot field, and a form submitted in under 2.5 s, are accepted
  silently and dropped.
- At most 8 reports per visitor per hour (`REPORTS_PER_HOUR`). The visitor is
  identified by a hashed IP that's never stored.
- The event must be on the published calendar.
- Field lengths are capped.

KV's free tier allows 1,000 writes a day. Each report uses 2, and so does each
tabling rating (§6). If spam
gets through, add Cloudflare Turnstile, which is free and needs a site key
and a secret.

**Privacy.** Notes and emails stay in KV. Open reports stay until resolved,
and resolved ones are kept 180 days and then expire. Only the outcome (event,
field, values) is committed to `moderation/corrections.csv`.


## 10. Relay for sites that refuse GitHub's servers — automatic, no PC

Some sites return HTTP 403 to GitHub Actions' datacenter IPs. They're marked
`refresh: relay` in `sources/sources.yaml` (list in `docs/SOURCES.md`). During
the daily scrape, requests to their hosts (plus any `relay_hosts:` extras,
e.g. `api.ovationtix.com` for NorShor) go to the site's own Worker at
`/api/relay`, which makes the request from Cloudflare. Plain requests and
the headless browser (via a Playwright route) both use it.

- **Owner decision, 2026-10-12** (CLAUDE.md Rule 1 exception). One fixed
  origin, the scraper's own 2 s per-domain delay, no rotation, no challenge
  solving. The Worker refuses any host that isn't on a `refresh: relay`
  entry.
- **Auth needs no secret.** CI sends its own short-lived `GITHUB_TOKEN`
  (`RELAY_TOKEN`) and run id (`RELAY_RUN`). The Worker checks with GitHub
  that this run of this repo is still in progress (the workflow grants
  `actions: read` for that) and reads the relay list with the same token.
  The relay works even before the admin secrets in §9 are set.
- **If a relayed site still refuses** (Cloudflare is a datacenter too), the
  source just comes back empty, and its cached events carry forward for 10
  days. Check the CI log for `relay` lines.
- **Local test:** `.dev.vars` with `RELAY_DEV=1`, run `wrangler dev`, then
  `RELAY_URL=http://127.0.0.1:8787/api/relay RELAY_TOKEN=<gh token> python main.py scrape --only <id>`.

## 12. Backups — weekly, automatic (since 2026-12-07)

Two layers, both free:

1. **Git history.** Every daily data commit (`scrape.yml`) and every
   `/admin` decision (Worker commits) is a version on GitHub. Any file can
   be recovered with `git log -- <path>` and `git show <sha>:<path>`.
2. **Weekly snapshot releases** (`.github/workflows/backup.yml`):
   - Runs Sundays at about 06:40 Central, or any time from Actions →
     "Weekly data backup" → Run workflow.
   - Zips `site/data/`, `archive/`, `moderation/`, `sources/sources.yaml` and
     `scraper/output/`.
   - Checks that every JSON file in the zip parses.
   - Publishes the zip as the release `backup-YYYY-MM-DD` and keeps the
     last 26 (about 6 months).
   - Releases sit outside git history, so a bad force-push or a corrupted
     data commit can't take them out.

**Restore:** download the zip from the release, unzip it at the repo root
(it holds the same paths), review with `git diff`, then commit.
`event_history.json` and `archive/` are the irreplaceable ones (Rule 5).
`archive/` was seeded from git history once (`python archive.py
--seed-from-git`); that refuses to run over an existing ledger, so restore it
from a backup, never by re-seeding. Everything else regenerates on the next scrape, apart from `moderation/*.csv` (owner
decisions).

**Not backed up:** the community-report inbox (Cloudflare KV
`northland-reports`, §11). Reporters' notes and emails must never go in the
repo or its public releases (Rule 12). Resolved reports already live on as
`moderation/corrections.csv`. The tabling team's ratings (`tfb:*`) are in KV
too; since 2026-12-11 they never expire, but they aren't in the zip.

## 13. Emailed press releases — code DONE (2026-12-11), address not set up yet

Organizers can email an event or a press release. Each message joins the
same KV inbox as the "Don't see your event?" form (`sub:open:<id>`, `kind:
"email"`) and shows on `/admin` → **Submitted events** with its sender, text
and attachment names. The next scrape reads the event(s) out of the text with
the `posts` reader (`inferred`) into the **Review** tab (§5). Attachments
(PDF flyers) aren't read. Open the email when the text says "see attached".
Each sender is limited to 10 messages a day.

There are two ways in, both free. Pick one:

**A. Cloudflare Email Routing (needs a domain on Cloudflare).** If a domain
is ever added to the Cloudflare account (e.g. for the PBS North move):
1. Dashboard → the domain → Email → Email Routing → enable it.
2. Routes → Custom address, e.g. `events@<domain>` → action **Send to a
   Worker** → `northland-events`.
3. The Worker's `email()` handler stores each message. No secret is needed.

**B. A Gmail address + Apps Script (works today, no domain).**
1. Make a dedicated free Gmail account for submissions, so the owner's own
   address is never published.
2. Create a long random secret and set it as the Worker secret
   `INBOUND_SECRET`: Cloudflare dashboard → Worker → Settings → Variables
   and Secrets.
3. In that Gmail account, open script.google.com → New project, and paste in
   `scripts/gmail_forwarder.gs`.
4. Project Settings → Script properties:
   - `INBOUND_URL` = `https://northland-events.cbrown21.workers.dev/api/inbound`
   - `INBOUND_SECRET` = the same secret.
5. Triggers → Add trigger → `forwardNewMail`, time-driven, every 10
   minutes. Approve the Gmail and external-request permissions once.
6. Each forwarded thread gets the Gmail label `sent-to-calendar`.

Then publish the address: add it next to "Don't see your event?" on the
calendar (`site/index.html`).

**Not backed up**, like the rest of the KV inbox (§12): senders' addresses
must not go in the repo.

## 14. Google and the newsletter — code DONE (2026-12-11)

**Search engines.** Every upcoming event has its own page
(`/event/<fingerprint>/<slug>`, rendered by the Worker, `worker/pages.js`),
and every town has one (`/events/<town>`, written by `scraper/seo.py`).
`/sitemap.xml` lists them all and `/robots.txt` points to it. Google finds
these on its own over time. To speed it up and see what it indexed (owner, one
time, free):
1. Go to [Google Search Console](https://search.google.com/search-console) →
   **Add property** → **URL prefix** → `https://northland-events.cbrown21.workers.dev/`.
2. Verify with **HTML file**: Google offers a file named `google<code>.html`
   (its content is one line, `google-site-verification: google<code>.html`).
   Put it in `site/`, commit and push (or give the file name to Claude). Wait
   for the deploy (a couple of minutes), then press **Verify**. Keep the file
   for good: Google re-checks it.
3. **Sitemaps** → enter `sitemap.xml` → **Submit**.
4. Check **Pages** and **Enhancements → Events** after a few days.

**Bing, DuckDuckGo, Yahoo (IndexNow, automatic since 2026-12-11).** No
account. The site serves its key at `/<KEY>.txt` (`site/<KEY>.txt`; the key is
in `scraper/indexnow.py`). Each daily scrape's "Announce new pages" step sends
the event and town pages that are new since yesterday's sitemap. The first
full submission was sent by hand on 2026-12-11 (`python indexnow.py --all`
with `SITE_URL` set). Google doesn't use IndexNow.

**Moving to PBS North.** It depends on how PBS North hosts the calendar:
- **In a frame on a PBS North page** (as Google Sites does now): the indexed
  pages stay at workers.dev. Keep the Search Console property, and nothing
  else changes. A PBS North page can link to `/events/` so its own visitors
  and Google find the town pages.
- **At a PBS North address** (e.g. events.pbsnorth.org; a Workers custom
  domain needs that DNS zone on Cloudflare, or a proxy on PBS North's side):
  1. Add the new address in Search Console and submit its `sitemap.xml`.
  2. In `worker/index.js`, answer every workers.dev request with a 301 to
     the same path on the new address. Rankings move with permanent
     redirects.
  3. Change `SITE_URL` in `.github/workflows/scrape.yml`.

  The pages build their links, canonical addresses and sitemap from whichever
  address they're served on, so nothing else changes.

**Newsletter.** Staff login → **Newsletter**:
1. Pick a region and dates, then use "Pick for me" and adjust: tick or untick,
   ★ to feature.
2. Use **Copy for pasting** and paste into the newsletter editor, or **Copy
   HTML code** for an HTML block.
3. "Link to the calendar at" sets the address the links use. Change it when
   the calendar has its PBS North address.

**Launching sign-ups:** the "Events by email" buttons are hidden (owner,
2026-12-12) by one CSS rule in `site/index.html` (`.open-email { display: none
!important; }`). Delete it and push to show them; nothing else changes.

**Sign-ups** ("Events by email" on the calendar, `POST /api/subscribe`) are
kept in the KV namespace (`nl:*` keys) only:
- never in the repo, the weekly backups, or the scrape;
- the address and chosen regions only;
- one key per address, so signing up again updates the regions.

The admin sees counts on the Newsletter page and downloads a CSV, filtered by
region or "signed up since", to import into the newsletter software. The
newsletter software sends the email and handles unsubscribes. The calendar's
own "unsubscribe here" (`POST /api/unsubscribe`) and the page's **Remove
addresses** only take an address off this list. Remove it in the newsletter
software too.

The sign-up text names no business (Rule 3): "We use your address only to send
this email." If PBS North's privacy policy needs the sender named, that's an
owner decision.

