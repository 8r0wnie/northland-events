"""Newspapers' weekly "community calendar" stories (2026-12-11).

Some papers publish their calendar as an article, not a calendar. The
adapter finds the newest story (or two) linked from `events_url` and reads
its items. Two layouts:

**Forum Communications** (Superior Telegram, Cloquet Pine Journal),
`/news/local/community-calendar-...`, every two weeks:

    <h2>Saturday, Dec. 5</h2>
    <p><b>Superior: </b>A craft fair is 9 a.m. to 3 p.m. at the Douglas County
       Historical Society, 1101 John Ave.</p>

The bold label is the town. The title comes from the prose: "A craft fair
is ..." -> "Craft fair". Otherwise it's the words before the time ("Pianist
Alex Sandor gives a Christmas concert"). The place is "at ..." up to the
sentence end.

**Bold-lead** (Ely Echo), `/article/NNNN,ely-echo-community-calendar-...`,
weekly:

    <p><b>Ely for Ely Leadership Workshop </b>by Boundary Waters Connect will
       take place on Saturday, Dec. 5 at the Grand Ely Lodge from 10 a.m. to 3 p.m.</p>

The bold text is the title, and the first upcoming date in the paragraph
is the day (posts.find_dates). Items with no date are skipped.

Times use dailyglobe.find_time (the first a.m./p.m. or noon, not phone
numbers). Forum robots.txt asks for Crawl-delay 10: a run is 3 requests.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from urllib.parse import urljoin

from selectolax.parser import HTMLParser

from models import Event, clean_text
from registry import Source
from adapters.base import AdapterResult, tag_from_source
from adapters.dailyglobe import _DAY, _IN, _md, find_time, first_sentence, place_of, town_in
import fetch

STORIES = 2
_FORUM_LINK = re.compile(r'href="([^"]*/community-calendar[^"]*)"', re.I)
_ECHO_LINK = re.compile(r'href="([^"]*/article/\d+,[^"]*community-calendar[^"]*)"', re.I)
_LEAD_ARTICLE = re.compile(r"^(?:a|an|the)\s+(.{3,80}?)\s+(?:is|are|will be|takes place|runs)\b", re.I)


def _cap(t: str) -> str:
    return t[:1].upper() + t[1:] if t else t


def prose_title(text: str, time_at: int) -> str:
    """'A craft fair is 9 a.m. ...' -> 'Craft fair'; else the words before the
    time (or the first sentence), trimmed of 'at', 'from', 'is'..."""
    m = _LEAD_ARTICLE.match(text)
    if m and (time_at < 0 or m.end() <= time_at + 1):
        return _cap(m[1].strip(" ,"))
    t = text[:time_at] if time_at > 0 else first_sentence(text)
    t = first_sentence(t)
    for _ in range(2):
        t = re.sub(r"\s*(?:,|\bis\b|\bare\b|\bfrom\b|\bat\b|\bon\b|\bstarting\b|\bbegins?\b|\bwill be\b)\s*$", "",
                   t, flags=re.I).strip(" ,;:-")
    if len(t) > 90:
        t = t[:90].rsplit(" ", 1)[0] + "…"
    return _cap(t)


_TIMEISH = re.compile(r"\d{1,2}(?::\d\d)?\s*(?:-\s*\d{1,2}(?::\d\d)?\s*)?[ap]\.?m\b|\bnoon\b", re.I)


def venue_after(text: str, words: str = "at|in") -> str:
    """'... from 9 a.m. to 3 p.m. at the Douglas County Historical Society, 1101 John Ave.'
    -> 'Douglas County Historical Society, 1101 John Ave.' A capitalised place
    after 'at'/'in', up to the sentence end, a ';', or a time or date."""
    s = first_sentence(text)
    for m in re.finditer(r"\b(?:" + words + r")\s+(?:the\s+)?([A-Z0-9].{2,120})", s):
        v = m[1]
        if _TIMEISH.match(v):
            continue                     # "at 6:30 p.m.": a time, not a place
        v = re.split(r";|\s+(?:from|on|at|until|through)\s+(?=\d|[A-Z][a-z]+day\b|noon)|\s+\d{1,2}(?::\d\d)?\s*[ap]\.?m", v)[0]
        # "1401 Tower Ave. Refreshments provided": an abbreviation, then a new sentence
        v = re.split(r"\.\s+(?=[A-Z][a-z]+\s+[a-z])", v)[0]
        return v.strip(" ,.")[:90]
    return ""


def _story_links(html: str, base: str, pat: re.Pattern) -> list[str]:
    out = []
    for m in pat.finditer(html):
        u = urljoin(base, m[1])
        if u not in out:
            out.append(u)
    return out


def parse_forum(html: str, story_date: date, url: str) -> list[Event]:
    tree = HTMLParser(html)
    body = tree.css_first(".RichTextArticleBody") or tree.body
    if body is None:
        return []
    out: list[Event] = []
    day = None
    # Is the bold label the town (Superior Telegram) or the title (Pine
    # Journal)? Decided per story: most labels are known towns -> towns.
    labels = [clean_text(b.text()).strip(" :,").lower() for b in body.css("p > b:first-child, p > strong:first-child")]
    town_labels = bool(labels) and sum(l in _IN for l in labels) * 2 >= len(labels)
    for node in body.traverse():             # document order: headings, then their items
        if node.tag not in ("h2", "h3", "p"):
            continue
        text = clean_text(node.text())
        if not text:
            continue
        if node.tag in ("h2", "h3"):
            m = _DAY.match(text)
            day = _md(m[1], m[2], story_date) if m else None
            continue
        b = node.css_first("b") or node.css_first("strong")
        if day is None or b is None:
            continue
        label = clean_text(b.text()).strip(" :,")
        if not label or not text.startswith(clean_text(b.text()).strip()) or len(label) > 120:
            continue
        rest = text[len(clean_text(b.text()).strip()):].lstrip(" :,")
        rest = re.sub(r"\b([ap])\.\s?m\b(?:\s?\.)?", r"\1.m.", rest)
        st, et, a, b_end = find_time(rest)
        if town_labels:
            # Superior Telegram: "<b>Superior:</b> A craft fair is 9 a.m. ... at <place>."
            title = prose_title(rest, a)
            venue = venue_after(rest[b_end:] if a >= 0 else rest) or (venue_after(rest[:a], "at") if a > 0 else "")
            city, state = town_in(label)
            city = city or label                 # a town missing from our lists (Amnicon)
        else:
            # Pine Journal: "<b>Adult craft,</b> 4-6 p.m., Cloquet Public Library. Make ..."
            title = _cap(label)
            venue, city, state, ok = place_of(first_sentence(rest[b_end:]).lstrip(" ,") if a >= 0 else "")
            if not ok:
                continue
            if not city:
                city, state = town_in(rest[:300])
        if not title:
            continue
        out.append(Event(
            source_id="", title=title, start=datetime.combine(day, st or time.min),
            end=datetime.combine(day, et) if et else None, all_day=st is None,
            venue=venue, city=city, state=state, url=url, description=f"{label}: {rest}"[:600],
        ))
    return out


def parse_boldlead(html: str, story_date: date, url: str) -> list[Event]:
    from adapters.posts import find_dates
    tree = HTMLParser(html)
    out: list[Event] = []
    for p in tree.css("p"):
        b = p.css_first("b") or p.css_first("strong")
        if b is None:
            continue
        text = re.sub(r"\b([ap])\.\s?m\b(?:\s?\.)?", r"\1.m.", clean_text(p.text()))
        title = clean_text(b.text()).strip(" ,.:")
        if len(title) < 4 or len(title) > 100:
            continue
        dates = find_dates(text, story_date)
        # the first date is the item's; one already past ("will start on
        # Tuesday, Dec. 1 ... runs through March 2") is an ongoing program
        if not dates or dates[0][0] < story_date - timedelta(days=1):
            continue
        start_day, end_day, ds, de = dates[0]
        st, et, a, b_end = find_time(text[ds:])
        venue = venue_after(text[de:])
        city, state = town_in(venue + " " + text[:300])
        out.append(Event(
            source_id="", title=_cap(title), start=datetime.combine(start_day, st or time.min),
            end=datetime.combine(start_day, et) if et else None, all_day=st is None,
            venue=venue, city=city, state=state, url=url, description=text[:600],
        ))
    return out


class CalStoryAdapter:
    name = "calstory"

    def scrape(self, source: Source) -> AdapterResult:
        index = source.events_url or source.url
        r = fetch.get(index)
        if r is None:
            return AdapterResult(self.name, ok=False, detail="index page failed")
        echo = bool(_ECHO_LINK.search(r.text))
        links = _story_links(r.text, index, _ECHO_LINK if echo else _FORUM_LINK)[:STORIES]
        today = date.today()
        events: list[Event] = []
        for u in links:
            s = fetch.get(u)
            if s is None:
                continue
            pub = re.search(r'article:published_time"\s+content="(\d{4})-(\d{2})-(\d{2})', s.text)
            ref = date(int(pub[1]), int(pub[2]), int(pub[3])) if pub else today
            events += (parse_boldlead if echo else parse_forum)(s.text, ref, u)
        uniq = {}
        for e in events:
            uniq.setdefault((e.title.lower(), e.start), e)
        events = tag_from_source(list(uniq.values()), source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} items from {len(links)} {'Ely Echo' if echo else 'Forum'} stories")
