"""Per-crawler robots.txt access with its provenance: named, generic rule, or dated allowlist.

Read-only analysis on top of the parsed robots.txt. It never changes a score: the scoring functions read
``bots_allowed`` / ``bots_blocked`` / ``bots_partial`` and never this module. All functions return dataclasses.
"""

from __future__ import annotations

from typing import Any

from geo_optimizer.models.config import BOT_TIERS
from geo_optimizer.models.results import BotAccess
from geo_optimizer.utils.robots_parser import AgentRules, BotStatus, classify_bot, decisive_rule

# A generic rule that refuses a crawler while this many other agents are named and allowed reads as an allowlist
# written before that crawler existed. With exactly one other agent named the omission may well be a choice, so the
# reading stays undetermined instead of guessing.
ALLOWLIST_MIN_NAMED = 2

_SUMMARY = {
    "allowed_named": "Allowed: the group for this crawler permits it.",
    "allowed_wildcard": "Allowed by the generic rule (User-agent: *); this crawler is not named.",
    "allowed_default": "Allowed: no rule in robots.txt names or refuses this crawler.",
    "blocked_explicit": "Blocked by name: the robots.txt group for this crawler refuses it.",
    "blocked_wildcard": "Blocked implicitly by a generic robots.txt rule; this crawler is not named.",
    "blocked_allowlist": (
        "Blocked implicitly: robots.txt names other agents and allows them, and a generic rule refuses every crawler "
        "that is not named, including this one. This looks like an allowlist written before this crawler existed."
    ),
    "partial": "Partly blocked: some paths are refused and the rest is allowed.",
    "partial_wildcard": "Partly blocked by a generic rule (User-agent: *); this crawler is not named.",
}


def tier_of(bot: str) -> str:
    """``search``, ``training`` or ``user`` from BOT_TIERS; ``other`` for a crawler the tiers do not list."""
    for tier, names in BOT_TIERS.items():
        if bot in names:
            return tier
    return "other"


def _named_allowed(bot: str, agent_rules: dict[str, AgentRules], page_path: str, wildcards: bool) -> list[str]:
    """Agents other than ``*`` and ``bot`` itself whose own record lets them in (usage pseudo-groups excluded)."""
    out = []
    for agent in agent_rules:
        if agent == "*" or agent.lower() == bot.lower() or agent.lower().startswith("__usage_"):
            continue
        status = classify_bot(agent, "", agent_rules, page_path=page_path, wildcards=wildcards)
        if status.status in ("allowed", "partial") and not status.via_wildcard:
            out.append(agent)
    return sorted(out)


def _rule_for(rules: AgentRules, status: BotStatus, page_path: str, wildcards: bool) -> tuple[str, str, int]:
    """The rule that decided, or ("", "", 0). The root reading also refuses on ``Disallow: /*`` (classify_bot does)."""
    if page_path == "/" and status.status in ("blocked", "partial"):
        for i, pattern in enumerate(rules.disallow):
            if pattern in ("/", "/*"):
                return "Disallow", pattern, rules.disallow_lines[i] if i < len(rules.disallow_lines) else 0
    found = decisive_rule(rules, page_path, wildcards=wildcards)
    return found if found else ("", "", 0)


def bot_access_for(
    bot: str,
    description: str,
    agent_rules: dict[str, AgentRules],
    *,
    page_path: str = "/",
    wildcards: bool = False,
) -> BotAccess:
    """Classify one crawler the way the audit does, and say which rule and which record decided."""
    status = classify_bot(bot, description, agent_rules, page_path=page_path, wildcards=wildcards)
    tier = tier_of(bot)

    if status.status == "missing":
        return BotAccess(bot=bot, tier=tier, access="allowed", summary=_SUMMARY["allowed_default"])

    rules = agent_rules[status.matched_agent] if status.matched_agent in agent_rules else AgentRules()
    directive, pattern, rule_line = _rule_for(rules, status, page_path, wildcards)
    common: dict[str, Any] = {
        "bot": bot,
        "tier": tier,
        "matched_group": status.matched_agent,
        "via_wildcard": status.via_wildcard,
        "directive": directive,
        "pattern": pattern,
        "rule_line": rule_line,
        "group_line": rules.line,
        "paths": [p for p in status.disallow_paths if p],
    }

    if status.status == "allowed":
        key = "allowed_wildcard" if status.via_wildcard else "allowed_named"
        return BotAccess(access="allowed", summary=_SUMMARY[key], **common)
    if status.status == "partial":
        key = "partial_wildcard" if status.via_wildcard else "partial"
        return BotAccess(access="partial", summary=_SUMMARY[key], **common)

    # blocked
    if not status.via_wildcard:
        return BotAccess(access="blocked_explicit", summary=_SUMMARY["blocked_explicit"], **common)
    named = _named_allowed(bot, agent_rules, page_path, wildcards)
    if not named:
        return BotAccess(access="blocked_wildcard", summary=_SUMMARY["blocked_wildcard"], **common)
    if len(named) >= ALLOWLIST_MIN_NAMED:
        return BotAccess(
            access="blocked_allowlist", summary=_SUMMARY["blocked_allowlist"], named_allowed=named, **common
        )
    reason = (
        "A generic rule refuses this crawler and one other agent is named and allowed "
        f"({named[0]}): robots.txt alone cannot tell a deliberate choice from an allowlist that predates this crawler."
    )
    return BotAccess(
        access="undetermined",
        summary=f"Blocked by a generic rule; {reason}",
        named_allowed=named,
        reason=reason,
        **common,
    )


def bot_access_unreadable(bots: dict, status_code: int) -> list[BotAccess]:
    """One entry per crawler when no robots.txt could be judged.

    A 4xx other than 429 means there is no robots.txt: RFC 9309 lets crawlers fetch everything. A 5xx, a 429 or no
    response means the rules could not be read and crawlers assume a full block until they can.
    """
    out = []
    for bot in bots:
        if 400 <= status_code < 500 and status_code != 429:
            out.append(
                BotAccess(
                    bot=bot,
                    tier=tier_of(bot),
                    access="allowed",
                    summary=f"Allowed: the site has no robots.txt (HTTP {status_code}), so nothing is restricted.",
                )
            )
        else:
            shown = f"HTTP {status_code}" if status_code else "no response"
            reason = f"robots.txt could not be read ({shown}); crawlers assume a full block until it can be."
            out.append(BotAccess(bot=bot, tier=tier_of(bot), access="undetermined", summary=reason, reason=reason))
    return out
