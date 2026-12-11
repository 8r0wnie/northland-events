// Related search terms for community events (owner, 2026-12-11).
//
// A search for "diversity" (or diverse, multicultural, inclusion, BIPOC...)
// also finds Native/Indigenous, Black, Latine, Asian and LGBTQI2S+ events,
// and a search for one community ("native", "latino", "queer"...) finds that
// community's events under their other names. It is search only: there is no
// category for this, and nothing is tagged. An event matches when its title,
// description, place or source names one of the group's terms.
//
// Each search word that triggers an expansion matches either itself (as
// plain search does) or any term of its groups. Other words still have to
// appear as typed. Loaded by index.html before its own script; also run
// in Node by scraper/tests/test_search_terms.py.
(function (root) {
  "use strict";

  // Regex sources, matched case-insensitively against the event's text.
  // Kept specific: "native" alone would also match native plants.
  const GROUPS = {
    indigenous: [
      "indigenous", "native americans?", "native (?:people|peoples|nations?|artists?|community|communities|youth|women|elders?|culture|language|led|owned|veterans?)",
      "native-(?:led|owned|run)", "american indian", "first nations?", "ojibw[ea]", "anishinaab\\w*", "anishinab\\w*",
      "chippewa(?! flowage| falls| valley| river| county| city| lake)", "lakota", "(?<!north |south )dakota (?:people|language|nation)", "pow ?wows?", "two[- ]spirit",
      "tribal", "jingle dress", "\\bmanoomin", "fond du lac band", "grand portage band", "bois forte",
      "red cliff band", "bad river band", "lac courte oreilles", "leech lake band", "\\baicho\\b", "\\bmmiw\\w*",
      "indigenous peoples'? day", "native american heritage",
    ],
    black: [
      "african[- ]americans?", "black (?:history|community|communities|artists?|owned|led|excellence|joy|women|men|youth|culture|lives|voices|heritage|families|authors?|musicians?)",
      "black-(?:owned|led)", "juneteenth", "kwanzaa", "\\bmlk\\b", "martin luther king", "\\bnaacp\\b",
      "clayton[, ]+jackson[, ]+mc ?ghie", "\\bhbcu\\b", "black history", "african diaspora", "pan[- ]african", "afro-\\w+",
    ],
    latine: [
      "\\blatin[aoex]s?\\b", "\\blatine\\b", "hispanic", "chican[aox]s?", "\\bmexican", "d[ií]a de (?:los )?muertos",
      "cinco de mayo", "latin american", "puerto ric\\w*", "mariachi", "folkl[oó]ric\\w*", "las posadas",
      "en espa[nñ]ol", "spanish[- ]language", "hispanic heritage",
    ],
    asian: [
      "\\basian\\b", "asian[- ]americans?", "\\baapi\\b", "pacific islanders?", "\\bhmong\\b", "\\bchinese\\b", "\\bjapanese\\b",
      "\\bkorean\\b", "vietnamese", "filipin[oa]s?", "lunar new year", "\\bdiwali\\b", "\\bholi\\b", "\\btet\\b festival",
      "\\btaiko\\b", "dragon boat", "mid-autumn", "moon festival", "south asian", "\\bindian (?:classical|dance|food|cuisine|music)",
    ],
    lgbtq: [
      "\\blgbt\\w*", "\\bqueer", "\\bgay\\b", "lesbian", "bisexual", "transgender", "\\btrans\\b", "non-?binary",
      "two[- ]spirit", "\\b2s\\b",
      "pride (?:fest\\w*|festival|month|parade|picnic|prom|celebration|march|week|night|party|flag|brunch|run|5k|dance|drag|center)",
      "(?:twin ports|duluth[- ]superior|lgbtq\\+?|queer|trans) pride", "\\bpride (?:and|&) (?:joy|equality)",
      "drag (?:show|brunch|queens?|kings?|bingo|story|storytime|performance)", "\\bpflag\\b", "\\bgsa\\b",
      "gender and sexuality", "\\bsogi\\b",
    ],
  };
  const ALL = Object.keys(GROUPS);

  // Search words (and phrases) that expand, and the groups each one pulls in.
  const EXPAND = [
    { words: ["diversity", "diverse", "multicultural", "multi-cultural", "intercultural", "cross-cultural",
              "inclusion", "inclusive", "inclusivity", "equity", "dei", "bipoc", "poc", "people of color",
              "minority", "minorities", "underrepresented", "identity", "identities"], groups: ALL,
      anywhere: true },   // "diversity" still finds "neurodiversity", as plain search did
    { words: ["native american heritage month", "indigenous peoples day", "indigenous peoples' day", "native american", "native", "indigenous", "ojibwe", "ojibwa", "anishinaabe", "anishinaabeg",
              "american indian", "first nations", "tribal", "chippewa"], groups: ["indigenous"] },
    { words: ["black history month", "black history", "african american", "african-american", "black"], groups: ["black"] },
    { words: ["hispanic heritage month", "latine", "latino", "latina", "latinx", "latinos", "latinas", "hispanic", "chicano", "chicana"],
      groups: ["latine"] },
    { words: ["asian american and pacific islander heritage month", "aapi heritage month", "asian american", "asian", "aapi", "pacific islander", "hmong"], groups: ["asian"] },
    { words: ["lgbtqi2s+", "lgbtqi2s", "lgbtqia+", "lgbtqia", "lgbtq+", "lgbtq", "lgbt", "queer", "gay", "lesbian",
              "trans", "transgender", "bisexual", "nonbinary", "non-binary", "2slgbtq+",
              "2slgbtq", "pride month", "pride"], groups: ["lgbtq"] },
    // Two-Spirit: Indigenous and LGBTQ+ both
    { words: ["two-spirit", "two spirit", "2s"], groups: ["indigenous", "lgbtq"] },
  ];

  const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const groupRe = {};
  for (const g of ALL) groupRe[g] = GROUPS[g].join("|");
  const RULES = EXPAND.map((x) => ({
    // longest first, so "native american" wins over "native"
    trigger: new RegExp("(?:^|\\s)(" + x.words.slice().sort((a, b) => b.length - a.length).map(esc).join("|") + ")(?=\\s|$)", "i"),
    match: new RegExp(x.groups.map((g) => groupRe[g]).join("|"), "i"),
    anywhere: !!x.anywhere,
  }));

  const cache = new Map();
  // q (lower-case) -> { terms: plain words, reqs: [{ literal, match }] }
  function parseQuery(q) {
    if (cache.has(q)) return cache.get(q);
    let rest = " " + q + " ";
    const reqs = [];
    for (const r of RULES) {
      let m;
      while ((m = r.trigger.exec(rest))) {
        // the typed word itself as a whole word (plural too): "native" isn't
        // "alternative", "trans" isn't "transit", "black" isn't "Blackduck"
        const w = esc(m[1].toLowerCase());
        reqs.push({ literal: new RegExp(r.anywhere ? w : "\\b" + w + "s?(?![a-z])", "i"), match: r.match });
        rest = rest.slice(0, m.index) + " " + rest.slice(m.index + m[0].length);
      }
    }
    const parsed = { terms: rest.split(/\s+/).filter(Boolean), reqs };
    if (cache.size > 200) cache.clear();
    cache.set(q, parsed);
    return parsed;
  }

  // hay: the event's searchable text, lower-cased
  // hay: the event's searchable text, lower-cased, title first.
  // A game ("Esko vs Proctor", "Bayfield vs Lac Courte Oreilles") doesn't
  // pull in community terms: a team's name isn't a community event.
  const MATCHUP = /\bvs?\.?\s/i;
  function matches(hay, q) {
    const p = parseQuery(q);
    if (!p.terms.every((t) => hay.includes(t))) return false;
    if (!p.reqs.length) return true;
    const title = hay.split("\n")[0];
    const game = MATCHUP.test(title);
    return p.reqs.every((r) => r.literal.test(hay) || (!game && r.match.test(hay)));
  }

  root.SearchTerms = { parseQuery, matches, GROUPS, EXPAND };
})(typeof window !== "undefined" ? window : globalThis);
