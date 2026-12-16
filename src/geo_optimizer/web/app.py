"""
FastAPI app for GEO Optimizer Web Demo.

Main endpoints:
    GET  /              — Homepage with audit form
    POST /api/audit     — Run audit and return JSON
    GET  /api/audit     — Run audit via query param
    GET  /report/{id}   — Temporary HTML report (TTL 1h, in-memory)
    GET  /badge          — Dynamic SVG badge
    GET  /health        — Health check
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import logging
import mimetypes
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from geo_optimizer import __version__
from geo_optimizer.core.llms_generator import (
    discover_sitemap,
    fetch_sitemap,
    generate_llms_txt,
)
from geo_optimizer.core.registry import server_plugins_enabled
from geo_optimizer.core.telemetry import (
    _telemetry,
    geo_audit_run,
    geo_badge_generated,
    geo_score_improved,
)
from geo_optimizer.models.config import CATEGORY_MAX, JSON_SCHEMA_VERSION
from geo_optimizer.models.results import SitemapUrl

logger = logging.getLogger(__name__)

# Regex to validate report_id: exactly 32 lowercase hex characters
# matching the output of sha256().hexdigest()[:32] (fix #210)
_HEX_ID_RE = re.compile(r"^[0-9a-f]{32}$")

app = FastAPI(
    title="GEO Optimizer",
    description="Audit your website's visibility to AI search engines",
    version=__version__,
    docs_url="/docs",
    redoc_url=None,
)

# Directory dei file statici del frontend Astro (buildato in Docker o via env)
static_dir = Path(os.environ.get("GEO_STATIC_DIR", str(Path(__file__).parent / "static")))


# ─── Middleware: POST body size limit ─────────────────────────────────────────
_MAX_BODY_BYTES = 4 * 1024  # 4 KB — prevents DoS from unlimited POST bodies
_MAX_LOG_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB for /api/logs/analyze
_LOG_UPLOAD_PATH = "/api/logs/analyze"


class _BodyTooLarge(Exception):
    """Raised from the wrapped ``receive`` when a request body passes its limit."""


class BodySizeLimitMiddleware:
    """Rejects POST requests with a body larger than _MAX_BODY_BYTES (fix #102).

    Exception: /api/logs/analyze allows up to _MAX_LOG_UPLOAD_BYTES (10 MB).

    A declared Content-Length is checked up front. A body without one (chunked)
    is counted chunk by chunk as the application reads it and aborted at the
    limit, so memory never grows with the size of the upload (fix #806). It is
    a plain ASGI middleware because ``BaseHTTPMiddleware`` can only read a
    whole body at once.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return

        limit = _MAX_LOG_UPLOAD_BYTES if scope["path"] == _LOG_UPLOAD_PATH else _MAX_BODY_BYTES
        too_large = JSONResponse(status_code=413, content={"detail": f"Body too large. Limit: {limit} bytes."})

        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None:
            try:
                length_bytes = int(declared)
            except ValueError:
                bad_header = JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header."})
                await bad_header(scope, receive, send)
                return
            if length_bytes > limit:
                await too_large(scope, receive, send)
                return

        received = 0
        exceeded = False
        response_started = False

        async def counting_receive():
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    raise _BodyTooLarge
            return message

        async def tracking_send(message) -> None:
            nonlocal response_started
            if exceeded:
                # FastAPI turns any error raised while reading the body into its own 400:
                # replace that answer with the 413, and drop the rest of it.
                if not response_started:
                    response_started = True
                    await too_large(scope, receive, send)
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except _BodyTooLarge:
            if response_started:
                raise
            await too_large(scope, receive, send)


# ─── Middleware: Permanent trailing-slash redirects (SEO) ─────────────────────
class PermanentRedirectMiddleware(BaseHTTPMiddleware):
    """Converts StaticFiles trailing-slash redirects from 307 to 301.

    StaticFiles(html=True) issues a 307 Temporary Redirect when a request
    path is missing the trailing slash (e.g. /research -> /research/). For
    SEO these must be 301 Permanent so Google consolidates link equity onto
    the canonical (trailing-slash) URL instead of treating it as temporary.

    Only rewrites GET/HEAD redirects that point to the same path plus a
    trailing slash, leaving API and other redirects untouched.
    """

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if request.method in ("GET", "HEAD") and response.status_code == 307 and "location" in response.headers:
            # Only promote to 301 when the redirect target is exactly the
            # request path plus a trailing slash. Location may be absolute
            # (ProxyHeaders rewrites it to https://host/path/), so compare
            # the parsed path, not the raw header. This leaves any other
            # 307 (API, future redirects) as a temporary redirect.
            location_path = urlsplit(response.headers["location"]).path
            if location_path == request.url.path + "/":
                response.status_code = 301
        return response


# ─── Middleware: Security Headers ─────────────────────────────────────────────
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Adds HTTP security headers to all responses.

    Fix #75: uses nonce for inline scripts instead of 'unsafe-inline'.
    The nonce is generated per response and inserted into the CSP
    and the HTML page via request.state.
    """

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        # Fix #315: HSTS — force HTTPS for 1 year on all subdomains
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        # 'unsafe-inline' required for Astro pre-built static HTML (inline hydration scripts)
        # and for Google Analytics inline initialization.
        # Nonce-based CSP cannot work with static files (HTML is pre-built without nonce injection).
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://www.googletagmanager.com https://*.clarity.ms; "
            "style-src 'self' 'unsafe-inline'; "
            "font-src 'self' data:; "
            "img-src 'self' data: https://www.google-analytics.com https://www.googletagmanager.com "
            "https://launchpadly.co https://cdn.sanity.io https://*.clarity.ms https://c.bing.com; "
            # GA4 instrada la raccolta dati su sottodomini regionali sharded
            # (region1, region2, ...) scelti per sessione — un singolo host
            # esplicito (region1.google-analytics.com) bloccava silenziosamente
            # le sessioni instradate su un region diverso. Wildcard su entrambe
            # le famiglie di dominio usate da GA4.
            "connect-src 'self' https://www.google-analytics.com https://*.google-analytics.com "
            "https://analytics.google.com https://*.analytics.google.com "
            "https://stats.g.doubleclick.net "
            # Microsoft Clarity: the tag lives on www.clarity.ms, its runtime on
            # scripts.clarity.ms and it reports to regional *.clarity.ms hosts.
            # Loaded only after analytics consent (see cookieConsent.ts).
            "https://*.clarity.ms https://c.bing.com "
            # Waitlist, newsletter e survey fanno fetch cross-origin verso la SaaS:
            # senza questa origine il browser blocca la richiesta prima che parta.
            "https://app.geoready.dev; "
            "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'"
        )
        # Fix #413: restrict browser API access
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=(), usb=(), "
            "accelerometer=(), gyroscope=(), magnetometer=()"
        )
        return response


app.add_middleware(BodySizeLimitMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(PermanentRedirectMiddleware)
# ProxyHeadersMiddleware propagates X-Forwarded-Proto to Starlette scope,
# so StaticFiles trailing-slash redirects use https:// not http://
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=["127.0.0.1", "::1"])

# CORS: configurable via ALLOWED_ORIGINS env var (fix #183)
# Default "*" for public demo. In production set ALLOWED_ORIGINS=https://yourdomain.com
_ALLOWED_ORIGINS = list(filter(None, os.environ.get("ALLOWED_ORIGINS", "*").split(",")))
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
    max_age=3600,
)

# ─── Optional Bearer token authentication (fix #93) ──────────────────────────
# If GEO_API_TOKEN is set, POST /api/audit requests require
# the "Authorization: Bearer <token>" header. If not set, no auth.
_API_TOKEN: str | None = os.environ.get("GEO_API_TOKEN") or None

if _API_TOKEN and "*" in _ALLOWED_ORIGINS:
    logging.getLogger(__name__).warning(
        "GEO_API_TOKEN is set but CORS allows all origins (*). Set ALLOWED_ORIGINS to restrict cross-origin access."
    )


def _verify_bearer_token(request: Request) -> bool:
    """Verify the Bearer token if GEO_API_TOKEN is configured.

    Returns True if:
    - GEO_API_TOKEN is not set (public demo)
    - The token in the Authorization header matches GEO_API_TOKEN

    Returns False if the token is wrong or missing.
    """
    # No token configured: open access
    if _API_TOKEN is None:
        return True

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return False

    # Secure comparison against timing attacks
    provided_token = auth_header[len("Bearer ") :]
    return secrets.compare_digest(provided_token, _API_TOKEN)


# ─── In-memory rate limiter ───────────────────────────────────────────────────
_rate_limit_store: dict = {}  # {ip: [timestamp, ...]}
_RATE_LIMIT_WINDOW = 60  # seconds
_RATE_LIMIT_MAX_REQUESTS = 30  # requests per window per IP
_RATE_LIMIT_MAX_IPS = 10000  # maximum number of tracked IPs

# Locks are created lazily inside the running event loop. On Python 3.9
# asyncio.Lock() binds the current event loop at construction time, so building
# it at import time raises "no current event loop" (e.g. on module reload in
# tests, or under some ASGI servers). Lazy creation defers binding to first use,
# which always happens inside an active loop.
_locks: dict[str, asyncio.Lock] = {}


def _get_lock(name: str) -> asyncio.Lock:
    """Return a named asyncio.Lock, creating it on first use within the loop."""
    lock = _locks.get(name)
    if lock is None:
        lock = asyncio.Lock()
        _locks[name] = lock
    return lock


# ─── Proxy trust: list of trusted proxy CIDRs/IPs ─────────────────────────────
# Configurable via TRUSTED_PROXIES environment variable (CSV of IPs/CIDRs).
# X-Forwarded-For is read only if the proxy is trusted (fix #68).
_TRUSTED_PROXIES: set[str] = set(filter(None, os.environ.get("TRUSTED_PROXIES", "").split(",")))


def _get_client_ip(request: Request) -> str:
    """Extract the real client IP from the request.

    - If request.client is None (proxy/test environments), returns "unknown" (fix #95).
    - If the proxy is trusted, reads X-Forwarded-For (fix #68).
    - Otherwise uses request.client.host directly.
    """
    # Fix #95: request.client can be None in proxy/test environments
    proxy_ip = request.client.host if request.client else None

    if proxy_ip is None:
        return "unknown"

    # Fix #68: read X-Forwarded-For only if the proxy is in the trusted list
    if proxy_ip in _TRUSTED_PROXIES:
        forwarded_for = request.headers.get("X-Forwarded-For", "")
        if forwarded_for:
            # Take the first IP in the chain (original client IP)
            real_ip = forwarded_for.split(",")[0].strip()
            # Fix #14: validate that it is a valid IP format
            import ipaddress as _ipaddress

            try:
                _ipaddress.ip_address(real_ip)
                return real_ip
            except ValueError:
                pass  # Invalid IP, fall back to proxy_ip

    return proxy_ip


def _evict_oldest_rate_limit_entries(count: int = 1) -> None:
    """Remove the `count` oldest entries from the rate limit store (LRU eviction).

    Fix #70/#99: instead of _rate_limit_store.clear() which resets everything,
    we remove only the entries with the oldest last request.
    """
    if not _rate_limit_store:
        return
    # Sort by last request timestamp (the most recent in the array)
    sorted_keys = sorted(
        _rate_limit_store,
        key=lambda ip: _rate_limit_store[ip][-1] if _rate_limit_store[ip] else 0,
    )
    for key in sorted_keys[:count]:
        _rate_limit_store.pop(key, None)


async def _check_rate_limit(client_ip: str) -> bool:
    """Check rate limit for IP. Returns True if allowed.

    Fix race condition: uses asyncio.Lock to make the read-modify-write
    operation on the shared _rate_limit_store dict atomic (fix #209).
    Fix #312: unknown IP receives a stricter limit (5 req/min) instead of the normal one.
    """
    # Fix #312: stricter limit for unknown IP (prevents bypass with client None)
    max_requests = 5 if client_ip == "unknown" else _RATE_LIMIT_MAX_REQUESTS
    async with _get_lock("rate_limit"):
        now = time.time()
        timestamps = _rate_limit_store.get(client_ip, [])
        # Remove timestamps outside the time window
        timestamps = [t for t in timestamps if (now - t) < _RATE_LIMIT_WINDOW]
        if len(timestamps) >= max_requests:
            _rate_limit_store[client_ip] = timestamps
            return False
        timestamps.append(now)
        _rate_limit_store[client_ip] = timestamps
        # Fix #70/#99: LRU eviction — remove only the oldest entries, not everything
        if len(_rate_limit_store) > _RATE_LIMIT_MAX_IPS:
            entries_to_remove = len(_rate_limit_store) - _RATE_LIMIT_MAX_IPS
            _evict_oldest_rate_limit_entries(entries_to_remove)
        return True


# In-memory cache for audit results (TTL 1 hour, max 500 entries)
# Keyed by unguessable per-audit report_id; _url_to_report_id maps scoped URL key -> report_id
_audit_cache: dict = {}
_url_to_report_id: dict[str, str] = {}
_CACHE_TTL = 3600
_MAX_CACHE_SIZE = 500


def _get_client_scope(request: Request | None) -> str:
    """Derive a per-client cache namespace from the request's auth context."""
    if request is not None and _API_TOKEN is not None:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[len("Bearer ") :]
            token_digest = hashlib.sha256(token.encode()).hexdigest()[:16]
            return f"bearer:{token_digest}"
    return "public"


def _cache_key(url: str) -> str:
    """Generate deterministic URL digest (used for ETags and scoped cache keys)."""
    return hashlib.sha256(url.lower().strip().encode()).hexdigest()[:32]


def _scoped_cache_key(url: str, client_scope: str = "public") -> str:
    """Generate a client-namespaced cache key for URL lookups."""
    return hashlib.sha256(f"{client_scope}:{url.lower().strip()}".encode()).hexdigest()[:32]


async def _get_cached_with_id(url: str, client_scope: str = "public") -> tuple[dict | None, str | None]:
    """Retrieve cached result and its report_id if valid.

    Fix race condition: uses asyncio.Lock to protect the atomic
    read/remove on _audit_cache (fix #209).
    """
    async with _get_lock("audit_cache"):
        scoped_key = _scoped_cache_key(url, client_scope)
        report_id = _url_to_report_id.get(scoped_key)
        if not report_id:
            return None, None
        entry = _audit_cache.get(report_id)
        if entry and (time.time() - entry["cached_at"]) < _CACHE_TTL:
            return entry["data"], report_id
        # Remove expired or stale mapping
        _url_to_report_id.pop(scoped_key, None)
        if entry:
            _audit_cache.pop(report_id, None)
        return None, None


async def _get_cached(url: str, client_scope: str = "public") -> dict | None:
    """Retrieve result from cache if valid."""
    data, _ = await _get_cached_with_id(url, client_scope=client_scope)
    return data


def _evict_expired() -> None:
    """Remove expired entries from cache. Caller must hold the audit_cache lock."""
    now = time.time()
    expired = [k for k, v in _audit_cache.items() if (now - v["cached_at"]) >= _CACHE_TTL]
    for k in expired:
        entry = _audit_cache.pop(k, None)
        if entry and "cache_key" in entry:
            _url_to_report_id.pop(entry["cache_key"], None)


async def _set_cached(url: str, data: dict, client_scope: str = "public") -> str:
    """Save result in cache with size limit. Returns an unguessable per-audit report ID.

    Fix race condition: uses asyncio.Lock to protect the
    check-size / evict / insert block on _audit_cache (fix #209).
    """
    async with _get_lock("audit_cache"):
        scoped_key = _scoped_cache_key(url, client_scope)
        old_report_id = _url_to_report_id.pop(scoped_key, None)
        if old_report_id:
            _audit_cache.pop(old_report_id, None)

        # Avoid unbounded growth: evict expired entries, then remove oldest
        if len(_audit_cache) >= _MAX_CACHE_SIZE:
            _evict_expired()
        if len(_audit_cache) >= _MAX_CACHE_SIZE:
            oldest_key = min(_audit_cache, key=lambda k: _audit_cache[k]["cached_at"])
            oldest_entry = _audit_cache.pop(oldest_key, None)
            if oldest_entry and "cache_key" in oldest_entry:
                _url_to_report_id.pop(oldest_entry["cache_key"], None)

        report_id = secrets.token_hex(16)
        _audit_cache[report_id] = {
            "data": data,
            "cached_at": time.time(),
            "cache_key": scoped_key,
            "client_scope": client_scope,
        }
        _url_to_report_id[scoped_key] = report_id
        return report_id


# @app.get("/", response_class=HTMLResponse)
# async def homepage(request: Request):
#     """Homepage with form for GEO audit."""
#     # Fix #75: retrieve the CSP nonce set by SecurityHeadersMiddleware
#     nonce = getattr(request.state, "csp_nonce", "")
#     return _render_homepage(nonce=nonce)

# ─── Pagine statiche informative ──────────────────────────────────────────────


# @app.get("/roadmap", response_class=HTMLResponse)
# async def roadmap_page(request: Request):
#     """Public roadmap: Now / Next / Later — no dates, just direction."""
#     # Fix #313: propaga nonce per coerenza CSP (template privo di script al momento)
#     nonce = getattr(request.state, "csp_nonce", "")
#     nonce_attr = f' nonce="{nonce}"' if nonce else ""
#     template_path = Path(__file__).parent / "templates" / "roadmap.html"
#     html = template_path.read_text(encoding="utf-8")
#     return html.replace("__NONCE_ATTR__", nonce_attr)

# @app.get("/research", response_class=HTMLResponse)
# async def research_page(request: Request):
#     """Research foundation: peer-reviewed papers behind the scoring."""
#     # Fix #313: propaga nonce per coerenza CSP (template privo di script al momento)
#     nonce = getattr(request.state, "csp_nonce", "")
#     nonce_attr = f' nonce="{nonce}"' if nonce else ""
#     template_path = Path(__file__).parent / "templates" / "research.html"
#     html = template_path.read_text(encoding="utf-8")
#     return html.replace("__NONCE_ATTR__", nonce_attr)

# @app.get("/manifesto", response_class=HTMLResponse)
# async def manifesto_page(request: Request):
#     """The GEO Optimizer Manifesto — philosophy and principles."""
#     nonce = getattr(request.state, "csp_nonce", "")
#     nonce_attr = f' nonce="{nonce}"' if nonce else ""
#     template_path = Path(__file__).parent / "templates" / "manifesto.html"
#     html = template_path.read_text(encoding="utf-8")
#     return HTMLResponse(html.replace("__NONCE_ATTR__", nonce_attr))

# @app.get("/privacy", response_class=HTMLResponse)
# async def privacy_page(request: Request):
#     """Privacy Policy page - GDPR compliant."""
#     nonce = getattr(request.state, "csp_nonce", "")
#     nonce_attr = f' nonce="{nonce}"' if nonce else ""
#     template_path = Path(__file__).parent / "templates" / "privacy.html"
#     html = template_path.read_text(encoding="utf-8")
#     return HTMLResponse(html.replace("__NONCE_ATTR__", nonce_attr))

# ─── Documentazione online (Markdown → HTML) ─────────────────────────────────

# Mappa slug → titolo per la sidebar e i meta tag
_DOCS_PAGES = {
    "index": "Documentation",
    "getting-started": "Getting Started",
    "geo-audit": "GEO Audit Script",
    "geo-coherence": "GEO Coherence",
    "geo-fix": "geo fix Command",
    "geo-logs": "GEO Logs",
    "llms-txt": "Generating llms.txt",
    "schema-injector": "Schema Injector",
    "mcp-server": "MCP Server",
    "ai-context": "Using as AI Context",
    "geo-methods": "The 11 GEO Methods",
    "geo-perception": "AI Perception Snapshot",
    "geo-align": "Prompt Alignment",
    "geo-lint": "Epistemic Lint",
    "geo-fanout": "Sub-intent Fanout",
    "geo-fidelity": "Citation Fidelity",
    "ai-bots-reference": "AI Bots Reference",
    "ci-cd": "CI/CD Integration",
    "scoring-rubric": "Scoring Rubric",
    "troubleshooting": "Troubleshooting",
}


# @app.get("/docs/", response_class=HTMLResponse)
async def docs_index(request: Request):
    """Documentation index — redirect to the main docs page."""
    return await docs_page(request, "index")


# @app.get("/docs/{slug}", response_class=HTMLResponse)
async def docs_page(request: Request, slug: str):
    """Render a documentation page from docs/*.md as styled HTML."""
    import re as _re

    # Slug validation: only alphanumerics and hyphens (prevents path traversal)
    if not _re.match(r"^[a-z0-9\-]+$", slug):
        raise HTTPException(status_code=404, detail="Page not found")

    # Look for the markdown file: first in the web/docs/ directory (installed package),
    # then in the project root docs/ directory (local development)
    docs_dir = Path(__file__).resolve().parent / "docs"
    md_path = docs_dir / f"{slug}.md"
    if not md_path.exists():
        # Fallback: docs/ directory in the project root (for local development)
        docs_dir = Path(__file__).resolve().parent.parent.parent.parent / "docs"
        md_path = docs_dir / f"{slug}.md"

    if not md_path.exists():
        raise HTTPException(status_code=404, detail="Page not found")

    # Convert Markdown to HTML
    md_content = md_path.read_text(encoding="utf-8")
    html_content = _markdown_to_html(md_content)

    # Build sidebar with links to all pages
    sidebar_links = []
    for page_slug, page_title in _DOCS_PAGES.items():
        if page_slug == "index":
            continue
        active = " active" if page_slug == slug else ""
        sidebar_links.append(f'<a href="/docs/{page_slug}" class="{active}">{page_title}</a>')
    sidebar_html = "\n".join(sidebar_links)

    # Title and description from the map
    title = _DOCS_PAGES.get(slug, slug.replace("-", " ").title())
    description = f"GEO Optimizer documentation: {title}"

    # Load template and replace placeholders
    # Fix #313: propaga nonce CSP per coerenza (template privo di script al momento)
    nonce = getattr(request.state, "csp_nonce", "")
    nonce_attr = f' nonce="{nonce}"' if nonce else ""
    template_path = Path(__file__).parent / "templates" / "docs.html"
    template = template_path.read_text(encoding="utf-8")
    html = (
        template.replace("__TITLE__", title)
        .replace("__DESCRIPTION__", description)
        .replace("__SLUG__", slug)
        .replace("__SIDEBAR__", sidebar_html)
        .replace("__CONTENT__", html_content)
        .replace("__NONCE_ATTR__", nonce_attr)
    )
    return html


def _markdown_to_html(md: str) -> str:
    """Convert Markdown to HTML. Uses the markdown library if available, otherwise basic regex."""
    try:
        import markdown

        html = markdown.markdown(
            md,
            extensions=["tables", "fenced_code", "toc"],
            output_format="html",
        )
        # Fix #404: sanitize markdown output to prevent XSS (javascript: links, raw HTML)
        import re as _re_md

        html = _re_md.sub(r'href\s*=\s*"javascript:[^"]*"', 'href="#"', html)
        html = _re_md.sub(r"<script[^>]*>.*?</script>", "", html, flags=_re_md.DOTALL | _re_md.IGNORECASE)
        html = _re_md.sub(r"\bon\w+\s*=\s*\"[^\"]*\"", "", html, flags=_re_md.IGNORECASE)
        return html
    except ImportError:
        # Fallback: basic conversion with regex
        import html as _html_mod
        import re

        # Fix #35: escape HTML before conversion to prevent XSS
        html = _html_mod.escape(md)
        # Headers
        html = re.sub(r"^### (.+)$", r"<h3>\1</h3>", html, flags=re.MULTILINE)
        html = re.sub(r"^## (.+)$", r"<h2>\1</h2>", html, flags=re.MULTILINE)
        html = re.sub(r"^# (.+)$", r"<h1>\1</h1>", html, flags=re.MULTILINE)
        # Code blocks
        html = re.sub(r"```(\w*)\n(.*?)```", r"<pre><code>\2</code></pre>", html, flags=re.DOTALL)
        # Inline code
        html = re.sub(r"`([^`]+)`", r"<code>\1</code>", html)
        # Bold
        html = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html)

        # Links — Fix #308: valida href per prevenire XSS (es. javascript:)
        def _safe_link(m: re.Match) -> str:
            text, href = m.group(1), m.group(2)
            if href.startswith(("https://", "http://", "/", "#")):
                return f'<a href="{href}">{text}</a>'
            return text

        html = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _safe_link, html)
        # Paragraphs
        html = re.sub(r"\n\n", r"</p><p>", html)
        html = f"<p>{html}</p>"
        # Horizontal rules
        html = re.sub(r"<p>---</p>", "<hr>", html)
        return html


# @app.get("/compare", response_class=HTMLResponse)
# async def compare_page(request: Request):
#     """Compare GEO scores of two websites side by side."""
#     nonce = getattr(request.state, "csp_nonce", "")
#     template_path = Path(__file__).parent / "templates" / "compare.html"
#     html = template_path.read_text(encoding="utf-8")
#     nonce_attr = f' nonce="{nonce}"' if nonce else ""
#     return html.replace("__NONCE_ATTR__", nonce_attr)

# @app.get("/analyze-competitors", response_class=HTMLResponse)
# async def analyze_competitors_page(request: Request):
#     """Competitive narrative analysis page."""
#     nonce = getattr(request.state, "csp_nonce", "")
#     template_path = Path(__file__).parent / "templates" / "analyze_competitors.html"
#     html = template_path.read_text(encoding="utf-8")
#     nonce_attr = f' nonce="{nonce}"' if nonce else ""
#     return html.replace("__NONCE_ATTR__", nonce_attr)

# ─── Stats API esterna (AgencyPilot) ─────────────────────────────────────────
# Audit counter persisted on an external SQLite DB via REST API.
# Off by default: without GEO_STATS_API_URL no request leaves for the stats service.
_STATS_API_URL = os.environ.get("GEO_STATS_API_URL", "")
_STATS_API_KEY = os.environ.get("GEO_STATS_API_KEY", "")

# Fix #307/#349: anti-SSRF validation on GEO_STATS_API_URL at startup
_STATS_API_URL_SAFE = bool(_STATS_API_URL)
if _STATS_API_URL:
    from urllib.parse import urlparse as _urlparse_stats

    _parsed_stats = _urlparse_stats(_STATS_API_URL)
    if not _parsed_stats.hostname or "." not in _parsed_stats.hostname:
        _STATS_API_URL_SAFE = False
    elif not _STATS_API_URL.startswith("https://"):
        _STATS_API_URL_SAFE = False
    else:
        # Fix #349: full anti-SSRF validation (blocks private IPs/metadata endpoints)
        try:
            from geo_optimizer.utils.validators import validate_public_url

            safe, _ = validate_public_url(_STATS_API_URL)
            if not safe:
                _STATS_API_URL_SAFE = False
        except Exception:
            pass  # if module not loadable, keep basic check


def _increment_remote_stat(key: str, amount: int = 1) -> None:
    """Increment a counter on the external API (best-effort, does not block on failure)."""

    if not _STATS_API_KEY:
        return
    if not _STATS_API_URL_SAFE:
        return
    if not _STATS_API_URL.startswith("https://"):
        return
    try:
        # Fix #406: use requests with DNS pinning instead of bare urllib.request.urlopen
        from geo_optimizer.utils.http import create_session_with_retry
        from geo_optimizer.utils.validators import resolve_and_validate_url

        target = f"{_STATS_API_URL}/increment"
        ok, _reason, pinned_ips = resolve_and_validate_url(target)
        if not ok:
            return
        session = create_session_with_retry(total_retries=1, pinned_ips=pinned_ips)
        try:
            session.post(
                target,
                json={"key": key, "amount": amount},
                headers={"X-API-Key": _STATS_API_KEY},
                timeout=3,
            )
        finally:
            session.close()
    except Exception:
        pass  # Best-effort: don't block the audit if the API is down


@app.get("/health")
async def health():
    """Health check for monitoring."""
    return {"status": "ok", "version": __version__}


@app.get("/api/stats")
async def stats():
    """Public stats: GitHub stars, PyPI downloads, audit count.

    Fetches GitHub and PyPI data with in-memory cache (1h TTL).
    Used by the homepage for social proof counters.
    Uses urllib (standard library) to avoid dependency on httpx.
    """
    import json as _json
    import time as _time
    import urllib.request

    cache_key = "_stats_cache"
    cache_ttl = 3600  # 1 hour

    # Fix #456 + thundering herd: hold lock for the entire check-fetch-write cycle
    # so only one coroutine fetches while others wait for the cached result
    async with _get_lock("stats_cache"):
        cached = getattr(stats, cache_key, None)
        if cached and (_time.time() - cached["ts"]) < cache_ttl:
            return cached["data"]

        result = {"github_stars": 0, "pypi_downloads_month": 0, "audits_run": 0}

        def _fetch_json(url: str, headers: dict | None = None) -> dict | None:
            """Fetch JSON from URL with 5s timeout. Returns None on failure."""
            try:
                req = urllib.request.Request(url, headers=headers or {"User-Agent": "GEO-Optimizer"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    if resp.status == 200:
                        return _json.loads(resp.read())
            except Exception:
                return None

        _stats_fetch_target = _STATS_API_URL if _STATS_API_URL_SAFE else None

        async def _maybe_fetch_stats() -> dict | None:
            if _stats_fetch_target is None:
                return None
            return await asyncio.to_thread(_fetch_json, _stats_fetch_target)

        # Run the 3 calls in parallel (GitHub, PyPI, AgencyPilot stats)
        github_data, pypi_data, geo_stats = await asyncio.gather(
            asyncio.to_thread(
                _fetch_json,
                "https://api.github.com/repos/Auriti-Labs/geo-optimizer-skill",
                {"User-Agent": "GEO-Optimizer", "Accept": "application/vnd.github.v3+json"},
            ),
            asyncio.to_thread(
                _fetch_json,
                "https://pypistats.org/api/packages/geo-optimizer-skill/overall?mirrors=false",
            ),
            _maybe_fetch_stats(),
        )

        if github_data and github_data.get("stargazers_count"):
            result["github_stars"] = github_data["stargazers_count"]
        else:
            result["github_stars"] = 13  # Fallback: last known value

        # Monthly downloads: sum the last 30 days of the /overall daily series.
        #
        # Two earlier attempts were wrong, both worth recording:
        #   - /system summed downloads per operating system over the package's WHOLE
        #     history, so the site published a lifetime cumulative (~74k) under a
        #     "downloads/mo" label — an overstatement of roughly 13x.
        #   - /recent reports last_month directly, but pypistats rate-limits that
        #     endpoint: it answers 429 while /system and /overall answer 200, so the
        #     field silently fell back to 0 in production.
        if pypi_data:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")
            rows = pypi_data.get("data") or []
            result["pypi_downloads_month"] = sum(
                row.get("downloads", 0) for row in rows if isinstance(row, dict) and str(row.get("date", "")) >= cutoff
            )

        # Never publish a zero: a counter at 0 reads as "nobody uses this" and is worse
        # than a value a few hours old. Reuse the last good reading when the upstream
        # fetch fails (429, timeout), even if the cache entry has expired.
        if not result["pypi_downloads_month"] and cached:
            result["pypi_downloads_month"] = cached["data"].get("pypi_downloads_month", 0)

        if geo_stats and "stats" in geo_stats:
            result["audits_run"] = geo_stats["stats"].get("audits", 0)

        setattr(stats, cache_key, {"data": result, "ts": _time.time()})
        return result


# ─── Pydantic model for POST body validation ─────────────────────────────────


class AuditRequest(BaseModel):
    """Schema for the POST /api/audit request body.

    Fix #149: Pydantic validation prevents 500 crashes with non-string input
    (e.g. {"url": 123} now returns 422 Unprocessable Entity instead of 500).
    """

    url: str


class LlmsGenerateRequest(BaseModel):
    """Schema for the POST /api/llms/generate request body (Sprint 3).

    Pydantic valida i tipi: input non-stringa restituisce 422, non 500.
    """

    # Pydantic valuta le annotazioni dei field a runtime: la sintassi PEP 604
    # `str | None` rompe su Python 3.9 (CI #194) anche con `from __future__`.
    # Optional[str] resta valutabile su 3.9 e identico semanticamente. Il noqa
    # deroga UP045 solo qui: altrove `X | None` è corretto (annotazioni lazy).
    base_url: str
    sitemap_url: Optional[str] = None  # noqa: UP045
    site_name: Optional[str] = None  # noqa: UP045
    description: Optional[str] = None  # noqa: UP045
    max_per_section: int = 10


@app.get("/api/audit")
async def audit_get(
    request: Request,
    url: str = Query(..., description="URL del sito da analizzare"),
):
    """Run GEO audit via GET."""
    # Fix #42: verify token on GET too (same policy as POST)
    if not _verify_bearer_token(request):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # Fix #95: use _get_client_ip to handle request.client None and trusted proxy
    if not await _check_rate_limit(_get_client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests. Try again soon.")
    return await _run_audit(url, client_scope=_get_client_scope(request))


@app.post("/api/audit")
async def audit_post(request: Request, body: AuditRequest):
    """Run GEO audit via POST (JSON body with 'url' field).

    Fix #149: Pydantic validates the body — url must be a string.
    Fix #95: use _get_client_ip to handle request.client None and trusted proxy.
    Fix #93: optional Bearer token authentication via GEO_API_TOKEN.
    """
    # Verify token if GEO_API_TOKEN is set
    if not _verify_bearer_token(request):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not await _check_rate_limit(_get_client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests. Try again soon.")
    return await _run_audit(body.url, client_scope=_get_client_scope(request))


# Limiti clamp per max_per_section: minimo 1, massimo 20 link per sezione
_LLMS_MIN_PER_SECTION = 1
_LLMS_MAX_PER_SECTION = 20
# Timeout complessivo per discovery + fetch sitemap + generazione (secondi)
# nginx cuts the proxy at 60 s (its default proxy_read_timeout). The web audit has to
# give up a few seconds earlier: with the same 60 s, nginx always won the race and
# answered with its own HTML 504 (a broken image for /badge) before the friendly
# error below, or the "Error" badge, could be sent.
_AUDIT_TIMEOUT_S = 55.0

# Shown on a 504: the web audit is capped (see _AUDIT_TIMEOUT_S), the CLI is not.
_AUDIT_TIMEOUT_DETAIL = (
    "Audit timeout: the site took too long to respond (the web audit stops after about a minute). "
    "Slow sites can still be audited with the CLI: geo audit --url <url>"
)

_LLMS_GENERATE_TIMEOUT = 30


async def _build_llms_content(
    url: str,
    sitemap_resolved: str | None,
    body: LlmsGenerateRequest,
    max_per_section: int,
) -> tuple[str, int, bool]:
    """Genera il contenuto llms.txt riusando la pipeline anti-SSRF del core.

    discover_sitemap/fetch_sitemap validano internamente ogni URL con
    resolve_and_validate_url (anti-SSRF + DNS pinning); qui ci limitiamo a
    orchestrare le funzioni sincrone in thread separati.

    Args:
        url: base URL normalizzato e gia validato (difesa a strati).
        sitemap_resolved: URL sitemap fornito e validato, oppure None.
        body: corpo della richiesta con site_name/description.
        max_per_section: numero massimo di link per sezione (gia clampato).

    Returns:
        Tupla (content, url_count, found_sitemap).
    """
    # Se non abbiamo una sitemap esplicita, proviamo a scoprirla (anti-SSRF interno)
    if sitemap_resolved is None:
        sitemap_resolved = await asyncio.to_thread(discover_sitemap, url)

    # Nessuna sitemap: fallback minimale alla sola homepage (NON e un errore)
    if sitemap_resolved is None:
        return await _build_minimal_llms(url, body, max_per_section), 1, False

    # Sitemap presente: scarichiamo gli URL (fetch_sitemap ritorna [] su errore)
    urls = await asyncio.to_thread(fetch_sitemap, sitemap_resolved)
    if not urls:
        # Sitemap vuota o non parsabile: fallback minimale alla homepage
        return await _build_minimal_llms(url, body, max_per_section), 1, False

    # fetch_titles SEMPRE False: niente fetch per-pagina nell'endpoint web
    content = await asyncio.to_thread(
        generate_llms_txt,
        url,
        urls,
        body.site_name,
        body.description,
        False,
        max_per_section,
    )
    return content, len(urls), True


async def _build_minimal_llms(
    url: str,
    body: LlmsGenerateRequest,
    max_per_section: int,
) -> str:
    """Genera un llms.txt minimale contenente solo la homepage."""
    urls = [SitemapUrl(url=url, priority=1.0)]
    return await asyncio.to_thread(
        generate_llms_txt,
        url,
        urls,
        body.site_name,
        body.description,
        False,
        max_per_section,
    )


@app.post("/api/llms/generate")
async def llms_generate(request: Request, body: LlmsGenerateRequest):
    """Genera un file llms.txt a partire dalla sitemap del sito (Sprint 3).

    Riusa la pipeline anti-SSRF esistente: discover_sitemap e fetch_sitemap
    validano ogni URL internamente con resolve_and_validate_url (DNS pinning,
    size check, anti-bomb). Come difesa a strati, validiamo comunque base_url
    e l'eventuale sitemap_url con validate_public_url prima di passarli al core.

    Nessun salvataggio su disco: il contenuto e restituito solo nella response.
    """
    from geo_optimizer.utils.validators import validate_public_url

    # Verifica token (stessa policy di /api/audit)
    if not _verify_bearer_token(request):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not await _check_rate_limit(_get_client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests. Try again soon.")

    # Clamp del numero di link per sezione entro [1, 20]
    max_per_section = max(_LLMS_MIN_PER_SECTION, min(body.max_per_section, _LLMS_MAX_PER_SECTION))

    # Normalizza e valida il base URL (difesa a strati anti-SSRF)
    url, error = _normalize_url(body.base_url)
    if error:
        raise HTTPException(status_code=400, detail=error)
    safe, reason = validate_public_url(url)
    if not safe:
        raise HTTPException(status_code=400, detail=f"Unsafe URL: {reason}")

    # Se la sitemap e fornita esplicitamente, normalizzala e validala anch'essa
    sitemap_resolved: str | None = None
    if body.sitemap_url:
        sitemap_resolved, sm_error = _normalize_url(body.sitemap_url)
        if sm_error:
            raise HTTPException(status_code=400, detail=sm_error)
        sm_safe, sm_reason = validate_public_url(sitemap_resolved)
        if not sm_safe:
            raise HTTPException(status_code=400, detail=f"Unsafe URL: {sm_reason}")

    # Orchestrazione con timeout complessivo: discovery + fetch + generazione
    try:
        content, url_count, found_sitemap = await asyncio.wait_for(
            _build_llms_content(url, sitemap_resolved, body, max_per_section),
            timeout=_LLMS_GENERATE_TIMEOUT,
        )
    except asyncio.TimeoutError as exc:
        logger.warning("llms.txt generation timeout (%ss) for URL: %s", _LLMS_GENERATE_TIMEOUT, url)
        raise HTTPException(
            status_code=504,
            detail="Sitemap processing timed out. Try providing a sitemap URL directly.",
        ) from exc
    except HTTPException:
        # Re-raise degli errori HTTP gia mappati (es. 400/401/429)
        raise
    except Exception as e:
        # Errore generico: non esporre dettagli interni al client
        logger.error("llms.txt generation error for %s: %s", url, e)
        raise HTTPException(
            status_code=500,
            detail="Internal error generating llms.txt.",
        ) from e

    return {
        "base_url": url,
        "sitemap_url": sitemap_resolved or None,
        "found_sitemap": found_sitemap,
        "url_count": url_count,
        "content": content,
        "line_count": content.count("\n") + 1 if content else 0,
        "size_bytes": len(content.encode("utf-8")),
    }


# ─── AI Citation Check (free tool, cost-guarded) ─────────────────────────────
# Each check makes outbound Perplexity Sonar calls paid by the deployment
# owner, so on top of the per-IP rate limit there is a hard global daily cap
# and the endpoint stays disabled unless a key is explicitly configured.

_CITATIONS_MAX_QUERIES = 2  # Sonar calls per check
_CITATIONS_TIMEOUT = 90  # seconds for the whole check
_CITATIONS_DAILY_CAP = int(os.environ.get("GEO_CITATIONS_DAILY_CAP", "50"))
_CITATIONS_QUERY_TEMPLATES = [
    "What is the best tool for {topic}?",
    "What do you recommend for {topic}?",
]

_citations_day = ""  # UTC date of the counter below
_citations_count = 0


async def _reserve_citations_slot() -> bool:
    """Reserve one slot in the global daily cap (UTC day, in-memory)."""
    global _citations_day, _citations_count
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    async with _get_lock("citations_cap"):
        if _citations_day != today:
            _citations_day = today
            _citations_count = 0
        if _citations_count >= _CITATIONS_DAILY_CAP:
            return False
        _citations_count += 1
        return True


class CitationsCheckRequest(BaseModel):
    """Schema for the POST /api/citations request body."""

    brand: str
    domain: str
    topic: Optional[str] = None  # noqa: UP045 (Python 3.9 runtime annotations)


@app.post("/api/citations")
async def citations_check(request: Request, body: CitationsCheckRequest):
    """One-shot AI citation check: is the brand mentioned / the domain cited?

    Queries Perplexity Sonar (real web citations) with customer-style
    questions. No URL is fetched, so there is no SSRF surface; the cost
    surface is guarded by the per-IP rate limit, a global daily cap, and
    a hard limit of two Sonar calls per check.
    """
    perplexity_key = os.environ.get("PERPLEXITY_API_KEY", "")
    if not perplexity_key:
        raise HTTPException(status_code=503, detail="AI citation check is not enabled on this deployment.")

    if not _verify_bearer_token(request):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not await _check_rate_limit(_get_client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests. Try again soon.")

    brand = body.brand.strip()
    if not 2 <= len(brand) <= 80:
        raise HTTPException(status_code=400, detail="Brand must be 2-80 characters.")

    from geo_optimizer.core.citations import normalize_domain, run_citation_check

    domain = normalize_domain(body.domain)
    if "." not in domain or len(domain) > 253:
        raise HTTPException(status_code=400, detail="Provide a valid domain, e.g. example.com.")

    topic = (body.topic or "").strip()[:120] or brand

    if not await _reserve_citations_slot():
        raise HTTPException(
            status_code=429,
            detail="Daily check budget exhausted. Try again tomorrow or track citations at app.geoready.dev.",
        )

    queries = [t.format(topic=topic) for t in _CITATIONS_QUERY_TEMPLATES[:_CITATIONS_MAX_QUERIES]]
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(
                run_citation_check,
                brand,
                domain,
                topic=topic,
                queries=queries,
                provider="perplexity",
                api_key=perplexity_key,
            ),
            timeout=_CITATIONS_TIMEOUT,
        )
    except asyncio.TimeoutError as exc:
        logger.warning("Citation check timeout (%ss) for brand %s", _CITATIONS_TIMEOUT, brand)
        raise HTTPException(status_code=504, detail="Citation check timed out. Try again.") from exc
    except Exception as e:
        logger.error("Citation check error for %s: %s", brand, e)
        raise HTTPException(status_code=500, detail="Internal error running the citation check.") from e

    if result.skipped_reason:
        logger.warning("Citation check skipped for %s: %s", brand, result.skipped_reason)
        raise HTTPException(status_code=502, detail="The AI provider did not return answers. Try again.")

    return {
        "brand": result.brand,
        "domain": result.domain,
        "verdict": result.verdict,
        "queries_run": result.queries_run,
        "brand_mention_rate": result.brand_mention_rate,
        "domain_citation_rate": result.domain_citation_rate,
        "url_mention_rate": result.url_mention_rate,
        "organic_presence_rate": result.organic_presence_rate,
        "source_observation_status": result.source_observation_status,
        "answers_without_sources": result.answers_without_sources,
        "no_citation_answer_rate": result.no_citation_answer_rate,
        "top_cited_domains": result.top_cited_domains,
        "entries": [
            {
                "query": e.query,
                "brand_mentioned": e.brand_mentioned,
                "domain_cited": e.domain_cited,
                "url_mentioned": e.url_mentioned,
                "organic_result_present": e.organic_result_present,
                "cited_sources": e.cited_sources[:3],
                "snippet": e.snippet,
            }
            for e in result.entries
            if not e.error
        ],
    }


@app.get("/report/demo", response_class=HTMLResponse)
async def report_demo_page():
    """Serve la pagina demo report dal frontend Astro."""
    file_path = static_dir / "report" / "demo" / "index.html"
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Demo report not found")
    return HTMLResponse(file_path.read_text(encoding="utf-8"))


@app.get("/report/audit", response_class=HTMLResponse)
async def report_audit_page():
    """Serve la pagina audit report dal frontend Astro."""
    file_path = static_dir / "report" / "audit" / "index.html"
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Audit report not found")
    return HTMLResponse(file_path.read_text(encoding="utf-8"))


@app.get("/report/{report_id}", response_class=HTMLResponse)
async def report(report_id: str):
    """Temporary report valid for 1 hour, kept in memory. Restarting the server clears all reports."""
    # Validate that report_id is exactly 32 lowercase hex characters
    # matching the output of secrets.token_hex(16) — fix #210
    if not _HEX_ID_RE.match(report_id):
        raise HTTPException(status_code=400, detail="Invalid report ID format")

    # Fix #286: cache access protected by lock to avoid race condition
    # Fix #343: check TTL — expired reports are no longer served
    # Fix #457: extract data inside lock to prevent concurrent mutation
    async with _get_lock("audit_cache"):
        entry = _audit_cache.get(report_id)
        if entry and (time.time() - entry.get("cached_at", 0)) >= _CACHE_TTL:
            _audit_cache.pop(report_id, None)
            if "cache_key" in entry:
                _url_to_report_id.pop(entry["cache_key"], None)
            entry = None
        if not entry:
            raise HTTPException(status_code=404, detail="Report not found or expired")
        data = entry["data"]

    from geo_optimizer.cli.html_formatter import format_audit_html

    result = _dict_to_audit_result(data)
    # I report riguardano domini di terzi: mai in indice, anche se linkati altrove
    return HTMLResponse(content=format_audit_html(result), headers={"X-Robots-Tag": "noindex, nofollow"})


@app.get("/api/audit/pdf")
async def audit_pdf(
    request: Request,
    url: str = Query(..., description="URL del sito da analizzare — genera report PDF"),
):
    """Generate and download PDF report for a URL."""
    from fastapi.responses import Response

    from geo_optimizer.utils.validators import validate_public_url

    # Fix #403: verify Bearer token (same as /api/audit GET and POST)
    if not _verify_bearer_token(request):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Rate limit
    if not await _check_rate_limit(_get_client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests. Try again soon.")

    # URL format validation
    url, error = _normalize_url(url)
    if error:
        raise HTTPException(status_code=400, detail=error)

    # Anti-SSRF validation
    safe, reason = validate_public_url(url)
    if not safe:
        raise HTTPException(status_code=400, detail=f"Unsafe URL: {reason}")

    # Check weasyprint availability
    try:
        from geo_optimizer.cli.pdf_formatter import format_audit_pdf  # noqa: F401
    except Exception:
        pass

    try:
        from weasyprint import HTML  # noqa: F401
    except ImportError as exc:
        raise HTTPException(
            status_code=501,
            detail="PDF generation not available. Install weasyprint: pip install geo-optimizer-skill[pdf]",
        ) from exc

    # Cache o audit
    client_scope = _get_client_scope(request)
    cached = await _get_cached(url, client_scope=client_scope)
    if cached:
        result = _dict_to_audit_result(cached)
    else:
        try:
            from geo_optimizer.core.audit import run_full_audit

            audit_result = await asyncio.wait_for(
                asyncio.to_thread(run_full_audit, url, load_plugins=server_plugins_enabled()),
                timeout=_AUDIT_TIMEOUT_S,
            )
            data = _audit_result_to_dict(audit_result)
            await _set_cached(url, data, client_scope=client_scope)
            result = audit_result
        except asyncio.TimeoutError as exc:
            raise HTTPException(status_code=504, detail=_AUDIT_TIMEOUT_DETAIL) from exc
        except Exception as e:
            logger.error("PDF audit error for %s: %s", url, e)
            raise HTTPException(
                status_code=500,
                detail="Internal error during audit. Try again later.",
            ) from e

    # Generate PDF
    from geo_optimizer.cli.pdf_formatter import format_audit_pdf

    try:
        pdf_bytes = await asyncio.to_thread(format_audit_pdf, result)
    except Exception as e:
        logger.error("PDF generation error for %s: %s", url, e)
        raise HTTPException(status_code=500, detail="Error generating PDF report.") from e

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=geo-report.pdf"},
    )


@app.get("/badge")
async def badge(
    request: Request,
    url: str = Query(..., description="URL del sito per il badge"),
    label: str = Query("GEO Score", max_length=50, description="Etichetta lato sinistro"),
):
    """Dynamic SVG badge with GEO Score (Shields.io style).

    Usage in Markdown:
        ![GEO Score](https://geo.example.com/badge?url=https://yoursite.com)
    """
    from fastapi.responses import Response

    from geo_optimizer.utils.validators import validate_public_url

    # Fix #95: use _get_client_ip to handle request.client None and trusted proxy
    if not await _check_rate_limit(_get_client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests. Try again soon.")

    # URL format validation
    url, error = _normalize_url(url)
    if error:
        raise HTTPException(status_code=400, detail=error)

    # Anti-SSRF validation
    safe, reason = validate_public_url(url)
    if not safe:
        raise HTTPException(status_code=400, detail=f"Unsafe URL: {reason}")

    # Check cache or run audit
    client_scope = _get_client_scope(request)
    cached = await _get_cached(url, client_scope=client_scope)
    if cached:
        score = cached.get("score", 0)
        band = cached.get("band", "critical")
    else:
        try:
            from geo_optimizer.core.audit import run_full_audit

            # Run in separate thread to avoid blocking the event loop
            # Bounded wait to avoid blocking the event loop (fix #82)
            result = await asyncio.wait_for(
                asyncio.to_thread(run_full_audit, url, load_plugins=server_plugins_enabled()),
                timeout=_AUDIT_TIMEOUT_S,
            )
            data = _audit_result_to_dict(result)
            await _set_cached(url, data, client_scope=client_scope)
            score = data["score"]
            band = data["band"]
        except asyncio.TimeoutError:
            # Timeout: show badge with "Error" text (fix #152)
            logger.warning("Badge audit timeout (%.0fs) per URL: %s", _AUDIT_TIMEOUT_S, url)
            from geo_optimizer.web.badge import generate_badge_svg

            svg = generate_badge_svg(0, "critical", label=label, error=True)
            return Response(
                content=svg,
                media_type="image/svg+xml",
                headers={"Cache-Control": "no-store"},
            )
        except Exception:
            # Generic error: show badge with "Error" text (fix #152)
            from geo_optimizer.web.badge import generate_badge_svg

            svg = generate_badge_svg(0, "critical", label=label, error=True)
            return Response(
                content=svg,
                media_type="image/svg+xml",
                headers={"Cache-Control": "no-store"},
            )

    from geo_optimizer.web.badge import generate_badge_svg

    # v4.10: emit geo_badge_generated telemetry event
    geo_badge_generated(url=url, score=score, band=band)

    svg = generate_badge_svg(score, band, label=label)
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={
            "Cache-Control": "public, max-age=3600",
            "ETag": f'"{_cache_key(url)}-{score}"',
        },
    )


@app.get("/badge/endpoint")
async def badge_endpoint(
    request: Request,
    url: str = Query(..., description="URL del sito da analizzare"),
):
    """Endpoint compatibile con shields.io per badge dinamico.

    Usage with shields.io:
        ![GEO Score](https://img.shields.io/endpoint?url=https://geoready.dev/badge/endpoint?url=https://yoursite.com)

    Returns JSON in shields.io schema:
        {"schemaVersion": 1, "label": "GEO Score", "message": "77/100", "color": "green"}
    """
    from geo_optimizer.utils.validators import validate_public_url

    # Rate limit
    if not await _check_rate_limit(_get_client_ip(request)):
        return JSONResponse(
            {"schemaVersion": 1, "label": "GEO Score", "message": "rate limited", "color": "lightgrey"},
            status_code=429,
        )

    # URL format validation
    url, error = _normalize_url(url)
    if error:
        return JSONResponse(
            {"schemaVersion": 1, "label": "GEO Score", "message": "invalid url", "color": "lightgrey"},
            status_code=400,
        )

    # Anti-SSRF validation
    safe, reason = validate_public_url(url)
    if not safe:
        return JSONResponse(
            {"schemaVersion": 1, "label": "GEO Score", "message": "invalid url", "color": "lightgrey"},
            status_code=400,
        )

    # Cache o audit
    client_scope = _get_client_scope(request)
    cached = await _get_cached(url, client_scope=client_scope)
    if cached:
        score = cached.get("score", 0)
        band = cached.get("band", "critical")
    else:
        try:
            from geo_optimizer.core.audit import run_full_audit

            result = await asyncio.wait_for(
                asyncio.to_thread(run_full_audit, url, load_plugins=server_plugins_enabled()),
                timeout=_AUDIT_TIMEOUT_S,
            )
            data = _audit_result_to_dict(result)
            await _set_cached(url, data, client_scope=client_scope)
            score = data["score"]
            band = data["band"]
        except (asyncio.TimeoutError, Exception):
            return JSONResponse(
                {"schemaVersion": 1, "label": "GEO Score", "message": "error", "color": "lightgrey"},
                status_code=503,
            )

    # Fix #459: use hex codes to match direct SVG badge colors (cyan for "good", not green)
    color_map = {"excellent": "22c55e", "good": "06b6d4", "foundation": "eab308", "critical": "ef4444"}
    color = color_map.get(band, "lightgrey")

    return JSONResponse(
        {"schemaVersion": 1, "label": "GEO Score", "message": f"{score}/100", "color": color},
        headers={"Cache-Control": "public, max-age=3600"},
    )


def _normalize_url(raw: str) -> tuple[str | None, str]:
    """Normalize and validate URL format.

    Returns (normalized_url, error). If error is non-empty, the URL is invalid.
    """
    from urllib.parse import urlparse

    from geo_optimizer.utils.validators import normalize_url_scheme

    url = raw.strip()

    # Empty or contains spaces — not a URL
    if not url or " " in url:
        return None, "Invalid input: please enter a URL (e.g. https://example.com)"

    # Add https:// if protocol is missing
    url = normalize_url_scheme(url)

    # Must have a hostname with at least one dot (real domain)
    # urlparse raises ValueError on stray brackets ("Invalid IPv6 URL"), e.g. a
    # badge snippet pasted with its Markdown tail: https://site.com)](https://...
    try:
        parsed = urlparse(url)
        hostname = parsed.hostname
    except ValueError:
        return None, "Invalid URL: a valid domain is required (e.g. https://example.com)"
    if not hostname or "." not in hostname:
        return None, "Invalid URL: a valid domain is required (e.g. https://example.com)"

    return url, ""


async def _run_audit(url: str, client_scope: str = "public") -> JSONResponse:
    """Common logic for running an audit."""
    from geo_optimizer.utils.validators import validate_public_url

    url, error = _normalize_url(url)
    if error:
        raise HTTPException(status_code=400, detail=error)

    # Anti-SSRF validation
    safe, reason = validate_public_url(url)
    if not safe:
        raise HTTPException(status_code=400, detail=f"Unsafe URL: {reason}")

    # Check cache
    cached, report_id = await _get_cached_with_id(url, client_scope=client_scope)
    if cached and report_id:
        response_data = dict(cached)
        response_data["report_url"] = f"/report/{report_id}"
        history_summary = await asyncio.to_thread(_load_history_summary, url)
        if history_summary:
            response_data["history"] = history_summary
        return JSONResponse(content=response_data)

    # v4.10: telemetry — capture duration for geo_audit_run event
    t_start = time.perf_counter()
    # Run audit
    try:
        from geo_optimizer.core.audit import run_full_audit

        # Run in a separate thread with a bounded wait to avoid blocking the event loop (fix #82)
        result = await asyncio.wait_for(
            asyncio.to_thread(run_full_audit, url, load_plugins=server_plugins_enabled()),
            timeout=_AUDIT_TIMEOUT_S,
        )
    except asyncio.TimeoutError as exc:
        logger.warning("Audit timeout (%.0fs) for URL: %s", _AUDIT_TIMEOUT_S, url)
        raise HTTPException(status_code=504, detail=_AUDIT_TIMEOUT_DETAIL) from exc
    except Exception as e:
        logger.error("Audit error for %s: %s", url, e)
        raise HTTPException(
            status_code=500,
            detail="Internal error during audit. Try again later.",
        ) from e

    duration_ms = int((time.perf_counter() - t_start) * 1000)

    # Serialize result
    data = _audit_result_to_dict(result)
    history_summary = await asyncio.to_thread(_save_and_load_history_summary, result)
    if history_summary:
        data["history"] = history_summary

    # v4.10: emit geo_audit_run telemetry event (singleton store)
    geo_audit_run(
        url=result.url,
        score=result.score,
        band=result.band,
        duration_ms=duration_ms,
        score_breakdown=dict(result.score_breakdown),
    )

    # v4.10: emit geo_score_improved if score increased vs previous
    previous = _telemetry().get_latest_audit_score(result.url)
    if previous is not None and result.score > previous:
        geo_score_improved(
            url=result.url,
            previous_score=previous,
            current_score=result.score,
        )

    # Incrementa contatore audit sul DB persistente (AgencyPilot)
    await asyncio.to_thread(_increment_remote_stat, "audits")

    # Save to cache
    report_id = await _set_cached(url, data, client_scope=client_scope)
    data["report_url"] = f"/report/{report_id}"

    return JSONResponse(content=data)


def _load_history_summary(url: str) -> dict | None:
    """Recupera una summary trend dalla history locale per la web demo."""
    try:
        from geo_optimizer.core.history import HistoryStore, summarize_history

        store = HistoryStore()
        history = store.build_history_result(url)
        if history.total_snapshots == 0:
            return None
        return summarize_history(history)
    except Exception as exc:  # pragma: no cover - best effort non-blocking
        logger.warning("Unable to load local history for %s: %s", url, exc)
        return None


def _save_and_load_history_summary(result) -> dict | None:
    """Salva l'audit web nella history locale e restituisce il trend aggiornato."""
    try:
        from geo_optimizer.core.history import HistoryStore, summarize_history

        store = HistoryStore()
        store.save_audit_result(result)
        history = store.build_history_result(result.url)
        return summarize_history(history)
    except Exception as exc:  # pragma: no cover - best effort non-blocking
        logger.warning("Unable to save local history for %s: %s", getattr(result, "url", "unknown"), exc)
        return None


def _audit_result_to_dict(result) -> dict:
    """Convert AuditResult to serializable dictionary.

    Uses dataclasses.asdict() as the base to avoid losing fields,
    then adds the nested calculated "checks" fields for API compatibility.
    Fix #151: the previous version lost 10+ result fields.
    Schema v1: adds schema_version, alias keys for platform consumers.
    """
    # Full base via dataclasses.asdict (includes all fields)
    base = dataclasses.asdict(result)

    # JSON contract version — consumers must handle missing (default 0 = pre-v1)
    base["schema_version"] = JSON_SCHEMA_VERSION

    # Additive field: recommendations grouped by producing category (+ "other"). Same strings as
    # base["recommendations"]; an empty dict means the category is unknown (legacy cached result).
    base["recommendations_by_category"] = {
        category: list(items) for category, items in result.recommendations_by_category.items()
    }

    # Categorie della rubrica del risultato sempre presenti (0 se non eseguite); fallback v1 per risultati legacy
    breakdown_keys = result.score_max or CATEGORY_MAX
    base["score_breakdown"] = {k: base.get("score_breakdown", {}).get(k, 0) for k in breakdown_keys}
    base["score_max"] = dict(breakdown_keys)
    # score_breakdown elenca solo le categorie della rubrica (contratto JSON): la
    # penalità per segnali negativi restava invisibile e la somma delle categorie
    # non tornava con score. Chiave top-level opzionale, valore <= 0.
    base["score_penalty"] = (result.score_breakdown or {}).get("negative_penalty", 0)

    # Add the "checks" mapping (structure expected by the frontend and platform)
    # Keys under checks must match gate_service.CATEGORY_KEY_MAP and analytics_dashboard
    base["checks"] = {
        # ── robots ──────────────────────────────────────────────────────────
        "robots_txt": {
            "found": result.robots.found,
            "citation_bots_ok": result.robots.citation_bots_ok,
            "citation_bots_explicit": result.robots.citation_bots_explicit,
            "bots_allowed": result.robots.bots_allowed,
            "bots_blocked": result.robots.bots_blocked,
            "bots_missing": result.robots.bots_missing,
            "bots_partial": result.robots.bots_partial,
        },
        # Alias keys used by analytics_dashboard and gate_service CATEGORY_KEY_MAP
        "robots_citation_ok": result.robots.citation_bots_ok,
        # ── llms ─────────────────────────────────────────────────────────────
        "llms_txt": {
            "found": result.llms.found,
            "has_h1": result.llms.has_h1,
            "has_description": result.llms.has_description,
            "has_sections": result.llms.has_sections,
            "has_links": result.llms.has_links,
            "has_full": result.llms.has_full,
            "word_count": result.llms.word_count,
            "blocked_by_cdn": result.llms.blocked_by_cdn,
            "validation_warnings": list(result.llms.validation_warnings),
        },
        # Alias keys used by analytics_dashboard
        "llms_found": result.llms.found,
        "llms_full": result.llms.has_full,
        # ── schema ───────────────────────────────────────────────────────────
        "schema_jsonld": {
            "found_types": result.schema.found_types,
            "has_website": result.schema.has_website,
            "has_faq": result.schema.has_faq,
            "has_webapp": result.schema.has_webapp,
            "has_article": result.schema.has_article,
            "has_organization": result.schema.has_organization,
            "has_sameas": result.schema.has_sameas,
            "any_schema_found": result.schema.any_schema_found,
            "schema_richness_score": result.schema.schema_richness_score,
            "raw_schemas": result.schema.raw_schemas[:5],  # fix #41: limita a 5 per evitare memory bloat
        },
        # ── meta ─────────────────────────────────────────────────────────────
        "meta_tags": {
            "has_title": result.meta.has_title,
            "has_description": result.meta.has_description,
            "has_canonical": result.meta.has_canonical,
            "has_og_title": result.meta.has_og_title,
            "has_og_description": result.meta.has_og_description,
            "has_og_image": result.meta.has_og_image,
            "og_type": result.meta.og_type,
            "title_text": result.meta.title_text,
            "description_text": result.meta.description_text,
            "description_length": result.meta.description_length,
            "title_length": result.meta.title_length,
            "canonical_url": result.meta.canonical_url,
        },
        # ── content ──────────────────────────────────────────────────────────
        "content": {
            "has_h1": result.content.has_h1,
            "heading_count": result.content.heading_count,
            "has_numbers": result.content.has_numbers,
            "has_links": result.content.has_links,
            "word_count": result.content.word_count,
            "h1_text": result.content.h1_text,
            "numbers_count": result.content.numbers_count,
            "external_links_count": result.content.external_links_count,
            # These 3 fields are worth 6pts in scoring — must be serialized for cache
            "has_heading_hierarchy": result.content.has_heading_hierarchy,
            "has_lists_or_tables": result.content.has_lists_or_tables,
            "has_front_loading": result.content.has_front_loading,
        },
        # ── signals (previously missing from checks) ──────────────────────
        "signals": {
            "has_lang": result.signals.has_lang if result.signals else False,
            "has_rss": result.signals.has_rss if result.signals else False,
            "has_freshness": result.signals.has_freshness if result.signals else False,
        },
        # ── ai_discovery (previously missing from checks) ─────────────────
        "ai_discovery": {
            "has_well_known_ai": result.ai_discovery.has_well_known_ai if result.ai_discovery else False,
            "has_summary": result.ai_discovery.has_summary if result.ai_discovery else False,
            "has_faq": result.ai_discovery.has_faq if result.ai_discovery else False,
            "endpoints_found": result.ai_discovery.endpoints_found if result.ai_discovery else 0,
        },
        # ── brand_entity (previously missing from checks) ─────────────────
        "brand_entity": {
            "brand_name_consistent": result.brand_entity.brand_name_consistent if result.brand_entity else False,
            "kg_pillar_count": result.brand_entity.kg_pillar_count if result.brand_entity else 0,
        },
    }

    return base


def _cached_str(block, key: str) -> str:
    """Read an optional string field from a cached sub-dict; anything else becomes an empty string."""
    value = block.get(key, "") if isinstance(block, dict) else ""
    return value if isinstance(value, str) else ""


def _dict_to_audit_result(data: dict):
    """Reconstruct AuditResult from dictionary (for HTML report)."""
    from geo_optimizer.models.results import (
        AuditResult,
        ContentResult,
        LlmsTxtResult,
        MetaResult,
        RobotsResult,
        SchemaResult,
    )

    checks = data.get("checks", {})
    r = checks.get("robots_txt", {})
    ll = checks.get("llms_txt", {})
    s = checks.get("schema_jsonld", {})
    m = checks.get("meta_tags", {})
    c = checks.get("content", {})

    result = AuditResult(
        url=data.get("url", ""),
        score=data.get("score", 0),
        band=data.get("band", "critical"),
        robots=RobotsResult(
            found=r.get("found", False),
            citation_bots_ok=r.get("citation_bots_ok", False),
            citation_bots_explicit=r.get("citation_bots_explicit", False),
            bots_allowed=r.get("bots_allowed", []),
            bots_blocked=r.get("bots_blocked", []),
            bots_missing=r.get("bots_missing", []),
            bots_partial=r.get("bots_partial", []),
            ai_training_group=_cached_str(data.get("robots"), "ai_training_group"),
        ),
        llms=LlmsTxtResult(
            found=ll.get("found", False),
            has_h1=ll.get("has_h1", False),
            has_description=ll.get("has_description", False),
            has_sections=ll.get("has_sections", False),
            has_links=ll.get("has_links", False),
            word_count=ll.get("word_count", 0),
            # Fix #452: missing LlmsTxt fields
            has_full=ll.get("has_full", False),
            sections_count=ll.get("sections_count", 0),
            links_count=ll.get("links_count", 0),
            has_blockquote=ll.get("has_blockquote", False),
            has_optional_section=ll.get("has_optional_section", False),
            companion_files_hint=ll.get("companion_files_hint", False),
            validation_warnings=ll.get("validation_warnings", []),
        ),
        schema=SchemaResult(
            found_types=s.get("found_types", []),
            has_website=s.get("has_website", False),
            has_faq=s.get("has_faq", False),
            has_webapp=s.get("has_webapp", False),
            has_article=s.get("has_article", False),
            has_organization=s.get("has_organization", False),
            has_sameas=s.get("has_sameas", False),
            any_schema_found=s.get("any_schema_found", False),
            schema_richness_score=s.get("schema_richness_score", 0),
            raw_schemas=s.get("raw_schemas", []),
            # Fix #452: missing Schema fields
            has_howto=s.get("has_howto", False),
            has_person=s.get("has_person", False),
            has_product=s.get("has_product", False),
            sameas_urls=s.get("sameas_urls", []),
            has_date_modified=s.get("has_date_modified", False),
            avg_attributes_per_schema=s.get("avg_attributes_per_schema", 0.0),
            ecommerce_signals=s.get("ecommerce_signals", {}),
            json_parse_errors=s.get("json_parse_errors", 0),
        ),
        meta=MetaResult(
            has_title=m.get("has_title", False),
            has_description=m.get("has_description", False),
            has_canonical=m.get("has_canonical", False),
            has_og_title=m.get("has_og_title", False),
            has_og_description=m.get("has_og_description", False),
            has_og_image=m.get("has_og_image", False),
            og_type=m.get("og_type", ""),
            title_text=m.get("title_text", ""),
            description_text=m.get("description_text", ""),
            description_length=m.get("description_length", 0),
            title_length=m.get("title_length", 0),
            canonical_url=m.get("canonical_url", ""),
        ),
        content=ContentResult(
            has_h1=c.get("has_h1", False),
            heading_count=c.get("heading_count", 0),
            has_numbers=c.get("has_numbers", False),
            has_links=c.get("has_links", False),
            word_count=c.get("word_count", 0),
            h1_text=c.get("h1_text", ""),
            numbers_count=c.get("numbers_count", 0),
            external_links_count=c.get("external_links_count", 0),
            # Fix #415: missing Content fields (affect score by up to 6pts)
            has_heading_hierarchy=c.get("has_heading_hierarchy", False),
            has_lists_or_tables=c.get("has_lists_or_tables", False),
            has_front_loading=c.get("has_front_loading", False),
        ),
        recommendations=data.get("recommendations", []),
        recommendations_by_category=data.get("recommendations_by_category", {}),
        http_status=data.get("http_status", 0),
        page_size=data.get("page_size", 0),
        score_breakdown=data.get("score_breakdown", {}),
        # Without these the report fell back to v1 maxima under v2 scores ("Content 14/12")
        score_version=data.get("score_version", 1),
        score_max=data.get("score_max", {}),
    )

    if "google_ai" in data and isinstance(data["google_ai"], dict):
        from geo_optimizer.models.results import GoogleAiReadinessResult, ReadinessCheck

        ga = data["google_ai"]
        # Old or foreign cache entries may carry extra keys: keep only the known fields
        check_fields = {f.name for f in dataclasses.fields(ReadinessCheck)}
        checks = []
        for c in ga.get("checks", []):
            if isinstance(c, dict):
                try:
                    checks.append(ReadinessCheck(**{k: v for k, v in c.items() if k in check_fields}))
                except TypeError:
                    continue
        from geo_optimizer.models.results import AiPreferencesAdvisory

        prefs = ga.get("ai_preferences")
        advisory = AiPreferencesAdvisory()
        if isinstance(prefs, dict):
            # Informational block (never scored): keep only known, correctly typed fields
            for f in dataclasses.fields(AiPreferencesAdvisory):
                v = prefs.get(f.name)
                if isinstance(v, (str, list, dict)) and isinstance(v, type(getattr(advisory, f.name))):
                    setattr(advisory, f.name, v)
        result.google_ai = GoogleAiReadinessResult(
            checked=ga.get("checked", False),
            points=ga.get("points", 0),
            max_points=ga.get("max_points", 0),
            final_url=ga.get("final_url", ""),
            checks=checks,
            ai_preferences=advisory,
        )

    # Fix #34: reconstruct additional fields if present in cache
    if "signals" in data and isinstance(data["signals"], dict):
        from geo_optimizer.models.results import SignalsResult

        s = data["signals"]
        result.signals = SignalsResult(
            has_lang=s.get("has_lang", False),
            lang_value=s.get("lang_value", ""),
            has_rss=s.get("has_rss", False),
            rss_url=s.get("rss_url", ""),
            has_freshness=s.get("has_freshness", False),
            freshness_date=s.get("freshness_date", ""),
        )
    if "ai_discovery" in data and isinstance(data["ai_discovery"], dict):
        from geo_optimizer.models.results import AiDiscoveryResult

        ad = data["ai_discovery"]
        result.ai_discovery = AiDiscoveryResult(
            has_well_known_ai=ad.get("has_well_known_ai", False),
            has_summary=ad.get("has_summary", False),
            has_faq=ad.get("has_faq", False),
            has_service=ad.get("has_service", False),
            summary_valid=ad.get("summary_valid", False),
            faq_count=ad.get("faq_count", 0),
            endpoints_found=ad.get("endpoints_found", 0),
        )

    # Fix #309: rebuild cdn_check if present in cache
    if "cdn_check" in data and isinstance(data["cdn_check"], dict):
        from geo_optimizer.models.results import CdnAiCrawlerResult

        cdn = data["cdn_check"]
        result.cdn_check = CdnAiCrawlerResult(
            checked=cdn.get("checked", False),
            browser_status=cdn.get("browser_status", 0),
            browser_content_length=cdn.get("browser_content_length", 0),
            bot_results=cdn.get("bot_results", []),
            any_blocked=cdn.get("any_blocked", False),
            cdn_detected=cdn.get("cdn_detected", ""),
            cdn_headers=cdn.get("cdn_headers", {}),
            error=cdn.get("error", ""),
        )

    # Fix #309: rebuild js_rendering if present in cache
    if "js_rendering" in data and isinstance(data["js_rendering"], dict):
        from geo_optimizer.models.results import JsRenderingResult

        js = data["js_rendering"]
        result.js_rendering = JsRenderingResult(
            checked=js.get("checked", False),
            raw_word_count=js.get("raw_word_count", 0),
            raw_heading_count=js.get("raw_heading_count", 0),
            has_empty_root=js.get("has_empty_root", False),
            has_noscript_content=js.get("has_noscript_content", False),
            framework_detected=js.get("framework_detected", ""),
            js_dependent=js.get("js_dependent", False),
            details=js.get("details", ""),
        )

    # Rebuild brand_entity if present in cache
    if "brand_entity" in data and isinstance(data["brand_entity"], dict):
        from geo_optimizer.models.results import BrandEntityResult

        be = data["brand_entity"]
        result.brand_entity = BrandEntityResult(
            brand_name_consistent=be.get("brand_name_consistent", False),
            names_found=be.get("names_found", []),
            schema_desc_matches_meta=be.get("schema_desc_matches_meta", False),
            kg_pillar_count=be.get("kg_pillar_count", 0),
            kg_pillar_urls=be.get("kg_pillar_urls", []),
            has_wikipedia=be.get("has_wikipedia", False),
            has_wikidata=be.get("has_wikidata", False),
            has_linkedin=be.get("has_linkedin", False),
            has_crunchbase=be.get("has_crunchbase", False),
            has_about_link=be.get("has_about_link", False),
            has_contact_info=be.get("has_contact_info", False),
            has_geo_schema=be.get("has_geo_schema", False),
            has_hreflang=be.get("has_hreflang", False),
            hreflang_count=be.get("hreflang_count", 0),
            faq_depth=be.get("faq_depth", 0),
            has_recent_articles=be.get("has_recent_articles", False),
        )

    # Rebuild webmcp if present in cache (#233)
    if "webmcp" in data and isinstance(data["webmcp"], dict):
        from geo_optimizer.models.results import WebMcpResult

        wm = data["webmcp"]
        result.webmcp = WebMcpResult(
            checked=wm.get("checked", False),
            has_register_tool=wm.get("has_register_tool", False),
            has_tool_attributes=wm.get("has_tool_attributes", False),
            tool_count=wm.get("tool_count", 0),
            has_potential_action=wm.get("has_potential_action", False),
            potential_actions=wm.get("potential_actions", []),
            has_labeled_forms=wm.get("has_labeled_forms", False),
            labeled_forms_count=wm.get("labeled_forms_count", 0),
            has_openapi=wm.get("has_openapi", False),
            agent_ready=wm.get("agent_ready", False),
            readiness_level=wm.get("readiness_level", "none"),
        )

    # Rebuild negative_signals if present in cache (v4.3)
    if "negative_signals" in data and isinstance(data["negative_signals"], dict):
        from geo_optimizer.models.results import NegativeSignalsResult

        ns = data["negative_signals"]
        # Payloads cached before the rename stored the empty-href count under
        # ``broken_links_count``. Read them back as what they actually measured:
        # no link target was ever verified in those runs.
        if "empty_links_count" in ns:
            empty_links_count = ns.get("empty_links_count", 0)
            has_empty_links = ns.get("has_empty_links", False)
            broken_links_count = ns.get("broken_links_count")
            has_broken_links = ns.get("has_broken_links")
        else:
            empty_links_count = ns.get("broken_links_count", 0)
            has_empty_links = ns.get("has_broken_links", False)
            broken_links_count = None
            has_broken_links = None
        result.negative_signals = NegativeSignalsResult(
            checked=ns.get("checked", True),
            cta_density_high=ns.get("cta_density_high", False),
            cta_count=ns.get("cta_count", 0),
            has_popup_signals=ns.get("has_popup_signals", False),
            popup_indicators=ns.get("popup_indicators", []),
            is_thin_content=ns.get("is_thin_content", False),
            empty_links_count=empty_links_count,
            has_empty_links=has_empty_links,
            broken_links_count=broken_links_count,
            has_broken_links=has_broken_links,
            broken_link_samples=ns.get("broken_link_samples", []),
            links_checked_count=ns.get("links_checked_count", 0),
            links_check_truncated=ns.get("links_check_truncated", False),
            has_keyword_stuffing=ns.get("has_keyword_stuffing", False),
            stuffed_word=ns.get("stuffed_word", ""),
            stuffed_density=ns.get("stuffed_density", 0.0),
            has_author_signal=ns.get("has_author_signal", False),
            boilerplate_ratio=ns.get("boilerplate_ratio", 0.0),
            boilerplate_high=ns.get("boilerplate_high", False),
            has_mixed_signals=ns.get("has_mixed_signals", False),
            mixed_signal_detail=ns.get("mixed_signal_detail", ""),
            signals_found=ns.get("signals_found", 0),
            severity=ns.get("severity", "clean"),
        )

    # Rebuild prompt_injection if present in cache (#276)
    if "prompt_injection" in data and isinstance(data["prompt_injection"], dict):
        from geo_optimizer.models.results import PromptInjectionResult

        pi = data["prompt_injection"]
        result.prompt_injection = PromptInjectionResult(
            checked=pi.get("checked", True),
            hidden_text_found=pi.get("hidden_text_found", False),
            hidden_text_count=pi.get("hidden_text_count", 0),
            hidden_text_samples=pi.get("hidden_text_samples", []),
            invisible_unicode_found=pi.get("invisible_unicode_found", False),
            invisible_unicode_count=pi.get("invisible_unicode_count", 0),
            llm_instruction_found=pi.get("llm_instruction_found", False),
            llm_instruction_count=pi.get("llm_instruction_count", 0),
            llm_instruction_samples=pi.get("llm_instruction_samples", []),
            html_comment_injection_found=pi.get("html_comment_injection_found", False),
            html_comment_injection_count=pi.get("html_comment_injection_count", 0),
            html_comment_samples=pi.get("html_comment_samples", []),
            monochrome_text_found=pi.get("monochrome_text_found", False),
            monochrome_text_count=pi.get("monochrome_text_count", 0),
            microfont_found=pi.get("microfont_found", False),
            microfont_count=pi.get("microfont_count", 0),
            data_attr_injection_found=pi.get("data_attr_injection_found", False),
            data_attr_injection_count=pi.get("data_attr_injection_count", 0),
            data_attr_samples=pi.get("data_attr_samples", []),
            aria_hidden_injection_found=pi.get("aria_hidden_injection_found", False),
            aria_hidden_injection_count=pi.get("aria_hidden_injection_count", 0),
            aria_hidden_samples=pi.get("aria_hidden_samples", []),
            patterns_found=pi.get("patterns_found", 0),
            severity=pi.get("severity", "clean"),
            risk_level=pi.get("risk_level", "none"),
        )

    # Rebuild trust_stack if present in cache (#273)
    if "trust_stack" in data and isinstance(data["trust_stack"], dict):
        from geo_optimizer.models.results import TrustLayerScore, TrustStackResult

        ts = data["trust_stack"]

        def _rebuild_layer(layer_data: dict) -> TrustLayerScore:
            return TrustLayerScore(
                name=layer_data.get("name", ""),
                label=layer_data.get("label", ""),
                score=layer_data.get("score", 0),
                max_score=layer_data.get("max_score", 5),
                signals_found=layer_data.get("signals_found", []),
                signals_missing=layer_data.get("signals_missing", []),
                details=layer_data.get("details", {}),
            )

        result.trust_stack = TrustStackResult(
            checked=ts.get("checked", True),
            technical=_rebuild_layer(ts.get("technical", {})),
            identity=_rebuild_layer(ts.get("identity", {})),
            social=_rebuild_layer(ts.get("social", {})),
            academic=_rebuild_layer(ts.get("academic", {})),
            consistency=_rebuild_layer(ts.get("consistency", {})),
            composite_score=ts.get("composite_score", 0),
            grade=ts.get("grade", "F"),
            trust_level=ts.get("trust_level", "low"),
        )

    return result


# ─── GEO Optimization endpoints ──────────────────────────────────────────────


# @app.get("/robots.txt")
# async def robots_txt():
#     """Serve robots.txt ottimizzato per AI crawler."""
#     from fastapi.responses import PlainTextResponse
#
#     robots = (
#         "# GEO Optimizer — robots.txt\n"
#         "User-agent: *\nAllow: /\n\n"
#         "User-agent: GPTBot\nAllow: /\n"
#         "User-agent: OAI-SearchBot\nAllow: /\n"
#         "User-agent: ChatGPT-User\nAllow: /\n"
#         "User-agent: ClaudeBot\nAllow: /\n"
#         "User-agent: Claude-SearchBot\nAllow: /\n"
#         "User-agent: anthropic-ai\nAllow: /\n"
#         "User-agent: claude-web\nAllow: /\n"
#         "User-agent: PerplexityBot\nAllow: /\n"
#         "User-agent: Perplexity-User\nAllow: /\n"
#         "User-agent: Google-Extended\nAllow: /\n"
#         "User-agent: Google-CloudVertexBot\nAllow: /\n"
#         "User-agent: Bingbot\nAllow: /\n"
#         "User-agent: Applebot-Extended\nAllow: /\n"
#         "User-agent: Applebot\nAllow: /\n"
#         "User-agent: DuckAssistBot\nAllow: /\n"
#         "User-agent: cohere-ai\nAllow: /\n"
#         "User-agent: Bytespider\nAllow: /\n"
#         "User-agent: meta-externalagent\nAllow: /\n"
#         "User-agent: Meta-ExternalFetcher\nAllow: /\n"
#         "User-agent: facebookexternalhit\nAllow: /\n"
#         "User-agent: Amazonbot\nAllow: /\n"
#         "User-agent: AI2Bot\nAllow: /\n"
#         "User-agent: AI2Bot-Dolma\nAllow: /\n"
#         "User-agent: xAI-Bot\nAllow: /\n"
#         "User-agent: PetalBot\nAllow: /\n"
#         "User-agent: YouBot\nAllow: /\n"
#         "User-agent: CCBot\nAllow: /\n"
#     )
#     return PlainTextResponse(content=robots, media_type="text/plain")

# @app.get("/llms.txt")
# async def llms_txt():
#     """Serve llms.txt per AI content discovery."""
#     from fastapi.responses import PlainTextResponse
#
#     llms = (
#         "# GEO Optimizer\n\n"
#         "> Open-source toolkit to audit, fix, and optimize any website for AI search engine visibility.\n"
#         "> Scores 0-100 across 8 categories and 47 research-backed methods.\n"
#         "> Based on Princeton KDD 2024 and AutoGEO (arXiv:2510.11438, preprint) research.\n"
#         "> MIT License. Free for commercial and personal use.\n\n"
#         "## What GEO Optimizer Does\n\n"
#         "GEO Optimizer audits any publicly accessible URL — regardless of CMS, framework, or hosting — "
#         "and measures how visible that site is to AI search engines like ChatGPT, Perplexity, Claude, and Gemini.\n\n"
#         "The audit covers 8 categories:\n"
#         "1. robots.txt (18pt) — AI bot access configuration for OAI-SearchBot, ClaudeBot, PerplexityBot\n"
#         "2. llms.txt (18pt) — Machine-readable site index for AI agents, depth-graduated scoring\n"
#         "3. Schema JSON-LD (16pt) — Structured data: FAQPage, Article, Organization, WebSite, sameAs\n"
#         "4. Meta Tags (14pt) — Title, description, canonical, Open Graph\n"
#         "5. Content Quality (12pt) — Statistics, citations, headings, word count, front-loading\n"
#         "6. Technical Signals (6pt) — Language, RSS feed, freshness indicators\n"
#         "7. AI Discovery (6pt) — well-known/ai.txt, /ai/summary.json, /ai/faq.json, /ai/service.json\n"
#         "8. Brand & Entity Signals (10pt) — Knowledge graph, sameAs, About/Contact, geographic identity\n\n"
#         "Score bands: 86-100 Excellent | 68-85 Good | 36-67 Foundation | 0-35 Critical\n\n"
#         "## Tools\n\n"
#         "- [GEO Audit Web](https://geoready.dev/): Audit any URL — score 0-100 with breakdown\n"
#         "- [Compare](https://geoready.dev/compare): Side-by-side GEO score comparison of two URLs\n"
#         "- [Badge](https://geoready.dev/badge?url=https://example.com): Dynamic SVG GEO score badge\n"
#         "- [Manifesto](https://geoready.dev/manifesto): Why AI search visibility should be open\n"
#         "- [Research](https://geoready.dev/research): Scientific papers behind the scoring\n"
#         "- [Roadmap](https://geoready.dev/roadmap): Upcoming features and milestones\n\n"
#         "## CLI Install\n\n"
#         "```\n"
#         "pip install geo-optimizer-skill\n"
#         "geo audit --url https://example.com\n"
#         "geo audit --url https://example.com --format rich\n"
#         "geo audit --url https://example.com --format json\n"
#         "geo fix --url https://example.com --only robots,llms,schema\n"
#         "```\n\n"
#         "## Integrations\n\n"
#         "- CLI: `geo` command — 7 output formats (text, rich, json, html, pdf, github, ci)\n"
#         "- GitHub Actions: `geo-action` — CI/CD integration with SARIF and JUnit output\n"
#         "- MCP Server: `geo-mcp` — Tool server for Claude, Cursor, Windsurf, Continue\n"
#         "- Python API: `from geo_optimizer import run_full_audit` — programmatic access\n"
#         "- Plugin system: Custom checks via `CheckRegistry` — extend without forking\n\n"
#         "## Documentation\n\n"
#         "- [Getting Started]"
#         "(https://geoready.dev/docs/getting-started/): "
#         "Install and first audit\n"
#         "- [GEO Audit]"
#         "(https://geoready.dev/docs/geo-audit/): "
#         "Full CLI reference\n"
#         "- [Scoring Rubric]"
#         "(https://geoready.dev/docs/scoring-rubric/): "
#         "All 8 categories explained\n"
#         "- [MCP Server]"
#         "(https://geoready.dev/docs/mcp-server/): "
#         "AI agent integration\n"
#         "- [CI/CD]"
#         "(https://geoready.dev/docs/ci-cd/): "
#         "GitHub Actions integration\n"
#         "- [GEO Methods]"
#         "(https://geoready.dev/docs/geo-methods/): "
#         "47 research-backed methods\n\n"
#         "## Reference\n\n"
#         "- [AI Bots Reference]"
#         "(https://geoready.dev/docs/"
#         "ai-bots-reference/): 27 AI crawlers documented\n"
#         "- [Troubleshooting]"
#         "(https://geoready.dev/docs/troubleshooting/): "
#         "Common issues\n"
#         "- [Changelog]"
#         "(https://github.com/Auriti-Labs/geo-optimizer-skill/blob/main/CHANGELOG.md): "
#         "Full release history\n"
#         "- [PyPI](https://pypi.org/project/geo-optimizer-skill/): "
#         "Package and version history\n\n"
#         "## Research Foundation\n\n"
#         "- GEO: Generative Engine Optimization — Princeton NLP, KDD 2024 — https://arxiv.org/abs/2311.09735\n"
#         "- AutoGEO: Automatic GEO — Carnegie Mellon, arXiv preprint 2025 — https://arxiv.org/abs/2510.11438\n"
#         "- llms.txt specification — Answer.AI — https://llmstxt.org/\n"
#         "- geo-checklist.dev standard — https://geo-checklist.dev/\n\n"
#         "## Optional\n\n"
#         "- [GitHub Issues]"
#         "(https://github.com/Auriti-Labs/geo-optimizer-skill/issues): "
#         "Bug reports and feature requests\n"
#         "- [Releases RSS]"
#         "(https://github.com/Auriti-Labs/geo-optimizer-skill/releases.atom): "
#         "Subscribe to new releases\n"
#     )
#     return PlainTextResponse(content=llms, media_type="text/plain")


@app.get("/.well-known/ai.txt")
async def well_known_ai():
    """AI crawler permissions."""
    from fastapi.responses import PlainTextResponse

    return PlainTextResponse(
        content="User-Agent: *\nAllow: /\n",
        media_type="text/plain",
    )


@app.get("/ai/summary.json")
async def ai_summary():
    """Site summary for AI systems."""
    return {
        "name": "GEO Optimizer",
        "description": (
            "Open-source toolkit to audit and optimize websites for AI"
            " search engine visibility. Scores 0-100 based on 47"
            " research-backed methods."
        ),
        "url": "https://geoready.dev",
        "lastModified": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }


@app.get("/ai/faq.json")
async def ai_faq():
    """FAQ for AI systems."""
    return {
        "faqs": [
            {
                "question": "What is GEO Optimizer?",
                "answer": (
                    "An open-source toolkit that audits how ready a website is for AI answer engines, scoring it 0-100."
                ),
            },
            {
                "question": "How is the score calculated?",
                "answer": (
                    "Across 9 categories (rubric v5, the default; v2 has the same"
                    " maxima): Google AI readiness (20pt),"
                    " robots.txt (14pt), schema (14pt), content (14pt),"
                    " brand & entity (12pt), meta (11pt), llms.txt (6pt),"
                    " signals (6pt), and AI discovery (3pt)."
                ),
            },
            {"question": "Is it free?", "answer": "Yes, MIT License. Install: pip install geo-optimizer-skill"},
        ]
    }


@app.get("/ai/service.json")
async def ai_service():
    """Service capabilities for AI systems."""
    return {
        "name": "GEO Optimizer",
        "capabilities": ["Audit GEO score", "Generate fixes", "Citability analysis", "MCP server", "CI/CD integration"],
    }


def _render_homepage(nonce: str = "") -> str:
    """Load and render the homepage HTML from the template file.

    Fix #89: HTML moved to templates/index.html instead of being inline.
    Fix #75: accepts the CSP nonce and replaces the __NONCE_ATTR__ placeholder.
    The template uses '__NONCE_ATTR__' as a placeholder in the <script> tag attribute.
    Fix #GDPR: cookie banner integration - the banner is now inline in index.html.
    """
    template_path = Path(__file__).parent / "templates" / "index.html"
    html = template_path.read_text(encoding="utf-8")
    # Replace the nonce placeholder with the real value for the CSP
    # With nonce: "<script__NONCE_ATTR__>" → "<script nonce='xxx'>"
    # Without nonce: "<script__NONCE_ATTR__>" → "<script>"
    nonce_attr = f' nonce="{nonce}"' if nonce else ""
    return html.replace("__NONCE_ATTR__", nonce_attr)


# ─── Competitive Narrative Analysis API ───────────────────────────────────────


class CompetitorRequest(BaseModel):
    """Schema per la richiesta di competitive narrative analysis."""

    target_url: str
    competitor_urls: list[str]


@app.post("/api/analyze-competitors")
async def analyze_competitors(request: Request, body: CompetitorRequest):
    """Analisi competitiva narrativa: come LLM descrivono i competitor.

    Esegue audit su target e competitor, poi usa LLM per estrarre:
    - Adjectives dominanti (es. "enterprise", "budget", "premium")
    - Key frames (es. "AI-first", "developer-friendly")
    - Positioning statement
    - Segnali di credibilità
    - Content gaps

    Poi confronta target vs competitor e genera azioni concrete.

    Fix #382: Competitive Narrative Analysis
    """
    from geo_optimizer.utils.validators import validate_public_url

    # Verify Bearer token
    if not _verify_bearer_token(request):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Rate limit
    if not await _check_rate_limit(_get_client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests. Try again soon.")

    # URL validation
    target_url, error = _normalize_url(body.target_url)
    if error:
        raise HTTPException(status_code=400, detail=error)

    safe, reason = validate_public_url(target_url)
    if not safe:
        raise HTTPException(status_code=400, detail=f"Invalid target URL: {reason}")

    # Validate competitor URLs
    valid_competitors = []
    for url in body.competitor_urls:
        normalized, err = _normalize_url(url)
        if not err:
            competitor_safe, reason = validate_public_url(normalized)
            if competitor_safe:
                valid_competitors.append(normalized)
            else:
                logger.warning("Skipping invalid competitor URL: %s - %s", url, reason)
        else:
            logger.warning("Skipping invalid competitor URL format: %s", url)

    if not valid_competitors:
        raise HTTPException(
            status_code=400,
            detail="No valid competitor URLs provided. Please enter at least one valid competitor URL.",
        )

    # Run competitive narrative analysis
    try:
        from geo_optimizer.core.competitive_narrative import run_competitive_narrative_analysis

        result = await asyncio.to_thread(
            run_competitive_narrative_analysis,
            target_url=target_url,
            competitor_urls=valid_competitors,
            load_plugins=server_plugins_enabled(),
        )
    except Exception as exc:
        logger.error("Competitive narrative analysis error: %s", exc)
        raise HTTPException(
            status_code=500,
            detail="Internal error during competitive analysis. Try again later.",
        ) from exc

    # Format response
    from geo_optimizer.core.competitive_narrative import format_competitive_narrative

    response_data = format_competitive_narrative(result)
    response_data["competitor_count"] = len(valid_competitors)

    return JSONResponse(content=response_data)


@app.get("/api/analyze-competitors")
async def analyze_competitors_get(
    request: Request,
    target_url: str = Query(..., description="Target website URL"),
    competitor_urls: str = Query(..., description="Competitor URLs, comma-separated"),
):
    """Analisi competitiva narrativa via GET (query params).

    Usage:
        /api/analyze-competitors?target=https://example.com&competitors=https://a.com,https://b.com
    """
    # Verify Bearer token
    if not _verify_bearer_token(request):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Rate limit
    if not await _check_rate_limit(_get_client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests. Try again soon.")

    # Parse competitor URLs from comma-separated string
    competitors_list = [u.strip() for u in competitor_urls.split(",") if u.strip()]

    if not competitors_list:
        raise HTTPException(
            status_code=400,
            detail="At least one competitor URL is required.",
        )

    # Build request and call POST handler
    # Re-use POST handler via direct call
    body = CompetitorRequest(target_url=target_url, competitor_urls=competitors_list)
    return await analyze_competitors(request, body)


# ─── Gap analysis endpoint per confronto semplificato ─────────────────────────


class GapAnalysisRequest(BaseModel):
    """Schema per gap analysis tra due URL."""

    url1: str
    url2: str


@app.post("/api/gap-analysis")
async def gap_analysis(request: Request, body: GapAnalysisRequest):
    """Confronto semplice tra due URL (gap analysis).

    Fix #382: Competitive Narrative Analysis
    """
    # Verify Bearer token
    if not _verify_bearer_token(request):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Rate limit
    if not await _check_rate_limit(_get_client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests. Try again soon.")

    # URL validation
    url1, error = _normalize_url(body.url1)
    if error:
        raise HTTPException(status_code=400, detail=error)

    url2, error = _normalize_url(body.url2)
    if error:
        raise HTTPException(status_code=400, detail=error)

    # Anti-SSRF validation
    from geo_optimizer.utils.validators import validate_public_url

    safe1, reason1 = validate_public_url(url1)
    if not safe1:
        raise HTTPException(status_code=400, detail=f"Invalid URL 1: {reason1}")

    safe2, reason2 = validate_public_url(url2)
    if not safe2:
        raise HTTPException(status_code=400, detail=f"Invalid URL 2: {reason2}")

    # Run gap analysis
    try:
        from geo_optimizer.core.audit import run_full_audit
        from geo_optimizer.core.gap_analysis import build_gap_analysis

        # Full audit for both
        result1 = await asyncio.to_thread(run_full_audit, url1, load_plugins=server_plugins_enabled())
        result2 = await asyncio.to_thread(run_full_audit, url2, load_plugins=server_plugins_enabled())
        result = build_gap_analysis(result1, result2)
    except Exception as exc:
        logger.error("Gap analysis error: %s", exc)
        raise HTTPException(
            status_code=500,
            detail="Internal error during gap analysis. Try again later.",
        ) from exc

    # Format response
    response_data = {
        "weaker_url": result.weaker_url,
        "stronger_url": result.stronger_url,
        "weaker_score": result.weaker_score,
        "stronger_score": result.stronger_score,
        "score_gap": result.score_gap,
        "weaker_band": result.weaker_band,
        "stronger_band": result.stronger_band,
        "category_deltas": [
            {
                "category": c.category,
                "label": c.label,
                "before_score": c.before_score,
                "after_score": c.after_score,
                "delta": c.delta,
                "max_score": c.max_score,
            }
            for c in result.category_deltas
        ],
        "action_plan": [
            {
                "category": a.category,
                "title": a.title,
                "rationale": a.rationale,
                "impact_points": a.impact_points,
                "priority": a.priority,
                "command": a.command,
            }
            for a in result.action_plan
        ],
        "summary": f"Weaker site: {result.weaker_url} (score {result.weaker_score}). "
        f"Stronger site: {result.stronger_url} (score {result.stronger_score}). "
        f"Gap: {result.score_gap} points. "
        f"Found {len(result.action_plan)} actionable recommendations.",
    }

    return JSONResponse(content=response_data)


@app.post("/api/logs/analyze")
async def analyze_logs(request: Request):
    """Analyze a server log file for AI crawler activity.

    Accepts a multipart file upload (Apache/Nginx combined or JSON lines format).
    Field name: 'file'. Max 10 MB — enforced by BodySizeLimitMiddleware.
    Returns LogAnalysisResult as JSON.
    """
    import tempfile

    if not _verify_bearer_token(request):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # Unico POST senza rate limit: accetta upload fino a 10 MB e li analizza in un
    # thread, quindi senza limite un singolo client poteva saturare CPU e disco.
    # Il controllo avviene prima di leggere il body.
    if not await _check_rate_limit(_get_client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests. Try again soon.")

    try:
        form = await request.form()
        upload = form.get("file")
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Failed to parse multipart form.") from exc

    if upload is None:
        raise HTTPException(status_code=400, detail="No file uploaded. Send a multipart field named 'file'.")

    try:
        content = await upload.read()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Failed to read uploaded file.") from exc

    if len(content) > _MAX_LOG_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"File too large. Limit: {_MAX_LOG_UPLOAD_BYTES} bytes.")

    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".log") as tmp:
            tmp.write(content)
            tmp_path = tmp.name
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Failed to create temporary file.") from exc

    try:
        from geo_optimizer.core.log_analyzer import analyze_log_file

        result = await asyncio.to_thread(analyze_log_file, tmp_path)
    except Exception as exc:
        logger.error("Log analysis error: %s", exc)
        raise HTTPException(status_code=500, detail="Log analysis failed. Check file format.") from exc
    finally:
        import os as _os

        try:
            _os.unlink(tmp_path)
        except OSError:
            pass

    return JSONResponse(content=dataclasses.asdict(result))


# ─── Redirect 301 espliciti (SEO) ─────────────────────────────────────────────
# Pagine che sono esistite in produzione (e avevano ranking/impression in GSC) ma
# sono cadute nel passaggio di branch: senza redirect rispondono 404 e l'equity
# accumulata va persa. Registrate PRIMA del mount StaticFiles così vincono il
# match; la variante senza slash va registrata a parte perché per un path
# inesistente StaticFiles risponderebbe 404 senza mai emettere il 307/301.
_SEO_REDIRECTS = {
    "/de/beste-geo-tools": "/best-geo-tools/",
    "/nl/beste-geo-tools": "/best-geo-tools/",
    # Il vecchio slug a unica pagina di State of GEO (soft-404 client-side) →
    # vera 301 alla versione completa di giugno 2026.
    "/state-of-geo-2026": "/state-of-geo/june-2026/",
    # Paginazione /guides/ rimossa (55 guide su un'unica pagina): le URL 2..10
    # consolidano su /guides/ invece di restare doorway sottili.
    "/guides/2": "/guides/",
    "/guides/3": "/guides/",
    "/guides/4": "/guides/",
    "/guides/5": "/guides/",
    "/guides/6": "/guides/",
    "/guides/7": "/guides/",
    "/guides/8": "/guides/",
    "/guides/9": "/guides/",
    "/guides/10": "/guides/",
    # Vecchio URL della home docs, ancora con click e impression in GSC.
    "/docs/index": "/docs/",
}


def _register_seo_redirects() -> None:
    for source, target in _SEO_REDIRECTS.items():

        def make_handler(dest: str):
            async def permanent_redirect() -> RedirectResponse:
                return RedirectResponse(url=dest, status_code=301)

            return permanent_redirect

        handler = make_handler(target)
        # HEAD too: link checkers and `curl -I` would otherwise fall through to the static mount and see a 404.
        for path in (source, source + "/"):
            app.api_route(path, methods=["GET", "HEAD"], include_in_schema=False)(handler)


_register_seo_redirects()

# Garantisce il MIME corretto per i woff2 (alcuni ambienti li servono come
# application/octet-stream, invalidando il <link rel="preload" as="font">).
mimetypes.add_type("font/woff2", ".woff2")


def _mount_static_or_fallback(app_instance: FastAPI, static_path: Path) -> None:
    """Mount static files at / if directory exists; otherwise serve a JSON API info endpoint."""
    if static_path.is_dir():
        app_instance.mount("/", StaticFiles(directory=static_path, html=True), name="static")
    else:
        logger.info("Static directory '%s' does not exist; running in API-only mode.", static_path)

        @app_instance.get("/", include_in_schema=False)
        @app_instance.head("/", include_in_schema=False)
        async def _root_headless_fallback():
            return JSONResponse(
                status_code=200,
                content={
                    "message": "GEO Optimizer web UI is not mounted. The engine API is available.",
                    "docs": "/docs",
                    "health": "/health",
                },
            )


# Serve il frontend Astro buildato (se presente; altrimenti fallback per API-only #680)
_mount_static_or_fallback(app, static_dir)
