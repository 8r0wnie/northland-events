"""What a college or university calendar may put on the public calendar.

Campus calendars mix community events (concerts, plays, planetarium shows,
lectures, art openings, blood drives, home games) with student deadlines,
admissions recruiting and staff business. Sources with `category: college`
pass through `filter_college`, which drops:

  academic calendar   classes begin/end, last day to add/drop/withdraw,
                      registration, breaks, exams, campus closed, grades
  recruiting          info sessions, virtual or campus open houses, campus
                      visits and tours, transfer-centre and employer visits,
                      PSEO / concurrent-enrollment nights
  internal            meetings and senates, staff/faculty training, room
                      reservations, accreditation visits, pinning ceremonies,
                      commencement, appreciation days, study and tutoring
                      sessions, student-government tables
  elsewhere           events whose text names a US state other than MN, WI
                      or MI ("Alumni & Friends Event: Punta Gorda, FL"), or
                      whose venue is abroad (a conference in Zurich)
  cancelled entries

Where the calendar itself says who an event is for, the source asks for the
public events at the feed: UMD's LiveWhale category "Open to the Public",
UW-Superior's Tribe category `open-to-the-public` (athletics excluded, since
Sidearm already has them), Lake Superior College's "Community" audience, and
St. Scholastica's Trumba field "Is this event open to the public?". This
filter catches what those tags let through.
"""
from __future__ import annotations

import re

from models import Event

ACADEMIC = re.compile(
    r"\bclasses (?:begin|start|end|resume)\b|\b(?:begin|start|end) of (?:classes|term|semester)\b"
    r"|\b(?:semester|subterm|term|session [ivx\d]+) (?:classes )?(?:begins?|starts?|ends?)\b"
    r"|\blast day (?:of|to|for)\b|\bdrop/add\b|\badd/drop\b|\badd ?drop\b|\bwithdraw(?:al)?\b"
    r"|\bregistration\b|\bapplications? (?:to|for) graduate\b|\bacademic advis\w+\b|\badvisement\b"
    r"|\b(?:spring|fall|winter|summer|semester|thanksgiving|easter|holiday) break\b|\bno classes\b"
    r"|\b(?:final|end of course|midterm) exams?\b|\bfinals week\b|\bgrades? due\b"
    r"|\b(?:campus|college|offices?) closed\b|\bclosed for\b|\bduty day\b|\bcritical date\b",
    re.I)
RECRUITING = re.compile(
    r"\binfo(?:rmation(?:al)?)? sessions?\b|\bvirtual open house\b|\bcampus open house\b"
    r"|\b(?:program|admissions?) open house\b|\bcampus visit\b|\bvisit campus\b|\bcampus tours?\b"
    r"|\btransfer center\b|\bemployer on campus\b|\bpseo\b|\bconcurrent enrollment\b"
    r"|\bpreview day\b|\badmitted student\b|\bdiscover \w+ career\b",
    re.I)
INTERNAL = re.compile(
    r"\bmeetings?\b|\bsenate\b|\bstaff (?:training|development|meeting|day)\b|\bfaculty (?:meeting|development)\b"
    r"|\bprofessional development\b|\btraining\b|\breserved for\b|\breservation\b|\bblock for\b"
    r"|\baccreditation\b|\bpinning ceremony\b|\bcommencement\b|\bgraduation reception\b"
    r"|\bappreciation\b|\bstudy (?:abroad|buzz|session|hall|group)\b|\btutoring\b|\boffice hours\b"
    r"|\bstudent government\b|\bpress room\b|\bband practice\b|\bpractice\b|\bretiree\b"
    r"|\bdept\.?\b|\bdepartment meeting\b|\bsenior year experience\b|\bcapstone\b",
    re.I)
CANCELLED = re.compile(r"^\s*cancel+ed\b|\bcancel+ed\s*$|\bpostponed\b", re.I)
# ", FL" / ", Arizona": a state outside the three the calendar covers
_ABBR = (r"A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT"
         r"|V[AT]|W[AVY]")
_NAMES = (r"Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii"
          r"|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Mississippi"
          r"|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina"
          r"|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota"
          r"|Tennessee|Texas|Utah|Vermont|West Virginia|Wyoming")   # not Virginia (MN) or Washington (streets)
ELSEWHERE = re.compile(rf",\s*(?:(?:{_ABBR})(?![\w'’])|(?:{_NAMES})\b)")
# a venue abroad (conference listings: "3rd Global Summit on Neuroscience" in
# Zurich). Venue and address only: titles say "London Falling" (a book club)
ABROAD = re.compile(r"\b(?:Canada|Mexico|Switzerland|Zurich|Geneva|England|United Kingdom|Germany|France|"
                    r"Paris|Italy|Rome|Spain|Japan|Tokyo|China|India|Australia|Dubai|Singapore|Netherlands|"
                    r"Amsterdam|Vienna|Austria|Ireland|Dublin)\b")


# "UMD Men's Basketball vs St. Cloud State - Staff & Faculty Appreciation":
# a game keeps its promo night; only the trip placeholder goes
GAME = re.compile(r"\bvs\.?\s", re.I)
NOT_A_GAME = re.compile(r"\btrip\b|\bvs\.? (?:tba|tbd)\b", re.I)


def keep(e: Event) -> bool:
    t = e.title
    if (CANCELLED.search(t) or ELSEWHERE.search(f"{t} | {e.venue} | {e.address}")
            or ABROAD.search(f"{e.venue} | {e.address}")):
        return False
    if GAME.search(t):
        return not NOT_A_GAME.search(t)
    return not (ACADEMIC.search(t) or RECRUITING.search(t) or INTERNAL.search(t))


def filter_college(events: list[Event]) -> tuple[list[Event], int]:
    """(kept events, number dropped) for one college source."""
    kept = [e for e in events if keep(e)]
    return kept, len(events) - len(kept)
