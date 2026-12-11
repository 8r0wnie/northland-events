"""Base adapter contract."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Protocol

from models import Event
from registry import Source


@dataclass
class AdapterResult:
    adapter: str
    events: list[Event] = field(default_factory=list)
    ok: bool = False
    detail: str = ""
    # True when an empty result is the truth (the inbox after the owner declined
    # everything): main must not carry yesterday's cached events forward
    empty_is_real: bool = False


class Adapter(Protocol):
    name: str

    def scrape(self, source: Source) -> AdapterResult:
        """Fetch `source` and return whatever events were found.

        Must not raise for ordinary network/parse failures — return
        AdapterResult(ok=False, detail=...) instead so the orchestrator can
        fall through to the next adapter.
        """
        ...


_STATE_NAMES = {"minnesota": "MN", "wisconsin": "WI", "michigan": "MI"}


def state_code(value: str) -> str:
    """'Minnesota' / 'MN' / 'mn' -> 'MN'; '' for anything else."""
    v = (value or "").strip()
    return _STATE_NAMES.get(v.lower(), v.upper() if len(v) == 2 else "")


def in_dma(city: str = "", state: str = "", zip_code: str = "") -> bool:
    """Is a venue inside the Duluth DMA? For regional media calendars that
    also list Twin Cities shows or Northwoods events outside our area.
    True when there's nothing to judge by: the source itself is local.
    Minnesota: a DMA town, or a 556-558 ZIP. Wisconsin/Michigan: one of the
    DMA towns in evvnt's list, or a 548 (NW Wisconsin) ZIP."""
    from adapters.exploremn import DMA_TOWNS        # lazy: both import this module
    from adapters.evvnt import _TOWN_STATE
    city = (city or "").strip().lower()
    st = state_code(state) if state else ""
    z = (zip_code or "").strip()[:3]
    if st and st not in ("MN", "WI", "MI"):
        return False
    if not city and not z:
        return True
    if city in DMA_TOWNS or city in _TOWN_STATE:
        return True
    return z in ("556", "557", "558", "548")


def tag_from_source(events: Iterable[Event], source: Source) -> list[Event]:
    """Fill in provenance/geo fields the site itself didn't give us."""
    out = []
    for e in events:
        e.source_id = source.id
        if not e.state:
            e.state = source.state
        if not e.area:
            e.area = source.area
        if not e.city and source.area and "County" not in source.area:
            e.city = source.area
        out.append(e.normalize())
    return [e for e in out if e.is_valid()]
