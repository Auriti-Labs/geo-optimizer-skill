"""
Audit robots.txt for AI bot access.

Extracted from audit.py (#402-bis) — separation of concerns.
All functions return dataclasses, NEVER print.
"""

from __future__ import annotations

from urllib.parse import urljoin

from geo_optimizer.core.robots_access import bot_access_for, bot_access_unreadable
from geo_optimizer.models.config import AI_BOTS, AI_TRAINING_ROBOTS_GROUP, CITATION_BOTS
from geo_optimizer.models.results import RobotsResult
from geo_optimizer.utils.http import fetch_url
from geo_optimizer.utils.robots_parser import classify_bot, parse_robots_txt, usage_group_state


def audit_robots_txt(base_url: str, bots: dict | None = None) -> RobotsResult:
    """Check robots.txt for AI bot access. Returns RobotsResult.

    Args:
        base_url: Base URL of the site.
        bots: Dictionary of bots to check. Default: AI_BOTS from config.
              Fix #120: allows passing extra bots from project_config.extra_bots.
    """
    robots_url = urljoin(base_url, "/robots.txt")
    r, err = fetch_url(robots_url)

    result = RobotsResult()
    result.status_code = int(getattr(r, "status_code", 0) or 0) if r is not None else 0

    effective_bots = bots if bots is not None else AI_BOTS

    if err or not r:
        result.bot_access = bot_access_unreadable(effective_bots, result.status_code)
        return result

    # Only 200 responses contain a valid robots.txt (403, 500, etc. do not)
    if r.status_code != 200:
        result.bot_access = bot_access_unreadable(effective_bots, result.status_code)
        return result

    result.found = True

    content = r.text

    # Parse robots.txt into structured rules
    agent_rules = parse_robots_txt(content)

    # Classify each AI bot
    for bot, description in effective_bots.items():
        result.bot_access.append(bot_access_for(bot, description, agent_rules))
        bot_status = classify_bot(bot, description, agent_rules)

        if bot_status.status == "missing":
            result.bots_missing.append(bot)
        elif bot_status.status == "blocked":
            result.bots_blocked.append(bot)
        elif bot_status.status == "partial":
            # #106 — Partially blocked: treated as allowed for compatibility
            # but tracked separately in bots_partial
            result.bots_allowed.append(bot)
            result.bots_partial.append(bot)
        else:
            # "allowed" (fully permitted)
            result.bots_allowed.append(bot)

    # Check citation bots (allowed includes partial matches)
    result.citation_bots_ok = all(b in result.bots_allowed for b in CITATION_BOTS)

    # #111 — Check that citation bots are EXPLICITLY allowed (not just via wildcard)
    # Full score only with specific rules for citation bots
    citation_explicit = []
    for bot in CITATION_BOTS:
        bot_status = classify_bot(bot, "", agent_rules)
        if bot_status.status in ("allowed", "partial") and not bot_status.via_wildcard:
            citation_explicit.append(bot)
    result.citation_bots_explicit = len(citation_explicit) == len(CITATION_BOTS)

    # gap #8: extract crawl_delay from wildcard agent (applies to all bots by default)
    if "*" in agent_rules and agent_rules["*"].crawl_delay is not None:
        result.crawl_delay = agent_rules["*"].crawl_delay
    result.sitemaps = _sitemaps(content)
    result.ai_training_group = usage_group_state(agent_rules, AI_TRAINING_ROBOTS_GROUP)

    return result


def _audit_robots_from_response(
    r, bots: dict | None = None, *, page_path: str = "/", wildcards: bool = False
) -> RobotsResult:
    """Analyze robots.txt from an already-downloaded HTTP response.

    Args:
        r: HTTP response (or None if fetch failed).
        bots: Dictionary of bots to check. Default: AI_BOTS from config.
              Allows passing extra bots from project_config.extra_bots.
        page_path: Path (and query) the bots are judged on. "/" keeps the root-only reading (rubrics v1-v4).
        wildcards: Apply RFC 9309 wildcard matching (rubric v5).
    """
    result = RobotsResult()
    # requests.Response is falsy for 4xx/5xx, so the status is read before the `not r` shortcut
    result.status_code = int(getattr(r, "status_code", 0) or 0) if r is not None else 0

    effective_bots = bots if bots is not None else AI_BOTS

    if not r or r.status_code != 200:
        result.bot_access = bot_access_unreadable(effective_bots, result.status_code)
        return result

    result.found = True
    content = r.text
    agent_rules = parse_robots_txt(content)

    for bot, description in effective_bots.items():
        result.bot_access.append(
            bot_access_for(bot, description, agent_rules, page_path=page_path, wildcards=wildcards)
        )
        bot_status = classify_bot(bot, description, agent_rules, page_path=page_path, wildcards=wildcards)

        if bot_status.status == "missing":
            result.bots_missing.append(bot)
        elif bot_status.status == "blocked":
            result.bots_blocked.append(bot)
        elif bot_status.status == "partial":
            result.bots_allowed.append(bot)
            result.bots_partial.append(bot)
        else:
            result.bots_allowed.append(bot)

    result.citation_bots_ok = all(b in result.bots_allowed for b in CITATION_BOTS)

    # #111 — Distinguish explicit permission from wildcard fallback
    citation_explicit = []
    for bot in CITATION_BOTS:
        bot_status = classify_bot(bot, "", agent_rules, page_path=page_path, wildcards=wildcards)
        if bot_status.status in ("allowed", "partial") and not bot_status.via_wildcard:
            citation_explicit.append(bot)
    result.citation_bots_explicit = len(citation_explicit) == len(CITATION_BOTS)

    # gap #8: extract crawl_delay from wildcard agent
    if "*" in agent_rules and agent_rules["*"].crawl_delay is not None:
        result.crawl_delay = agent_rules["*"].crawl_delay
    result.sitemaps = _sitemaps(content)
    result.ai_training_group = usage_group_state(agent_rules, AI_TRAINING_ROBOTS_GROUP)

    return result


def _sitemaps(content: str) -> list[str]:
    """Estrae gli URL assoluti delle direttive Sitemap: (case-insensitive)."""
    out = []
    for line in content.splitlines():
        key, _, value = line.partition(":")
        value = value.split("#", 1)[0].strip()
        if key.strip().lower() == "sitemap" and value.lower().startswith(("http://", "https://")):
            out.append(value)
    return out
