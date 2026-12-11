"""Pages search engines can read (2026-12-11, owner: "Google not finding this is
the biggest problem").

The calendar draws everything with JavaScript inside a Google Sites frame, so
a search engine sees no events. Each scrape now also writes:

- `site/events/index.html`: every town with upcoming events, linked.
- `site/events/<town-slug>.html`: that town's events for the next 60 days,
  grouped by day, each title linking to its event page. Served as
  /events/<town-slug> (Workers assets drop the .html).
- `site/data/sitemap.txt`: one site path per line (the calendar, the town
  pages and every event page). The Worker turns it into /sitemap.xml with
  the request's own origin, so nothing here names the domain.

Event pages themselves (/event/<fingerprint>/<slug>) are rendered by the
Worker (worker/pages.js) from the event's shard: ~8,000 static files would
sit too close to the free plan's 20,000-asset limit.
Plain HTML, no scripts, neutral wording (Rule 3), Central times (Rule 10).
"""
from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta
from pathlib import Path

TOWN_DAYS = 60          # how far ahead a town page lists
TOWN_MAX = 400          # events per town page, at most
STATE_NAMES = {"MN": "Minnesota", "WI": "Wisconsin", "MI": "Michigan"}


def slug(text: str, limit: int = 60) -> str:
    """URL slug; the same rule as worker/pages.js `slug` (keep them in step)."""
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:limit].rstrip("-") or "event"


def event_path(e: dict) -> str:
    return f"/event/{e['fingerprint']}/{slug(e.get('title', ''))}"


def _when(e: dict) -> str:
    if e.get("all_day") or len(e.get("start", "")) < 16:
        return "All day"
    t = datetime.fromisoformat(e["start"])
    s = t.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    if e.get("times") and len(e["times"]) > 1:
        s = " · ".join(e["times"])
    return s


def _page(title: str, description: str, body: str, depth: int) -> str:
    up = "../" * depth
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(description)}">
<link rel="stylesheet" href="{up}theme.css">
<style>
  body {{ margin: 0; font-family: var(--font); background: var(--bg); color: var(--ink); }}
  main {{ max-width: 760px; margin: 0 auto; padding: 20px 16px 40px; }}
  h1 {{ font-size: 1.6rem; margin: .2em 0 .3em; }}
  h2 {{ font-size: 1.05rem; margin: 1.4em 0 .4em; border-bottom: 1px solid var(--line); padding-bottom: .2em; }}
  ul {{ list-style: none; padding: 0; margin: 0; }}
  li {{ padding: .35em 0; }}
  .t {{ color: var(--muted); display: inline-block; min-width: 6.5em; font-variant-numeric: tabular-nums; }}
  .v {{ color: var(--muted); }}
  a {{ color: var(--accent); }}
  .crumbs, .foot {{ color: var(--muted); font-size: .9rem; }}
  .towns {{ columns: 3 12em; }}
</style>
</head>
<body><main>
{body}
</main></body>
</html>
"""


def _town_name(area: str, state: str) -> str:
    return f"{area}, {state}" if state else area


def write_seo(site_dir: Path, published: list[dict], today: date) -> dict:
    """Write the town pages and data/sitemap.txt. Returns {"towns": n, "paths": n}."""
    until = (today + timedelta(days=TOWN_DAYS)).isoformat()
    by_area: dict[str, list[dict]] = {}
    for e in published:
        if e.get("vanished"):         # no longer listed: kept off the search pages
            continue
        if e.get("area") and e.get("fingerprint") and today.isoformat() <= e.get("start", "")[:10] <= until:
            by_area.setdefault(e["area"], []).append(e)

    out_dir = site_dir / "events"
    out_dir.mkdir(parents=True, exist_ok=True)
    towns = []
    for area, evs in by_area.items():
        states = [e.get("state") for e in evs if e.get("state")]
        state = max(set(states), key=states.count) if states else ""
        towns.append((area, state, slug(area), len(evs)))
    towns.sort(key=lambda t: t[0].lower())
    written = set()
    for area, state, s, _n in towns:
        evs = sorted(by_area[area], key=lambda e: e["start"])[:TOWN_MAX]
        name = _town_name(area, state)
        parts = [f'<p class="crumbs"><a href="../">Northland Events calendar</a> › '
                 f'<a href="./">Events by town</a></p>',
                 f"<h1>Events in {html.escape(area)}, {html.escape(STATE_NAMES.get(state, state))}</h1>",
                 f"<p>{len(by_area[area])} upcoming community events in and around "
                 f"{html.escape(area)} over the next {TOWN_DAYS} days, gathered daily from local "
                 f"public calendars.</p>"]
        day = None
        for e in evs:
            d = e["start"][:10]
            if d != day:
                if day:
                    parts.append("</ul>")
                day = d
                parts.append(f"<h2>{_long_date(d)}</h2><ul>")
            v, c = e.get("venue") or "", e.get("city") or ""
            venue = v if c.lower() in v.lower() else ", ".join(x for x in (v, c) if x)
            parts.append(f'<li><span class="t">{html.escape(_when(e))}</span> '
                         f'<a href="..{event_path(e)}">{html.escape(e.get("title", ""))}</a>'
                         + (f' <span class="v">· {html.escape(venue)}</span>' if venue else "") + "</li>")
        if day:
            parts.append("</ul>")
        parts.append('<p class="foot"><a href="../">Open the full calendar</a> to search, filter and '
                     'add events to your own calendar.</p>')
        desc = (f"Upcoming events in {name}: " +
                "; ".join(e.get("title", "") for e in evs[:6]))[:155]
        (out_dir / f"{s}.html").write_text(
            _page(f"Events in {name} | Northland Events", desc, "\n".join(parts), 1), encoding="utf-8")
        written.add(f"{s}.html")

    items = "\n".join(f'<li><a href="{s}">{html.escape(_town_name(a, st))}</a> ({n})</li>'
                      for a, st, s, n in towns)
    index = (f'<p class="crumbs"><a href="../">Northland Events calendar</a></p>'
             f"<h1>Events by town</h1><p>Community events across northeastern Minnesota, "
             f"northwestern Wisconsin and the Ironwood area, by town, for the next "
             f"{TOWN_DAYS} days.</p><ul class=\"towns\">{items}</ul>")
    (out_dir / "index.html").write_text(
        _page("Events by town | Northland Events",
              "Community events by town across the Duluth, North Shore, Iron Range, "
              "northwestern Wisconsin and Ironwood region.", index, 1), encoding="utf-8")
    written.add("index.html")
    for old in out_dir.glob("*.html"):          # a town with nothing coming up
        if old.name not in written:
            old.unlink()

    paths = ["/", "/events/"] + [f"/events/{s}" for _a, _st, s, _n in towns]
    paths += [event_path(e) for e in sorted(published, key=lambda e: (e.get("start", ""), e.get("fingerprint", "")))
              if e.get("fingerprint") and not e.get("vanished") and e.get("start", "")[:10] >= today.isoformat()]
    (site_dir / "data" / "sitemap.txt").write_text("\n".join(paths) + "\n", encoding="utf-8")
    return {"towns": len(towns), "paths": len(paths)}


def _long_date(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{x.strftime('%A, %B')} {x.day}, {x.year}"
