"""Adapter registry.

Each adapter takes a Source and yields Events. The orchestrator uses a
platform-specific adapter when the registry pins one (`platform:` in
sources.yaml), otherwise it walks GENERIC in order and takes the first adapter
that returns events.

GENERIC order matters: cheap/precise first, expensive/broad last.
`simpleview` and `tribehtml` drive a headless browser, so they are pin-only
(BY_PLATFORM) and never run in the generic chain.
"""
from __future__ import annotations

from .base import Adapter, AdapterResult
from .tribe import TribeEventsAdapter
from .weblink import WebLinkAdapter
from .civicplus import CivicPlusAdapter
from .revize import RevizeAdapter
from .mycalendar import MyCalendarAdapter
from .webcalendar import WebCalendarAdapter
from .govoffice import GovOfficeAdapter
from .heygov import HeyGovAdapter
from .simpleview import SimpleviewAdapter
from .tribehtml import TribeHtmlAdapter
from .allevents import AllEventsAdapter
from .sidearm import SidearmAdapter
from .ovationtix import OvationTixAdapter
from .decc import DeccAdapter
from .eventscalendar import EventsCalendarAdapter
from .spektrix import SpektrixAdapter
from .jsonld import JsonLdAdapter
from .ics import IcsAdapter
from .chamberorganizer import ChamberOrganizerAdapter
from .chambermaster import ChamberMasterAdapter
from .birkie import BirkieAdapter
from .northhouse import NorthHouseAdapter
from .posts import PostsAdapter
from .eventbrite import EventbriteAdapter
from .dpcalendar import DPCalendarAdapter
from .exploremn import ExploreMnAdapter
from .squarespace import SquarespaceAdapter
from .nps import NpsAdapter
from .microdata import MicrodataAdapter
from .simplecalendar import SimpleCalendarAdapter
from .evvnt import EvvntAdapter
from .agile import AgileAdapter
from .visitduluth import VisitDuluthAdapter
from .bound import BoundAdapter
from .watersmeet import WatersmeetAdapter
from .presto import PrestoAdapter
from .lsc import LscAdapter
from .grove import GroveAdapter
from .socast import SocastAdapter
from .duluthreader import DuluthReaderAdapter
from .geodir import GeoDirAdapter
from .dailyglobe import DailyGlobeAdapter
from .inbox import InboxAdapter
from .calstory import CalStoryAdapter
from .datehead import DateHeadAdapter
from .mnhs import MnhsAdapter

GENERIC: list[Adapter] = [
    TribeEventsAdapter(),      # one API call, unambiguous when present
    WebLinkAdapter(),          # one API call once the tenant is known
    CivicPlusAdapter(),        # one RSS feed fetch
    RevizeAdapter(),           # one JSON handler fetch
    MyCalendarAdapter(),       # one REST call
    WebCalendarAdapter(),      # ~6 month POSTs (DocAccess .NET calendar)
    GovOfficeAdapter(),        # ~6 month calendar-grid pages
    HeyGovAdapter(),           # ~6 month API calls
    JsonLdAdapter(),           # page fetch (+ optional render)
    MicrodataAdapter(),        # page fetch, schema.org itemprop markup (GrowthZone Hub)
    SimpleCalendarAdapter(),   # page fetch, WP Simple Calendar (google-calendar-events)
    IcsAdapter(),              # page fetch + feed fetch
    ChamberOrganizerAdapter(), # ~6 month POSTs
    ChamberMasterAdapter(),    # many calendar + detail-page fetches
]

# Platform id (from sources.yaml) -> adapter to use directly, skipping the chain.
BY_PLATFORM: dict[str, Adapter] = {
    "wordpress-tribe": TribeEventsAdapter(),
    "tribe": TribeEventsAdapter(),
    "weblink": WebLinkAdapter(),
    "civicplus": CivicPlusAdapter(),
    "revize": RevizeAdapter(),
    "mycalendar": MyCalendarAdapter(),
    "webcalendar": WebCalendarAdapter(),
    "govoffice": GovOfficeAdapter(),
    "heygov": HeyGovAdapter(),
    "simpleview": SimpleviewAdapter(),
    "tribehtml": TribeHtmlAdapter(),
    "allevents": AllEventsAdapter(),
    "sidearm": SidearmAdapter(),
    "ovationtix": OvationTixAdapter(),
    "decc": DeccAdapter(),
    "eventscalendar": EventsCalendarAdapter(),
    "spektrix": SpektrixAdapter(),
    "ics": IcsAdapter(),
    "jsonld": JsonLdAdapter(),
    "chamberorganizer": ChamberOrganizerAdapter(),
    "chambermaster": ChamberMasterAdapter(),
    "growthzone": ChamberMasterAdapter(),
    "birkie": BirkieAdapter(),
    "northhouse": NorthHouseAdapter(),
    "posts": PostsAdapter(),
    "eventbrite": EventbriteAdapter(),
    "dpcalendar": DPCalendarAdapter(),
    "exploremn": ExploreMnAdapter(),
    "squarespace": SquarespaceAdapter(),
    "nps": NpsAdapter(),
    "microdata": MicrodataAdapter(),
    "simplecalendar": SimpleCalendarAdapter(),
    "evvnt": EvvntAdapter(),
    "agile": AgileAdapter(),
    "visitduluth": VisitDuluthAdapter(),
    "bound": BoundAdapter(),
    "watersmeet": WatersmeetAdapter(),
    "presto": PrestoAdapter(),
    "lsc": LscAdapter(),
    "grove": GroveAdapter(),
    "socast": SocastAdapter(),
    "duluthreader": DuluthReaderAdapter(),
    "geodir": GeoDirAdapter(),
    "dailyglobe": DailyGlobeAdapter(),
    "inbox": InboxAdapter(),
    "calstory": CalStoryAdapter(),
    "datehead": DateHeadAdapter(),
    "mnhs": MnhsAdapter(),
}

__all__ = ["Adapter", "AdapterResult", "GENERIC", "BY_PLATFORM"]
