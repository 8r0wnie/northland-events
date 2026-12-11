// Northland Events — admin API (Cloudflare Worker, free tier).
//
// Static files in site/ are served by the Workers assets binding exactly as
// before; this script only answers /api/*. Every write is a commit to the
// GitHub repo (the single source of truth), made with a fine-grained token
// stored as a Worker secret — so decisions are versioned, the daily scrape
// picks them up from the repo, and nothing depends on the owner's computer.
//
// Secrets (Cloudflare dashboard → Worker → Settings → Variables and Secrets):
//   ADMIN_PASSWORD  the admin passphrase (checked server-side)
//   GITHUB_TOKEN    fine-grained PAT, this repo only: Contents R/W, Actions R/W
// Vars (wrangler.toml): GITHUB_REPO, GITHUB_BRANCH
//
// Cron (wrangler.toml [triggers]): `scheduled` dispatches the scrape workflow
// daily at 03:20 America/Chicago (docs/DEPLOY.md §2).
//
// Endpoints (all require header X-Admin-Key: <passphrase>):
//   POST /api/login                      -> {ok}
//   GET  /api/decisions                  -> review decisions (moderation/decisions.csv)
//   POST /api/decisions   {items:[...]}  -> upsert {key, decision, title, date, source, note}
//   GET  /api/annual                     -> annual-series decisions
//   POST /api/annual      {items:[...]}  -> upsert {key, decision: confirm|reject|"", title}
//   GET  /api/sources                    -> sources.yaml entries (fresh from the repo)
//   POST /api/sources     {changes:[{id, tier?, status?, inferred_ok?: "yes"|""}]}
//        inferred_ok = owner opt-in: publish this prose source's clean text-read
//        events without review (verify._opt_in_confirms, 2026-12-05)
//   POST /api/sources/add {name, url, events_url?, area, state, category}
//   POST /api/rescrape                   -> dispatch the scrape workflow now
//   GET  /api/runs                       -> latest scrape workflow runs
//   GET  /api/reports                    -> open community reports (KV inbox)
//   POST /api/reports/resolve {items:[{id, decision: apply|ignore|reject,
//        corrections:[{field, value}]}]} -> rows in moderation/corrections.csv,
//        then the reports leave the inbox
//   GET  /api/corrections                -> moderation/corrections.csv
//   POST /api/corrections {items:[{key, decision:""}]} -> undo applied fixes
//   GET  /api/category-rules             -> moderation/category_rules.csv
//   POST /api/category-rules {items:[{key, decision: off|""}]} -> switch a learned rule off/on
//   GET  /api/tabling-feedback           -> PBS North team ratings of tabling picks
//        {configured, open:[...], read:[...]} (KV inbox, same REPORTS namespace)
//   POST /api/tabling-feedback/read {ids:[...]} -> mark read (kept for good: tabling training data)
//   GET  /api/submissions                -> "Don't see your event?" submissions
//        {configured, open:[...], done:[...]} (KV, same REPORTS namespace)
//   POST /api/submissions/resolve {items:[{id, decision: added|declined}]}
//        -> filed as sub:done:<id> (kept 365 days). Nothing is published by this.
//   GET  /api/subscribers                -> "Events by email" sign-ups {configured, items:
//        [{email, regions, signed_up, updated}]} (KV nl:*, newsletter.html)
//   POST /api/subscribers/remove {emails:[...]} -> take addresses off the list
//
// Public endpoints (no passphrase):
//   POST /api/report {event, kind, value?, note?, contact?, website, elapsed_ms}
//        -> stores a report in the REPORTS KV namespace (binding in
//        wrangler.toml). `website` is a honeypot; reports are rate-limited
//        per visitor and must name a published event (looked up in its
//        data/ev/<xx>.json shard; events.json only if the shards are missing).
//   POST /api/tabling-feedback {event, verdict: good|bad, reasons:[...], note?, name?,
//        key, website, elapsed_ms} -> the PBS North team rating a tabling pick
//        on tabling.html. `key` is the team passphrase (checked against
//        TABLING_PASS_HASH, keep it in step with TEAM_HASH in site/staff.js) or
//        the admin password (staff login, 2026-12-11); the event
//        must be a current tabling candidate. Stored as tfb:open:<id> in KV.
//   POST /api/submit {title, date, end_date?, start?, end?, all_day?, venue?, city,
//        state, url?, description, category?, role?, name?, contact?, website,
//        elapsed_ms} -> a visitor's event for the owner to consider, stored as
//        sub:open:<id>. Honeypot + rate limit like /api/report.
//   GET  /api/ics?event=<fingerprint> -> that published event as an iCalendar
//        file (text/calendar, attachment), for the calendar's "Add to calendar"
//        → Apple / other. Read from its shard like /api/report; times are
//        Central wall time with TZID=America/Chicago and a VTIMEZONE block.
//   POST /api/relay  (scraper only; auth = an in-progress Actions run, not the
//        passphrase) -> fetch one URL from Cloudflare for a `refresh: relay` host
//   GET  /api/inbox/feed  (scraper only; same run auth) -> {items:[...]}: open and
//        "added" submissions and emails, without names or email addresses, for
//        the `inbox` adapter (community-inbox source → review queue)
//   POST /api/inbound {from, subject, text, html?, date?, attachments?} or
//        {messages:[...]}  (header X-Inbound-Key = INBOUND_SECRET secret)
//        -> an emailed press release into the inbox as sub:open:<id>, kind
//        "email". Used by scripts/gmail_forwarder.gs. Max 10 a sender a day.
//
//   POST /api/subscribe {email, regions:[region ids from site/regions.js], website, elapsed_ms}
//        -> one KV key per address, nl:<sha256(address)>, data in its metadata.
//        Honeypot + rate limit. Never in the repo (docs/DEPLOY.md §14).
//   POST /api/unsubscribe {email} -> deletes that key (same answer either way)
//
// Pages (worker/pages.js, any path that isn't a file in site/):
//   GET /event/<fingerprint>[/<slug>]  the event's own page (JSON-LD, Open Graph)
//   GET /sitemap.xml, GET /robots.txt
//
// Email handler: `email(message)` takes mail from Cloudflare Email Routing
// (when a domain is set up, docs/DEPLOY.md §13) into the same inbox.

import { page } from "./pages.js";

const DECISIONS = "moderation/decisions.csv";
const ANNUAL = "moderation/annual_decisions.csv";
const SOURCES = "sources/sources.yaml";
const CORRECTIONS = "moderation/corrections.csv";
const CATEGORY_RULES = "moderation/category_rules.csv";
const DECISION_COLS = ["key", "decision", "title", "date", "source", "note", "decided_at"];
const CORRECTION_COLS = ["key", "decision", "event", "field", "value", "was", "title", "date",
                         "source", "kind", "decided_at"];
const RULE_COLS = ["key", "decision", "decided_at"];
const REPORT_KINDS = new Set(["when", "category", "location", "title", "cancelled", "duplicate",
                              "not-public", "link", "other"]);
const FIX_FIELDS = new Set(["category", "when", "venue", "city", "state", "title", "url", "hide"]);
const EVENT_CATEGORIES = new Set(["music", "arts", "family", "food-drink", "sports-rec", "community",
                                  "education", "holiday", "other"]);
const REPORTS_PER_HOUR = 8;          // per visitor
// the tabling team's passphrase, sha256 (same value as TEAM_HASH in site/staff.js)
const TABLING_PASS_HASH = "c4983dfac6aae24d8937bb1005e8be60ac4c8878b428989a8f46365cc3e0b5f3";
const TABLING_REASONS = new Set(["right-audience", "mission", "has-tables", "tabled-before", "rank-too-low",
                                 "no-tables", "wrong-audience", "too-small", "too-far", "cost",
                                 "rank-too-high", "other"]);
const TABLING_PER_HOUR = 40;         // per visitor: a team member may rate a whole page
const SUBMITS_PER_HOUR = 5;          // per visitor
const SUBSCRIBES_PER_HOUR = 10;      // per visitor (sign-ups + unsubscribes)
const EMAIL_RE = /^[^\s@<>(),;:"]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$/;
const SUBMIT_DONE_TTL = 365 * 86400;
const SUBMIT_ROLES = new Set(["organizer", "attending", "other"]);
const DONE_TTL = 180 * 86400;        // resolved reports stay in KV this long (seconds)
const ANNUAL_COLS = ["key", "decision", "title", "decided_at"];
const TIERS = new Set(["trusted", "source", "potential"]);
const STATUSES = new Set(["active", "paused", "todo", "no-calendar", "blocked", "broken",
                          "dead", "duplicate", "closed"]);
const CATEGORIES = new Set(["gov", "chamber", "tourism", "venue", "news", "school", "college", "social", "aggregator"]);
const FIELD_ORDER = ["id", "name", "url", "events_url", "category", "state", "area", "platform",
                     "status", "tier", "autopromote", "coverage", "inferred_ok", "trust", "refresh", "relay_hosts", "timefix", "notes"];

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith("/api/")) {
      // event pages, sitemap.xml, robots.txt for search engines (worker/pages.js);
      // any path that is a file in site/ never reaches the Worker at all
      try {
        const res = await page(request, env, url, findEvent);
        if (res) return res;
      } catch (err) {
        return new Response("Something went wrong. Please try again.", { status: 500 });
      }
      return env.ASSETS.fetch(request);
    }
    try {
      return await api(request, env, url);
    } catch (err) {
      return json({ error: String(err && err.message || err) }, err && err.status || 500);
    }
  },

  // Cloudflare Email Routing → emailed press releases (docs/DEPLOY.md §13)
  async email(message, env, ctx) {
    await receiveEmail(message, env);
  },

  // Daily scrape trigger (owner, 2026-12-08): GitHub's own schedule is
  // best-effort and ran 13 hours late on 2026-12-07, then skipped 2026-12-08.
  // Cloudflare Cron Triggers fire on time. wrangler.toml fires at 08:20 and
  // 09:20 UTC; only the one that is 03:20 in Chicago dispatches, so the
  // scrape stays at 03:20 local through daylight-saving changes.
  async scheduled(event, env, ctx) {
    if (chicagoHour(new Date(event.scheduledTime)) !== SCRAPE_HOUR) return;
    if (!env.GITHUB_TOKEN) { console.log("scheduled scrape: GITHUB_TOKEN not set"); return; }
    ctx.waitUntil(rescrape(env).then(
      () => console.log("scheduled scrape dispatched"),
      (err) => console.log(`scheduled scrape failed: ${err && err.message || err}`)));
  },
};

const SCRAPE_HOUR = 3;   // 03:20 America/Chicago

function chicagoHour(d) {
  return Number(new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", hour: "numeric", hourCycle: "h23" })
    .format(d));
}

// ── routing ──────────────────────────────────────────────────────────────────
async function api(request, env, url) {
  // the scraper's relay authenticates differently (a live GitHub Actions run)
  // and uses that run's token, so it works without the admin secrets
  if (url.pathname === "/api/relay" && request.method === "POST") return relay(request, env);
  // the scrape reading the submissions/email inbox: same run-token auth
  if (url.pathname === "/api/inbox/feed" && request.method === "GET") return inboxFeed(request, env);
  // emailed press releases from the Gmail forwarder: INBOUND_SECRET
  if (url.pathname === "/api/inbound" && request.method === "POST") return inboundEmail(request, env);
  // community "Report a problem": public, so it never touches GitHub
  if (url.pathname === "/api/report" && request.method === "POST") return report(request, env, url);
  // PBS North team feedback on tabling picks: gated by the tabling page's passphrase
  if (url.pathname === "/api/tabling-feedback" && request.method === "POST") return tablingFeedback(request, env, url);
  // "Don't see your event?": public, KV only, the owner decides on /admin
  if (url.pathname === "/api/submit" && request.method === "POST") return submitEvent(request, env);
  // weekly events email sign-up: public, KV only, never in the repo
  if (url.pathname === "/api/subscribe" && request.method === "POST") return subscribe(request, env);
  if (url.pathname === "/api/unsubscribe" && request.method === "POST") return unsubscribe(request, env);
  // "Add to calendar" → Apple / other: one published event as an .ics file
  if (url.pathname === "/api/ics" && request.method === "GET") return icsFile(env, url);
  if (!env.ADMIN_PASSWORD || !env.GITHUB_TOKEN) {
    return json({ error: "admin API not configured (ADMIN_PASSWORD / GITHUB_TOKEN secrets)" }, 503);
  }
  if (!(await authorized(request, env))) {
    await new Promise((r) => setTimeout(r, 600));   // blunt password guessing a little
    return json({ error: "wrong passphrase" }, 401);
  }
  const route = `${request.method} ${url.pathname.replace(/\/+$/, "")}`;
  switch (route) {
    case "POST /api/login": return json({ ok: true });
    case "GET /api/decisions": return json({ items: await readCsv(env, DECISIONS) });
    case "POST /api/decisions": return json(await upsertCsv(env, DECISIONS, DECISION_COLS,
      await body(request), ["approve", "reject", ""], "review decision"));
    case "GET /api/annual": return json({ items: await readCsv(env, ANNUAL) });
    case "POST /api/annual": return json(await upsertCsv(env, ANNUAL, ANNUAL_COLS,
      await body(request), ["confirm", "reject", ""], "annual-event decision"));
    case "GET /api/sources": return json({ sources: parseSources((await getFile(env, SOURCES)).text) });
    case "POST /api/sources": return json(await changeSources(env, await body(request)));
    case "POST /api/sources/add": return json(await addSource(env, await body(request)));
    case "POST /api/rescrape": return json(await rescrape(env));
    case "GET /api/runs": return json(await runs(env));
    case "GET /api/reports": return json(await listReports(env));
    case "POST /api/reports/resolve": return json(await resolveReports(env, await body(request)));
    case "GET /api/corrections": return json({ items: await readCsv(env, CORRECTIONS) });
    case "POST /api/corrections": return json(await upsertCsv(env, CORRECTIONS, CORRECTION_COLS,
      await body(request), [""], "correction undo"));
    case "GET /api/category-rules": return json({ items: await readCsv(env, CATEGORY_RULES) });
    case "POST /api/category-rules": return json(await upsertCsv(env, CATEGORY_RULES, RULE_COLS,
      await body(request), ["off", ""], "category-rule switch"));
    case "GET /api/tabling-feedback": return json(await listTablingFeedback(env));
    case "POST /api/tabling-feedback/read": return json(await readTablingFeedback(env, await body(request)));
    case "GET /api/submissions": return json(await listSubmissions(env));
    case "GET /api/subscribers": return json(await listSubscribers(env));
    case "POST /api/subscribers/remove": return json(await removeSubscribers(env, await body(request)));
    case "POST /api/submissions/resolve": return json(await resolveSubmissions(env, await body(request)));
    default: return json({ error: "not found" }, 404);
  }
}

// ── auth ─────────────────────────────────────────────────────────────────────
async function sha256(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function authorized(request, env) {
  const given = request.headers.get("X-Admin-Key") || "";
  const [a, b] = await Promise.all([sha256(given), sha256(env.ADMIN_PASSWORD)]);
  let diff = 0;   // compare digests in constant time
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return given.length > 0 && diff === 0;
}

// ── GitHub contents API ──────────────────────────────────────────────────────
async function gh(env, path, init = {}) {
  const res = await fetch(`https://api.github.com/repos/${env.GITHUB_REPO}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "User-Agent": "northland-events-admin",
      "X-GitHub-Api-Version": "2022-11-28",
      ...(init.body ? { "Content-Type": "application/json" } : {}),
    },
  });
  return res;
}

function b64decode(b64) {
  const bin = atob(b64.replace(/\n/g, ""));
  return new TextDecoder().decode(Uint8Array.from(bin, (c) => c.charCodeAt(0)));
}

function b64encode(text) {
  const bytes = new TextEncoder().encode(text);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

async function getFile(env, path) {
  const res = await gh(env, `/contents/${path}?ref=${encodeURIComponent(env.GITHUB_BRANCH)}`);
  if (res.status === 404) return { text: "", sha: null };
  if (!res.ok) throw httpError(`GitHub read ${path}: ${res.status}`, 502);
  const data = await res.json();
  return { text: b64decode(data.content || ""), sha: data.sha };
}

// read -> mutate -> write, retrying if someone (CI) committed in between
async function updateFile(env, path, mutate, message) {
  for (let attempt = 0; attempt < 4; attempt++) {
    const { text, sha } = await getFile(env, path);
    const out = mutate(text);
    if (out === text) return { changed: false };
    const res = await gh(env, `/contents/${path}`, {
      method: "PUT",
      body: JSON.stringify({
        message: `[admin] ${message}`,
        content: b64encode(out),
        branch: env.GITHUB_BRANCH,
        ...(sha ? { sha } : {}),
      }),
    });
    if (res.ok) return { changed: true, commit: (await res.json()).commit?.sha };
    if (res.status !== 409 && res.status !== 422) {
      throw httpError(`GitHub write ${path}: ${res.status} ${await res.text()}`, 502);
    }
    await new Promise((r) => setTimeout(r, 400 * (attempt + 1)));
  }
  throw httpError(`GitHub write ${path}: kept conflicting, try again`, 409);
}

// ── CSV (decisions files) ────────────────────────────────────────────────────
function parseCsv(text) {
  const rows = [];
  let row = [], cell = "", q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) {
      if (c === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (c === '"') q = false;
      else cell += c;
    } else if (c === '"') q = true;
    else if (c === ",") { row.push(cell); cell = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(cell); rows.push(row); row = []; cell = "";
    } else cell += c;
  }
  if (cell !== "" || row.length) { row.push(cell); rows.push(row); }
  const [head, ...rest] = rows.filter((r) => r.length > 1 || r[0]);
  if (!head) return [];
  return rest.map((r) => Object.fromEntries(head.map((h, i) => [h.trim(), r[i] ?? ""])));
}

function toCsv(cols, rows) {
  const esc = (v) => {
    const s = String(v ?? "");
    return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n") + "\n";
}

async function readCsv(env, path) {
  return parseCsv((await getFile(env, path)).text);
}

async function upsertCsv(env, path, cols, payload, allowed, label) {
  const items = Array.isArray(payload.items) ? payload.items : [];
  for (const it of items) {
    if (!it || typeof it.key !== "string" || !it.key || it.key.length > 300) throw httpError("bad key", 400);
    if (!allowed.includes(String(it.decision ?? ""))) throw httpError(`bad decision: ${it.decision}`, 400);
  }
  if (!items.length) return { changed: false, count: 0 };
  const now = new Date().toISOString().slice(0, 19) + "Z";
  const res = await updateFile(env, path, (text) => {
    const rows = parseCsv(text);
    const byKey = new Map(rows.map((r) => [r.key, r]));
    for (const it of items) {
      const row = byKey.get(it.key) || { key: it.key };
      for (const c of cols) if (c !== "key" && c !== "decided_at" && it[c] !== undefined) row[c] = String(it[c]).slice(0, 500);
      row.decided_at = now;
      if (!byKey.has(it.key)) { rows.push(row); byKey.set(it.key, row); }
    }
    // a cleared decision ("undo") drops the row entirely
    return toCsv(cols, rows.filter((r) => r.decision));
  }, `${items.length} ${label}${items.length === 1 ? "" : "s"}`);
  return { ...res, count: items.length };
}

// ── sources.yaml (one-line flow mappings; same format as scraper/srcedit.py) ──
const LINE_RE = /^([ \t]*- )\{id: ([A-Za-z0-9_-]+),[^\n]*\}[ \t]*$/gm;

function parseFlow(line) {
  // "{id: x, name: "a, b", tier: potential}" -> [[k, v], ...] keeping order
  const s = line.trim().replace(/^-\s*/, "");
  const out = [];
  let i = s.indexOf("{") + 1;
  while (i < s.length) {
    while (s[i] === " " || s[i] === ",") i++;
    if (s[i] === "}") break;
    const colon = s.indexOf(":", i);
    const key = s.slice(i, colon).trim();
    i = colon + 1;
    while (s[i] === " ") i++;
    let val;
    if (s[i] === '"') {
      let j = i + 1, raw = '"';
      while (j < s.length) {
        if (s[j] === "\\") { raw += s[j] + s[j + 1]; j += 2; continue; }
        raw += s[j];
        if (s[j] === '"') break;
        j++;
      }
      val = JSON.parse(raw);
      i = j + 1;
    } else {
      let j = i;
      while (j < s.length && s[j] !== "," && s[j] !== "}") j++;
      val = s.slice(i, j).trim();
      i = j;
    }
    out.push([key, val]);
  }
  return out;
}

function formatFlow(indent, pairs) {
  const map = new Map(pairs);
  const keys = [...FIELD_ORDER.filter((k) => map.has(k)), ...[...map.keys()].filter((k) => !FIELD_ORDER.includes(k))];
  const parts = keys.map((k) => {
    const v = String(map.get(k) ?? "");
    const bare = ["id", "category", "state", "status"].includes(k) && /^[A-Za-z0-9_-]+$/.test(v);
    return `${k}: ${bare ? v : JSON.stringify(v)}`;
  });
  return `${indent}{${parts.join(", ")}}`;
}

function parseSources(text) {
  const out = [];
  for (const m of text.matchAll(LINE_RE)) out.push(Object.fromEntries(parseFlow(m[0])));
  return out;
}

function setFields(text, id, fields) {
  const re = new RegExp(`^([ \\t]*- )\\{id: ${id.replace(/[-]/g, "\\-")},[^\\n]*\\}[ \\t]*$`, "m");
  const m = text.match(re);
  if (!m) throw httpError(`source ${id} not found`, 404);
  const pairs = parseFlow(m[0]);
  const map = new Map(pairs);
  for (const [k, v] of Object.entries(fields)) map.set(k, v);
  return text.replace(re, formatFlow(m[1], [...map.entries()]));
}

async function changeSources(env, payload) {
  const changes = Array.isArray(payload.changes) ? payload.changes : [];
  if (!changes.length) return { changed: false, count: 0 };
  for (const c of changes) {
    if (!c || !/^[A-Za-z0-9_-]+$/.test(c.id || "")) throw httpError("bad source id", 400);
    if (c.tier !== undefined && !TIERS.has(c.tier)) throw httpError(`bad tier: ${c.tier}`, 400);
    if (c.status !== undefined && !STATUSES.has(c.status)) throw httpError(`bad status: ${c.status}`, 400);
    if (c.inferred_ok !== undefined && !["", "yes"].includes(c.inferred_ok)) throw httpError(`bad inferred_ok: ${c.inferred_ok}`, 400);
  }
  const res = await updateFile(env, SOURCES, (text) => {
    let out = text;
    for (const c of changes) {
      const f = {};
      // a manual tier choice is final: switch off auto-promotion for it
      if (c.tier !== undefined) { f.tier = c.tier; f.autopromote = ""; }
      if (c.status !== undefined) f.status = c.status;
      if (c.inferred_ok !== undefined) f.inferred_ok = c.inferred_ok;
      out = setFields(out, c.id, f);
    }
    return out;
  }, `${changes.length} source change${changes.length === 1 ? "" : "s"}`);
  return { ...res, count: changes.length };
}

function slug(text) {
  return String(text).toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40) || "source";
}

async function addSource(env, p) {
  const name = String(p.name || "").trim().slice(0, 120);
  const url = String(p.url || "").trim();
  const eventsUrl = String(p.events_url || "").trim();
  const area = String(p.area || "").trim().slice(0, 60);
  const state = String(p.state || "MN").toUpperCase();
  const category = String(p.category || "venue");
  if (!name) throw httpError("name required", 400);
  for (const u of [url, eventsUrl].filter(Boolean)) {
    let parsed;
    try { parsed = new URL(u); } catch { throw httpError(`not a URL: ${u}`, 400); }
    if (!/^https?:$/.test(parsed.protocol)) throw httpError(`not http(s): ${u}`, 400);
  }
  if (!url) throw httpError("url required", 400);
  if (!["MN", "WI", "MI"].includes(state)) throw httpError("state must be MN, WI or MI", 400);
  if (!CATEGORIES.has(category)) throw httpError(`bad category: ${category}`, 400);
  let id = "";
  const res = await updateFile(env, SOURCES, (text) => {
    const existing = new Set(parseSources(text).map((s) => s.id));
    const sameUrl = parseSources(text).find((s) => (s.url || "").replace(/\/+$/, "") === url.replace(/\/+$/, ""));
    if (sameUrl) throw httpError(`already in the list as ${sameUrl.id}`, 409);
    const base = slug(name);
    id = base;
    for (let n = 2; existing.has(id); n++) id = `${base}-${n}`;
    const today = new Date().toISOString().slice(0, 10);
    const line = formatFlow("  - ", [
      ["id", id], ["name", name], ["url", url], ["events_url", eventsUrl], ["category", category],
      ["state", state], ["area", area], ["platform", ""], ["status", "active"],
      ["tier", "potential"], ["autopromote", "yes"],
      ["notes", `Added from the admin page ${today}. Potential source: events go to review; auto-promotes to source after events on 5 of 7 runs.`],
    ]);
    const header = "  # ─────────────────────────── Added from the admin page ───────────────────────────";
    let out = text.replace(/\s*$/, "\n");
    if (!out.includes(header)) out += `\n${header}\n`;
    return out + line + "\n";
  }, `add potential source "${name}"`);
  return { ...res, id };
}

// ── workflow runs ────────────────────────────────────────────────────────────
async function rescrape(env) {
  const res = await gh(env, `/actions/workflows/scrape.yml/dispatches`, {
    method: "POST", body: JSON.stringify({ ref: env.GITHUB_BRANCH }),
  });
  if (res.status !== 204) throw httpError(`could not start the scrape: ${res.status} ${await res.text()}`, 502);
  return { started: true };
}

async function runs(env) {
  const res = await gh(env, `/actions/workflows/scrape.yml/runs?per_page=3&branch=${encodeURIComponent(env.GITHUB_BRANCH)}`);
  if (!res.ok) throw httpError(`GitHub runs: ${res.status}`, 502);
  const data = await res.json();
  return {
    runs: (data.workflow_runs || []).map((r) => ({
      status: r.status, conclusion: r.conclusion, event: r.event,
      created_at: r.created_at, updated_at: r.updated_at, url: r.html_url,
    })),
  };
}

// ── relay for `refresh: relay` sources ───────────────────────────────────────
// Owner decision 2026-10-12 (CLAUDE.md Rule 1): a few sites refuse GitHub's
// datacenter IPs. For those sources only, the daily scrape sends its requests
// here and this Worker makes them from Cloudflare instead. One fixed origin,
// the scraper's own 2 s per-domain delay, no rotation, no challenge solving —
// and only for hosts listed by `refresh: relay` entries in sources.yaml.
//
// Auth: the caller must present the GitHub Actions token of a run of THIS repo
// that is still in progress (X-Relay-Run + X-Relay-Token); we confirm it with
// GitHub. No extra secret to manage, and it is useless once the run ends.
const verifiedRuns = new Map();   // run id -> expiry (per isolate; best effort)
let relayHostsCache = { at: 0, hosts: new Set() };

async function relayHosts(env, token) {
  if (Date.now() - relayHostsCache.at < 10 * 60 * 1000) return relayHostsCache.hosts;
  const hosts = new Set();
  const { text } = await getFile({ ...env, GITHUB_TOKEN: token || env.GITHUB_TOKEN }, SOURCES);
  for (const s of parseSources(text)) {
    if (s.refresh !== "relay") continue;
    for (const u of [s.url, s.events_url]) {
      try { hosts.add(new URL(u).hostname.toLowerCase()); } catch {}
    }
    for (const h of String(s.relay_hosts || "").split(",")) if (h.trim()) hosts.add(h.trim().toLowerCase());
  }
  relayHostsCache = { at: Date.now(), hosts };
  return hosts;
}

async function verifyRun(env, runId, token) {
  if (!/^\d{1,20}$/.test(runId || "") || !token) return false;
  const until = verifiedRuns.get(runId);
  if (until && until > Date.now()) return true;
  const res = await fetch(`https://api.github.com/repos/${env.GITHUB_REPO}/actions/runs/${runId}`, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json",
               "User-Agent": "northland-events-relay" },
  });
  if (!res.ok) return false;
  const run = await res.json();
  if (run.status === "completed") return false;
  verifiedRuns.set(runId, Date.now() + 15 * 60 * 1000);
  return true;
}

async function relay(request, env) {
  const ok = env.RELAY_DEV === "1"   // local `wrangler dev` testing only (.dev.vars)
    || await verifyRun(env, request.headers.get("X-Relay-Run"), request.headers.get("X-Relay-Token"));
  if (!ok) return json({ error: "relay: not an in-progress run of this repo" }, 401);
  const p = await body(request);
  let target;
  try { target = new URL(p.url); } catch { return json({ error: "relay: bad url" }, 400); }
  if (!/^https?:$/.test(target.protocol)) return json({ error: "relay: http(s) only" }, 400);
  const hosts = await relayHosts(env, request.headers.get("X-Relay-Token"));
  if (!hosts.has(target.hostname.toLowerCase())) {
    return json({ error: `relay: ${target.hostname} is not a refresh: relay host` }, 403);
  }
  const method = (p.method || "GET").toUpperCase();
  if (!["GET", "POST", "HEAD"].includes(method)) return json({ error: "relay: bad method" }, 400);
  const headers = {};
  const DROP = /^(host|content-length|cookie|authorization|connection|accept-encoding|transfer-encoding|upgrade|keep-alive|te|x-relay-.*|cf-.*|proxy-.*|sec-.*)$/i;
  for (const [k, v] of Object.entries(p.headers || {})) {
    if (!DROP.test(k)) headers[k] = String(v);   // never credentials or hop-by-hop headers
  }
  const res = await fetch(target.toString(), {
    method, headers, redirect: "follow",
    body: method === "POST" && p.body_b64 ? Uint8Array.from(atob(p.body_b64), (c) => c.charCodeAt(0)) : undefined,
  });
  const buf = new Uint8Array(await res.arrayBuffer());
  if (buf.length > 12 * 1024 * 1024) return json({ error: "relay: response too large" }, 502);
  let bin = "";
  for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  return json({
    status: res.status, url: res.url,
    headers: { "content-type": res.headers.get("content-type") || "" },
    body_b64: btoa(bin),
  });
}

// ── community reports (KV inbox, binding REPORTS) ────────────────────────────
// A report lives in KV as open:<id> until the owner resolves it on /admin;
// then its outcome is committed to moderation/corrections.csv (no note or
// contact — those stay private in KV) and it moves to done:<id> for 180 days.
// One published event by fingerprint. Reads its shard, data/ev/<first 2 hex>.json
// (~30 events, written by scraper/views.py), so a report costs a few KB of
// JSON instead of parsing all of events.json (~8 MB, far past the free plan's
// ~10 ms CPU per request). Falls back to events.json if the shards are missing,
// e.g. after rolling the data split back.
const SHARD_CACHE = new Map();   // shard key -> {at, byKey}
const SHARD_TTL = 10 * 60 * 1000;
let FULL_CACHE = { at: 0, byKey: null };
async function findEvent(env, url, fingerprint) {
  const fp = String(fingerprint || "").toLowerCase();
  if (!/^[0-9a-f]{16}$/.test(fp)) return null;
  const key = fp.slice(0, 2);
  let hit = SHARD_CACHE.get(key);
  if (!hit || Date.now() - hit.at > SHARD_TTL) {
    const res = await env.ASSETS.fetch(new Request(new URL(`/data/ev/${key}.json`, url)));
    if (res.ok) {
      const data = await res.json();
      hit = { at: Date.now(), byKey: new Map((data.events || []).map((e) => [e.fingerprint, e])) };
      SHARD_CACHE.set(key, hit);
    } else {
      hit = null;
    }
  }
  if (hit) return hit.byKey.get(fp) || null;
  if (!FULL_CACHE.byKey || Date.now() - FULL_CACHE.at > SHARD_TTL) {
    const res = await env.ASSETS.fetch(new Request(new URL("/data/events.json", url)));
    if (!res.ok) throw httpError("calendar data unavailable", 503);
    const data = await res.json();
    FULL_CACHE = { at: Date.now(), byKey: new Map((data.events || []).map((e) => [e.fingerprint, e])) };
  }
  return FULL_CACHE.byKey.get(fp) || null;
}

const clip = (v, n) => String(v ?? "").replace(/[\u0000-\u001f\u007f]/g, " ").trim().slice(0, n);
const clipNote = (v, n) => String(v ?? "").replace(/[\u0000-\u0009\u000b-\u001f\u007f]/g, " ").trim().slice(0, n);

async function report(request, env, url) {
  if (!env.REPORTS) return json({ error: "Reporting isn't switched on yet. Please try again soon." }, 503);
  const p = await body(request);
  // bots fill the hidden field or submit instantly: say thanks, store nothing
  if (p.website || !(Number(p.elapsed_ms) >= 2500)) return json({ ok: true });
  const kind = String(p.kind || "");
  if (!REPORT_KINDS.has(kind)) throw httpError("Please pick what's wrong.", 400);
  const ev = await findEvent(env, url, p.event);
  if (!ev) throw httpError("That event is no longer on the calendar.", 404);

  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  const rl = `rl:${(await sha256(`${ip}|${new Date().toISOString().slice(0, 13)}`)).slice(0, 24)}`;
  const n = Number(await env.REPORTS.get(rl)) || 0;
  if (n >= REPORTS_PER_HOUR) {
    throw httpError("Thanks! That's a lot of reports from here, though. Please try again in an hour.", 429);
  }
  await env.REPORTS.put(rl, String(n + 1), { expirationTtl: 3600 });

  const v = p.value && typeof p.value === "object" ? p.value : {};
  const value = {};
  for (const k of ["date", "start", "end", "category", "venue", "city", "state", "title", "url"]) {
    if (v[k] != null && v[k] !== "") value[k] = clip(v[k], 300);
  }
  if (v.all_day) value.all_day = true;
  const at = new Date().toISOString();
  const id = `${at.replace(/[-:.TZ]/g, "").slice(0, 14)}-${crypto.randomUUID().slice(0, 8)}`;
  const snapshot = {};
  for (const k of ["title", "start", "end", "all_day", "venue", "city", "state", "area", "category",
                   "url", "source_id", "sources"]) snapshot[k] = ev[k];
  const rec = { id, at, kind, value, note: clipNote(p.note, 600), contact: clip(p.contact, 120),
                event: ev.fingerprint, snapshot };
  await env.REPORTS.put(`open:${id}`, JSON.stringify(rec), { metadata: { event: ev.fingerprint, kind } });
  return json({ ok: true });
}

async function listReports(env) {
  if (!env.REPORTS) return { configured: false, items: [] };
  const keys = [];
  let cursor;
  do {
    const page = await env.REPORTS.list({ prefix: "open:", cursor });
    keys.push(...page.keys);
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor && keys.length < 2000);
  const items = (await Promise.all(keys.slice(0, 400).map((k) => env.REPORTS.get(k.name, "json")))).filter(Boolean);
  return { configured: true, items, more: Math.max(0, keys.length - 400) };
}

// which corrections.csv field a report is about when it's ignored / rejected
const KIND_FIELD = { when: "when", category: "category", location: "venue", title: "title", cancelled: "hide",
                     duplicate: "hide", "not-public": "hide", link: "url", other: "none" };

function wasValue(s, field) {
  if (field === "when") return `${s.start || ""}${s.end ? "/" + s.end : ""}`;
  return ["category", "venue", "city", "state", "title", "url"].includes(field) ? String(s[field] ?? "") : "";
}

function proposedValue(rec) {
  const v = rec.value || {};
  switch (rec.kind) {
    case "category": return v.category || "";
    case "when": return v.date ? (v.all_day || !v.start ? v.date : `${v.date}T${v.start}${v.end ? `/${v.date}T${v.end}` : ""}`) : "";
    case "location": return [v.venue, v.city, v.state].filter(Boolean).join(" | ");
    case "title": return v.title || "";
    case "link": return v.url || "";
    case "cancelled": case "duplicate": case "not-public": return rec.kind;
    default: return "";
  }
}

async function resolveReports(env, payload) {
  if (!env.REPORTS) throw httpError("the REPORTS KV namespace isn't bound yet (docs/DEPLOY.md §11)", 503);
  const items = Array.isArray(payload.items) ? payload.items.slice(0, 200) : [];
  const resolved = [];
  for (const it of items) {
    if (!["apply", "ignore", "reject"].includes(it?.decision)) throw httpError(`bad decision: ${it?.decision}`, 400);
    const fixes = it.decision === "apply" && Array.isArray(it.corrections) ? it.corrections : [];
    for (const f of fixes) {
      if (!FIX_FIELDS.has(f?.field)) throw httpError(`bad field: ${f?.field}`, 400);
      if (f.field === "category" && !EVENT_CATEGORIES.has(f.value)) throw httpError(`bad category: ${f.value}`, 400);
    }
    if (it.decision === "apply" && !fixes.length) throw httpError("Apply fix needs at least one fix filled in", 400);
    const rec = await env.REPORTS.get(`open:${String(it.id)}`, "json");
    if (rec) resolved.push({ rec, decision: it.decision, fixes });   // else: already resolved
  }
  const rows = [];
  for (const { rec, decision, fixes } of resolved) {
    const s = rec.snapshot || {};
    const base = { decision, event: rec.event, title: s.title || "", date: String(s.start || "").slice(0, 10),
                   source: s.source_id || "", kind: rec.kind };
    if (fixes.length) {
      for (const f of fixes) rows.push({ ...base, key: `${rec.id}:${f.field}`, field: f.field,
                                         value: String(f.value ?? ""), was: wasValue(s, f.field) });
    } else {
      const field = KIND_FIELD[rec.kind] || "none";
      rows.push({ ...base, key: `${rec.id}:${field}`, field, value: proposedValue(rec), was: wasValue(s, field) });
    }
  }
  const res = rows.length
    ? await upsertCsv(env, CORRECTIONS, CORRECTION_COLS, { items: rows }, ["apply", "ignore", "reject"], "report resolution")
    : { changed: false };
  const now = new Date().toISOString();
  await Promise.all(resolved.map(({ rec, decision }) => Promise.all([
    env.REPORTS.put(`done:${rec.id}`, JSON.stringify({ ...rec, decision, resolved_at: now }), { expirationTtl: DONE_TTL }),
    env.REPORTS.delete(`open:${rec.id}`),
  ])));
  return { ...res, count: resolved.length };
}

// ── PBS North tabling feedback (KV, binding REPORTS) ─────────────────────────
// The team rates tabling picks on tabling.html. Nothing is committed to the
// repo (names and notes stay private, like report notes); the owner reads it
// on /admin and uses it to retune scraper/tabling.py. tfb:open:<id> until
// marked read, then tfb:read:<id>, kept for good (no expiry): the team's
// ratings are what the tabling ranking will be tuned against.
async function tablingFeedback(request, env, url) {
  if (!env.REPORTS) return json({ error: "Feedback isn't switched on yet. Please try again soon." }, 503);
  const p = await body(request);
  if (p.website || !(Number(p.elapsed_ms) >= 1500)) return json({ ok: true });
  // the team's passphrase, or the admin password (staff login, 2026-12-11)
  const k = String(p.key || "");
  const team = (await sha256(k)) === TABLING_PASS_HASH;
  if (!team && !(env.ADMIN_PASSWORD && k.length > 0 && (await sha256(k)) === (await sha256(env.ADMIN_PASSWORD)))) {
    throw httpError("Please log in again (Staff login on the calendar).", 403);
  }
  const verdict = String(p.verdict || "");
  if (!["good", "bad"].includes(verdict)) throw httpError("Pick 👍 or 👎.", 400);
  const reasons = [...new Set((Array.isArray(p.reasons) ? p.reasons : []).map(String))].filter((r) => TABLING_REASONS.has(r)).slice(0, 8);
  const note = clipNote(p.note, 800);
  if (!reasons.length && !note) throw httpError("Tick a reason or say why.", 400);
  const ev = await findEvent(env, url, p.event);
  if (!ev || !ev.tabling) throw httpError("That event is no longer on the tabling list.", 404);

  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  const rl = `rl:tfb:${(await sha256(`${ip}|${new Date().toISOString().slice(0, 13)}`)).slice(0, 24)}`;
  const n = Number(await env.REPORTS.get(rl)) || 0;
  if (n >= TABLING_PER_HOUR) throw httpError("That's a lot of feedback from here. Please try again in an hour.", 429);
  await env.REPORTS.put(rl, String(n + 1), { expirationTtl: 3600 });

  const at = new Date().toISOString();
  const id = `${at.replace(/[-:.TZ]/g, "").slice(0, 14)}-${crypto.randomUUID().slice(0, 8)}`;
  const snapshot = {};   // the ranking as the team member saw it
  for (const k of ["title", "start", "all_day", "venue", "city", "state", "url", "category", "source_id",
                   "tabling_priority", "tabling_fit", "tabling_evidence", "tabling_initiatives",
                   "tabling_reasons", "tabling_why", "tabling_summary"]) snapshot[k] = ev[k];
  const rec = { id, at, verdict, reasons, note, name: clip(p.name, 80), event: ev.fingerprint, snapshot };
  await env.REPORTS.put(`tfb:open:${id}`, JSON.stringify(rec), { metadata: { event: ev.fingerprint, verdict } });
  return json({ ok: true });
}

async function kvJsonByPrefix(env, prefix, max) {
  const keys = [];
  let cursor;
  do {
    const page = await env.REPORTS.list({ prefix, cursor });
    keys.push(...page.keys);
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor && keys.length < 2000);
  // ids start with a timestamp, so the newest are last
  const pick = keys.slice(-max);
  return (await Promise.all(pick.map((k) => env.REPORTS.get(k.name, "json")))).filter(Boolean);
}

async function listTablingFeedback(env) {
  if (!env.REPORTS) return { configured: false, open: [], read: [] };
  const [open, read] = await Promise.all([kvJsonByPrefix(env, "tfb:open:", 400), kvJsonByPrefix(env, "tfb:read:", 200)]);
  return { configured: true, open, read };
}

async function readTablingFeedback(env, payload) {
  if (!env.REPORTS) throw httpError("the REPORTS KV namespace isn't bound yet (docs/DEPLOY.md §11)", 503);
  const ids = (Array.isArray(payload.ids) ? payload.ids : []).slice(0, 400).map(String);
  const now = new Date().toISOString();
  let count = 0;
  for (const id of ids) {
    const rec = await env.REPORTS.get(`tfb:open:${id}`, "json");
    if (!rec) continue;   // already read
    await env.REPORTS.put(`tfb:read:${id}`, JSON.stringify({ ...rec, read_at: now }));
    await env.REPORTS.delete(`tfb:open:${id}`);
    count++;
  }
  return { ok: true, count };
}

// ── "Don't see your event?" submissions (KV, binding REPORTS) ────────────────
// A visitor tells the owner about an event the calendar is missing. It lives
// in KV only (the submitter's name and email never reach the repo) as
// sub:open:<id> until the owner marks it added or declined on /admin, then
// sub:done:<id> for a year. Nothing here publishes an event.
// ── weekly events email sign-ups (2026-12-11) ───────────────────────────────
// The calendar's "Get events by email" form. One KV key per address,
// nl:<sha256(lowercased address)>; the address, regions and dates live in the
// key's metadata so the admin export is one list() call, not one read each.
// Never committed, never in the backups (docs/DEPLOY.md §14). The owner
// exports the list on newsletter.html and imports it into the newsletter
// software, which sends the email and handles its own unsubscribes.
async function rateLimited(env, request, prefix, max) {
  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  const rl = `rl:${prefix}:${(await sha256(`${ip}|${new Date().toISOString().slice(0, 13)}`)).slice(0, 24)}`;
  const n = Number(await env.REPORTS.get(rl)) || 0;
  if (n >= max) return true;
  await env.REPORTS.put(rl, String(n + 1), { expirationTtl: 3600 });
  return false;
}

async function subscribe(request, env) {
  if (!env.REPORTS) return json({ error: "Sign-ups aren't switched on yet. Please try again soon." }, 503);
  const p = await body(request);
  if (p.website || !(Number(p.elapsed_ms) >= 2000)) return json({ ok: true });   // bots: store nothing
  const email = String(p.email || "").trim();
  if (!EMAIL_RE.test(email)) throw httpError("Please check your email address.", 400);
  const regions = [...new Set((Array.isArray(p.regions) ? p.regions : []).map(String)
    .filter((r) => /^[a-z][a-z-]{1,30}$/.test(r)))].slice(0, 12);
  if (!regions.length) throw httpError("Please pick at least one area.", 400);
  if (await rateLimited(env, request, "nl", SUBSCRIBES_PER_HOUR)) {
    throw httpError("That's a lot of sign-ups from here. Please try again in an hour.", 429);
  }
  const key = `nl:${await sha256(email.toLowerCase())}`;
  const old = await env.REPORTS.getWithMetadata(key);
  const now = new Date().toISOString();
  const meta = { e: email.slice(0, 254), r: regions, at: (old.metadata && old.metadata.at) || now, up: now };
  await env.REPORTS.put(key, "1", { metadata: meta });
  return json({ ok: true, updated: !!old.metadata });
}

async function unsubscribe(request, env) {
  if (!env.REPORTS) return json({ ok: true });
  const p = await body(request);
  const email = String(p.email || "").trim().toLowerCase();
  if (!EMAIL_RE.test(email)) throw httpError("Please check your email address.", 400);
  if (await rateLimited(env, request, "nl", SUBSCRIBES_PER_HOUR)) {
    throw httpError("Please try again in an hour.", 429);
  }
  // the same answer whether or not the address was on the list
  await env.REPORTS.delete(`nl:${await sha256(email)}`);
  return json({ ok: true });
}

async function listSubscribers(env) {
  if (!env.REPORTS) return { configured: false, items: [] };
  const items = [];
  let cursor;
  do {
    const page = await env.REPORTS.list({ prefix: "nl:", cursor });
    for (const k of page.keys) {
      const m = k.metadata || {};
      if (m.e) items.push({ email: m.e, regions: m.r || [], signed_up: m.at || "", updated: m.up || "" });
    }
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor);
  items.sort((a, b) => a.signed_up.localeCompare(b.signed_up));
  return { configured: true, items };
}

async function removeSubscribers(env, p) {
  if (!env.REPORTS) return { removed: 0 };
  const emails = (Array.isArray(p.emails) ? p.emails : []).map((e) => String(e).trim().toLowerCase())
    .filter((e) => EMAIL_RE.test(e)).slice(0, 1000);
  for (const e of emails) await env.REPORTS.delete(`nl:${await sha256(e)}`);
  return { removed: emails.length };
}

async function submitEvent(request, env) {
  if (!env.REPORTS) return json({ error: "Submissions aren't switched on yet. Please try again soon." }, 503);
  const p = await body(request);
  if (p.website || !(Number(p.elapsed_ms) >= 4000)) return json({ ok: true });
  const title = clip(p.title, 200), city = clip(p.city, 80), description = clipNote(p.description, 2000);
  const date = clip(p.date, 10), endDate = clip(p.end_date, 10);
  if (!title) throw httpError("Please give the event's name.", 400);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw httpError("Please give the event's date.", 400);
  // a day of slack: the Worker runs in UTC, which is tomorrow by Central evening
  const today = new Date(Date.now() - 86400 * 1000).toISOString().slice(0, 10);
  const limit = new Date(Date.now() + 2 * 365 * 86400 * 1000).toISOString().slice(0, 10);
  if (date < today || date > limit) throw httpError("The date should be today or later (within two years).", 400);
  if (endDate && (!/^\d{4}-\d{2}-\d{2}$/.test(endDate) || endDate < date)) throw httpError("The end date should be on or after the start date.", 400);
  if (!city) throw httpError("Please say which town it's in.", 400);
  if (description.length < 10) throw httpError("Please add a short description.", 400);
  const time = (v) => (/^\d{2}:\d{2}$/.test(String(v || "")) ? String(v) : "");
  const link = clip(p.url, 300);
  if (link && !/^https?:\/\//i.test(link)) throw httpError("The link should start with http:// or https://", 400);
  const contact = clip(p.contact, 120);
  if (contact && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(contact)) throw httpError("That email address doesn't look right.", 400);

  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  const rl = `rl:sub:${(await sha256(`${ip}|${new Date().toISOString().slice(0, 13)}`)).slice(0, 24)}`;
  const n = Number(await env.REPORTS.get(rl)) || 0;
  if (n >= SUBMITS_PER_HOUR) throw httpError("Thanks! That's a lot of events from here, though. Please try again in an hour.", 429);
  await env.REPORTS.put(rl, String(n + 1), { expirationTtl: 3600 });

  const at = new Date().toISOString();
  const id = `${at.replace(/[-:.TZ]/g, "").slice(0, 14)}-${crypto.randomUUID().slice(0, 8)}`;
  const allDay = !!p.all_day || !time(p.start);
  const rec = {
    id, at, title, date, end_date: endDate && endDate !== date ? endDate : "",
    start: allDay ? "" : time(p.start), end: allDay ? "" : time(p.end), all_day: allDay,
    venue: clip(p.venue, 150), city, state: ["MN", "WI", "MI"].includes(p.state) ? p.state : "Other",
    url: link, description, category: EVENT_CATEGORIES.has(p.category) ? p.category : "",
    role: SUBMIT_ROLES.has(p.role) ? p.role : "", name: clip(p.name, 80), contact,
  };
  await env.REPORTS.put(`sub:open:${id}`, JSON.stringify(rec), { metadata: { date, title: title.slice(0, 60) } });
  return json({ ok: true });
}

async function listSubmissions(env) {
  if (!env.REPORTS) return { configured: false, open: [], done: [] };
  const [open, done] = await Promise.all([kvJsonByPrefix(env, "sub:open:", 400), kvJsonByPrefix(env, "sub:done:", 200)]);
  return { configured: true, open, done };
}

async function resolveSubmissions(env, payload) {
  if (!env.REPORTS) throw httpError("the REPORTS KV namespace isn't bound yet (docs/DEPLOY.md §11)", 503);
  const items = Array.isArray(payload.items) ? payload.items.slice(0, 400) : [];
  const now = new Date().toISOString();
  let count = 0;
  for (const it of items) {
    if (!["added", "declined"].includes(it?.decision)) throw httpError(`bad decision: ${it?.decision}`, 400);
    const id = String(it.id);
    const rec = await env.REPORTS.get(`sub:open:${id}`, "json");
    if (!rec) continue;
    await env.REPORTS.put(`sub:done:${id}`, JSON.stringify({ ...rec, decision: it.decision, resolved_at: now }),
                          { expirationTtl: SUBMIT_DONE_TTL });
    await env.REPORTS.delete(`sub:open:${id}`);
    count++;
  }
  return { ok: true, count };
}

// ── emailed press releases (2026-12-11) ──────────────────────────────────────
// Organizers email an event or a press release; it joins the same KV inbox as
// "Don't see your event?" (sub:open:<id>, kind "email") and shows on /admin →
// Submitted events. Two ways in, both free:
//   1. Cloudflare Email Routing → this Worker's `email` handler (needs a
//      domain on Cloudflare; docs/DEPLOY.md §13).
//   2. A Gmail inbox + scripts/gmail_forwarder.gs (Apps Script), which posts
//      each new message to POST /api/inbound with X-Inbound-Key = the
//      INBOUND_SECRET Worker secret.
// The daily scrape reads the inbox through GET /api/inbox/feed (an
// in-progress Actions run, like the relay) and its `inbox` source turns each
// message into review-queue candidates. Nothing publishes until the owner
// approves it in the review queue (sources.yaml: community-inbox is
// tier potential). Senders' addresses stay in KV and never reach the repo.
const EMAILS_PER_SENDER_DAY = 10;
const EMAIL_TEXT_MAX = 20000;

async function storeEmail(env, m) {
  if (!env.REPORTS) throw httpError("the REPORTS KV namespace isn't bound", 503);
  const from = clip(m.from, 200).toLowerCase();
  const subject = clip(m.subject, 300) || "(no subject)";
  let text = clipNote(m.text, EMAIL_TEXT_MAX);
  if (text.length < 20 && m.html) text = clipNote(htmlToText(m.html), EMAIL_TEXT_MAX);
  if (!from || text.length < 20) return { ok: false, reason: "empty" };
  const day = new Date().toISOString().slice(0, 10);
  const rl = `rl:mail:${(await sha256(`${from}|${day}`)).slice(0, 24)}`;
  const n = Number(await env.REPORTS.get(rl)) || 0;
  if (n >= EMAILS_PER_SENDER_DAY) return { ok: false, reason: "rate" };
  await env.REPORTS.put(rl, String(n + 1), { expirationTtl: 86400 });
  const at = new Date().toISOString();
  const id = `${at.replace(/[-:.TZ]/g, "").slice(0, 14)}-${crypto.randomUUID().slice(0, 8)}`;
  const rec = {
    id, at, kind: "email", title: subject, subject, from, text,
    sent: clip(m.date, 60), attachments: (m.attachments || []).slice(0, 10).map((a) => clip(a, 120)),
    // the form's fields, so /admin can show it like a submission
    date: "", city: "", description: text.slice(0, 2000), contact: from,
  };
  await env.REPORTS.put(`sub:open:${id}`, JSON.stringify(rec), { metadata: { date: "", title: subject.slice(0, 60) } });
  return { ok: true, id };
}

async function inboundEmail(request, env) {
  const key = request.headers.get("X-Inbound-Key") || "";
  if (!env.INBOUND_SECRET || key.length < 16) return json({ error: "inbound: not configured" }, 401);
  const [a, b] = await Promise.all([sha256(key), sha256(env.INBOUND_SECRET)]);
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  if (diff) return json({ error: "inbound: wrong key" }, 401);
  const p = await body(request);
  const items = Array.isArray(p.messages) ? p.messages.slice(0, 50) : [p];
  const out = [];
  for (const m of items) out.push(await storeEmail(env, m));
  return json({ ok: true, results: out });
}

// Cloudflare Email Routing hands us the raw message (RFC 822).
async function receiveEmail(message, env) {
  const raw = await new Response(message.raw).arrayBuffer();
  const parsed = parseMime(new TextDecoder("latin1").decode(raw));
  const res = await storeEmail(env, {
    from: message.from, subject: decodeWords(message.headers.get("subject") || ""),
    date: message.headers.get("date") || "", text: parsed.text, html: parsed.html,
    attachments: parsed.attachments,
  });
  if (!res.ok && res.reason === "rate") message.setReject("Too many messages today; please try tomorrow.");
}

// A small MIME reader: enough for text/plain or text/html bodies, nested
// multiparts, base64 and quoted-printable, and RFC 2047 headers.
function parseMime(src) {
  const out = { text: "", html: "", attachments: [] };
  walk(src);
  return out;
  function walk(part) {
    const cut = part.search(/\r?\n\r?\n/);
    const head = cut < 0 ? part : part.slice(0, cut);
    const bodyText = cut < 0 ? "" : part.slice(cut).replace(/^\r?\n\r?\n/, "");
    const headers = {};
    for (const line of head.replace(/\r?\n[ \t]+/g, " ").split(/\r?\n/)) {
      const i = line.indexOf(":");
      if (i > 0) headers[line.slice(0, i).trim().toLowerCase()] = line.slice(i + 1).trim();
    }
    const ctype = (headers["content-type"] || "text/plain").toLowerCase();
    const disp = (headers["content-disposition"] || "").toLowerCase();
    const boundary = /boundary="?([^";]+)"?/i.exec(headers["content-type"] || "");
    if (ctype.startsWith("multipart/") && boundary) {
      const parts = bodyText.split("--" + boundary[1]);
      for (const p of parts.slice(1)) {
        if (p.startsWith("--")) break;
        walk(p.replace(/^\r?\n/, ""));
      }
      return;
    }
    const name = /filename\*?="?([^";]+)"?/i.exec(headers["content-disposition"] || "")
      || /name="?([^";]+)"?/i.exec(headers["content-type"] || "");
    if (disp.startsWith("attachment") || (!ctype.startsWith("text/") && name)) {
      out.attachments.push(decodeWords(name ? name[1] : ctype));
      return;
    }
    const charset = (/charset="?([^";]+)"?/i.exec(ctype) || [, "utf-8"])[1];
    const enc = (headers["content-transfer-encoding"] || "").toLowerCase();
    let bytes;
    if (enc === "base64") {
      try { bytes = Uint8Array.from(atob(bodyText.replace(/\s+/g, "")), (c) => c.charCodeAt(0)); }
      catch { bytes = latin1Bytes(bodyText); }
    } else if (enc === "quoted-printable") {
      bytes = latin1Bytes(bodyText.replace(/=\r?\n/g, "").replace(/=([0-9A-F]{2})/gi,
        (_, h) => String.fromCharCode(parseInt(h, 16))));
    } else {
      bytes = latin1Bytes(bodyText);
    }
    let text;
    try { text = new TextDecoder(charset).decode(bytes); } catch { text = new TextDecoder("utf-8").decode(bytes); }
    if (ctype.startsWith("text/html")) { if (!out.html) out.html = text; }
    else if (ctype.startsWith("text/plain")) { if (!out.text) out.text = text; }
  }
}

function latin1Bytes(s) {
  return Uint8Array.from(s, (c) => c.charCodeAt(0) & 0xff);
}

function decodeWords(s) {
  return String(s || "").replace(/=\?([^?]+)\?([BQ])\?([^?]*)\?=/gi, (_, cs, mode, data) => {
    let bytes;
    if (mode.toUpperCase() === "B") {
      try { bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0)); } catch { return data; }
    } else {
      bytes = latin1Bytes(data.replace(/_/g, " ").replace(/=([0-9A-F]{2})/gi, (_, h) => String.fromCharCode(parseInt(h, 16))));
    }
    try { return new TextDecoder(cs).decode(bytes); } catch { return data; }
  });
}

function htmlToText(html) {
  return String(html || "")
    .replace(/<(script|style)[\s\S]*?<\/\1>/gi, " ")
    .replace(/<br\s*\/?>|<\/(p|div|li|h[1-6]|tr)>/gi, "\n")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"').replace(/&#39;|&rsquo;/g, "'")
    .replace(/[ \t]+/g, " ").replace(/\n\s*\n+/g, "\n\n").trim();
}

// The scrape's view of the inbox: open items and ones the owner marked added,
// never declined ones, and never names or email addresses.
async function inboxFeed(request, env) {
  const ok = env.RELAY_DEV === "1"
    || await verifyRun(env, request.headers.get("X-Relay-Run"), request.headers.get("X-Relay-Token"));
  if (!ok) return json({ error: "inbox: not an in-progress run of this repo" }, 401);
  if (!env.REPORTS) return json({ items: [] });
  const [open, done] = await Promise.all([kvJsonByPrefix(env, "sub:open:", 1000), kvJsonByPrefix(env, "sub:done:", 1000)]);
  const scrub = (t) => String(t || "").replace(/[^\s@<>()]+@[^\s@<>()]+\.[a-z]{2,}/gi, "[email]");
  const items = [...open, ...done.filter((r) => r.decision === "added")].map((r) => (r.kind === "email"
    ? { id: r.id, kind: "email", at: r.at, sent: r.sent, subject: scrub(r.subject), text: scrub(r.text) }
    : { id: r.id, kind: "form", at: r.at, title: r.title, date: r.date, end_date: r.end_date,
        start: r.start, end: r.end, all_day: r.all_day, venue: r.venue, city: r.city, state: r.state,
        url: r.url, description: scrub(r.description), category: r.category }));
  return json({ items });
}

// ── "Add to calendar" .ics (2026-12-10) ──────────────────────────────────────
// Event times are Central wall time ("2026-12-09T10:00:00", Rule 10), so they
// go out as local times with TZID=America/Chicago; the VTIMEZONE block holds
// the US rules (since 2007) so every client reads them the same way.
const ICS_TZ = [
  "BEGIN:VTIMEZONE", "TZID:America/Chicago",
  "BEGIN:DAYLIGHT", "TZOFFSETFROM:-0600", "TZOFFSETTO:-0500", "TZNAME:CDT",
  "DTSTART:20070311T020000", "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU", "END:DAYLIGHT",
  "BEGIN:STANDARD", "TZOFFSETFROM:-0500", "TZOFFSETTO:-0600", "TZNAME:CST",
  "DTSTART:20071104T020000", "RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU", "END:STANDARD",
  "END:VTIMEZONE",
];
const icsText = (v) => String(v ?? "").replace(/\r\n?/g, "\n").replace(/\\/g, "\\\\")
  .replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\n/g, "\\n");
// RFC 5545: lines over 75 octets continue on the next line after a space
function icsFold(line) {
  const enc = new TextEncoder();
  let out = "", cur = "", bytes = 0;
  for (const ch of line) {
    const n = enc.encode(ch).length;
    if (bytes + n > 74) { out += cur + "\r\n "; cur = ""; bytes = 1; }
    cur += ch; bytes += n;
  }
  return out + cur;
}
const icsDate = (s) => s.slice(0, 10).replace(/-/g, "");
const icsLocal = (s) => s.slice(0, 19).replace(/[-:]/g, "");
function addDaysIso(day, n) {
  const d = new Date(`${day}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
function addHourLocal(s) {
  const d = new Date(`${s.slice(0, 19)}Z`);
  d.setUTCHours(d.getUTCHours() + 1);
  return d.toISOString().slice(0, 19);
}

async function icsFile(env, url) {
  const ev = await findEvent(env, url, url.searchParams.get("event"));
  if (!ev || !ev.start) {
    return new Response("This event is no longer on the Northland Events calendar.", {
      status: 404, headers: { "Content-Type": "text/plain; charset=utf-8", "X-Robots-Tag": "noindex" } });
  }
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Northland Events//Calendar//EN",
                 "CALSCALE:GREGORIAN", "METHOD:PUBLISH"];
  if (ev.all_day) {
    // an iCal all-day end is the next day; sources give either that or 23:59:59 / the same day
    let last = (ev.end || ev.start).slice(0, 10);
    if (ev.end && last > ev.start.slice(0, 10) && ev.end.slice(11, 19) === "00:00:00") last = addDaysIso(last, -1);
    if (last < ev.start.slice(0, 10)) last = ev.start.slice(0, 10);
    lines.push("BEGIN:VEVENT", `DTSTART;VALUE=DATE:${icsDate(ev.start)}`, `DTEND;VALUE=DATE:${icsDate(addDaysIso(last, 1))}`);
  } else {
    const end = ev.end && ev.end > ev.start ? ev.end : addHourLocal(ev.start);   // no end listed: an hour
    lines.splice(5, 0, ...ICS_TZ);
    lines.push("BEGIN:VEVENT", `DTSTART;TZID=America/Chicago:${icsLocal(ev.start)}`,
               `DTEND;TZID=America/Chicago:${icsLocal(end)}`);
  }
  const place = ev.address || [ev.venue, [ev.city || ev.area, ev.state].filter(Boolean).join(", ")]
    .filter(Boolean).join(", ");
  const details = [ev.times && ev.times.length > 1 ? `Times: ${ev.times.join(" · ")}` : "",
                   ev.description || "", ev.url || ""].filter(Boolean).join("\n\n");
  lines.push(`UID:${ev.fingerprint}@northland-events`,
             `DTSTAMP:${new Date().toISOString().replace(/[-:]/g, "").slice(0, 15)}Z`,
             `SUMMARY:${icsText(ev.title)}`);
  if (place) lines.push(`LOCATION:${icsText(place)}`);
  if (details) lines.push(`DESCRIPTION:${icsText(details)}`);
  if (/^https?:\/\//.test(ev.url || "")) lines.push(`URL:${ev.url}`);
  lines.push("END:VEVENT", "END:VCALENDAR");
  const name = (ev.title || "event").replace(/[^A-Za-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60) || "event";
  return new Response(lines.map(icsFold).join("\r\n") + "\r\n", {
    headers: { "Content-Type": "text/calendar; charset=utf-8",
               "Content-Disposition": `attachment; filename="${name}.ics"`,
               "Cache-Control": "public, max-age=3600", "X-Robots-Tag": "noindex" },
  });
}

// ── helpers ──────────────────────────────────────────────────────────────────
async function body(request) {
  try { return await request.json(); } catch { throw httpError("expected a JSON body", 400); }
}

function httpError(message, status) {
  const e = new Error(message);
  e.status = status;
  return e;
}

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store",
               "X-Robots-Tag": "noindex" },
  });
}
