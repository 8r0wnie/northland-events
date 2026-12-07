"""PBS North tabling opportunities: which events, how sure, how good a fit.

Scope was set by PBS North: fairs, festivals and community celebrations;
expos, health fairs and resource days; parades and large outdoor gatherings.
Farmers markets are excluded on purpose (recurring, small footprint).

This only annotates events. It never filters the public calendar. The fields
ride along in site/data/events.json and only the private, passphrase-gated
site/tabling.html reads them.

Three questions, answered separately (owner request 2026-12-07):

1. **Is it a candidate?** The event's *title* names a fair, festival, expo,
   show, parade or community celebration (descriptions mention "Bayfront
   Festival Park" or a band's festival tour in passing), or its description
   says vendors / exhibitors / booths are part of it. Event types that never
   take outside tables are dropped: school music festivals (WSMA solo &
   ensemble, choir and band festivals), Scholastic book fairs, touring film
   screenings, worship services, meetings.

2. **How sure are we there are tables?** (`tabling_evidence`)
   - `signup`: the listing invites vendors or exhibitors ("interested in
     being a vendor", "vendor applications", "reserve a booth").
   - `vendors`: the listing says vendors, exhibitors or booths are there
     ("40+ vendors", "130 wedding vendors").
   - `type`: only the kind of event suggests it (a fair, an expo).
   Only the organizer can truly confirm. `tabling_quote` carries the sentence
   that gave the evidence, so it can be checked at a glance.

3. **How well does it fit PBS North?** (`tabling_fit`, `tabling_initiatives`,
   `tabling_why`) Scored against the mission ("inspire and enrich lives for a
   more vibrant and connected community") and the four core initiatives:
   learning for children and young people, informing the curious adult,
   community partnerships, and technology. Plus reach (annual, free, all
   ages, many vendors), minus a poor fit (alcohol-centred, 21+, trade-only).
   Every point has a reason a person can read and disagree with.

`tabling_priority` combines 2 and 3: "top", "good" or "possible", and
`tabling_summary` explains that rank for one event in plain English (owner
request 2026-12-07: the list is shared with the PBS North team). The team
rates each recommendation on tabling.html; that feedback goes to the private
KV inbox and the owner reads it on /admin (docs/DEPLOY.md §6).
"""
from __future__ import annotations

import re

# ── 1. candidates ────────────────────────────────────────────────────────

_EXCLUDE = re.compile(
    r"farmers?.?s?\s*market"
    # an administrative meeting *about* a fair/parade is never a place for a table
    r"|\bmeeting\b"
    # in-school Scholastic sales ("Book Fair Begins", "Book Fair Ends")
    r"|\bbook\s+fair\b|\bscholastic\b"
    # touring film screenings (Banff Mountain Film Festival World Tour)
    r"|\bworld\s+tour\b|\bbanff\b"
    r"|\bworship\b|\bmass\b"
    # a school calendar's day-off marker, not an event ("Juneteenth Observed")
    r"|\bobserved\b|^\s*holiday\s*:",
    re.I)

# Student music adjudications and school concerts called "festival": WSMA
# Solo & Ensemble, Choral Concert Festival, "Festival Concert", ISD 318 Jazz
# Festival. Choir and adjudicated festivals are never tabled; band, jazz and
# orchestra festivals only when a school runs them (a public blues or jazz
# festival is a real festival).
_ADJUDICATED = re.compile(
    r"\b(?:wsma|nwma|solo\s*(?:&|and)\s*ensemble|large\s+group|honors?\s+choir|choral|choir|"
    r"concert\s+festival|festival\s+concert)\b", re.I)
_SCHOOL_MUSIC = re.compile(r"\b(?:band|orchestra|concert|jazz)\b", re.I)
_SCHOOL_MARK = re.compile(r"\bisd\s*\d+|\bschool\b|\bhigh\b|\bms\b|\bhs\b|\bhsd\b", re.I)

# "fest" is matched as a substring: it's fused into names (Oktoberfest,
# MuralFest). manifest/infest are false positives, and so is "festive"
# ("Festive Family worship").
_FEST = re.compile(r"fest(?!ive)", re.I)
_FEST_FALSE = re.compile(r"manifest|infest", re.I)
_FAIR_ETC = re.compile(r"\b(?:fair|jubilee|carnival|community\s+days?|founders'?\s+day|heritage\s+days?)\b", re.I)
_EXPO = re.compile(
    r"\b(?:expo|health\s+fair|resource\s+(?:day|fair)|job\s+fair|career\s+fair|"
    r"community\s+(?:resource|info(?:rmation)?)\s+day|"
    r"(?:home|sports?|outdoors?|boat|garden|business|wedding|bridal|women'?s|health|"
    r"wellness|senior|kids|family|vendor|trade)\s+(?:&\s+\w+\s+)?show)\b", re.I)
_CELEBRATION = re.compile(
    r"\b(?:community\s+celebration|pow\s?wow|wacipi|earth\s+day|juneteenth|rendezvous|"
    r"winter\s+carnival|block\s+party|national\s+night\s+out)\b", re.I)
_PARADE = re.compile(r"\bparade\b", re.I)
_EXCLUDE_PARADE = re.compile(r"\btribute\b", re.I)   # "Black Parade" tribute shows

# ── 2. evidence of tables ────────────────────────────────────────────────

_SIGNUP = re.compile(
    r"(?:become|be|being|interested\s+in\s+being)\s+(?:an?\s+)?(?:vendor|exhibitor)"
    r"|(?:vendor|exhibitor|booth)\s+(?:applications?|registration|sign[- ]?ups?|spots?|space|inquir\w+|info\w*|fees?)"
    r"|call\s+for\s+(?:vendors|exhibitors|artists)"
    r"|(?:reserve|rent|register\s+for|book)\s+(?:a|your)\s+(?:booth|table|vendor\s+space)"
    r"|if\s+you\s+are\s+a\s+vendor|vendors?\s+wanted|looking\s+for\s+(?:vendors|exhibitors)"
    r"|accepting\s+(?:vendors|exhibitors|vendor\s+applications)"
    r"|(?:vendors?|exhibitors?)\s+(?:can|should|may|interested\s+\w+)\s+(?:contact|call|email|apply|register)"
    r"|(?:sponsor|vendor)\s+or\s+(?:vendor|sponsor)",
    re.I)
_VENDORS = re.compile(
    r"\b(?:vendors?|exhibitors?|exhibit\s+hall|(?<!photo\s)booths?|information\s+tables?|"
    r"resource\s+tables?|community\s+(?:organizations|partners)\s+(?:will|on\s+hand))\b", re.I)

# ── 3. mission fit ───────────────────────────────────────────────────────

INITIATIVES = {
    "Kids & young people": re.compile(
        r"\b(?:kids?|children'?s?|child|youth|teens?|students?|famil(?:y|ies)|kindergarten|preschool\w*|"
        r"toddlers?|junior|scouts?|4-h|story\s?time|literacy|reading|all\s+ages|school|stem|steam|"
        r"science\s+fair|camp)\b", re.I),
    "Curious adults": re.compile(
        r"\b(?:lectures?|talks?|authors?|history|historic(?:al)?|heritage|museum|science|nature|naturalist|"
        r"wildlife|astronomy|dark\s+sky|planetarium|films?|documentar\w+|cultur(?:e|al)|workshops?|"
        r"discussions?|panel|books?|conservation|environment(?:al)?|indigenous|ojibwe|anishinaabe|"
        r"native|tribal|exhibits?|exhibition|learn(?:ing)?|art\s+show|arts?)\b", re.I),
    "Community partnerships": re.compile(
        r"\b(?:non-?profits?|community|resources?|coalition|partners?|partnerships?|volunteers?|"
        r"librar(?:y|ies)|health|foundation|organizations?|civic|neighbou?rs?|neighbou?rhood|"
        r"tradition|local\s+(?:groups|organizations|businesses)|free\s+(?:and\s+)?open\s+to\s+the\s+public)\b", re.I),
    "Technology": re.compile(
        r"\b(?:technolog\w+|tech|stem|steam|robot\w*|coding|maker\s?space|makers?|digital|innovation|"
        r"olympiad|engineer\w*|computers?|drones?|broadband|media|electronics)\b", re.I),
}
_REACH = re.compile(
    r"\b(?:\d+(?:st|nd|rd|th)\s+annual|annual|thousands|hundreds|largest|regional|all\s+ages|"
    r"free\s+(?:admission|event|entry|to\s+attend)|free\s+and\s+open|family[- ]friendly|"
    r"\d{2,}\+?\s+(?:\w+\s+)?(?:vendors|exhibitors|booths|artisans|organizations))\b", re.I)
_POOR_FIT = re.compile(
    r"\b(?:21\+|adults?\s+only|bar\s+crawl|pub\s+crawl|beer|brew(?:ery|ing|s)?|wine|cocktails?|"
    r"bloody\s+mary|whiske?y|boozy|b2b|wedding|bridal|no\s+gimmicks)\b", re.I)

# Gatherings the mission names directly ("a more vibrant and connected
# community"): every one of these starts with community-partnership points,
# and so do expos built around partners (health, resource, career fairs).
_GATHERING_TYPES = {"Fair / festival", "Community celebration", "Parade / large public gathering"}
_PARTNER_EXPO = re.compile(r"\b(?:health|wellness|resource|career|college|job|kindergarten|family|"
                           r"kids|senior|women'?s|community)\b", re.I)

DESC_WINDOW = 800      # descriptions past this are boilerplate more often than not


def _hits(rx: re.Pattern, text: str) -> list[str]:
    seen: list[str] = []
    for m in rx.finditer(text or ""):
        w = m.group(0).lower()
        if w not in seen:
            seen.append(w)
    return seen


def _quote(text: str, m: re.Match) -> str:
    """The sentence around a match, trimmed for one line on a card."""
    a = max(text.rfind(".", 0, m.start()), text.rfind("!", 0, m.start()),
            text.rfind("\n", 0, m.start())) + 1
    ends = [i for i in (text.find(".", m.end()), text.find("!", m.end()), text.find("\n", m.end())) if i != -1]
    b = min(ends) + 1 if ends else len(text)
    q = " ".join(text[a:b].split())
    if len(q) > 180:
        mid = m.start() - a
        lo = max(0, mid - 80)
        q = ("…" if lo else "") + q[lo:lo + 170].strip() + "…"
    return q


def event_types(title: str, school: bool = False) -> list[str]:
    """The tabling kinds the title names ([] = none, or an excluded kind)."""
    title = title or ""
    if _EXCLUDE.search(title):
        return []
    fest = bool(_FEST.search(title)) and not _FEST_FALSE.search(title)
    if fest and (_ADJUDICATED.search(title)
                 or (_SCHOOL_MUSIC.search(title) and (school or _SCHOOL_MARK.search(title)))):
        return []
    out = []
    if fest or _FAIR_ETC.search(title):
        out.append("Fair / festival")
    if _EXPO.search(title):
        out.append("Expo / show / resource day")
    if _CELEBRATION.search(title):
        out.append("Community celebration")
    if _PARADE.search(title) and not _EXCLUDE_PARADE.search(title):
        out.append("Parade / large public gathering")
    return out


def assess(title: str, description: str = "", category: str = "", school: bool = False) -> dict:
    """Every tabling field for one event. {"tabling": False} when it isn't a candidate."""
    title = title or ""
    desc = (description or "")[:DESC_WINDOW]
    if _EXCLUDE.search(title):
        return {"tabling": False, "tabling_reasons": []}
    types = event_types(title, school)
    signup = _SIGNUP.search(desc) or _SIGNUP.search(title)
    vendors = _VENDORS.search(desc) or _VENDORS.search(title)
    if not types:
        # no tabling kind in the title: only a listing that itself talks about
        # vendors/booths qualifies, and a school's internal list never does
        if school or not (signup or vendors):
            return {"tabling": False, "tabling_reasons": []}
        types = ["Vendors / booths listed"]
    if signup:
        evidence, quote = "signup", _quote(desc or title, signup)
    elif vendors:
        evidence, quote = "vendors", _quote(desc or title, vendors)
    else:
        evidence, quote = "type", ""

    # every point carries the words behind it: "Kids & young people +3: kids, family"
    why: list[str] = []
    initiatives: list[str] = []
    fit = 0
    for name, rx in INITIATIVES.items():
        in_title, in_desc = _hits(rx, title), _hits(rx, desc)
        pts = min(3, 2 * len(in_title) + len(in_desc))
        words = list(dict.fromkeys(in_title + in_desc))[:3]
        if category == "education" and name == "Curious adults" and pts < 1:
            pts, words = 1, ["listed as a class or talk"]
        if category == "family" and name == "Kids & young people" and pts < 2:
            pts, words = 2, words or ["listed as a family event"]
        if name == "Community partnerships" and pts < 2 and (
                _GATHERING_TYPES.intersection(types)
                or ("Expo / show / resource day" in types and _PARTNER_EXPO.search(title))):
            pts = 2
            words = words or ["a community gathering" if _GATHERING_TYPES.intersection(types)
                              else "partner organizations"]
        if pts >= 2:
            initiatives.append(name)
        if pts:
            fit += pts
            why.append(f"{name} +{pts}: " + ", ".join(words))
    reach = _hits(_REACH, f"{title}\n{desc}")
    if reach:
        pts = min(2, len(reach))
        fit += pts
        why.append(f"Reach +{pts}: " + ", ".join(reach[:3]))
    poor = _hits(_POOR_FIT, f"{title}\n{desc}")
    if poor:
        fit -= 3
        why.append("Weaker fit −3: " + ", ".join(poor[:3]))
    fit = max(0, min(10, fit))

    weight = EVIDENCE_WEIGHT[evidence]
    if fit >= 7 or (fit >= 5 and evidence != "type"):
        priority = "top"
    elif fit + weight >= 4:
        priority = "good"
    else:
        priority = "possible"
    return {
        "tabling": True,
        "tabling_reasons": types,
        "tabling_evidence": evidence,
        "tabling_quote": quote,
        "tabling_fit": fit,
        "tabling_initiatives": initiatives,
        "tabling_why": why,
        "tabling_priority": priority,
        "tabling_summary": summary(priority, fit, evidence, initiatives, poor),
    }


EVIDENCE_WEIGHT = {"signup": 3, "vendors": 2, "type": 0}
_EVIDENCE_TEXT = {
    "signup": "the listing invites vendors or exhibitors to sign up",
    "vendors": "the listing says vendors, booths or exhibitors will be there",
    "type": "only the kind of event suggests tables (the listing doesn't mention any)",
}
_INITIATIVE_TEXT = {
    "Kids & young people": "kids and young people",
    "Curious adults": "curious adults",
    "Community partnerships": "community partnerships",
    "Technology": "technology",
}


def _fit_phrase(fit: int, initiatives: list[str]) -> str:
    if fit == 0:
        return "no clear link to the mission (0/10)"
    strength = "strong" if fit >= 7 else "solid" if fit >= 5 else "modest" if fit >= 3 else "weak"
    inits = [_INITIATIVE_TEXT[i] for i in initiatives]
    about = (" for " + (", ".join(inits[:-1]) + " and " + inits[-1] if len(inits) > 1 else inits[0])
             if inits else "")
    return f"a {strength} mission fit{about} ({fit}/10)"


def summary(priority: str, fit: int, evidence: str, initiatives: list[str], poor: list[str]) -> str:
    """One plain-English paragraph: why this event got its rank, and what would change it.

    Written for the PBS North team reading a card, not for the code: it
    restates the rule in `assess` for this one event.
    """
    lead = {"top": "Top pick", "good": "Good", "possible": "Possible"}[priority]
    out = f"{lead}: {_fit_phrase(fit, initiatives)}, and {_EVIDENCE_TEXT[evidence]}."
    if poor:
        out += f" Scored down for {', '.join(poor[:3])}."
    if priority == "top":
        if evidence == "type":
            out += " Tables aren't confirmed: ask the organizer."
    elif priority == "good":
        if fit >= 5:   # only evidence held it back
            out += " It would be a top pick if the listing mentioned vendors or booths."
        else:
            out += (" It would be a top pick with a clearer link to kids, learning, community partners"
                    " or technology.")
    elif evidence != "type":
        out += " Tables are likely, but the event has little to do with PBS North's mission."
    else:
        out += (" Neither the fit nor the listing makes a strong case, so check with the organizer"
                " before planning around it.")
    return out
