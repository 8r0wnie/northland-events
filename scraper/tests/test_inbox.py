"""Community inbox: form submissions and emailed press releases (adapters/inbox.py)."""
from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

from adapters import inbox  # noqa: E402
from adapters.base import AdapterResult  # noqa: E402
from registry import Source  # noqa: E402

TODAY = date(2026, 12, 11)
SRC = Source(id="community-inbox", name="Community inbox", url="", events_url="",
             category="aggregator", state="MN", area="", platform="inbox", status="active",
             tier="potential")


def test_form_event_timed():
    e = inbox.form_event({"title": "Coat Drive", "date": "2026-12-19", "start": "09:00", "end": "12:00",
                          "venue": "Esko Town Hall", "city": "Esko", "state": "MN",
                          "description": "Bring coats.", "category": "community"})
    assert e.start == datetime(2026, 12, 19, 9) and e.end == datetime(2026, 12, 19, 12)
    assert not e.all_day and not e.inferred and e.category == "community" and e.state == "MN"


def test_form_event_all_day_span_and_bad_date():
    e = inbox.form_event({"title": "Winter Fest", "date": "2027-01-15", "end_date": "2027-01-17",
                          "all_day": True, "city": "Ely", "state": "MN", "description": "Three days."})
    assert e.all_day and e.start == datetime(2027, 1, 15) and e.end == datetime(2027, 1, 17)
    assert inbox.form_event({"title": "x", "date": "soon"}) is None
    assert inbox.form_event({"title": "x", "date": "2027-01-15", "category": "nonsense"}).category == "other"


PRESS = """FOR IMMEDIATE RELEASE

The Esko Lions Club will hold its annual coat drive on Saturday, Dec. 19, from 9 a.m. to noon at the Esko Town Hall. New and gently used coats, hats and mittens are welcome.

More information: https://eskolions.example.org/coats. Contact: Jo Smith, jo@example.org"""


def test_press_release_reads_one_event():
    evs = inbox.email_events(SRC, {"subject": "Fwd: PRESS RELEASE: Esko Lions coat drive Dec. 19",
                                   "text": PRESS, "at": "2026-12-10T15:00:00Z"}, TODAY)
    assert len(evs) == 1, evs
    e = evs[0]
    assert e.start == datetime(2026, 12, 19, 9), e.start
    assert e.inferred and e.title == "Esko Lions coat drive", e.title
    assert e.url == "https://eskolions.example.org/coats"
    assert e.city == "Esko"


def test_past_dates_are_not_events():
    text = "Thank you to everyone who came to our coat drive on Saturday, Dec. 5, at the Esko Town Hall."
    assert inbox.email_events(SRC, {"subject": "Thanks!", "text": text, "at": "2026-12-10T15:00:00Z"}, TODAY) == []


def test_feed_url_from_relay():
    import os
    old = dict(os.environ)
    try:
        os.environ.pop("INBOX_URL", None)
        os.environ["RELAY_URL"] = "https://x.workers.dev/api/relay"
        assert inbox.feed_url() == "https://x.workers.dev/api/inbox/feed"
    finally:
        os.environ.clear()
        os.environ.update(old)


def test_empty_inbox_is_not_carried():
    import main
    class Empty:
        name = "inbox"
        def scrape(self, source):
            return AdapterResult("inbox", ok=True, empty_is_real=True, detail="0 events from 0 submissions + 0 emails")
    orig = main.adapters_for
    main.adapters_for = lambda s: [Empty()]
    try:
        events, detail = main.scrape_source(SRC)
    finally:
        main.adapters_for = orig
    assert events == [] and main.EMPTY_IS_REAL in detail


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print("ok  ", t.__name__)
    print(f"ok: {len(tests)} inbox tests")
