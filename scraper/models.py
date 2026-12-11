"""Event model + normalization used across all adapters."""
from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, time, timedelta, UTC
from typing import Optional
from urllib.parse import unquote

from dateutil import parser as dateparser

# Coarse category buckets surfaced as UI filters. Adapters map raw site
# categories/keywords onto these; unknown -> "other".
CATEGORIES = [
    "music",        # concerts, live music, DJ
    "arts",         # theater, gallery, film, literary
    "family",       # kid/family friendly, story time
    "food-drink",   # tastings, dinners, brewery/winery
    "sports-rec",   # races, tournaments, outdoor recreation
    "community",    # civic meetings, fundraisers, markets, fairs, festivals
    "education",    # classes, workshops, lectures
    "holiday",      # seasonal / holiday celebrations
    "other",
]

_WS = re.compile(r"\s+")

# Keyword -> category evidence, scored by `category_scores` below (the list
# order only breaks exact ties). Multi-word phrases and keys with spaces are
# matched as substrings; single tokens on word boundaries; "re:" keys are
# regexes.
_CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("holiday", [
        "christmas", "halloween", "thanksgiving", "new year", "hanukkah", "easter",
        "4th of july", "fourth of july", "independence day", "valentine",
        "st. patrick", "st patrick", "tree lighting", "trunk or treat",
        "pumpkin patch", "santa", "holiday market", "holiday", "menorah", "kwanzaa",
        "nye", "new year's eve", "solstice", "winter lights", "christmas lights",
        "light display", "lights display",
    ]),
    ("music", [
        "music", "musician", "musicians", "band", "bands", "live band", "dj",
        "piano", "pianist", "guitar", "guitarist", "fiddle", "drumming",
        "drum circle", "choir", "choral", "caroling", "carolers", "sing-along",
        "singalong", "polka", "duo", "trio", "quartet", "quintet", "ensemble",
        "songs", "music bingo", "unplugged", "dueling pianos",
        "concert", "live music", "orchestra", "symphony", "chorale",
        "acoustic", "open mic", "openmic", "jam session", "karaoke", "vinyl",
        "hip hop", "hip-hop", " jazz", "blues band", "bluegrass", "folk music", "punk",
        "metal show", "tribute band", "singer-songwriter", "songwriter", "recital",
        "porchfest", "music festival", "opera", "feat.", "& friends", "residency",
        "cover band", "cover show", "tribute", "live at the",
        "live at", "live in the lounge",
    ]),
    ("arts", [
        "theatre", "theater", "musical", "playhouse", "gallery", "exhibit",
        "art opening", "art show", "artist reception", "film ", "movie", "cinema",
        "screening", "author", "poetry", "poems", "book club", "book signing",
        "literary", "storytelling", "dance ", "ballet", "improv", "comedy",
        "stand-up", "standup", "painting", "pottery", "watercolor", "printmaking",
        "sculpture", "plein air", "craft fair", "quilt", "photography exhibit",
        "art crawl", "art walk", "open studio", "a play", "the play", "arts center", "drag show", "drag night", "drag brunch", "nutcracker", "christmas carol",
        "re:\\bmusicals?\\b",
    ]),
    ("family", [
        "story time", "storytime", "story hour", "kids ", "kid's", "children",
        "toddler", "preschool", "all ages", "family fun", "family-friendly",
        "petting zoo", "playground", "egg hunt", "lego", "puppet", "youth ",
        "teen ", "baby ", "sensory-friendly", "family day",
    ]),
    ("food-drink", [
        "dinner", "brunch", "luncheon", "tasting", "wine ", "winery", "beer ",
        "brewery", "brewing", "taproom", "cocktail", "happy hour", "food truck",
        "farmers market", "farmers' market", "farmer's market", "supper", "pancake",
        "chili ", "bbq", "barbecue", "cook-off", "cookoff", "bake sale", "brewfest",
        "wine walk", "distillery", "mead", "cider", "potluck", "fish fry",
        "oktoberfest", "beer garden", "tap takeover",
    ]),
    ("sports-rec", [
        "5k", "10k", "half marathon", "marathon", "fun run", "color run", "glow run",
        " run", "run/walk", "walk/run", " ride", "bike ride", "tournament",
        "hockey", "basketball", "soccer",
        "re:(?<!board )(?<!video )(?<!card )(?<!trivia )\\bgames?\\b(?!\\s+night)", "baseball", "softball", "volleyball",
        "golf", "disc golf", "varsity", "re:\\bvs\\.?\\s", "pickleball",
        "ski ", "skiing", "snowshoe", "fat bike", "paddle", "kayak", "canoe", "hike",
        "fishing", "regatta", "yoga", "zumba", "bootcamp", "fitness", "workout",
        "rec league", "climbing", "curling", "bonspiel", "rodeo", "barrel racing", "derby", "race ",
    ]),
    ("education", [
        "workshop", "class", "seminar", "lecture", "training", "webinar",
        "info session", "informational meeting", "tutorial", "how to",
        "how-to", "certification", "course", "lesson", "presentation",
        "learn to", "demonstration", "info night", "orientation", "book talk",
    ]),
    ("community", [
        "festival", "fair", "parade", "fundraiser", "fund raiser", "benefit ",
        "gala", "market", "city council", "county board", "planning commission",
        "town board", "village board", "school board", " meeting", "board of",
        "committee", "public hearing", "forum", "celebration", "pride", "cleanup",
        "clean-up", "blood drive", "ceremony", "open house", "grand opening",
        "ribbon cutting", "town hall", "rummage", "garage sale", "flea market",
        "craft show", "vendor", "expo", "conference", "networking", "chamber",
        "volunteer", "clinic", "food shelf", "food drive", "auction", "raffle",
        "commission", "council", "caucus", "bingo", "trivia", "game night",
        "board game", "card game",
    ]),
]
def _key_re(kw: str) -> re.Pattern:
    if kw.startswith("re:"):
        return re.compile(kw[3:], re.I)
    if " " not in kw.strip() and not kw.startswith(" ") and not kw.endswith(" "):
        return re.compile(rf"\b{re.escape(kw)}\b", re.I)    # single word: whole word
    return re.compile(re.escape(kw), re.I)                  # phrase / spaced key: substring


_CAT_KEYS: list[tuple[str, list[re.Pattern]]] = [
    (cat, [_key_re(kw) for kw in kws]) for cat, kws in _CATEGORY_RULES]
_PRIORITY = {cat: i for i, (cat, _) in enumerate(_CATEGORY_RULES)}

# Scoring (smart context). Every category collects evidence instead of the
# first keyword winning:
#   - a keyword in the title is worth TITLE_W, in the description DESC_W
#     (first DESC_CHARS, at most DESC_CAP per category), in the venue VENUE_W;
#     a second title keyword of the same category adds only a quarter;
#   - what an event IS beats its theme or a catch-all: "holiday" evidence
#     counts x THEME_SCALE and "community" x CATCHALL_SCALE, so a Halloween
#     band show is music and a Christmas market is holiday, not community;
#   - in "Act @ Venue" / "Act at the Venue" titles the part after @ counts as
#     venue, and a named act playing a bar/lounge/brewery/taproom is live
#     music (owner corrections 2026-10-12: "Sidestreet Detour @ Silver Bay
#     Lounge" was community);
#   - music emoji in the title (🎵🎶🎸🎤🎹🥁🎻🎷🎺) are music evidence.
TITLE_W, DESC_W, VENUE_W = 3.0, 1.0, 1.0
DESC_CHARS, DESC_CAP = 600, 2.0
THEME_SCALE, CATCHALL_SCALE = 0.75, 0.7
_SCALE = {"holiday": THEME_SCALE, "community": CATCHALL_SCALE}
_NOT_FROM_VENUE = {"education", "community", "holiday", "family"}
_MUSIC_EMOJI = re.compile("[\U0001F3B5\U0001F3B6\U0001F3B8\U0001F3A4\U0001F3B9\U0001F941\U0001F3BB\U0001F3B7\U0001F3BA]")
_AT_VENUE = re.compile(r"^(?P<act>.{2,80}?)\s+(?:@|at the|at|plays(?: at)?(?: the)?)\s+(?P<venue>[A-Z0-9'\"].{2,80})$")
_BAR_VENUE = re.compile(
    r"\b(?:lounge|bar|tavern|saloon|pub|brewing|brewery|brewpub|taproom|tap room|winery|"
    r"distillery|cidery|supper club|roadhouse|grill|the riv|vfw|legion|club|inn|cafe|"
    r"coffee|riv|music hall|amphitheat(?:er|re)|bandshell|ballroom)\b", re.I)


def _hits(text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    if not text:
        return out
    hay = f" {text} "
    for cat, pats in _CAT_KEYS:
        n = sum(1 for p in pats if p.search(hay))
        if n:
            out[cat] = n
    return out


def category_scores(title: str, description: str = "", venue: str = "") -> dict[str, dict]:
    """category -> {"title": title score, "score": total}, both after scaling."""
    title = title or ""
    head, at_venue = title, ""
    m = _AT_VENUE.match(title.strip())
    if m:
        head, at_venue = m.group("act"), m.group("venue")
    # more keywords of one category add a little, not a full keyword each
    raw_t = {c: TITLE_W * (1 + 0.25 * (n - 1)) for c, n in _hits(head).items()}
    raw = dict(raw_t)
    for c, n in _hits(description[:DESC_CHARS] if description else "").items():
        raw[c] = raw.get(c, 0.0) + min(n * DESC_W, DESC_CAP)
    for c, n in _hits(f"{at_venue} {venue or ''}".strip()).items():
        if c not in _NOT_FROM_VENUE:          # "Golf Course", "Community Center"
            raw[c] = raw.get(c, 0.0) + VENUE_W
    music_t = 0.0
    if _MUSIC_EMOJI.search(title):
        music_t += TITLE_W
    if m and not _hits(head) and _BAR_VENUE.search(at_venue):
        music_t += TITLE_W                      # a named act at a bar = live music
    if music_t:
        raw_t["music"] = raw_t.get("music", 0.0) + music_t
        raw["music"] = raw.get("music", 0.0) + music_t
    return {c: {"title": raw_t.get(c, 0.0) * _SCALE.get(c, 1.0), "score": s * _SCALE.get(c, 1.0)}
            for c, s in raw.items()}


def _best(scores: dict[str, dict]) -> Optional[str]:
    if not scores:
        return None
    return max(scores, key=lambda c: (scores[c]["score"], scores[c]["title"], -_PRIORITY.get(c, 99)))


def infer_category(title: str, description: str = "", fallback: str = "other", venue: str = "") -> str:
    """The best-supported category for an event's text, or `fallback` when
    nothing in the title, description or venue points anywhere."""
    return _best(category_scores(title, description, venue)) or (
        fallback if fallback in CATEGORIES else "other")


def refine_category(current: str, title: str, description: str = "", venue: str = "") -> str:
    """Check a category an adapter (or a site's own tags) assigned against the
    event's text, for every source:
      - "other" is replaced by any evidence; "community" / "holiday" by title
        evidence or a description that says it more than once (a holiday
        tag is kept unless something more specific than community wins);
      - any other category is kept unless the title has no word for it while
        it clearly names another (a brewery listing everything as food-drink:
        "Monday Music @ Voyageur Brewing" -> music)."""
    scores = category_scores(title, description, venue)
    best = _best(scores)
    if not best:
        return current
    if current == "other":
        return best
    # a site's holiday / community tag gives way to the title, or to a
    # description that says it more than once - not to one stray word
    sure = scores[best]["title"] > 0 or scores[best]["score"] >= DESC_CAP
    if current == "community":
        return best if sure else current
    if current == "holiday":
        return best if sure and best not in ("community", "other") else current
    if best != current and scores.get(current, {}).get("title", 0.0) == 0.0 \
            and scores[best]["title"] >= TITLE_W * _SCALE.get(best, 1.0) \
            and best not in ("community", "holiday"):
        return best
    return current


# ── court cases (owner decision 2026-12-07: never on the calendar) ──────────
# County calendars list hearings and foreclosure sales ("Rocket Mortgage, LLC
# vs. Harkins, Kim AKA ..."). They name private people and aren't community
# events. A title is a case when it pairs "v." / "vs" with a legal party
# marker (LLC, Inc., N.A., AKA, et al, Estate of, State of <state>...), or
# names a court proceeding. Sponsor names are not party markers, so
# "Bulldogs vs Gophers" and "Credit Union Night: A vs B" stay.
_LEGAL_PARTY = (r"(?:\bL\.?L\.?C\b|\bL\.?L\.?P\b|\bInc\b\.?|\bN\.\s?A\b\.?|\bF\.?S\.?B\b|\bAKA\b|\ba/k/a\b"
                r"|\bet\s+al\b|\bEstate\s+of\b|\bTrustee\b|\bState\s+of\s+(?:Wisconsin|Minnesota|Michigan)\b"
                r"|\bCounty\s+of\s+\w+)")
_VERSUS = r"\bvs?\.?\s"
_COURT_CASE = re.compile(
    rf"{_LEGAL_PARTY}[^|]{{0,80}}{_VERSUS}|{_VERSUS}[^|]{{0,80}}{_LEGAL_PARTY}"
    r"|\b(?:foreclosure(?:\s+(?:sale|hearing|auction))?|sheriff'?s\s+sale|circuit\s+court|district\s+court"
    r"|small\s+claims|arraignment|sentencing|(?<!mock\s)(?:jury|court)\s+trial|probate\s+(?:hearing|court)"
    r"|eviction\s+hearing|motion\s+hearing|pre-?trial\s+(?:hearing|conference)|court\s+hearing"
    r"|injunction\s+hearing)\b",
    re.I)


def is_court_case(title: str) -> bool:
    """A court case or proceeding listed on a public calendar."""
    return bool(_COURT_CASE.search(title or ""))


# ── description cleanup ───────────────────────────────────────────────────────
# Every adapter's description passes through clean_description() (from
# Event.normalize), so junk is fixed in one place:
#   - HTML -> text with <style>/<script> CONTENTS dropped (Reif Center's page
#     builder puts CSS inside the description; stripping tags alone kept it);
#   - leftover CSS rule blobs ".x #y a{color:#fff;}" removed;
#   - page boilerplate labels (SPONSORED BY, KNOW BEFORE YOU GO, Read More,
#     Add to Calendar, ...) removed - matched only in label form, so a sentence
#     like "buy tickets at the door" is never touched;
#   - a description that just repeats the title first loses that copy;
#   - long text ends at a sentence break with "…", never mid-word.
DESC_MAX = 1200

# Text that says an event repeats. A timed event that carries it and spans
# more than SERIES_SPAN is a series published as one block (first class ->
# last class), which the calendar draws as a week-long bar.
_SERIES_TEXT = re.compile(
    r"\b(?:recurring|recurs|weekly|bi-?weekly|monthly|every\s+(?:other\s+)?(?:week|month|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?))\b", re.I)
SERIES_SPAN = timedelta(days=6)

# No community event starts between midnight and 5 AM. On a multi-day listing
# that hour is a placeholder (Visit Ashland's "3:00 am" roundup pages, CivicPlus
# writing a date-only start as 00:00); on a game it's a TBA time or a typo
# (Arbiter and Bound store "time TBA" as midnight; a school once entered a
# 4:30 PM game as 4:30 AM).
PLACEHOLDER_HOURS = time(5, 0)
_GAME_TITLE = re.compile(r"\b(?:vs?\.?|varsity)\s|\s@\s|\bat\s+\w+\s+(?:high\s+)?school\b", re.I)

_PCT = re.compile(r"%[0-9A-Fa-f]{2}")

_CLOCK = re.compile(r"(?<![\d:])(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*([ap])\.?\s*m\b\.?", re.I)
_CLOCK_CUE = re.compile(r"(?:show|starts?|begins?|performance|concert|game|puck drop|tip-?off)\W{0,4}$", re.I)


# "5:30–9:00 PM", "4 - 4:30 PM", "11-1 pm": the first time borrows the second's
# AM/PM (or the other one when it would come after the second: 11-1 PM is 11 AM)
_CLOCK_RANGE = re.compile(
    r"(?<![\d:])(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*(?:([ap])\.?\s*m\b\.?)?\s*(?:-|–|—|to|until|till)\s*"
    r"(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*([ap])\.?\s*m\b\.?", re.I)


def _t24(h: str, m: Optional[str], ap: str) -> time:
    return time(int(h) % 12 + (12 if ap.lower() == "p" else 0), int(m or 0))


def clock_times(text: str) -> set[time]:
    """Every clock time the text names, AM/PM resolved."""
    text = text or ""
    out = {_t24(m[1], m[2], m[3]) for m in _CLOCK.finditer(text)}
    for m in _CLOCK_RANGE.finditer(text):
        if not m[3]:
            first = (int(m[1]) % 12) * 60 + int(m[2] or 0)
            second = (int(m[4]) % 12) * 60 + int(m[5] or 0)
            ap = m[6] if first <= second else ("a" if m[6].lower() == "p" else "p")
            out.add(_t24(m[1], m[2], ap))
    return out


def time_from_text(text: str) -> Optional[time]:
    """The event's start time named in its text, if that's unambiguous: the
    only distinct clock time, or the one right after "show"/"starts"/...
    ("Doors 6 PM | Show 7 PM" -> 7 PM). None when unsure."""
    found = []
    for m in _CLOCK.finditer(text or ""):
        h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)
        t = time(h, int(m.group(2) or 0))
        cued = bool(_CLOCK_CUE.search(text[max(0, m.start() - 14):m.start()]))
        found.append((t, cued))
    distinct = {t for t, _ in found}
    if len(distinct) == 1:
        return distinct.pop()
    cued = {t for t, c in found if c}
    return cued.pop() if len(cued) == 1 else None

_CSS_RULE = re.compile(
    r"(?:[#.@][\w-][^{}<>]{0,300}|\b(?:a|p|div|span|body|html|h[1-6]|li|ul|ol|img|table|td|tr|section|button)\b[^{}<>]{0,300})"
    r"\{[^{}]{0,1200}\}")
_CSS_LEFTOVER = re.compile(r"(?:[\w-]+\s*:\s*[^;{}]{1,80};\s*){2,}")   # "color: #fff; font-size: 13px;"
_BOILERPLATE = re.compile(
    r"(?:^|(?<=[\s.!?:|]))(?:"
    r"SPONSORED BY|Sponsored [Bb]y:|PRESENTED BY:|KNOW BEFORE YOU GO|Know Before You Go|ABOUT THE (?:SHOW|EVENT|ARTIST)S?|"
    r"EVENT DETAILS|TICKETS(?= [A-Z])|BUY TICKETS|Buy Tickets|GET TICKETS|Get Tickets|"
    # link labels: Title Case / CAPS anywhere; lowercase only with an arrow or
    # at the very end ("Read more about the band" is a sentence, not a label)
    r"Read More(?: »| ›| →|\.\.\.|…)?|READ MORE|Learn More(?: »| ›| →)?|LEARN MORE|More Info(?:rmation)?(?: »)?|"
    r"(?:Read more|Learn more|More info|Continue reading)(?:\s*(?:»|›|→|\.\.\.|…)|\s*$)|"
    r"Continue Reading(?: »| →)?|Click [Hh]ere(?: for [Mm]ore [Ii]nfo(?:rmation)?| to [Rr]egister)?|"
    r"Add to (?:Google )?[Cc]alendar|Google Calendar|iCalendar|Outlook 365|Outlook Live|"
    r"Export \.ics [Ff]ile|Export to Outlook|Share [Tt]his [Ee]vent|View on [Mm]ap|"
    r"See (?:the )?flyer below(?: for additional information)?\.?"
    r")(?=$|[\s.!?:|»›→])")
_SENT_END = re.compile(r"[.!?…][\"”')\]]?(?=\s|$)")


def _html_to_text(value: str) -> str:
    if "<" not in value or not re.search(r"</?[a-zA-Z][^>]*>", value):
        return value
    from selectolax.parser import HTMLParser
    tree = HTMLParser(f"<div>{value}</div>")
    for sel in ("style", "script", "noscript", "svg", "template", "iframe"):
        for n in tree.css(sel):
            n.decompose()
    node = tree.body or tree.root
    return node.text(separator=" ") if node else value


def truncate_desc(text: str, limit: int = DESC_MAX) -> str:
    """Cut at a sentence break (or a word break) with '…', never mid-word."""
    if len(text) <= limit:
        return text
    head = text[:limit]
    ends = [m.end() for m in _SENT_END.finditer(head)]
    if ends and ends[-1] >= limit * 0.5:
        return head[:ends[-1]].rstrip()
    cut = head.rsplit(" ", 1)[0] if " " in head else head
    return cut.rstrip(" ,;:-–—") + "…"


def clean_description(value: Optional[str], title: str = "", limit: int = DESC_MAX) -> str:
    if not value:
        return ""
    text = str(value)
    # URL-encoded text ("The%20RBC%20Program%2F...", Revize): decode it, but
    # only when it's clearly encoded, so "50%" or "100%25 cotton" stay put
    if len(_PCT.findall(text)) >= 3 and text.count(" ") <= len(text) // 40:
        text = unquote(text)
    text = html.unescape(text)
    text = _html_to_text(text)
    text = html.unescape(text)
    for _ in range(4):                       # nested/adjacent rules peel off in passes
        new = _CSS_RULE.sub(" ", text)
        if new == text:
            break
        text = new
    text = _CSS_LEFTOVER.sub(" ", text)
    text = _BOILERPLATE.sub(" ", text)
    text = clean_text(text)
    text = re.sub(r"^[\s|:•·–—-]+", "", text)
    # "Wilson Fairchild Wilson Fairchild is more than..." -> drop the title copy
    if title and len(title) >= 4:
        t = re.escape(clean_text(title))
        # only a clear copy: "Title - ...", "Title: ...", or "Title Title is ..."
        stripped = re.sub(rf"^\s*{t}\s*(?:[-–—:|•]\s*|(?={t}\b))", "", text, count=1, flags=re.I)
        if len(stripped) >= 20 and stripped != text:
            text = stripped[0].upper() + stripped[1:]
    text = truncate_desc(text, limit)
    # a source that cut its own excerpt mid-word ("...The Statler Brothers w")
    if len(text) >= 150 and not re.search(r"[.!?…\"”')\]]$", text):
        ends = [m.end() for m in _SENT_END.finditer(text)]
        if ends and ends[-1] >= len(text) * 0.6:
            text = text[:ends[-1]]
        else:
            text = text.rsplit(" ", 1)[0].rstrip(" ,;:-–—") + "…"
    return text


def clean_text(value: Optional[str]) -> str:
    if not value:
        return ""
    value = html.unescape(value)
    value = unicodedata.normalize("NFKC", value)
    value = value.replace("​", "").replace("\xad", "")
    return _WS.sub(" ", value).strip()


_CENTRAL = None


def _to_local_naive(dt: datetime) -> datetime:
    """Aware -> America/Chicago wall time, then drop tzinfo. A value with an
    offset is an instant; "2026-12-09T13:45:00Z" is 7:45 AM here, not 13:45.
    (Until 2026-10-11 the offset was simply stripped, which put every
    UTC-stamped ChamberMaster/JSON-LD event 5-6 hours late.) A value already
    in local offset ("...-05:00" in summer) is unchanged."""
    global _CENTRAL
    if dt.tzinfo is None:
        return dt
    if _CENTRAL is None:
        from zoneinfo import ZoneInfo
        _CENTRAL = ZoneInfo("America/Chicago")
    return dt.astimezone(_CENTRAL).replace(tzinfo=None)


def from_epoch(seconds: float) -> datetime:
    """Unix time -> naive America/Chicago wall time. Never use a bare
    datetime.fromtimestamp(): it uses the machine's zone, which is Central on
    the owner's PC but UTC on GitHub Actions (events 5-6 h off in CI)."""
    from datetime import timezone as _tz
    return _to_local_naive(datetime.fromtimestamp(seconds, tz=_tz.utc))


def parse_dt(value, *, default_tz=None, dayfirst=False) -> Optional[datetime]:
    """Best-effort parse of a date/datetime string or object.

    Always returns a naive datetime (wall-clock time as published) — every
    adapter and Event.normalize() assumes naive throughout, and a source that
    mixes offset-bearing and offset-free strings (JSON-LD startDate/endDate is
    a repeat offender) would otherwise produce a naive/aware pair that crashes
    the < comparison in normalize().
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return _to_local_naive(value)
    if isinstance(value, date):
        return datetime.combine(value, time.min)
    try:
        dt = dateparser.parse(str(value), dayfirst=dayfirst, fuzzy=True)
    except (ValueError, OverflowError, TypeError):
        return None
    return _to_local_naive(dt) if dt else dt


def fingerprint_of(title: str, day: str, city: str) -> str:
    """Event.fingerprint from plain values (`day` is YYYY-MM-DD), for records
    that are dicts, such as review-queue items (archive.py)."""
    key = "|".join([re.sub(r"[^a-z0-9]", "", (title or "").lower()), day or "",
                    re.sub(r"[^a-z0-9]", "", (city or "").lower())])
    return hashlib.sha1(key.encode()).hexdigest()[:16]


@dataclass
class Event:
    source_id: str
    title: str
    start: datetime
    end: Optional[datetime] = None
    all_day: bool = False
    venue: str = ""
    city: str = ""
    state: str = ""          # MN | WI | MI
    area: str = ""            # filter label inherited from the source, adapters may override
    address: str = ""
    url: str = ""             # canonical link to the event detail page
    description: str = ""
    category: str = "other"
    price: str = ""           # free-form ("Free", "$10", "$5-$20")
    image: str = ""
    # True when the adapter inferred this event from free text (news posts,
    # page prose) rather than a structured calendar. A single-source inferred
    # event always goes to the review queue, whatever the source's trust tier.
    inferred: bool = False
    # Start times when one source lists the same event several times a day
    # ("7:30 AM", "11:15 AM"); set by collapse.py, empty otherwise.
    times: list = field(default_factory=list)
    scraped_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"))

    def normalize(self) -> "Event":
        self.title = clean_text(self.title)
        self.venue = clean_text(self.venue)
        self.city = clean_text(self.city)
        self.area = clean_text(self.area)
        self.address = clean_text(self.address)
        self.description = clean_description(self.description, self.title)
        self.price = clean_text(self.price)
        if self.category not in CATEGORIES:
            self.category = "other"
        # Check every adapter's category against the event's own words
        # (weak defaults are replaced, strong ones only on clear title evidence).
        self.category = refine_category(self.category, self.title, self.description, self.venue)
        if self.end and self.end < self.start:
            self.end = None
        if self.looks_like_series_span():
            self.end = None          # keep the first occurrence, not a bar to the last
        self._fix_year_typo()
        self._fix_midnight_placeholder()
        self._fix_small_hours_placeholder()
        self._fix_ampm_against_text()
        return self

    def _fix_ampm_against_text(self) -> None:
        """A start time the event's own words contradict by exactly 12 hours is
        an AM/PM slip (AllEvents: "Big Band Ball" listed 5:30 AM, its text says
        "5:30–9:00 PM"; Wild State: Plant Bingo 6 AM, text "Game 1: 6–8 PM").
        Only when the listed time appears nowhere in the text and the flipped
        one does; never into the small hours."""
        if self.all_day or not self.start or self.times:
            return
        named = clock_times(f"{self.title}\n{self.description}")
        s = self.start.time()
        if not named or s in named:
            return
        flip = time((s.hour + 12) % 24, s.minute)
        if flip not in named or flip < PLACEHOLDER_HOURS:
            return
        self.start = datetime.combine(self.start.date(), flip)
        e = self.end
        if e and e.date() == self.start.date() and e <= self.start:
            e_flip = time((e.hour + 12) % 24, e.minute)
            self.end = datetime.combine(e.date(), e_flip) if e_flip in named and e_flip > flip else None

    def _fix_year_typo(self) -> None:
        """A one-session event whose end landed on the same date a year (or
        more) later (Mercer: a 1-hour talk "Dec 18 2026 - Dec 18 2027") is a
        typo in the year: end it the same day."""
        s, e = self.start, self.end
        if (s and e and not self.all_day and e - s > timedelta(days=300)
                and (e.month, e.day) == (s.month, s.day) and e.time() > s.time()):
            self.end = datetime.combine(s.date(), e.time())

    def _fix_small_hours_placeholder(self) -> None:
        """See PLACEHOLDER_HOURS. A multi-day event starting before 5 AM is a
        date range; a game starting then has no real time (date-only, unless
        its text names one)."""
        if self.all_day or not self.start or self.start.time() >= PLACEHOLDER_HOURS:
            return
        if self.end and self.end.date() > self.start.date():
            self.all_day = True
            last = self.end.date()
            if self.end.time() < PLACEHOLDER_HOURS:
                last -= timedelta(days=1)       # "Dec 20 3 AM - Dec 25 3 AM": through the 24th
            self.start = datetime.combine(self.start.date(), time(0, 0))
            self.end = datetime.combine(last, time(23, 59, 59)) if last > self.start.date() else None
            return
        if self.category == "sports-rec" and _GAME_TITLE.search(self.title):
            t = time_from_text(f"{self.title}\n{self.description}")
            if t and t >= PLACEHOLDER_HOURS:
                self.start, self.end = datetime.combine(self.start.date(), t), None
            else:
                self.start, self.end = datetime.combine(self.start.date(), time(0, 0)), None
                self.all_day = True

    def _fix_midnight_placeholder(self) -> None:
        """Many sources write "no time given" as 00:00 (Visit Duluth: start =
        end = midnight). Shown as-is that's a fake "12:00 AM". A midnight start
        with no real end is date-only: take the time from the description if it
        names one clearly, else make the event all-day. Midnight-to-midnight
        across days is a date range: all-day."""
        if self.all_day or not self.start or self.start.time() != time(0, 0):
            return
        end = self.end
        if end and end.time() >= time(23, 59):
            self.all_day = True         # 00:00 -> 23:59: the whole day, or a date range
            self.end = end if end.date() > self.start.date() else None
            return
        if end and end.time() == time(0, 0) and end.date() > self.start.date():
            self.all_day = True
            self.end = datetime.combine(end.date() - timedelta(days=1), time(23, 59, 59))
            if self.end <= self.start:
                self.end = None
            return
        if end and end != self.start:
            return                      # a real end time: a genuine midnight start
        t = time_from_text(f"{self.title}\n{self.description}")
        if t:
            self.start = datetime.combine(self.start.date(), t)
            self.end = None
        else:
            self.all_day = True
            self.end = None

    def looks_like_series_span(self) -> bool:
        """A repeating event whose end is the series' last date, not this
        occurrence's. Adapters should expand the series; this is the backstop."""
        return bool(self.end and self.start and not self.all_day
                    and self.end - self.start > SERIES_SPAN
                    and _SERIES_TEXT.search(f"{self.title}\n{self.description}"))

    @property
    def fingerprint(self) -> str:
        """Stable identity for cross-source dedup: same title + same day + same city."""
        return fingerprint_of(self.title, self.start.date().isoformat() if self.start else "",
                              self.city)

    def is_valid(self) -> bool:
        return bool(self.title) and isinstance(self.start, datetime)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["start"] = self.start.isoformat() if self.start else None
        d["end"] = self.end.isoformat() if self.end else None
        d["fingerprint"] = self.fingerprint
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Optional["Event"]:
        start = parse_dt(d.get("start"))
        if not start:
            return None
        ev = cls(source_id=d.get("source_id", ""), title=d.get("title", ""), start=start)
        ev.end = parse_dt(d.get("end"))
        for f in ("all_day", "venue", "city", "state", "area", "address", "url",
                  "description", "category", "price", "image", "inferred", "times"):
            if d.get(f) is not None:
                setattr(ev, f, d[f])
        return ev
