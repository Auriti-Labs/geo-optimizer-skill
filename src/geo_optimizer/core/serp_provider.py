"""
SerpBase Google SERP provider — optional, opt-in source for `geo citations`
(#527).

`geo citations` observes what AI answer engines actually say by asking them
questions as an LLM. Google AI Overviews can't be observed that way — it's a
SERP feature, not a model you can prompt — so this queries the real SERP via
serpbase.dev (https://serpbase.dev/docs) instead: organic results plus an
`ai_overview` block whenever Google renders one for the query.

Bring-your-own-key, pay-as-you-go (100 free searches, then $0.30/1k) — opt-in
only via `--provider serpbase` / SERPBASE_API_KEY, never part of the default
auto-detection chain in `citations.resolve_provider()`. Kept in its own
module so the default LLM citation path never imports it.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

SERPBASE_API_URL = "https://api.serpbase.dev/google/search"
_SERPBASE_TIMEOUT = 30

# serpbase's free tier is 100 searches total; a small fixed delay between
# consecutive calls keeps a multi-query citation run from bursting through
# it. Not a full backoff/retry strategy — just enough spacing for the
# request volumes `geo citations` actually makes (a handful of queries per
# run), per the rate-limiting guard requested in #527.
_SERPBASE_RATE_LIMIT_DELAY = 1.0

# serpbase's docs (as of this writing) confirm ai_overview *can* appear
# ("...ai_overview... when those modules appear in the SERP") but do not
# publish its internal field schema. Live testing against ~20 queries found
# it near-never populated, so this parses defensively across the plausible
# key names rather than asserting one shape — the organic-results check
# still runs unaffected if none match (#527, see the issue's own findings).
_AI_OVERVIEW_TEXT_KEYS = ("text", "content", "summary", "answer")
_AI_OVERVIEW_SOURCES_KEYS = ("sources", "references", "citations", "links", "source_links")
_SOURCE_URL_KEYS = ("url", "link", "href")


@dataclass
class SerpResult:
    """One organic result from a serpbase.dev Google search."""

    title: str = ""
    url: str = ""
    snippet: str = ""


@dataclass
class SerpResponse:
    """Response from a serpbase.dev Google search: organic results, plus an
    optional AI Overview when Google renders one for the query."""

    organic: list[SerpResult] = field(default_factory=list)
    ai_overview_present: bool = False
    ai_overview_text: str = ""
    ai_overview_sources: list[str] = field(default_factory=list)  # URLs cited inside the AI Overview
    error: str | None = None


def _extract_ai_overview(block: dict) -> tuple[str, list[str]]:
    """Best-effort parse of the undocumented ai_overview shape.

    Returns (text, source_urls) — either can be empty if none of the
    plausible keys are present. Never raises on an unexpected shape.
    """
    text = ""
    for key in _AI_OVERVIEW_TEXT_KEYS:
        value = block.get(key)
        if isinstance(value, str) and value:
            text = value
            break

    sources: list[str] = []
    for key in _AI_OVERVIEW_SOURCES_KEYS:
        items = block.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, str):
                    sources.append(item)
                elif isinstance(item, dict):
                    for url_key in _SOURCE_URL_KEYS:
                        if item.get(url_key):
                            sources.append(item[url_key])
                            break
            break

    return text, sources


_last_call_at = 0.0


def _rate_limit() -> None:
    global _last_call_at
    elapsed = time.monotonic() - _last_call_at
    if elapsed < _SERPBASE_RATE_LIMIT_DELAY:
        time.sleep(_SERPBASE_RATE_LIMIT_DELAY - elapsed)
    _last_call_at = time.monotonic()


def query_serpbase(query: str, *, api_key: str, hl: str = "en", gl: str = "us") -> SerpResponse:
    """Run a Google search via serpbase.dev.

    Args:
        query: Search query text.
        api_key: serpbase.dev API key (SERPBASE_API_KEY).
        hl: Language code (default "en").
        gl: Country code (default "us").

    Returns:
        SerpResponse with organic results and, when present, the AI Overview.
    """
    import requests

    _rate_limit()
    try:
        resp = requests.post(
            SERPBASE_API_URL,
            headers={"X-API-Key": api_key, "Content-Type": "application/json"},
            json={"q": query, "hl": hl, "gl": gl},
            timeout=_SERPBASE_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        logger.warning("serpbase query failed: %s: %s", type(exc).__name__, exc)
        return SerpResponse(error=f"{type(exc).__name__}: {exc}")

    # Documented organic shape: rank, title, link (primary URL), url
    # (canonical), snippet, display_url — link is preferred over url since
    # it's the field the docs mark required.
    organic = [
        SerpResult(
            title=r.get("title", ""),
            url=r.get("link") or r.get("url", ""),
            snippet=r.get("snippet", ""),
        )
        for r in (data.get("organic") or [])
        if isinstance(r, dict)
    ]

    ai_overview = data.get("ai_overview")
    if isinstance(ai_overview, dict):
        text, sources = _extract_ai_overview(ai_overview)
        return SerpResponse(
            organic=organic, ai_overview_present=True, ai_overview_text=text, ai_overview_sources=sources
        )

    return SerpResponse(organic=organic)


# ─── DataForSEO (opt-in, second SERP provider) ───────────────────────────────

DATAFORSEO_API_URL = "https://api.dataforseo.com/v3/serp/google/organic/live/advanced"
_DATAFORSEO_TIMEOUT = 120  # live calls with the asynchronous AI Overview option can take a while
_DATAFORSEO_US_LOCATION = 2840  # shortcut: US only, `gl` is not mapped; upgrade when another country is needed
_DATAFORSEO_OK = 20000
_DATAFORSEO_NO_RESULTS = 40102  # a valid answer: the query has no results
_TEXT_FRAGMENT = re.compile(r"#:~:text=.*$")


# Only Google Search itself (google.com, www.google.co.uk, google.com.au...) is not a source: other Google
# hosts such as developers.google.com or support.google.com are real publishers and stay in the list.
_GOOGLE_SEARCH_HOST = re.compile(r"^(?:www\.)?google\.(?:com?\.)?[a-z]{2,3}$")


def _is_google_url(url: str) -> bool:
    return bool(_GOOGLE_SEARCH_HOST.match((urlparse(url).hostname or "").lower()))


def _collect_dataforseo(node, urls: list[str], texts: list[str], *, in_sources: bool = False) -> None:
    """Walk an AI Overview node in document order.

    DataForSEO adds element types without notice, so every dict and list is visited. URLs are read only from
    the members of `references` and `links` lists; `text` comes from the other dicts.
    """
    if isinstance(node, list):
        for child in node:
            _collect_dataforseo(child, urls, texts, in_sources=in_sources)
        return
    if not isinstance(node, dict):
        return
    if in_sources:
        url = node.get("url")
        if isinstance(url, str) and url.strip():
            urls.append(url)
        return
    text = node.get("text")
    if isinstance(text, str) and text.strip():
        texts.append(text.strip())
    for key in ("references", "links"):
        _collect_dataforseo(node.get(key), urls, texts, in_sources=True)
    for key, value in node.items():
        if key not in ("references", "links") and isinstance(value, (dict, list)):
            _collect_dataforseo(value, urls, texts)


def _parse_dataforseo_items(items: list) -> SerpResponse:
    """Map the `items` of one DataForSEO Google organic SERP to a SerpResponse."""
    organic = [
        SerpResult(
            title=str(it.get("title") or ""),
            url=str(it.get("url") or ""),
            snippet=str(it.get("description") or ""),
        )
        for it in items
        if isinstance(it, dict) and it.get("type") == "organic"
    ]
    overview = next((it for it in items if isinstance(it, dict) and it.get("type") == "ai_overview"), None)
    if overview is None:
        return SerpResponse(organic=organic)

    raw_urls: list[str] = []
    texts: list[str] = []
    _collect_dataforseo(overview, raw_urls, texts)
    markdown = overview.get("markdown")
    text = markdown.strip() if isinstance(markdown, str) and markdown.strip() else "\n\n".join(texts)
    cleaned = (_TEXT_FRAGMENT.sub("", u.strip()).rstrip("#") for u in raw_urls)
    sources = [u for u in cleaned if u and not _is_google_url(u)]
    return SerpResponse(organic=organic, ai_overview_present=True, ai_overview_text=text, ai_overview_sources=sources)


def query_dataforseo(query: str, *, api_key: str, hl: str = "en", gl: str = "us") -> SerpResponse:
    """Run a Google search through DataForSEO's live SERP endpoint, asking for the AI Overview.

    Args:
        query: Search query text.
        api_key: `login:password` of the DataForSEO account (DATAFORSEO_CREDENTIALS). Sent as HTTP Basic
            auth only; it never goes in a URL, a log line or the returned error.
        hl: Language code (default "en").
        gl: Not used: the search runs for the United States (see `_DATAFORSEO_US_LOCATION`).

    Returns:
        SerpResponse with organic results and, when present, the AI Overview. A query with no results is a
        valid answer, not an error. One attempt per query: failures are returned, not retried.
    """
    import requests

    login, sep, password = api_key.partition(":")
    if not (sep and login and password):
        return SerpResponse(error="DATAFORSEO_CREDENTIALS must be login:password")
    body: list[dict[str, str | int | bool]] = [
        {
            "keyword": query,
            "location_code": _DATAFORSEO_US_LOCATION,
            "language_code": hl,
            "device": "desktop",
            "depth": 10,
            "load_async_ai_overview": True,
        }
    ]
    try:
        resp = requests.post(DATAFORSEO_API_URL, auth=(login, password), json=body, timeout=_DATAFORSEO_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        # Only the exception type and the HTTP status: the message of some errors can echo request details.
        status = getattr(getattr(exc, "response", None), "status_code", None)
        logger.warning("dataforseo query failed: %s (HTTP %s)", type(exc).__name__, status)
        return SerpResponse(error=f"{type(exc).__name__}" + (f" (HTTP {status})" if status else ""))

    tasks = data.get("tasks") if isinstance(data, dict) else None
    task = tasks[0] if isinstance(tasks, list) and tasks and isinstance(tasks[0], dict) else None
    if task is None:
        return SerpResponse(error="DataForSEO returned no task")
    code = task.get("status_code")
    if code == _DATAFORSEO_NO_RESULTS:
        return SerpResponse()
    if code != _DATAFORSEO_OK:
        return SerpResponse(error=f"DataForSEO task status {code}")
    results = task.get("result")
    result = results[0] if isinstance(results, list) and results and isinstance(results[0], dict) else {}
    items = result.get("items")
    return _parse_dataforseo_items(items if isinstance(items, list) else [])
