"""What a school calendar may put on the public calendar (owner decision 2026-12-06).

School district calendars mix public events with internal ones. For sources
with `category: school` the owner chose:

  keep   arts & community events (concerts, plays, art shows, open houses,
         fundraisers, community ed, graduation), school board meetings (and
         their committees), and HOME athletic games
  drop   internal days (no school, breaks, early release, staff development,
         grading, conferences, testing, report cards), practices and
         rehearsals, cancelled entries, AWAY games, and sub-varsity games
         when the level is stated (JV, middle school, elementary)

Away games are written several ways (seen 2026-12-06):
  "Basketball: Girls JV vs. Barron (Away)"                SharpSchool (Hayward)
  "Girls Basketball @ Ely. JV 5:45/V 7:15"                hand-typed (Cromwell, Mellen)
  "Girls Basketball: Solon Springs vs Bayfield (Varsity)" rSchoolToday: AWAY vs HOME,
                                                          LOCATION = the home school
"@ 6:30pm" is a time, not a place. In rSchoolToday's "A vs B" the school
whose calendar it is ("own") is the team that appears in most of them.
"""
from __future__ import annotations

import re
from collections import Counter

from models import Event

INTERNAL = re.compile(
    r"\bno school\b|\bschool resumes\b|\bschool(?:/offices)? closed\b|\boffices? closed\b"
    r"|\b(?:winter|spring|summer|christmas|thanksgiving|mid[- ]?winter|holiday) break\b"
    r"|\bearly (?:release|dismissal|out)\b|\blate start\b|\bhalf day\b"
    r"|\bin-?service\b|\bstaff (?:development|day|workshop|meeting)\b|\bteacher (?:work ?days?|workshop|days?|prep)\b"
    r"|\bprofessional development\b|\bpd day\b|\bgrading day\b|\bcomp day\b|\bplc\b"
    r"|\b(?:end|beginning|start) of (?:the )?(?:\d\w* )?(?:quarter|trimester|semester|rotation|term)\b"
    r"|\b(?:quarter|trimester|semester|rotation) \d* ?(?:begins|ends)\b|\bbeginning rotation\b"
    r"|\breport cards?\b|\bgrades? due\b|\bmidterms?\b|\bconferences?\b"
    r"|\b(?:act|mca|fast|map|ap|aspire|forward|accuplacer) (?:test|testing|exams?)\b|\btesting\b"
    r"|\bpictures?\b|\bpicture day\b|\bretakes?\b"
    r"|\bpractice\b|\brehearsal\b|\bscrimmage\b|\bbusy\b|\bmenus?\b"
    # daily meal menus ("Breakfast: Mini Waffles Lunch: Chicken Patty/Bun", Esko);
    # community meals ("Family Breakfast", "Breakfast with Santa") stay
    r"|^\s*(?:hot\s+)?(?:breakfast|lunch)\s*:"
    r"|\bdental\b|\bscreenings?\b|\bphysicals?\b|\bimmunizations?\b|\bfield trip\b"
    r"|^\s*ost\b|\bbackcourt\b|\bunnamed event\b|\btrip\b|\b(?:team|cheer) meal\b"
    r"|\bprac\b|\btutoring\b|\bhomework\b|\bfinal exams?\b|\bxello\b|\bsloyd\b"
    # observance and recognition days on district calendars (Hurley, Nashwauk-Keewatin)
    r"|\b(?:appreciation|recognition|awareness|remembrance|rememberance) (?:day|week|month)\b"
    r"|'s birthday\b|’s birthday\b|\barbor day\b|\bpatriots['’] day\b|\bpulaski day\b|\bcreed day\b"
    r"|\bnurses['’]? day\b|\bbus driver appreciation\b"
    r"|^\s*cancel+ed\b|\bcancel+ed\s*$|\bpostponed\b", re.I)

# a meeting stays only when it's a public board / committee / hearing
MEETING = re.compile(r"\bmeeting\b", re.I)
PUBLIC_MEETING = re.compile(r"\bboard\b|\bcommittee\b|\bbudget\b|\btruth in taxation\b|\bpublic hearing\b"
                            r"|\bpolicy\b|\bfinance\b|\bpersonnel\b|\bannual meeting\b|\bcommittee of the whole\b",
                            re.I)

SPORT = re.compile(
    r"\b(?:basketball|b-ball|bb[bg]?|g?bb|volleyball|football|soccer|hockey|wrestling|baseball|softball|"
    r"track|cross country|swim\w*|dive|diving|tennis|golf|gymnastics|dance team|nordic|alpine|ski\w*|"
    r"clay target|trap|archery|bowling|lacrosse|cheer\w*)\b", re.I)
SUB_VARSITY = re.compile(
    r"\((?:jv\d?|junior varsity(?: \d)?|c[- ]team|b[- ]squad|middle school|ms|elementary|freshman|"
    r"\d\w* grade|jh|junior high)\)|\[jv\d?\]|\bjv\d?\b(?!\s*\d)|\bjunior varsity\b|\bmiddle school\b|\bms\b|\bjh\b|"
    r"\b\d(?:st|nd|rd|th)(?:/\d\w*)? (?:grade |gr\.? )?(?:boys|girls|gbb|bbb|bb)\b|\belem(?:entary|\.)?\b",
    re.I)
# "JH 5:45/JV 5:45/V 7:15": a game night that includes varsity
VARSITY = re.compile(r"(?<!junior )\bvarsity\b|\(v\)|(?:^|[\s/])V\s*\d", re.I)
AWAY = re.compile(r"(?i:\(away\))|\s@\s*(?!\d)|^@|\bat\s+(?=[A-Z])"
                  r"|(?i:\b(?:games?|meet|match|tournament))\s+in\s+(?=[A-Z])")   # "b-ball games in Ontonagon"
ELSEWHERE = re.compile(r"\s@\s*(?=[A-Za-z])(?!(?i:home)\b)")   # "All-State Band @ Eau Claire" (not "@ 6:30pm")
# "(Home)", "here", and South Shore's "MSBBB vs Mellen @ Home"
HOME = re.compile(r"\(home\)|\bhere\b|@\s*home\b|\bat home\b", re.I)
# a multi-team event named for its host: "Menomonie Holiday Tournament",
# "Barron Triangular", "Oredocker Small School Invite". Home only when it
# carries the school's own name ("Spooner Quad").
HOSTED = re.compile(r"\b(?:tournament|invite|invitational|classic|quad|triangular|multi|relays|meet|"
                    r"jamboree|shootout|showcase)\b", re.I)
# a synced copy with no opponent ("Basketball: Boys Varsity Game") beside the named entry
GENERIC_GAME = re.compile(r"^[\w &]+:\s*(?:boys|girls)\s+[\w ]*\bgame\s*$", re.I)
VS = re.compile(r"(?:^|:\s*)(?P<a>[A-Z][\w.'&/ -]{1,40}?)\s+vs\.?\s+(?P<b>[A-Z][\w.'&/ -]{1,40}?)\s*(?:\(|$)")


def own_team(events: list[Event], area: str = "") -> str:
    """The calendar's own team: its town when that is a team name in the
    "A vs B" titles, else the team named in most of them."""
    c: Counter = Counter()
    for e in events:
        m = VS.search(e.title)
        if m:
            c[m.group("a").strip().lower()] += 1
            c[m.group("b").strip().lower()] += 1
    area = (area or "").strip().lower()
    if area and area in c:
        return area
    return c.most_common(1)[0][0] if c else ""


def is_home_game(e: Event, own: str) -> bool:
    t = e.title
    if HOME.search(t):
        return True
    if AWAY.search(t):
        return False
    loc = f"{e.venue} {e.address}".lower()
    m = VS.search(t)
    if m and own:
        a, b = m.group("a").strip().lower(), m.group("b").strip().lower()

        def is_own(team: str) -> bool:                # co-ops: "Hibbing/Chisholm", "Chisholm/North Woods"
            return team == own or own in [p.strip() for p in team.split("/")]
        if is_own(a) or is_own(b):
            if loc.strip():
                return own.split()[0] in loc          # LOCATION names the home school
            return is_own(b)                          # rSchoolToday / Bound: AWAY vs HOME
    if loc.strip() and own and own.split()[0] not in loc and re.search(r"high school|school|gym", loc):
        return False                                  # played at another school
    if not m and own and HOSTED.search(t) and own.split()[0] not in t.lower():
        return False                                  # another school's tournament / invite
    return True                                       # "vs. Northwood": a home game


def keep(e: Event, own: str, home_known: bool = False) -> bool:
    t = e.title
    if INTERNAL.search(t):
        return False
    if MEETING.search(t) and not PUBLIC_MEETING.search(t):
        return False
    if SPORT.search(t) or VS.search(t):
        if SUB_VARSITY.search(t) and not VARSITY.search(t):
            return False
        return True if home_known else is_home_game(e, own)
    return not ELSEWHERE.search(t)


def filter_school(events: list[Event], area: str = "", home_known: bool = False) -> tuple[list[Event], int]:
    """(kept events, number dropped) for one school source. `area` (the
    source's town) stands in for the team name when no "A vs B" titles say it.
    `home_known`: the adapter already kept only home games from structured
    data (Bound's HomeFlag), so titles aren't second-guessed."""
    own = own_team(events, area) or (area or "").strip().lower()
    kept = [e for e in events if keep(e, own, home_known)]
    named_days = {e.start.date() for e in kept if SPORT.search(e.title) and not GENERIC_GAME.match(e.title)}
    kept = [e for e in kept if not (GENERIC_GAME.match(e.title) and e.start.date() in named_days)]
    return kept, len(events) - len(kept)
