// Pages for search engines and sharing (2026-12-11). The calendar itself is a
// JavaScript app inside a Google Sites frame, which search engines can't see.
//
//   GET /event/<fingerprint>[/<slug>]  one event as a plain HTML page, with
//        schema.org Event JSON-LD (Google's event results) and Open Graph tags
//        (link previews). Read from the event's shard (findEvent); a wrong or
//        missing slug redirects (301) to the canonical one; a past or unknown
//        event is a 404 page pointing to the calendar.
//   GET /sitemap.xml   built from data/sitemap.txt (scraper/seo.py) with this
//        request's origin, so a move to another domain needs no change.
//   GET /robots.txt    allow all but the API and staff pages; names the sitemap.
// Town pages (/events/<town>) are static files written by scraper/seo.py.
// Times are Central wall time (Rule 10); JSON-LD gets the explicit offset.

export function slug(text, limit = 60) {   // same rule as scraper/seo.py `slug`
  const s = String(text || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return s.slice(0, limit).replace(/-+$/, "") || "event";
}

// prefixes: Cloudflare serves admin.html as /admin too, and a prefix covers both
const STAFF = ["/admin", "/review", "/tabling", "/recurring", "/newsletter"];
const STATES = { MN: "Minnesota", WI: "Wisconsin", MI: "Michigan" };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function parts(iso) {          // "2027-01-16T13:00:00" -> numbers, no time zone
  const m = /^(\d{4})-(\d\d)-(\d\d)(?:T(\d\d):(\d\d))?/.exec(iso || "");
  return m ? { y: +m[1], mo: +m[2], d: +m[3], h: m[4] ? +m[4] : null, mi: m[5] ? +m[5] : 0 } : null;
}

// Chicago's UTC offset at a Central wall time: "-06:00" or "-05:00"
export function ctOffset(iso) {
  const p = parts(iso);
  if (!p) return "-06:00";
  const wall = Date.UTC(p.y, p.mo - 1, p.d, p.h ?? 12, p.mi);
  for (const off of [-5, -6]) {
    const f = new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", hour: "numeric",
      hourCycle: "h23", day: "numeric" }).formatToParts(new Date(wall - off * 3600000));
    const h = +f.find((x) => x.type === "hour").value, d = +f.find((x) => x.type === "day").value;
    if (h === (p.h ?? 12) && d === p.d) return `${off < 0 ? "-" : "+"}0${Math.abs(off)}:00`;
  }
  return "-06:00";
}

function longDate(iso) {
  const p = parts(iso);
  return new Intl.DateTimeFormat("en-US", { timeZone: "UTC", weekday: "long", month: "long",
    day: "numeric", year: "numeric" }).format(new Date(Date.UTC(p.y, p.mo - 1, p.d)));
}

function clock(iso) {
  const p = parts(iso);
  if (!p || p.h === null) return "";
  const h12 = p.h % 12 || 12;
  return `${h12}${p.mi ? ":" + String(p.mi).padStart(2, "0") : ""} ${p.h < 12 ? "AM" : "PM"}`;
}

export function whenText(ev) {
  const start = ev.start || "";
  const endDay = (ev.end || "").slice(0, 10);
  let s = longDate(start);
  if (endDay && endDay > start.slice(0, 10)) s += ` – ${longDate(ev.end)}`;
  if (!ev.all_day && parts(start)?.h !== null) {
    if (ev.times && ev.times.length > 1) s += ` · ${ev.times.join(" · ")}`;
    else {
      s += ` · ${clock(start)}`;
      if (ev.end && endDay === start.slice(0, 10) && ev.end > start) s += ` – ${clock(ev.end)}`;
    }
  }
  return s;
}

export function eventJsonLd(ev, pageUrl) {
  const timed = !ev.all_day && parts(ev.start)?.h !== null;
  const stamp = (iso) => timed ? `${iso.slice(0, 19)}${ctOffset(iso)}` : iso.slice(0, 10);
  const addr = { "@type": "PostalAddress", addressCountry: "US" };
  if (ev.city || ev.area) addr.addressLocality = ev.city || ev.area;
  if (ev.state) addr.addressRegion = ev.state;
  if (ev.address) addr.streetAddress = ev.address.split(",")[0].trim();
  const ld = {
    "@context": "https://schema.org", "@type": "Event", name: ev.title,
    startDate: stamp(ev.start), eventStatus: "https://schema.org/EventScheduled",
    eventAttendanceMode: "https://schema.org/OfflineEventAttendanceMode",
    location: { "@type": "Place", name: ev.venue || ev.city || ev.area || "", address: addr },
    url: pageUrl,
  };
  if (ev.end && ev.end > ev.start) ld.endDate = stamp(ev.end);
  if (ev.description) ld.description = ev.description.slice(0, 500);
  if (/^https:\/\//.test(ev.image || "")) ld.image = [ev.image];
  if (/^free\b/i.test(ev.price || "")) {
    ld.isAccessibleForFree = true;
    ld.offers = { "@type": "Offer", price: "0", priceCurrency: "USD", url: ev.url || pageUrl,
                  availability: "https://schema.org/InStock" };
  }
  return ld;
}

function shell({ title, description, canonical, image, body, jsonld, status = 200, noindex = false }) {
  const meta = [
    `<meta name="description" content="${esc(description)}">`,
    canonical ? `<link rel="canonical" href="${esc(canonical)}">` : "",
    `<meta property="og:type" content="website"><meta property="og:title" content="${esc(title)}">`,
    `<meta property="og:description" content="${esc(description)}">`,
    canonical ? `<meta property="og:url" content="${esc(canonical)}">` : "",
    image ? `<meta property="og:image" content="${esc(image)}"><meta name="twitter:card" content="summary_large_image">` : "",
    noindex ? `<meta name="robots" content="noindex">` : "",
    // "</" can't close the script early: JSON-LD is escaped for HTML
    jsonld ? `<script type="application/ld+json">${JSON.stringify(jsonld).replace(/</g, "\\u003c")}</script>` : "",
  ].filter(Boolean).join("\n");
  const html = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(title)}</title>
${meta}
<link rel="stylesheet" href="/theme.css">
<style>
  body { margin: 0; font-family: var(--font); background: var(--bg); color: var(--ink); }
  main { max-width: 720px; margin: 0 auto; padding: 20px 16px 40px; }
  .card { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 20px 22px; }
  h1 { font-size: 1.6rem; margin: .1em 0 .4em; line-height: 1.2; }
  .when { font-weight: 600; } .where, .crumbs, .meta { color: var(--muted); }
  .crumbs { font-size: .9rem; margin-bottom: 10px; }
  img.hero { width: 100%; max-height: 360px; object-fit: cover; border-radius: 8px; margin: 12px 0; }
  .desc { white-space: pre-line; line-height: 1.5; }
  .notice { background: var(--warn-bg); color: var(--warn); border-radius: 8px; padding: 10px 12px; }
  .actions a { display: inline-block; margin: 8px 12px 0 0; }
  a { color: var(--accent); }
</style>
</head>
<body><main>
${body}
</main></body>
</html>`;
  return new Response(html, { status, headers: {
    "Content-Type": "text/html; charset=utf-8", "Cache-Control": "public, max-age=900",
    ...(noindex ? { "X-Robots-Tag": "noindex" } : {}) } });
}

async function eventPage(env, url, findEvent) {
  const [, , fp = "", given = ""] = url.pathname.split("/");
  const ev = await findEvent(env, url, fp);
  if (!ev || !ev.start) {
    return shell({ title: "Event not found | Northland Events", status: 404, noindex: true,
      description: "This event is no longer on the Northland Events calendar.",
      body: `<div class="card"><h1>This event has passed or is no longer listed</h1>
<p><a href="/">Open the calendar</a> or <a href="/events/">browse events by town</a>.</p></div>` });
  }
  const want = slug(ev.title);
  if (given !== want) return Response.redirect(`${url.origin}/event/${ev.fingerprint}/${want}`, 301);
  const canonical = `${url.origin}/event/${ev.fingerprint}/${want}`;
  const town = ev.city || ev.area || "";
  const placeLine = [ev.venue, ev.address && !(ev.venue || "").includes(ev.address) ? ev.address : "",
                     !(ev.address || ev.venue || "").includes(town) ? [town, ev.state].filter(Boolean).join(", ") : ""]
    .filter(Boolean).join(" · ");
  const when = whenText(ev);
  const desc = `${when}${town ? ` in ${town}, ${STATES[ev.state] || ev.state || ""}` : ""}. ${ev.description || ""}`
    .replace(/\s+/g, " ").trim().slice(0, 160);
  const img = /^https:\/\//.test(ev.image || "") ? ev.image : "";
  const sources = (ev.sources || []).filter((s) => s && s.name).map((s) =>
    /^https?:\/\//.test(s.url || "") ? `<a href="${esc(s.url)}" rel="nofollow">${esc(s.name)}</a>` : esc(s.name));
  const areaLink = ev.area ? `<a href="/events/${slug(ev.area)}">More events in ${esc(ev.area)}</a>` : "";
  const body = `<p class="crumbs"><a href="/">Northland Events calendar</a>${ev.area ? ` › <a href="/events/${slug(ev.area)}">${esc(ev.area)}</a>` : ""}</p>
<article class="card">
<h1>${esc(ev.title)}</h1>
${ev.vanished ? `<p class="notice">No longer listed. ${esc((ev.sources || []).map((s) => s && s.name).filter(Boolean).join(", ") || "Its source")} stopped listing this event${ev.last_listed ? ` after ${esc(longDate(ev.last_listed))}` : ""}. It may be cancelled, moved or full. Check with the organizer before you go.</p>` : ""}
<p class="when">${esc(when)}</p>
${placeLine ? `<p class="where">${esc(placeLine)}</p>` : ""}
${ev.price ? `<p class="meta">${esc(ev.price)}</p>` : ""}
${img ? `<img class="hero" src="${esc(img)}" alt="" loading="lazy">` : ""}
${ev.description ? `<p class="desc">${esc(ev.description)}</p>` : ""}
<p class="actions">
${/^https?:\/\//.test(ev.url || "") ? `<a href="${esc(ev.url)}" rel="nofollow">Details from the organizer</a>` : ""}
<a href="/api/ics?event=${esc(ev.fingerprint)}" rel="nofollow">Add to your calendar (.ics)</a>
${areaLink}
<a href="/">Full calendar</a>
</p>
${sources.length ? `<p class="meta">Listed by ${sources.join(", ")}. Check with the organizer before you go.</p>` : ""}
</article>`;
  return shell({ title: `${ev.title} – ${longDate(ev.start)}${town ? `, ${town}` : ""} | Northland Events`,
                 description: desc, canonical, image: img, body,
                 // a listing its source removed isn't offered to search engines
                 jsonld: ev.vanished ? null : eventJsonLd(ev, canonical), noindex: !!ev.vanished });
}

async function sitemap(env, url) {
  const res = await env.ASSETS.fetch(new Request(new URL("/data/sitemap.txt", url)));
  if (!res.ok) return new Response("sitemap unavailable", { status: 503 });
  const paths = (await res.text()).split("\n").filter((p) => p.startsWith("/"));
  const xml = ['<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ...paths.slice(0, 50000).map((p) => `<url><loc>${esc(url.origin + p)}</loc></url>`),
    "</urlset>"].join("\n");
  return new Response(xml, { headers: { "Content-Type": "application/xml; charset=utf-8",
                                        "Cache-Control": "public, max-age=3600" } });
}

function robots(url) {
  const lines = ["User-agent: *", "Disallow: /api/", ...STAFF.map((p) => `Disallow: ${p}`),
                 "", `Sitemap: ${url.origin}/sitemap.xml`, ""];
  return new Response(lines.join("\n"), { headers: { "Content-Type": "text/plain; charset=utf-8",
                                                     "Cache-Control": "public, max-age=3600" } });
}

// null when the path isn't one of these pages
export async function page(request, env, url, findEvent) {
  if (request.method !== "GET" && request.method !== "HEAD") return null;
  if (/^\/event\/[0-9a-fA-F]{16}(\/[^/]*)?\/?$/.test(url.pathname)) return eventPage(env, url, findEvent);
  if (url.pathname === "/sitemap.xml") return sitemap(env, url);
  if (url.pathname === "/robots.txt") return robots(url);
  return null;
}
