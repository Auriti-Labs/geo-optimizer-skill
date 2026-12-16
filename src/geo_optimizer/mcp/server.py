"""
MCP Server for GEO Optimizer.

Exposes core functionality as MCP tools usable from
Claude Code, Cursor, Windsurf and any MCP client.

Available tools (12):
    geo_audit            — Full GEO audit (score 0-100)
    geo_fix              — Generate automatic fixes (robots, llms, schema, meta)
    geo_llms_generate    — Generate llms.txt content from sitemap
    geo_citability       — Citability score (47 research-backed methods)
    geo_schema_validate  — Validate JSON-LD schema
    geo_compare          — Compare GEO scores across multiple sites
    geo_gap_analysis     — Interpret competitive gaps and suggest priorities
    geo_ai_discovery     — Check AI discovery endpoints (.well-known/ai.txt, etc.)
    geo_check_bots       — Check which AI bots can access via robots.txt
    geo_trust_score      — Trust Stack Score (5-layer trust signal aggregation)
    geo_negative_signals — Check negative signals that reduce AI citation probability
    geo_factual_accuracy — Audit claims, sources and factual consistency

Available resources:
    geo://ai-bots            — List of tracked AI bots
    geo://score-bands        — GEO score bands
    geo://methods            — 47 citability methods with legacy impact labels (dynamic)
    geo://changelog          — Latest changes
    geo://ai-discovery-spec  — AI discovery endpoint specification

Start:
    geo-mcp              # Entry point from pyproject.toml
    python -m geo_optimizer.mcp.server  # Direct
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from urllib.parse import urlparse

from mcp.server.fastmcp import FastMCP

from geo_optimizer.core.registry import server_plugins_enabled
from geo_optimizer.models.config import DEFAULT_SCORE_VERSION

logger = logging.getLogger(__name__)

mcp = FastMCP("geo-optimizer")


# ─── Serialization helper ────────────────────────────────────────────────────


def _to_json(data: object) -> str:
    """Serialize dataclass or dict to readable JSON."""
    if hasattr(data, "__dataclass_fields__"):
        data = asdict(data)
    return json.dumps(data, indent=2, ensure_ascii=False, default=str)


def _normalize_url(url: str) -> str:
    """Normalize URL by adding scheme if missing."""
    from geo_optimizer.utils.validators import normalize_url_scheme

    return normalize_url_scheme(url).rstrip("/")


def _normalize_terminal_error(err: str | None) -> str | None:
    """Normalize raw error message into a fixed terminal_error code (#557).

    Returns one of: 'timeout', 'connection_failed', 'http_error', 'too_large',
    'unsafe_url', 'invalid_argument', 'internal', or None if no error.
    """
    if not err:
        return None
    err_lower = err.lower()
    # Branch order matters: "unsafe"/"ssrf" before "http"/"redirect", and "http" before "invalid" (#557).
    if "unsafe" in err_lower or "ssrf" in err_lower:
        return "unsafe_url"
    if "timeout" in err_lower:
        return "timeout"
    if "connection" in err_lower:
        return "connection_failed"
    if "too large" in err_lower or "max_size" in err_lower:
        return "too_large"
    if "http" in err_lower or "redirect" in err_lower:
        return "http_error"
    if "invalid" in err_lower or "argument" in err_lower or "score_version" in err_lower:
        return "invalid_argument"
    return "internal"


def _sanitize_attempts(raw: object) -> int:
    """Clamp observed receipt attempts to an integer in the range 1..16 (#557)."""
    if isinstance(raw, bool) or not isinstance(raw, int):
        return 1
    return max(1, min(16, raw))


# ─── Tool 1: geo_audit ───────────────────────────────────────────────────────


@mcp.tool()
def geo_audit(url: str, score_version: int = DEFAULT_SCORE_VERSION, include_receipt: bool = False) -> str:
    """Run a complete GEO audit on a website.

    Uses rubric v5 by default (v2 plus robots as access, schema by page type and
    a strict schema visibility check) and supports v1 to v6. Rubric v2 analyzes Google AI Search readiness,
    robots.txt, JSON-LD schema, content, brand and entity signals, SEO meta
    tags, llms.txt, technical signals, and AI discovery endpoints.
    Returns score 0-100 with details and recommendations.

    Args:
        url: URL of the site to audit (e.g. https://example.com)
        score_version: Scoring rubric version: 5 (default; v4 plus robots judged on the page and a stricter schema visibility check), 2 (the default until 4.26.0), 3 (robots.txt scored as access), 4 (v3 plus schema by page type), 6 (v5 plus an access gate that caps the score of a page AI crawlers cannot read) or 1 (legacy).
        include_receipt: Optional boolean flag to attach an execution receipt
            with completed stages and telemetry metrics (default False).
            When enabled, receipt.terminal_error is one of: 'timeout',
            'connection_failed', 'http_error', 'too_large', 'unsafe_url',
            'invalid_argument', 'internal', or None on success.
            stages_failed may include a fetch stage when auxiliary files (such as
            robots.txt, llms.txt, or AI discovery endpoints) could not be fetched
            (listed in failed_fetches), while terminal_error remains None and the
            audit score is returned.
            The receipt also includes 'attempts', representing the observed
            HTTP attempts made for the main page (homepage) request on the
            sync path (transient retries and status retries; the async path
            always reports 1). The value is the highest attempt count reached
            on any single hop, not the total number of requests: each redirect
            hop starts a new session, so redirects are not counted. It is 1
            when the request is rejected before any HTTP call (unsafe URL, DNS
            failure) or served from the cache.
    """
    from geo_optimizer.utils.validators import validate_public_url

    url = _normalize_url(url)

    # Anti-SSRF validation
    safe, reason = validate_public_url(url)
    if not safe:
        err_payload = {"error": f"Unsafe URL: {reason}", "url": url}
        if include_receipt:
            err_payload["receipt"] = {
                "url": url,
                "stages_completed": [],
                "stages_failed": ["validate_url"],
                "attempts": 1,
                "terminal_error": "unsafe_url",
            }
        return json.dumps(err_payload)
    from geo_optimizer.models.config import AUDIT_STEPS, CATEGORY_MAX_BY_VERSION

    if isinstance(score_version, bool) or score_version not in CATEGORY_MAX_BY_VERSION:
        err_payload = {"error": "score_version must be 1, 2, 3, 4, 5 or 6", "url": url}
        if include_receipt:
            err_payload["receipt"] = {
                "url": url,
                "stages_completed": [],
                "stages_failed": ["validate_score_version"],
                "attempts": 1,
                "terminal_error": "invalid_argument",
            }
        return json.dumps(err_payload)

    # run_full_audit calls on_step when a stage starts, not when it ends
    stages_started: list[str] = []

    def on_step(stage: str) -> None:
        stages_started.append(stage)

    def split_failed() -> tuple[list[str], list[str]]:
        # The stage that failed is the last one started; a failure before any
        # stage started is attributed to the first one.
        if not stages_started:
            return [], [AUDIT_STEPS[0]]
        return stages_started[:-1], [stages_started[-1]]

    get_audit_telemetry_fn = None
    reset_audit_telemetry_fn = None
    try:
        from geo_optimizer.core.audit import get_audit_telemetry, reset_audit_telemetry, run_full_audit

        get_audit_telemetry_fn = get_audit_telemetry
        reset_audit_telemetry_fn = reset_audit_telemetry
        if include_receipt:
            reset_audit_telemetry()

        result = run_full_audit(
            url,
            score_version=score_version,
            on_step=on_step if include_receipt else None,
            load_plugins=server_plugins_enabled(),
        )
        if not include_receipt:
            return _to_json(result)

        telemetry = get_audit_telemetry()
        failed_fetches = list(telemetry.get("fetch_errors", []))
        attempts = _sanitize_attempts(telemetry.get("attempts", 1))

        # An unreachable homepage or an HTTP error ends the audit early with
        # result.error set instead of raising.
        raw_error = getattr(result, "error", None)
        terminal_error = _normalize_terminal_error(raw_error)
        if terminal_error:
            completed, failed = split_failed()
        else:
            completed = list(stages_started)
            failed = []
            if failed_fetches:
                fetch_stage = AUDIT_STEPS[0]
                if fetch_stage in completed:
                    completed.remove(fetch_stage)
                if fetch_stage not in failed:
                    failed.append(fetch_stage)
        data = asdict(result) if hasattr(result, "__dataclass_fields__") else dict(result)
        data["receipt"] = {
            "url": url,
            "stages_completed": completed,
            "stages_failed": failed,
            "failed_fetches": failed_fetches,
            "attempts": attempts,
            "duration_ms": getattr(result, "audit_duration_ms", 0),
            "terminal_error": terminal_error,
        }
        return json.dumps(data, indent=2, ensure_ascii=False, default=str)
    except Exception as e:
        # Fix #314: do not expose str(e) to the client — log internally
        logger.error("Error in geo_audit for %s: %s", url, e)
        err_payload = {"error": "Internal error during operation", "url": url}
        if include_receipt:
            telemetry = get_audit_telemetry_fn() if get_audit_telemetry_fn is not None else {}
            completed, failed = split_failed()
            err_payload["receipt"] = {
                "url": url,
                "stages_completed": completed,
                "stages_failed": failed,
                "attempts": _sanitize_attempts(telemetry.get("attempts", 1)),
                "terminal_error": "internal",
            }
        return json.dumps(err_payload)
    finally:
        if include_receipt and reset_audit_telemetry_fn is not None:
            reset_audit_telemetry_fn()


# ─── Tool 2: geo_fix ─────────────────────────────────────────────────────────


@mcp.tool()
def geo_fix(url: str, only: str = "") -> str:
    """Generate automatic GEO fixes for a website.

    Analyzes the site and generates corrective artifacts:
    - robots.txt with missing AI bots
    - Complete llms.txt via sitemap
    - Missing JSON-LD schemas (WebSite, Organization)
    - Missing HTML meta tags

    Args:
        url: URL of the site to optimize (e.g. https://example.com)
        only: Filter categories (comma-separated): robots,llms,schema,meta.
              Empty = all categories.
    """
    # Parse category filter with validation (fix #186)
    only_set = None
    if only:
        only_set = {c.strip().lower() for c in only.split(",")}
        valid = {"robots", "llms", "schema", "meta", "ai_discovery", "content"}
        invalid = only_set - valid
        if invalid:
            return json.dumps(
                {"error": f"Invalid categories: {', '.join(sorted(invalid))}. Valid: {', '.join(sorted(valid))}"}
            )

    from geo_optimizer.utils.validators import validate_public_url

    url = _normalize_url(url)

    safe, reason = validate_public_url(url)
    if not safe:
        return json.dumps({"error": f"Unsafe URL: {reason}", "url": url})

    try:
        from geo_optimizer.core.fixer import run_all_fixes

        plan = run_all_fixes(url=url, only=only_set, load_plugins=server_plugins_enabled())
        return _to_json(plan)
    except Exception as e:
        # Fix #314: do not expose str(e) to the client — log internally
        logger.error("Error in geo_fix for %s: %s", url, e)
        return json.dumps({"error": "Internal error during operation", "url": url})


# ─── Tool 3: geo_llms_generate ───────────────────────────────────────────────


@mcp.tool()
def geo_llms_generate(url: str) -> str:
    """Generate llms.txt content for a website.

    llms.txt is the AI index file at the site root (spec llmstxt.org).
    Discovers sitemap, categorizes URLs and generates the complete file
    with H1 header, description, H2 sections and markdown links.

    Args:
        url: Base URL of the site (e.g. https://example.com)
    """
    from geo_optimizer.utils.validators import validate_public_url

    url = _normalize_url(url)

    safe, reason = validate_public_url(url)
    if not safe:
        return json.dumps({"error": f"Unsafe URL: {reason}", "url": url})

    try:
        from geo_optimizer.core.llms_generator import (
            discover_sitemap,
            fetch_sitemap,
            generate_llms_txt,
        )

        parsed = urlparse(url)
        site_name = parsed.netloc.replace("www.", "")

        # Discover and download sitemap
        sitemap_url = discover_sitemap(url)
        urls = []
        if sitemap_url:
            urls = fetch_sitemap(sitemap_url)

        # Generate llms.txt
        content = generate_llms_txt(
            base_url=url,
            urls=urls,
            site_name=site_name,
            description=f"Information about {site_name} for AI search engines",
        )
        return content
    except Exception as e:
        # Fix #329: do not expose str(e) to the client — log internally
        logger.error("Error in geo_llms_generate for %s: %s", url, e)
        return json.dumps({"error": "Internal error generating llms.txt", "url": url})


# ─── Tool 4: geo_citability ───────────────────────────────────────────────────


@mcp.tool()
def geo_citability(url: str) -> str:
    """Analyze content citability using 47 methods (Princeton GEO + AutoGEO + content analysis).

    Evaluates page content with 47 methods from Princeton KDD 2024,
    AutoGEO (arXiv:2510.11438, preprint), SE Ranking 2025, and Growth Marshal 2026.

    Returns score 0-100 with per-method detail and suggestions.

    Args:
        url: URL of the page to analyze (e.g. https://example.com)
    """
    from geo_optimizer.utils.validators import validate_public_url

    url = _normalize_url(url)

    safe, reason = validate_public_url(url)
    if not safe:
        return json.dumps({"error": f"Unsafe URL: {reason}", "url": url})

    try:
        from bs4 import BeautifulSoup

        from geo_optimizer.core.citability import audit_citability
        from geo_optimizer.utils.http import fetch_url

        r, err = fetch_url(url)
        # `r is None`: a 4xx/5xx Response is falsy (__bool__ is `ok`), which used to
        # report an unreachable host and interpolate err=None into the message.
        if err or r is None:
            return json.dumps({"error": f"Cannot reach {url}: {err or 'connection failed'}", "url": url})

        soup = BeautifulSoup(r.text, "html.parser")
        result = audit_citability(soup, url)
        return _to_json(result)
    except Exception as e:
        # Fix #314: do not expose str(e) to the client — log internally
        logger.error("Error in geo_citability for %s: %s", url, e)
        return json.dumps({"error": "Internal error during operation", "url": url})


# ─── Tool 5: geo_schema_validate ─────────────────────────────────────────────


@mcp.tool()
def geo_schema_validate(json_string: str, schema_type: str = "") -> str:
    """Validate a JSON-LD schema against schema.org requirements.

    Checks that the JSON-LD contains all required fields
    for the specified schema type (e.g. WebSite, FAQPage, Article).

    Args:
        json_string: JSON-LD string to validate
        schema_type: Schema type (e.g. "website", "faqpage"). If empty, auto-detected.
    """
    # Size limit: prevent DoS from huge JSON-LD (fix #182)
    if len(json_string) > 512 * 1024:
        return json.dumps({"valid": False, "error": "JSON-LD too large (max 512 KB)"})

    try:
        from geo_optimizer.core.schema_validator import validate_jsonld_string

        schema_t = schema_type.strip().lower() if schema_type else None
        is_valid, error_msg = validate_jsonld_string(json_string, schema_t)

        return json.dumps(
            {
                "valid": is_valid,
                "error": error_msg,
                "schema_type": schema_type or "auto-detected",
            }
        )
    except Exception as e:
        # Fix #314: do not expose str(e) to the client — log internally
        logger.error("Error in geo_schema_validate: %s", e)
        return json.dumps({"valid": False, "error": "Internal error during validation"})


# ─── Tool 6: geo_compare ──────────────────────────────────────────────────────


@mcp.tool()
def geo_compare(urls: str) -> str:
    """Compare GEO scores across multiple websites (max 5).

    Returns a ranked comparison with score, band and per-category breakdown.

    Args:
        urls: Comma-separated URLs (e.g. "site1.com, site2.com")
    """
    from geo_optimizer.utils.validators import validate_public_url

    url_list = [u.strip() for u in urls.split(",") if u.strip()]
    if not url_list:
        return json.dumps({"error": "No URLs provided"})
    if len(url_list) > 5:
        return json.dumps({"error": "Maximum 5 URLs per comparison"})

    results = []
    for u in url_list:
        u = _normalize_url(u)
        safe, reason = validate_public_url(u)
        if not safe:
            results.append({"url": u, "error": f"Unsafe URL: {reason}"})
            continue
        try:
            from geo_optimizer.core.audit import run_full_audit

            result = run_full_audit(u, load_plugins=server_plugins_enabled())
            results.append(
                {
                    "url": u,
                    "score": result.score,
                    "band": result.band,
                    "breakdown": result.score_breakdown,
                    "recommendations_count": len(result.recommendations),
                }
            )
        except Exception as e:
            # Fix #314: do not expose str(e) to the client — log internally
            logger.error("Error in geo_compare for %s: %s", u, e)
            results.append({"url": u, "error": "Internal error during operation"})

    # Sort by score descending
    results.sort(key=lambda x: x.get("score", 0), reverse=True)
    return json.dumps({"comparison": results, "total_sites": len(results)}, indent=2)


# ─── Tool 7: geo_gap_analysis ────────────────────────────────────────────────


@mcp.tool()
def geo_gap_analysis(url1: str, url2: str) -> str:
    """Analyze the meaningful GEO gap between two sites.

    Identifies the weaker site, estimates the score gap, and returns
    prioritized actions with impact estimates and CLI commands where possible.

    Args:
        url1: First URL to compare.
        url2: Second URL to compare.
    """
    from geo_optimizer.utils.validators import validate_public_url

    normalized = [_normalize_url(url1), _normalize_url(url2)]
    for url in normalized:
        safe, reason = validate_public_url(url)
        if not safe:
            return json.dumps({"error": f"Unsafe URL: {reason}", "url": url})

    try:
        from geo_optimizer.core.gap_analysis import run_gap_analysis

        result = run_gap_analysis(normalized[0], normalized[1], load_plugins=server_plugins_enabled())
        return _to_json(result)
    except Exception as e:
        logger.error("Error in geo_gap_analysis for %s vs %s: %s", normalized[0], normalized[1], e)
        return json.dumps({"error": "Internal error during operation", "url1": normalized[0], "url2": normalized[1]})


# ─── Tool 8: geo_ai_discovery ────────────────────────────────────────────────


@mcp.tool()
def geo_ai_discovery(url: str) -> str:
    """Check AI discovery endpoints on a website.

    Verifies: /.well-known/ai.txt, /ai/summary.json, /ai/faq.json, /ai/service.json
    Based on the emerging geo-checklist.dev standard.

    Args:
        url: URL to check (e.g. https://example.com)
    """
    from geo_optimizer.utils.validators import validate_public_url

    url = _normalize_url(url)
    safe, reason = validate_public_url(url)
    if not safe:
        return json.dumps({"error": f"Unsafe URL: {reason}", "url": url})

    try:
        from geo_optimizer.core.audit import audit_ai_discovery

        result = audit_ai_discovery(url)
        return _to_json(result)
    except Exception as e:
        # Fix #314: do not expose str(e) to the client — log internally
        logger.error("Error in geo_ai_discovery for %s: %s", url, e)
        return json.dumps({"error": "Internal error during operation", "url": url})


# ─── Tool 9: geo_check_bots ──────────────────────────────────────────────────


@mcp.tool()
def geo_check_bots(url: str) -> str:
    """Check which AI bots can access a website via robots.txt.

    Returns per-bot status (allowed/blocked/missing) with tier classification
    (training/search/user) and citation bot verification.

    Args:
        url: URL to check (e.g. https://example.com)
    """
    from geo_optimizer.utils.validators import validate_public_url

    url = _normalize_url(url)
    safe, reason = validate_public_url(url)
    if not safe:
        return json.dumps({"error": f"Unsafe URL: {reason}", "url": url})

    try:
        from geo_optimizer.core.audit import audit_robots_txt
        from geo_optimizer.models.config import AI_BOTS, BOT_TIERS

        result = audit_robots_txt(url)

        # Build per-bot detail with tier
        bot_details = {}
        for bot, desc in AI_BOTS.items():
            tier = "unknown"
            for t, bots in BOT_TIERS.items():
                if bot in bots:
                    tier = t
                    break
            if bot in result.bots_allowed:
                status = "allowed"
            elif bot in result.bots_blocked:
                status = "blocked"
            else:
                status = "missing"
            bot_details[bot] = {"description": desc, "status": status, "tier": tier}

        # Fix: calcola i conteggi dal dizionario bot_details per coerenza con i dettagli
        # (len(result.bots_missing) e' 0 quando robots.txt non esiste, ma i bot restano "missing")
        summary_allowed = sum(1 for b in bot_details.values() if b["status"] == "allowed")
        summary_blocked = sum(1 for b in bot_details.values() if b["status"] == "blocked")
        summary_missing = sum(1 for b in bot_details.values() if b["status"] == "missing")

        return json.dumps(
            {
                "url": url,
                "robots_found": result.found,
                "citation_bots_ok": result.citation_bots_ok,
                "bots": bot_details,
                "summary": {
                    "allowed": summary_allowed,
                    "blocked": summary_blocked,
                    "missing": summary_missing,
                },
            },
            indent=2,
        )
    except Exception as e:
        # Fix #314: do not expose str(e) to the client — log internally
        logger.error("Error in geo_check_bots for %s: %s", url, e)
        return json.dumps({"error": "Internal error during operation", "url": url})


# ─── Tool 9: geo_trust_score (fix #396) ──────────────────────────────────────


@mcp.tool()
def geo_trust_score(url: str) -> str:
    """Get the Trust Stack Score for a website — 5-layer trust signal aggregation.

    Layers: Technical (HTTPS, headers), Identity (author, org), Social (sameAs, reviews),
    Academic (citations, references), Consistency (brand coherence, dates). Grade A-F.

    Args:
        url: URL to audit (e.g. https://example.com)
    """
    from geo_optimizer.utils.validators import validate_public_url

    url = _normalize_url(url)
    safe, reason = validate_public_url(url)
    if not safe:
        return json.dumps({"error": f"Unsafe URL: {reason}", "url": url})

    try:
        from geo_optimizer.core.audit import run_full_audit

        result = run_full_audit(url, use_cache=True, load_plugins=server_plugins_enabled())
        ts = result.trust_stack
        return json.dumps(
            {
                "url": url,
                "composite_score": ts.composite_score,
                "grade": ts.grade,
                "trust_level": ts.trust_level,
                "layers": {
                    layer.name: {
                        "score": layer.score,
                        "max": layer.max_score,
                        "signals": layer.signals_found,
                        "missing": layer.signals_missing,
                    }
                    for layer in [ts.technical, ts.identity, ts.social, ts.academic, ts.consistency]
                },
            },
            indent=2,
        )
    except Exception as e:
        logger.error("Error in geo_trust_score for %s: %s", url, e)
        return json.dumps({"error": "Internal error during operation", "url": url})


# ─── Tool 10: geo_negative_signals (fix #396) ────────────────────────────────


@mcp.tool()
def geo_negative_signals(url: str) -> str:
    """Check negative signals that reduce AI citation probability.

    Detects: CTA overload, popups, thin content, empty/placeholder links, keyword
    stuffing, missing author, high boilerplate, mixed signals. Severity:
    clean/low/medium/high.

    Link targets are NOT fetched here: ``empty_links_count`` counts hrefs that
    point nowhere in the markup, and ``broken_links_count`` stays null (not
    verified). Use ``geo audit --check-links`` to verify internal link targets.

    Args:
        url: URL to check (e.g. https://example.com)
    """
    from geo_optimizer.utils.validators import validate_public_url

    url = _normalize_url(url)
    safe, reason = validate_public_url(url)
    if not safe:
        return json.dumps({"error": f"Unsafe URL: {reason}", "url": url})

    try:
        from geo_optimizer.core.audit import run_full_audit

        result = run_full_audit(url, use_cache=True, load_plugins=server_plugins_enabled())
        return _to_json(result.negative_signals)
    except Exception as e:
        logger.error("Error in geo_negative_signals for %s: %s", url, e)
        return json.dumps({"error": "Internal error during operation", "url": url})


# ─── Tool 11: geo_factual_accuracy (#386) ────────────────────────────────────


@mcp.tool()
def geo_factual_accuracy(url: str) -> str:
    """Audit factual claims, sourcing quality, and obvious contradictions.

    Detects numeric or evidence-style claims, flags unsourced assertions,
    surfaces unverifiable wording, highlights simple date/number inconsistencies,
    and checks linked sources for obvious failures.

    Args:
        url: URL of the page to audit (e.g. https://example.com/blog/post)
    """
    from geo_optimizer.utils.validators import validate_public_url

    url = _normalize_url(url)
    safe, reason = validate_public_url(url)
    if not safe:
        return json.dumps({"error": f"Unsafe URL: {reason}", "url": url})

    try:
        from geo_optimizer.core.factual_accuracy import run_factual_accuracy_audit

        result = run_factual_accuracy_audit(url)
        return _to_json(result)
    except Exception as e:
        logger.error("Error in geo_factual_accuracy for %s: %s", url, e)
        return json.dumps({"error": "Internal error during operation", "url": url})


# ─── Resource: AI Bots ────────────────────────────────────────────────────────


@mcp.resource("geo://ai-bots")
def get_ai_bots() -> str:
    """List of AI bots tracked by GEO Optimizer with 3-tier classification."""
    from geo_optimizer.models.config import AI_BOTS, BOT_TIERS, CITATION_BOTS

    return json.dumps(
        {
            "ai_bots": AI_BOTS,
            "tiers": {k: sorted(v) for k, v in BOT_TIERS.items()},
            "citation_bots": sorted(CITATION_BOTS),
            "total": len(AI_BOTS),
        },
        indent=2,
    )


# ─── Resource: Score Bands ────────────────────────────────────────────────────


@mcp.resource("geo://score-bands")
def get_score_bands() -> str:
    """GEO score bands (critical 0-35, foundation 36-67, good 68-85, excellent 86-100)."""
    from geo_optimizer.models.config import SCORE_BANDS

    return json.dumps(SCORE_BANDS, indent=2)


# Fix #282: removed first duplicate registration of geo://methods

# ─── Resource: Citability Methods ─────────────────────────────────────────────


@mcp.resource("geo://methods")
def get_citability_methods() -> str:
    """All 47 citability methods with their historical impact label (generated dynamically from the engine).

    The ``impact`` value is a legacy label kept for compatibility: it is not measured on current
    engines and does not affect the score.
    """
    from bs4 import BeautifulSoup

    from geo_optimizer.core.citability import audit_citability

    # Generate methods from an empty soup to get real names, labels, max_score and impact
    empty_soup = BeautifulSoup("<html><body></body></html>", "html.parser")
    result = audit_citability(empty_soup, "http://example.com")

    methods = [
        {
            "name": m.name,
            "label": m.label,
            "impact": m.impact,
            "max_score": m.max_score,
        }
        for m in result.methods
    ]
    total_max = sum(m.max_score for m in result.methods)
    return json.dumps(
        {
            "methods": methods,
            "total_methods": len(methods),
            "total_max_score": total_max,
            "note": "Score capped at 100",
            "impact_note": "impact is a historical label, unverified and not re-measured on current engines; it does not affect the score",
            "source": "Princeton KDD 2024 + AutoGEO (arXiv:2510.11438, preprint) + SE Ranking 2025 + Growth Marshal 2026",
        },
        indent=2,
    )


# ─── Resource: Changelog ─────────────────────────────────────────────────────


@mcp.resource("geo://changelog")
def get_changelog() -> str:
    """Latest changes from CHANGELOG.md (first 50 lines)."""
    from pathlib import Path

    changelog_path = Path(__file__).parent.parent.parent.parent / "CHANGELOG.md"
    if not changelog_path.exists():
        return "CHANGELOG.md not found"
    lines = changelog_path.read_text(encoding="utf-8").splitlines()[:50]
    return "\n".join(lines)


# ─── Resource: AI Discovery Spec ─────────────────────────────────────────────


@mcp.resource("geo://ai-discovery-spec")
def get_ai_discovery_spec() -> str:
    """Specification of AI discovery endpoints (geo-checklist.dev standard)."""
    spec = {
        "standard": "geo-checklist.dev (emerging)",
        "endpoints": [
            {
                "path": "/.well-known/ai.txt",
                "description": "AI crawler permissions (similar to robots.txt but AI-specific)",
                "content_type": "text/plain",
                "required_fields": None,
            },
            {
                "path": "/ai/summary.json",
                "description": "Site summary for AI systems",
                "content_type": "application/json",
                "required_fields": ["name", "description"],
                "schema": {
                    "name": "string",
                    "description": "string (max 800 chars)",
                    "url": "string",
                    "lastModified": "ISO 8601 date",
                },
            },
            {
                "path": "/ai/faq.json",
                "description": "Structured FAQ for AI systems",
                "content_type": "application/json",
                "required_fields": ["faqs"],
                "schema": {"faqs": [{"question": "string", "answer": "string"}]},
            },
            {
                "path": "/ai/service.json",
                "description": "Service capabilities for AI systems",
                "content_type": "application/json",
                "required_fields": ["name", "capabilities"],
                "schema": {"name": "string", "description": "string", "capabilities": ["string"]},
            },
        ],
    }
    return json.dumps(spec, indent=2)


# ─── Entry point ──────────────────────────────────────────────────────────────


def main() -> None:
    """Entry point for the MCP server (stdio transport)."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
