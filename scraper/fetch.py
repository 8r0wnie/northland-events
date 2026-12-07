"""HTTP + optional headless-browser fetching, with per-domain politeness."""
from __future__ import annotations

import base64
import json
import os
import random
import time
import threading
from contextlib import contextmanager
from typing import Optional
from urllib.parse import urlencode, urlparse

import httpx

# Many municipal/WAF-fronted sites 403 anything that doesn't look like a browser.
# We send a real browser UA; the bot's purpose/contact lives on the site's /about
# page and in robots handling below rather than in the UA string.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
# Tried on retry — some WAFs / rate limiters key on the exact UA string, and a
# GitHub Actions IP hammering with one UA gets throttled where a browser doesn't.
_RETRY_UA = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0",
]
RETRIES = 2                      # extra attempts after the first
RETRYABLE = {403, 429, 500, 502, 503, 504}

# Minimum seconds between requests to the same host.
CRAWL_DELAY = 2.0

# A site's own robots.txt `Crawl-delay` (for `User-agent: *`) wins when it is
# longer, capped here (2026-12-06: ~30 source hosts ask for 10 s, three
# Sidearm athletics sites for 30 s). Read once per host per run.
MAX_CRAWL_DELAY = 30.0

_last_hit: dict[str, float] = {}
_robots_delay: dict[str, float] = {}
_lock = threading.Lock()


def _host(url: str) -> str:
    return urlparse(url).netloc.lower()


def parse_crawl_delay(robots_txt: str) -> float | None:
    """The Crawl-delay a robots.txt sets for `User-agent: *`, or None."""
    group: list[str] = []
    in_rules = False
    delay = None
    for line in robots_txt.splitlines():
        line = line.split("#")[0].strip()
        if not line or ":" not in line:
            continue
        key, val = (p.strip() for p in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if in_rules:              # a new group starts after rules
                group, in_rules = [], False
            group.append(val)
        else:
            in_rules = True
            if key == "crawl-delay" and "*" in group:
                try:
                    delay = float(val)
                except ValueError:
                    pass
    return delay


def crawl_delay(url: str) -> float:
    """Seconds to leave between requests to this URL's host."""
    host = _host(url)
    if host not in _robots_delay:
        d = None
        if os.environ.get("NO_ROBOTS_DELAY") != "1":
            try:
                r = httpx.get(f"{urlparse(url).scheme or 'https'}://{host}/robots.txt", timeout=8.0,
                              headers={"User-Agent": USER_AGENT}, follow_redirects=True)
                if r.status_code == 200:
                    d = parse_crawl_delay(r.text)
            except httpx.HTTPError:
                pass
        _robots_delay[host] = min(max(CRAWL_DELAY, d or 0.0), MAX_CRAWL_DELAY)
        if _robots_delay[host] > CRAWL_DELAY:
            print(f"    · {host}: robots.txt Crawl-delay {_robots_delay[host]:g}s")
    return _robots_delay[host]


def _throttle(url: str) -> None:
    host = _host(url)
    delay = crawl_delay(url)
    with _lock:
        wait = delay - (time.monotonic() - _last_hit.get(host, 0.0))
        if wait > 0:
            time.sleep(wait)
        _last_hit[host] = time.monotonic()


_client: Optional[httpx.Client] = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
            follow_redirects=True,
            timeout=httpx.Timeout(20.0),
            http2=True,
        )
    return _client


_client1: Optional[httpx.Client] = None
_h1_hosts: set[str] = set()   # hosts whose HTTP/2 is broken; served over HTTP/1.1


def client1() -> httpx.Client:
    global _client1
    if _client1 is None:
        _client1 = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
            follow_redirects=True,
            timeout=httpx.Timeout(20.0),
            http2=False,
        )
    return _client1


# ── relay for `refresh: relay` sources (owner decision 2026-10-12, Rule 1) ─────
# Some sites refuse GitHub's datacenter IPs. In CI, requests to their hosts go
# through the site's own Cloudflare Worker (/api/relay), one fixed origin, still
# under the per-domain CRAWL_DELAY above. Nothing else is relayed, and outside
# CI (RELAY_URL unset) everything is fetched directly as usual.
RELAY_HOSTS: set[str] = set()     # filled by main.py from sources.yaml


def relay_active(url: str) -> bool:
    return bool(os.environ.get("RELAY_URL")) and _host(url).split(":")[0] in RELAY_HOSTS


_RELAY_DROP = {"host", "content-length", "cookie", "authorization", "connection",
               "accept-encoding", "transfer-encoding", "upgrade", "keep-alive", "te"}


def _relay_payload(method: str, url: str, headers: dict, body: bytes | None) -> dict:
    hdrs = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
    for k, v in headers.items():
        # forward what the page itself sends (e.g. OvationTix's `clientid`), but
        # never credentials or connection-level headers
        if k.lower() not in _RELAY_DROP and not k.lower().startswith(("sec-", "proxy-")):
            hdrs[k] = v
    out = {"url": url, "method": method, "headers": hdrs}
    if body:
        out["body_b64"] = base64.b64encode(body).decode()
    return out


def relay_fetch(payload: dict) -> dict:
    """POST one request to the Worker relay; returns {status, url, headers, body_b64}."""
    r = client().post(os.environ["RELAY_URL"], json=payload, headers={
        "X-Relay-Run": os.environ.get("RELAY_RUN", ""),
        "X-Relay-Token": os.environ.get("RELAY_TOKEN", ""),
    }, timeout=httpx.Timeout(45.0))
    data = r.json()
    if r.status_code != 200 or "status" not in data:
        raise httpx.TransportError(f"relay refused: {data.get('error', r.status_code)}")
    return data


def _relay_request(method: str, url: str, headers: dict, kwargs: dict) -> httpx.Response:
    params, data, js = kwargs.get("params"), kwargs.get("data"), kwargs.get("json")
    full = str(httpx.URL(url, params=params)) if params else url
    hdrs = {"User-Agent": USER_AGENT, **(headers or {})}
    body = None
    if js is not None:
        body = json.dumps(js).encode()
        hdrs.setdefault("Content-Type", "application/json")
    elif isinstance(data, dict):
        body = urlencode(data, doseq=True).encode()
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif isinstance(data, (str, bytes)):
        body = data.encode() if isinstance(data, str) else data
    out = relay_fetch(_relay_payload(method, full, hdrs, body))
    return httpx.Response(out["status"], content=base64.b64decode(out["body_b64"]),
                          headers=out.get("headers") or {},
                          request=httpx.Request(method, out.get("url") or full))


def _request(method: str, url: str, **kwargs) -> Optional[httpx.Response]:
    headers = dict(kwargs.pop("headers", {}) or {})
    last_exc: Optional[Exception] = None
    for attempt in range(RETRIES + 1):
        _throttle(url)
        if attempt:
            time.sleep(min(8.0, 1.5 * (2 ** attempt)) + random.uniform(0, 1.2))
            headers["User-Agent"] = _RETRY_UA[(attempt - 1) % len(_RETRY_UA)]
        try:
            if relay_active(url):
                r = _relay_request(method, url, headers, kwargs)
            else:
                use = client1() if _host(url) in _h1_hosts else client()
                r = use.request(method, url, headers=headers or None, **kwargs)
        except httpx.RemoteProtocolError as exc:
            # some servers tear down HTTP/2 streams (ConnectionTerminated);
            # remember the host and retry it over HTTP/1.1
            _h1_hosts.add(_host(url))
            last_exc = exc
            continue
        except (httpx.TooManyRedirects, httpx.UnsupportedProtocol) as exc:
            last_exc = exc                      # redirect loop / bad scheme — won't change
            break
        except (httpx.TransportError, httpx.InvalidURL) as exc:
            last_exc = exc                      # connection/timeout — worth a retry
            continue
        if r.is_success:
            if attempt:
                print(f"    · recovered {url} on retry {attempt}")
            return r
        last_exc = httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
        if r.status_code not in RETRYABLE:
            break                               # 404/401/... won't change on retry
    print(f"    ! {method} failed {url}: {last_exc}")
    return None


def get(url: str, **kwargs) -> Optional[httpx.Response]:
    return _request("GET", url, **kwargs)


def get_text(url: str, **kwargs) -> Optional[str]:
    r = get(url, **kwargs)
    return r.text if r is not None else None


def post_text(url: str, **kwargs) -> Optional[str]:
    r = _request("POST", url, **kwargs)
    return r.text if r is not None else None


# ── Headless browser (lazy; only spun up when an adapter asks for it) ──────────
_pw = None
_browser = None


def browser():
    """The one shared Chromium for the whole run.

    Playwright's sync API allows a single running instance per process; a
    second `with sync_playwright()` while this one is up raises "using
    Playwright Sync API inside the asyncio loop". So every adapter must use
    this (or `playwright_session()`), never its own sync_playwright()."""
    global _pw, _browser
    if _browser is None:
        from playwright.sync_api import sync_playwright
        _pw = sync_playwright().start()
        _browser = _pw.chromium.launch(headless=True)
    return _browser


def _install_relay_route(page) -> None:
    """In CI, serve a page's requests to `refresh: relay` hosts through the
    Worker relay too (the browser-driven adapters, e.g. OvationTix)."""
    if not (os.environ.get("RELAY_URL") and RELAY_HOSTS):
        return

    def handle(route, request):
        if not relay_active(request.url):
            return route.continue_()
        try:
            _throttle(request.url)
            body = request.post_data_buffer if request.method == "POST" else None
            out = relay_fetch(_relay_payload(request.method, request.url, dict(request.headers), body))
            route.fulfill(status=out["status"], headers=out.get("headers") or {},
                          body=base64.b64decode(out["body_b64"]))
        except Exception as exc:  # noqa: BLE001 - a failed relay is just a failed request
            print(f"    ! relay failed {request.url}: {exc}")
            route.abort()

    page.route("**/*", handle)


class _SharedBrowser:
    """Looks like a launched Browser; close() closes only the pages it opened."""

    def __init__(self):
        self._pages = []

    def new_page(self, **kwargs):
        page = browser().new_page(**kwargs)
        _install_relay_route(page)
        self._pages.append(page)
        return page

    def close(self):
        for page in self._pages:
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass
        self._pages.clear()


class _SharedChromium:
    def launch(self, **_kwargs):
        return _SharedBrowser()


class _SharedPlaywright:
    chromium = _SharedChromium()


@contextmanager
def playwright_session():
    """Drop-in for `with sync_playwright() as p:` in adapters — same
    `p.chromium.launch().new_page()` shape, backed by the shared browser."""
    yield _SharedPlaywright()


def render(url: str, *, wait_selector: str | None = None, timeout: int = 25000) -> Optional[str]:
    """Return fully-rendered HTML for JS-heavy pages."""
    _throttle(url)
    try:
        page = browser().new_page(user_agent=USER_AGENT, locale="en-US")
        _install_relay_route(page)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=timeout)
            if wait_selector:
                try:
                    page.wait_for_selector(wait_selector, timeout=8000)
                except Exception:
                    pass
            page.wait_for_timeout(1500)
            return page.content()
        finally:
            page.close()
    except Exception as exc:  # noqa: BLE001 - browser failures are non-fatal
        print(f"    ! render failed {url}: {exc}")
        return None


def shutdown() -> None:
    global _pw, _browser, _client
    if _browser is not None:
        try:
            _browser.close()
        finally:
            _browser = None
    if _pw is not None:
        try:
            _pw.stop()
        finally:
            _pw = None
    if _client is not None:
        _client.close()
        _client = None
