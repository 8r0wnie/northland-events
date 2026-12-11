"""Ironwood Daily Globe weekly "Community Calendar" story.

The Globe has no event calendar: each Thursday it prints a "Community
Calendar" story, listed newest first at /section/calendar
(links /story/YYYY/MM/DD/calendar/community-calendar/NNNNN.html). The story
body is server-rendered in `div.c-box`, one paragraph per item:

    <P><strong>Daily </strong></P>
    <P><strong>Wakefield's Winter Wonderlights,</strong> 5 to 9 p.m. daily until Dec. 31, ...</P>
    <P><strong>Thursday, Dec. 17</strong></P>
    <P><strong>Red Light Rally Parade</strong>, 6 p.m., Downtown Hurley. This year's theme ...</P>
    <P><strong>Government</strong></P>
    <P><strong>Bessemer Township Board</strong>, 5 p.m., Township Hall, Ramsay.</P>

A paragraph that is only bold text is a heading: a day ("Thursday, Dec. 17",
no year: the story's year, or the next one when the month is earlier), "Daily"
(items that run "until <date>", read as one span from the story date), or
"Government" (meetings, category community). Other paragraphs are items: the
bold text is the title, the rest "time, place. details". The time is the
first one with a.m./p.m. or noon (phone numbers come first sometimes), and
the place is the text after it up to the end of that sentence. Times marked
EST/EDT (Ontonagon County is on Eastern time) move back an hour.

Out-of-DMA towns the Globe also covers (Ontonagon County, Vilas County) are
dropped; an item whose town isn't recognised is kept (the paper is local).
12-step meetings and support groups are dropped by main.NOT_PUBLIC (Rule 15).
robots.txt asks for Crawl-delay: 10; a run is 1 section page + 2 stories.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

from selectolax.parser import HTMLParser

from models import Event, clean_text
from registry import Source
from adapters.base import AdapterResult, tag_from_source
from adapters.duluthreader import _ONE, parse_times
import fetch

STORIES = 2      # the newest story covers the coming week; the one before fills the gap
_STORY = re.compile(r"https?://[^\"'\s>]+/story/(\d{4})/(\d{2})/(\d{2})/calendar/[^\"'\s>]+\.html", re.I)
_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_DAY = re.compile(r"^(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)[a-z]*\.?,?\s+"
                  r"([a-z]{3})[a-z]*\.?\s+(\d{1,2})\b", re.I)
_UNTIL = re.compile(r"\buntil\s+([a-z]{3})[a-z]*\.?\s+(\d{1,2})\b", re.I)
_RANGE_AP = re.compile(_ONE + r"\s*(?:-|–|to)\s*" + _ONE, re.I)
_SINGLE_AP = re.compile(_ONE, re.I)
# a sentence ends at ". " unless the word before is an abbreviation
_ABBR = {"st", "ave", "rd", "dr", "ln", "hwy", "mt", "e", "w", "n", "s",
         "co", "ft", "no", "jr", "sr", "u", "p", "mr", "mrs", "ms", "rev", "sgt", "lt", "capt", "i"}

# Towns the Globe covers. In the DMA: Gogebic County MI and Iron County WI.
_IN = {t: "MI" for t in ("ironwood township", "ironwood", "bessemer", "wakefield",
                         "watersmeet", "marenisco", "ramsay", "erwin", "anvil")}
_IN.update({t: "WI" for t in ("hurley", "mercer", "montreal", "pence", "saxon",
                              "gile", "kimball", "upson", "iron belt", "oma")})
def _more_towns() -> None:
    """Other DMA towns the Globe mentions (Ashland, Washburn...): evvnt's list."""
    from adapters.evvnt import _TOWN_STATE
    from adapters.exploremn import DMA_TOWNS
    for t, st in _TOWN_STATE.items():
        _IN.setdefault(t, st)
    for t in DMA_TOWNS:                 # Minnesota towns (Pine Knot: Cloquet, Carlton...)
        _IN.setdefault(t, "MN")


_more_towns()
_OUT = ("ontonagon", "bergland", "white pine", "mass city", "greenland", "rockland",
        "boulder junction", "presque isle", "land o' lakes", "lac du flambeau",
        "manitowish waters", "eagle river", "minocqua")


def _md(mon: str, day: str, ref: date) -> date | None:
    m = _MONTHS.get(mon.lower()[:3])
    if not m:
        return None
    try:
        d = date(ref.year, m, int(day))
    except ValueError:
        return None
    return d.replace(year=ref.year + 1) if d < ref - timedelta(days=60) else d


def find_time(text: str) -> tuple[time | None, time | None, int, int]:
    """First time in an item -> (start, end, span start, span end) in `text`.
    Phone numbers ("906-932-4325") are skipped: a time needs am/pm or noon."""
    t = text.lower().replace("a.m.", "am").replace("p.m.", "pm")
    t = re.sub(r"\bnoon\b", "12pm", t)
    best = None
    for m in _RANGE_AP.finditer(t):
        if m[6]:
            best = m
            break
    for m in _SINGLE_AP.finditer(t):
        if m[3]:
            if best is None or m.start() < best.start():
                best = m
            break
    if best is None:
        return None, None, -1, -1
    st, et = parse_times(best[0])
    # map the match back to `text`: count characters by re-normalising prefixes
    start = _orig_index(text, best.start())
    end = _orig_index(text, best.end())
    return st, et, start, end


def _orig_index(text: str, i_norm: int) -> int:
    """Index in `text` matching index `i_norm` of the normalised string."""
    j = n = 0
    low = text.lower()
    while j < len(text) and n < i_norm:
        if low.startswith("a.m.", j) or low.startswith("p.m.", j):
            j, n = j + 4, n + 2
        elif low.startswith("noon", j) and (j == 0 or not low[j - 1].isalpha()):
            j, n = j + 4, n + 4
        else:
            j, n = j + 1, n + 1
    return j


def first_sentence(text: str) -> str:
    """Text up to the first sentence end, skipping 'St.', 'E.', 'Wis.'..."""
    for m in re.finditer(r"\.(?=\s+|$)", text):
        word = re.search(r"([A-Za-z]+)$", text[:m.start()])
        if word and word[1].lower() in _ABBR:
            continue
        return text[:m.start()]
    return text


def is_out(text: str) -> bool:
    low = text.lower()
    return any(re.search(r"\b" + re.escape(t) + r"\b", low) for t in _OUT)


def town_in(text: str) -> tuple[str, str]:
    """The last DMA town named in `text` -> ('Ironwood', 'MI'), else ('', '')."""
    low = text.lower()
    best = None
    for t, st in _IN.items():
        for m in re.finditer(r"\b" + re.escape(t) + r"\b", low):
            if best is None or m.start() > best[0] or (m.start() == best[0] and len(t) > len(best[1])):
                best = (m.start(), t, st)
    return (best[1].title(), best[2]) if best else ("", "")


def place_of(text: str) -> tuple[str, str, str, bool]:
    """'Salem Lutheran Church, Ironwood' -> (venue, city, state, in_dma)."""
    place = clean_text(text.split(";")[0]).strip(" ,;")
    if is_out(place):
        return place, "", "", False
    city, state = town_in(place)
    if not state and re.search(r"\bWis\b\.?", place):
        state = "WI"
    venue = re.sub(r",?\s*Wis\.?$", "", place).strip(" ,")
    venue = re.sub(r"^(?:located\s+(?:at\s+)?|from\s+|at\s+(?:the\s+)?)", "", venue, flags=re.I)
    if re.match(r"^(?:the\s+)?(?:first|second|third|fourth|last|every|each)\b|^\w+days\b", venue, re.I):
        venue = ""     # "the third Wednesday of the month", "Mondays": a schedule, not a place
    if re.match(r"^\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}", venue) or venue in (")", "("):
        venue = ""     # a phone number, not a place
    if city and venue.lower().endswith(", " + city.lower()):
        venue = venue[: -len(city) - 2]
    return venue, city, state, True


def plain_title(text: str) -> str:
    """The words before an item's time: 'Community lunch at the Cloquet VFW.
    Social hour ' -> 'Community lunch at the Cloquet VFW'; 'Holiday tea ' -> 'Holiday tea'."""
    t = first_sentence(text).strip()
    t = re.sub(r"\s*(?:,|\bis\b|\bare\b|\bfrom\b|\bat\b|\bstarting\b|\bbegins?\b)\s*$", "", t, flags=re.I).strip(" ,;:-")
    t = re.sub(r"\s*(?:,|\bis\b|\bfrom\b)\s*$", "", t, flags=re.I).strip(" ,;:-")
    return t if 3 <= len(t) <= 120 else ""


def parse_story(html: str, story_date: date, url: str) -> list[Event]:
    box = HTMLParser(html).css_first("div.c-box")
    if box is None:
        return []
    out: list[Event] = []
    day: date | None = None
    section = ""
    for p in box.css("p"):
        strong = p.css_first("strong")
        whole = clean_text(p.text())
        if not whole:
            continue
        whole = re.sub(r"\b([ap])\.\s?m\b(?:\s?\.)?", r"\1.m.", whole)    # "a.m .", "a.m ;"
        if not strong:
            # Pine Knot: plain paragraphs. "FRIDAY, DEC. 11" is a heading;
            # an item is "Title 7 p.m., place. Details": the title is the
            # text before the time.
            m = _DAY.match(whole)
            if m and len(whole) <= 30:
                day = _md(m[1], m[2], story_date) or day
                section = ""
                continue
            if day is None:
                continue
            _, _, a0, _ = find_time(whole)
            if a0 <= 0:
                continue
            head = plain_title(whole[:a0])
            if not head:
                continue
            rest = whole[a0:]
            head, rest = head, rest
        else:
            head = clean_text(strong.text())
            rest = clean_text(whole[len(head):]) if whole.startswith(head) else ""
        if not rest.strip(" .,"):
            # heading paragraph
            m = _DAY.match(head)
            if m:
                day = _md(m[1], m[2], story_date) or day
                section = ""
            elif head.lower().startswith("daily"):
                day, section = None, "daily"
            elif head.lower().startswith("government"):
                section = "government"
            continue
        title = re.sub(r",([”\"])$", r"\1", head.rstrip(" ,;:."))     # 'Movie “The Santa Clause,”'
        if not title:
            continue
        rest = rest.lstrip(" ,;:")
        first, last = day, None
        if section == "daily":
            u = _UNTIL.search(rest)
            if not u:
                continue
            first, last = story_date, _md(u[1], u[2], story_date)
            if not last or last < first:
                continue
        if first is None:
            continue
        st, et, a, b = find_time(rest)
        venue = city = state = ""
        ok = True
        if a >= 0:
            # "Pioneer Park Apartments, Ironwood, 9 to 9:30 a.m.; ..." names
            # the place first; usually it follows: "6 p.m., Downtown Hurley."
            pre = re.sub(r"\s*\bfrom\s*$", "", rest[:a]).strip(" ,;")
            after = first_sentence(rest[b:]).lstrip(" ,")
            after = re.sub(r"^(?:E[SD]T|daily(?: until [a-z]+\.? \d+)?)\b\s*,?\s*", "", after, flags=re.I)
            use_pre = pre and (town_in(pre)[0] or is_out(pre) or not after.strip(" ;"))
            venue, city, state, ok = place_of(pre if use_pre else after)
            if re.search(r"\bE[SD]T\b", rest[b:b + 8]) and st:
                shift = lambda t: (datetime.combine(first, t) - timedelta(hours=1)).time()
                st, et = shift(st), (shift(et) if et else None)
        if not ok or is_out(rest[:a] if a >= 0 else ""):
            continue
        if not city:
            city, state = town_in(title)
        if section == "daily":
            venue = ""
        if last:   # a "Daily ... until" run: one span
            start = datetime.combine(first, time.min)
            end, all_day = datetime.combine(last, time.min), True
        else:
            start = datetime.combine(first, st or time.min)
            end = datetime.combine(first, et) if et else None
            all_day = st is None
        out.append(Event(
            source_id="", title=title, start=start, end=end, all_day=all_day,
            venue=venue if a >= 0 else "", city=city, state=state, url=url,
            description=whole,
            category="community" if section == "government" else "other",
        ))
    return out


def story_links(html: str) -> list[tuple[date, str]]:
    seen, out = set(), []
    for m in _STORY.finditer(html):
        url = m[0].replace("HTTPS://", "https://")
        if "community-calendar" not in url.lower() or url in seen:
            continue
        seen.add(url)
        out.append((date(int(m[1]), int(m[2]), int(m[3])), url))
    return sorted(out, reverse=True)


class DailyGlobeAdapter:
    name = "dailyglobe"

    def scrape(self, source: Source) -> AdapterResult:
        section = source.events_url or "https://www.yourdailyglobe.com/section/calendar"
        r = fetch.get(section)
        if r is None:
            return AdapterResult(self.name, ok=False, detail="section page failed")
        if "/page/" in section:
            # one standing calendar page, replaced each week (Pine Knot News)
            events = tag_from_source(parse_story(r.text, date.today(), section), source)
            return AdapterResult(self.name, events=events, ok=bool(events),
                                 detail=f"{len(events)} items from the calendar page")
        links = story_links(r.text)[:STORIES]
        events: list[Event] = []
        for d, url in links:
            s = fetch.get(url)
            if s is not None:
                events.extend(parse_story(s.text, d, url))
        # the two stories overlap: keep one copy per title and start
        uniq = {}
        for e in events:
            uniq.setdefault((e.title.lower(), e.start, e.end), e)
        events = tag_from_source(list(uniq.values()), source)
        return AdapterResult(self.name, events=events, ok=bool(events),
                             detail=f"{len(events)} items from {len(links)} stories")
