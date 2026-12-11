// Staff area (owner decision 2026-12-11): the private tools live behind one
// "Staff login" on the calendar itself, so they work inside the embedded
// site (Google Sites now, PBS North later) and not only at workers.dev.
//
//   admin.html      Review & sources (the login screen too)
//   recurring.html  Annual events & trends
//   tabling.html    PBS North tabling list
//   newsletter.html Newsletter builder (sign-up list: admin only, checked by the Worker)
//
// Two roles, chosen by which password is typed on admin.html:
//   admin  the ADMIN_PASSWORD Worker secret (checked by POST /api/login):
//          every page.
//   team   the PBS North tabling team's passphrase (TEAM_HASH below, same
//          value as TABLING_PASS_HASH in worker/index.js): Tabling and Newsletter.
// Both stay in sessionStorage for this browser tab. The data files are public
// (the repo is public), so this keeps the tools out of casual view; the admin
// API itself is checked on the server.
(function (root) {
  "use strict";
  const ADMIN = "nl-admin", TEAM = "nl-tabling";
  // sha256 of the tabling team's passphrase; keep in step with TABLING_PASS_HASH (worker)
  const TEAM_HASH = "c4983dfac6aae24d8937bb1005e8be60ac4c8878b428989a8f46365cc3e0b5f3";
  const PAGES = [
    { id: "admin", href: "admin.html", label: "Review & sources", roles: ["admin"] },
    { id: "recurring", href: "recurring.html", label: "Annual events & trends", roles: ["admin"] },
    { id: "tabling", href: "tabling.html", label: "Tabling", roles: ["admin", "team"] },
    { id: "newsletter", href: "newsletter.html", label: "Newsletter", roles: ["admin", "team"] },
  ];

  const get = (k) => { try { return sessionStorage.getItem(k) || ""; } catch { return ""; } };
  const set = (k, v) => { try { sessionStorage.setItem(k, v); } catch {} };
  const del = (k) => { try { sessionStorage.removeItem(k); } catch {} };

  async function sha256(s) {
    const b = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
    return [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");
  }
  async function adminOk(key) {
    if (!key) return false;
    try {
      const r = await fetch("/api/login", { method: "POST", body: "{}",
        headers: { "X-Admin-Key": key, "Content-Type": "application/json" } });
      return r.ok;
    } catch { return false; }
  }

  // "admin", "team" or "" for this browser tab
  async function role() {
    if (await adminOk(get(ADMIN))) return "admin";
    const t = get(TEAM);
    if (t && (await sha256(t)) === TEAM_HASH) return "team";
    return "";
  }

  // the password typed on the login screen -> "admin", "team" or ""
  async function login(pass) {
    if (await adminOk(pass)) { set(ADMIN, pass); return "admin"; }
    if (pass && (await sha256(pass)) === TEAM_HASH) { set(TEAM, pass); return "team"; }
    return "";
  }

  function logout() { del(ADMIN); del(TEAM); location.href = "index.html"; }

  // the key a page sends with its requests: the admin password, or the team's
  function key(r) { return r === "admin" ? get(ADMIN) : get(TEAM); }

  // Resolve with the role when it may see `page`; otherwise go to the login
  // screen, which comes back here afterwards.
  async function require(page) {
    const r = await role();
    const p = PAGES.find((x) => x.href === page);
    if (r && p && p.roles.includes(r)) return r;
    location.replace("admin.html?next=" + encodeURIComponent(page));
    return new Promise(() => {});
  }

  // where to go after logging in: ?next=..., if that role may see it. A page
  // this role can't open keeps the login screen up (to log in as admin).
  function after(r) {
    const next = new URLSearchParams(location.search).get("next") || "";
    if (next) {
      const p = PAGES.find((x) => x.href === next && x.roles.includes(r));
      return p && p.href !== "admin.html" ? p.href : "";
    }
    return r === "team" ? "tabling.html" : "";
  }

  const STYLE = `
  .staffnav{display:flex;flex-wrap:wrap;align-items:center;gap:4px 6px;margin:0 0 18px;padding:8px 12px;
    background:var(--band);color:var(--band-ink);border-radius:8px;font:600 14px/1.3 var(--font)}
  .staffnav .who{color:var(--band-muted);font-weight:500;margin-right:6px}
  .staffnav a,.staffnav button{color:var(--band-ink);text-decoration:none;background:none;border:0;
    font:inherit;padding:6px 10px;border-radius:6px;cursor:pointer}
  .staffnav a:hover,.staffnav button:hover{background:#ffffff22}
  .staffnav a[aria-current="page"]{background:var(--band-ink);color:var(--band)}
  .staffnav .sp{flex:1}
  .staffnav a:focus-visible,.staffnav button:focus-visible{outline:3px solid var(--focus);outline-offset:1px}`;

  // the staff menu at the top of the page
  function nav(active, r) {
    if (document.querySelector(".staffnav")) return;
    const st = document.createElement("style");
    st.textContent = STYLE;
    document.head.appendChild(st);
    const n = document.createElement("nav");
    n.className = "staffnav";
    n.setAttribute("aria-label", "Staff pages");
    const links = PAGES.filter((p) => p.roles.includes(r)).map((p) =>
      `<a href="${p.href}"${p.id === active ? ' aria-current="page"' : ""}>${p.label}</a>`).join("");
    const framed = (() => { try { return window.self !== window.top; } catch { return true; } })();
    n.innerHTML = `<span class="who">${r === "admin" ? "Staff" : "Tabling team"}</span>${links}<span class="sp"></span>`
      + (framed ? `<a href="${location.pathname.split("/").pop() || "admin.html"}" target="_blank" title="Opens the full page; you'll log in again there">Open in a new tab ↗</a>` : "")
      + `<a href="index.html">Back to calendar</a><button type="button">Log out</button>`;
    n.querySelector("button").onclick = logout;
    const host = document.querySelector(".wrap") || document.body;
    host.insertBefore(n, host.firstChild);
  }

  root.Staff = { role, login, logout, key, require, after, nav, TEAM_HASH };
})(window);
