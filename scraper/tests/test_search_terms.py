"""site/search_terms.js: "diversity" and community search words (owner, 2026-12-11).

Runs the calendar's own matcher in Node (skipped when node isn't installed).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
JS = Path(__file__).resolve().parents[2] / "site" / "search_terms.js"

# (query, event text (title first, as index.html builds it), should match)
CASES = [
    ("diversity", "Ojibwe Family Story Time \n library", True),
    ("diversity", "Juneteenth celebration \n canal park", True),
    ("diversity", "Dia de los Muertos altar workshop", True),
    ("diversity", "Lunar New Year potluck", True),
    ("diversity", "Drag Brunch \n holiday storytime", True),
    ("diversity", "Twin Ports Pride picnic", True),
    ("diversity", "Cultural Ceremonies - Sweat Lodge \n fond du lac band of lake superior chippewa", True),
    ("diversity", "Pancake breakfast \n fire hall", False),
    ("diversity", "Boys Basketball: Bayfield vs Lac Courte Oreilles (Varsity)", False),  # a team name
    ("diversity", "Polar plunge \n in the chippewa flowage", False),
    ("diversity", "Bronco pride assembly", False),
    ("inclusion", "MLK Day breakfast", True),
    ("native", "Powwow at UWS", True),
    ("native", "Concert \n with alternative rock", False),            # not inside "alternative"
    ("native", "Bio: a Minnesota native \n concert", True),           # the typed word, as before
    ("native plants", "Native plants sale", True),
    ("black history", "MLK Day breakfast", True),
    ("black", "Blackduck vs Bigfork", False),                          # a whole word, not "Blackduck"
    ("black", "Black Friday sale", True),
    ("latino", "Mariachi night", True),
    ("queer", "Pride month dance party", True),
    ("two-spirit", "Powwow at UWS", True),
    ("two-spirit", "Drag show", True),
    ("pride duluth", "Twin Ports Pride festival \n duluth", True),
    ("diversity", "Neurodiversity walk", True),                        # plain substring, as before
    ("trans", "Duluth Transit Authority board", False),                # word start, not "transit"
    ("asian", "Caucasian shepherd dog show", False),
    ("pizza", "Pizza night", True),                                    # no expansion: unchanged
    ("pizza", "Taco night", False),
]


def test_search_terms():
    node = shutil.which("node")
    if not node:
        print("skip: node not installed")
        return
    script = f"""
      require({json.dumps(str(JS))});
      const cases = {json.dumps(CASES)};
      const bad = cases.filter(([q, hay, want]) => SearchTerms.matches(hay.toLowerCase(), q) !== want);
      console.log(JSON.stringify(bad));
    """
    out = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True).stdout
    bad = json.loads(out)
    assert not bad, f"wrong matches: {bad}"


if __name__ == "__main__":
    test_search_terms()
    print("ok: search terms")
