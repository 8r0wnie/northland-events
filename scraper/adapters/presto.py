"""PrestoSports adapter: two-year and small-college athletics.

PrestoSports runs most NJCAA athletics sites (Minnesota North College's five
campuses, Gogebic Community College). Every site publishes one iCal feed of
all its sports at `<host>/composite?print=ical`, so a run is one request per
college. Presto's robots.txt asks for `Crawl-delay: 10`, which fetch honours.

SUMMARY reads "(Sport) Visitor vs. Home" or "(Sport) Visitor at Host", so the
college's own team is the home side exactly when it is named second:

    (Women's Basketball) Northland Community & Technical College vs. Gogebic Community College   home
    (Men's Basketball) Gogebic Community College at Minnesota North College-Vermilion            away

The calendar's own team is the one named in the most games. Away games are
dropped, and so are neutral-site games, which Presto titles like home games
(see home_games).
"""
from __future__ import annotations

import re
from collections import Counter
from urllib.parse import urlparse

from models import clean_text
from registry import Source
from adapters.base import AdapterResult, tag_from_source
from adapters.ics import IcsAdapter
import fetch

FEED = "/composite?print=ical"
HOME_VENUE_MIN = 4
GAME = re.compile(r"^\((?P<sport>[^)]+)\)\s*(?P<a>.+?)\s+(?:vs\.?|at)\s+(?P<b>.+?)\s*$", re.I)


def short_name(team: str) -> str:
    """'Minnesota North College-Hibbing' -> 'Minnesota North-Hibbing'."""
    return re.sub(r"\s+College-", "-", team.strip())


def own_team(titles: list[str]) -> str:
    c: Counter = Counter()
    for t in titles:
        m = GAME.match(t)
        if m:
            c[m.group("a").strip().lower()] += 1
            c[m.group("b").strip().lower()] += 1
    return c.most_common(1)[0][0] if c else ""


_NOT_A_VENUE = re.compile(r"^(?:neutral|tba|tbd|kansas|iowa|arizona|florida|texas|missouri|nebraska|"
                          r"north dakota|south dakota|illinois|indiana|ohio|minnesota|wisconsin|michigan)$", re.I)


def _venue(loc: str) -> str:
    return loc.split(",")[0].strip().lower()


def home_games(events: list, area: str = "") -> list:
    """Keep the calendar's own home games, retitled
    'Gogebic Community College Women's Basketball vs. Northland ...'.

    Presto writes neutral-site games exactly like home games ("NDSCS vs.
    Vermilion", LOCATION "Neutral" / "Central Lakes College, Brainerd" /
    "Kansas"), so a game named home must also be played at home: its
    location names the college's town (`area`), or a venue the feed uses
    for at least HOME_VENUE_MIN home-named games (Gogebic's bare "Lindquist
    Center"), or it has no location but a start time (a date-only game with
    no place is a tournament slot)."""
    own = own_team([e.title for e in events])
    town = (area or "").strip().lower()
    named_home = [e for e in events if (m := GAME.match(e.title)) and m.group("b").strip().lower() == own]
    counts = Counter(_venue(e.address) for e in named_home if e.address.strip())
    home_venues = {v for v, n in counts.items() if n >= HOME_VENUE_MIN and not _NOT_A_VENUE.match(v)}
    home_venues |= {_venue(e.address) for e in named_home if town and town in e.address.lower()}
    out = []
    for e in named_home:
        m = GAME.match(e.title)
        loc = e.address.strip()
        if loc:
            if not (town and town in loc.lower()) and _venue(loc) not in home_venues:
                continue
        elif e.all_day:
            continue
        e.title = f"{short_name(m.group('b'))} {m.group('sport').strip()} vs. {short_name(m.group('a'))}"
        e.category = "sports-rec"
        out.append(e)
    return out


class PrestoAdapter:
    name = "presto"

    def scrape(self, source: Source) -> AdapterResult:
        p = urlparse(source.url)
        feed = f"{p.scheme}://{p.netloc}{FEED}"
        text = fetch.get_text(feed)
        if not text or "BEGIN:VCALENDAR" not in text:
            return AdapterResult(self.name, ok=False, detail="no PrestoSports iCal feed")
        games = IcsAdapter()._parse(text, feed)
        for e in games:
            if e.url == feed:
                e.url = source.url
            e.description = clean_text(e.description)
        events = tag_from_source(home_games(games, source.area), source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} home games of {len(games)}")
