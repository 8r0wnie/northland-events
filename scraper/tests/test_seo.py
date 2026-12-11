"""Pages for search engines (seo.py, worker/pages.js) and the newsletter regions
(site/regions.js). The JavaScript parts run in Node (skipped without node)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

import seo  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TODAY = date(2026, 12, 11)
TITLES = ["Shanty Boys and Man Catchers", "NLAA's Christmas Musical: TBA", "  ¡Fiesta! — 2027  ",
          "A" * 80, "???", "Rock & Roll Bingo (21+)"]


def ev(fp, title, start, area="Ely", **kw):
    return {"fingerprint": fp, "title": title, "start": start, "area": area, "state": "MN",
            "city": area, **kw}


def test_town_pages_and_sitemap():
    site = Path(tempfile.mkdtemp())
    (site / "data").mkdir()
    (site / "events").mkdir()
    (site / "events" / "gone-town.html").write_text("old")
    published = [
        ev("aaaaaaaaaaaaaaa1", "Winter Festival", "2027-02-04T10:00:00", venue="Whiteside Park"),
        ev("aaaaaaaaaaaaaaa2", "Storytime", "2026-12-12T00:00:00", all_day=True,
           venue="224 E Chapman St, Ely, MN"),
        ev("aaaaaaaaaaaaaaa3", "Too far out", "2027-06-01T10:00:00"),           # past the 60 days
        ev("aaaaaaaaaaaaaaa4", "Yesterday", "2026-12-10T10:00:00"),             # already past
        ev("bbbbbbbbbbbbbbb1", "Sleigh Rides", "2026-12-20T10:30:00", area="Grand Rapids",
           times=["10:30 AM", "1:00 PM"]),
    ]
    r = seo.write_seo(site, published, TODAY)
    assert r["towns"] == 2
    names = sorted(p.name for p in (site / "events").glob("*.html"))
    assert names == ["ely.html", "grand-rapids.html", "index.html"], names   # stale page removed
    ely = (site / "events" / "ely.html").read_text(encoding="utf-8")
    assert "<h1>Events in Ely, Minnesota</h1>" in ely
    assert '../event/aaaaaaaaaaaaaaa1/winter-festival' in ely and "Too far out" not in ely
    assert "Yesterday" not in ely
    assert "· 224 E Chapman St, Ely, MN</span>" in ely          # town not repeated after an address
    assert ely.index("Storytime") < ely.index("Winter Festival")
    gr = (site / "events" / "grand-rapids.html").read_text(encoding="utf-8")
    assert "10:30 AM · 1:00 PM" in gr
    paths = (site / "data" / "sitemap.txt").read_text().split()
    assert paths[:4] == ["/", "/events/", "/events/ely", "/events/grand-rapids"]
    assert "/event/aaaaaaaaaaaaaaa3/too-far-out" in paths            # event pages: everything upcoming
    assert not any("yesterday" in p for p in paths)


def _node(script: str) -> str | None:
    node = shutil.which("node")
    if not node:
        print("skip: node not installed")
        return None
    out = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True,
                         encoding="utf-8", cwd=ROOT)
    assert out.returncode == 0, out.stderr
    return out.stdout


def test_worker_page_helpers():
    pages = (ROOT / "worker" / "pages.js").as_uri()
    script = f"""
import * as p from {json.dumps(pages)};
const titles = {json.dumps(TITLES)};
const ev = {{ fingerprint: "aaaaaaaaaaaaaaa1", title: "Shanty Boys", start: "2027-01-16T13:00:00",
  end: "2027-01-16T15:00:00", venue: "Forest History Center", address: "2609 County Road 76, Grand Rapids, MN",
  city: "Grand Rapids", state: "MN", price: "Free with admission", image: "https://x/y.jpg",
  description: "A talk </script> about loggers." }};
const allday = {{ ...ev, start: "2027-07-04T00:00:00", end: "2027-07-06T00:00:00", all_day: true }};
console.log(JSON.stringify({{
  slugs: titles.map((t) => p.slug(t)),
  winter: p.ctOffset("2027-01-16T13:00:00"), summer: p.ctOffset("2027-07-04T13:00:00"),
  when: p.whenText(ev), whenAll: p.whenText(allday),
  ld: p.eventJsonLd(ev, "https://h/event/x"), ldAll: p.eventJsonLd(allday, "https://h/event/x"),
}}));
"""
    out = _node(script)
    if out is None:
        return
    r = json.loads(out)
    assert r["slugs"] == [seo.slug(t) for t in TITLES], (r["slugs"], [seo.slug(t) for t in TITLES])
    assert r["winter"] == "-06:00" and r["summer"] == "-05:00"
    assert r["when"] == "Saturday, January 16, 2027 · 1 PM – 3 PM", r["when"]
    assert r["whenAll"] == "Sunday, July 4, 2027 – Tuesday, July 6, 2027", r["whenAll"]
    ld = r["ld"]
    assert ld["startDate"] == "2027-01-16T13:00:00-06:00" and ld["endDate"] == "2027-01-16T15:00:00-06:00"
    assert ld["location"]["address"]["streetAddress"] == "2609 County Road 76"
    assert ld["isAccessibleForFree"] and ld["offers"]["price"] == "0" and ld["image"] == ["https://x/y.jpg"]
    assert r["ldAll"]["startDate"] == "2027-07-04" and r["ldAll"]["endDate"] == "2027-07-06"


def test_regions_cover_current_areas():
    regions = (ROOT / "site" / "regions.js").as_uri()
    pub = ROOT / "site" / "data" / "events_public.json"
    areas = json.loads(pub.read_text(encoding="utf-8")).get("areas", []) if pub.exists() else []
    script = f"""
const R = (await import({json.dumps(regions)})).default || globalThis.Regions;
const areas = {json.dumps(areas)};
console.log(JSON.stringify({{ ids: R.REGIONS.map((r) => r.id), duluth: R.regionOf("duluth"),
  none: R.regionOf("Atlantis"), unmapped: areas.filter((a) => R.regionOf(a) === "elsewhere") }}));
"""
    out = _node(script)
    if out is None:
        return
    r = json.loads(out)
    assert len(r["ids"]) == 10 and len(set(r["ids"])) == 10
    assert r["duluth"] == "duluth" and r["none"] == "elsewhere"
    if r["unmapped"]:   # data changes daily: report, don't fail
        print("note: areas not in any region (add them to site/regions.js):", ", ".join(r["unmapped"]))


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print("ok  ", t.__name__)
    print(f"ok: {len(tests)} seo tests")
