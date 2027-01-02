"""
Robots.txt parser with RFC 9309 compliance.

Supports:
- Allow and Disallow directives
- User-agent: * wildcard fallback
- Consecutive User-agent line stacking (RFC 9309)
- Case-insensitive agent matching
- Inline comment stripping
- BOM UTF-8 stripping (§ encoding conformance)
- 500KB content limit (RFC 9309 §2.5)
- Longest-match rule per Allow/Disallow (RFC 9309 §2.2.2)
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from urllib.parse import quote

# Maximum byte limit for the robots.txt file (RFC 9309 §2.5)
_MAX_ROBOTS_BYTES = 500 * 1024

logger = logging.getLogger(__name__)


@dataclass
class AgentRules:
    """Rules for a single User-agent in robots.txt."""

    allow: list[str] = field(default_factory=list)
    disallow: list[str] = field(default_factory=list)
    # gap #8: Crawl-delay directive (seconds), None if not set
    crawl_delay: float | None = None
    # Provenance: 1-based line (in the parsed text) of the User-agent line that opened this agent's record, and of
    # every Allow/Disallow, parallel to ``allow`` and ``disallow``. Informational: no score reads them.
    line: int = 0
    allow_lines: list[int] = field(default_factory=list)
    disallow_lines: list[int] = field(default_factory=list)


@dataclass
class BotStatus:
    """Classification result for a single bot."""

    bot: str
    description: str
    status: str  # "allowed", "blocked", "partial", "missing"
    matched_agent: str | None = None
    disallow_paths: list[str] = field(default_factory=list)
    # True if the permission comes only from the wildcard (not a specific rule)
    via_wildcard: bool = False


def parse_robots_txt(content: str) -> dict[str, AgentRules]:
    """
    Parse robots.txt content into a dict of agent → rules.

    Implements RFC 9309:
    - Removes BOM UTF-8 if present (§ encoding)
    - Truncates to 500KB before parsing (RFC 9309 §2.5)
    - Consecutive User-agent lines share the same rule block
    - Only Allow, Disallow and Crawl-delay end the stacking group; Sitemap and unknown records are ignored
    - Allow and Disallow are both tracked

    Args:
        content: Raw robots.txt text

    Returns:
        Dict mapping agent names to their AgentRules
    """
    # #108 — Remove BOM UTF-8 if present
    content = content.lstrip("\ufeff")

    # #110 — Limit to 500KB (RFC 9309 §2.5): truncate to bytes, then safe decode
    content_bytes = content.encode("utf-8", errors="replace")
    if len(content_bytes) > _MAX_ROBOTS_BYTES:
        logger.warning(
            "robots.txt exceeds RFC 9309 limit of 500KB (%d bytes): content truncated to %d bytes",
            len(content_bytes),
            _MAX_ROBOTS_BYTES,
        )
        content = content_bytes[:_MAX_ROBOTS_BYTES].decode("utf-8", errors="replace")

    agent_rules: dict[str, AgentRules] = {}
    current_agents: list[str] = []
    last_was_agent = False

    for lineno, line in enumerate(content.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue

        lower = line.lower()
        if lower.startswith("user-agent:"):
            agent = line.split(":", 1)[1].strip()
            agent = agent.split("#")[0].strip()
            if not last_was_agent:
                current_agents = []
            if agent not in agent_rules:
                agent_rules[agent] = AgentRules(line=lineno)
            current_agents.append(agent)
            last_was_agent = True
        elif lower.startswith("disallow:"):
            path = line.split(":", 1)[1].strip()
            path = path.split("#")[0].strip()
            for agent in current_agents:
                agent_rules[agent].disallow.append(path)
                agent_rules[agent].disallow_lines.append(lineno)
            last_was_agent = False
        elif lower.startswith("allow:"):
            path = line.split(":", 1)[1].strip()
            path = path.split("#")[0].strip()
            for agent in current_agents:
                agent_rules[agent].allow.append(path)
                agent_rules[agent].allow_lines.append(lineno)
            last_was_agent = False
        elif lower.startswith("crawl-delay:"):
            # gap #8: parse Crawl-delay per-agent directive
            raw = line.split(":", 1)[1].strip().split("#")[0].strip()
            try:
                delay = float(raw)
                for agent in current_agents:
                    if agent_rules[agent].crawl_delay is None:
                        agent_rules[agent].crawl_delay = delay
            except ValueError:
                pass
            last_was_agent = False
        # Any other record (Sitemap, Host, unknown keys) is not a group member and must not
        # interrupt a run of User-agent lines (RFC 9309 §2.2.1: unknown records are ignored).

    return agent_rules


_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_PERCENT_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2})")


def _normalize_path(value: str) -> str:
    """Bring a rule or a path to one spelling before comparing them (RFC 9309 §2.2.2): raw non-ASCII
    characters become UTF-8 percent escapes, escape hex digits are upper case, and escapes of unreserved
    characters are decoded. ``%2F`` stays encoded: it is not the same as ``/``."""
    value = quote(value, safe="/%:@!$&'()*+,;=?-._~")

    def _fix(match: re.Match[str]) -> str:
        char = chr(int(match.group(1), 16))
        return char if char in _UNRESERVED else "%" + match.group(1).upper()

    return _PERCENT_ESCAPE.sub(_fix, value)


def _rule_matches(rule_path: str, path: str, *, wildcards: bool) -> bool:
    """Whether one Allow/Disallow value matches ``path``.

    Default (``wildcards=False``): plain prefix match, the behaviour of rubrics v1 to v4, where ``*`` and
    ``$`` are ordinary characters. With ``wildcards=True`` RFC 9309 §2.2.3 applies: ``*`` matches any run of
    characters and a final ``$`` anchors the end of the path; rule and path are percent-normalised first.
    """
    if not wildcards:
        return path.startswith(rule_path) or rule_path == "/"
    rule_path, path = _normalize_path(rule_path), _normalize_path(path)
    anchored = rule_path.endswith("$")
    body = rule_path[:-1] if anchored else rule_path
    return _glob_matches(body.split("*"), path, anchored)


def _glob_matches(parts: list[str], path: str, anchored: bool) -> bool:
    """Match the pieces of a rule between its ``*`` against ``path``, without a regular expression.

    The first piece must open the path; the middle pieces are found left to right (the leftmost find leaves the
    most room for what follows); the last piece must close the path when the rule ends with ``$``, otherwise it
    only has to occur after the previous piece. Cost: one ``str.find`` per piece. A regex built from the same
    rule backtracks without bound on a hostile robots.txt such as ``/a*a*a*a*a*b``.
    """
    first, *rest = parts
    if not path.startswith(first):
        return False
    pos = len(first)
    if not rest:
        return pos == len(path) if anchored else True
    *middle, last = rest
    for piece in middle:
        found = path.find(piece, pos)
        if found < 0:
            return False
        pos = found + len(piece)
    if anchored:
        return len(path) - len(last) >= pos and path.endswith(last)
    return path.find(last, pos) >= 0


def _is_path_allowed(path: str, rules: AgentRules, *, wildcards: bool = False) -> bool | None:
    """
    Check if a path is allowed according to the longest-match rule (RFC 9309 §2.2.2).

    The rule with the longest prefix matching the path wins.
    In case of a tie, Allow takes precedence over Disallow.

    Args:
        path: The path to check (e.g. "/public/page")
        rules: The agent's rules
        wildcards: Apply RFC 9309 §2.2.3 (``*`` and ``$``); off by default for rubrics v1 to v4

    Returns:
        True if allowed, False if blocked, None if no rule matches
    """
    best_length = -1
    best_decision = None  # True=allow, False=disallow

    # Evaluate Disallow rules
    for disallow_path in rules.disallow:
        if not disallow_path:
            # Empty Disallow = allow everything (RFC compliant)
            continue
        # Fix #428: RFC 9309 §2.2.2 — wildcard * is NOT a metacharacter, only / is root
        if _rule_matches(disallow_path, path, wildcards=wildcards):
            match_len = len(disallow_path)
            if match_len > best_length:
                best_length = match_len
                best_decision = False
            elif match_len == best_length and best_decision is False:
                # Tie: Allow wins (handled below)
                pass

    # Evaluate Allow rules (take precedence in case of length tie)
    for allow_path in rules.allow:
        if not allow_path:
            continue
        if _rule_matches(allow_path, path, wildcards=wildcards):
            match_len = len(allow_path)
            if match_len > best_length:
                best_length = match_len
                best_decision = True
            elif match_len == best_length:
                # Tie: Allow takes precedence over Disallow (RFC 9309 §2.2.2)
                best_decision = True

    return best_decision


def decisive_rule(rules: AgentRules, path: str, *, wildcards: bool = False) -> tuple[str, str, int] | None:
    """The rule that settles ``path`` for one agent's record, as ``(directive, pattern, line)``, or None.

    Same longest-match reading as ``_is_path_allowed`` (RFC 9309 §2.2.2: the longest matching pattern wins, Allow wins a
    tie). ``line`` is 0 when the record carries no line numbers. Informational: the score never reads it.
    """
    best: tuple[str, str, int] | None = None
    best_length = -1
    for i, pattern in enumerate(rules.disallow):
        if pattern and _rule_matches(pattern, path, wildcards=wildcards) and len(pattern) > best_length:
            best_length = len(pattern)
            best = ("Disallow", pattern, rules.disallow_lines[i] if i < len(rules.disallow_lines) else 0)
    for i, pattern in enumerate(rules.allow):
        if pattern and _rule_matches(pattern, path, wildcards=wildcards) and len(pattern) >= best_length:
            best_length = len(pattern)
            best = ("Allow", pattern, rules.allow_lines[i] if i < len(rules.allow_lines) else 0)
    return best


def classify_bot(
    bot: str,
    description: str,
    agent_rules: dict[str, AgentRules],
    *,
    page_path: str = "/",
    wildcards: bool = False,
) -> BotStatus:
    """
    Classify a bot as allowed, blocked, partial, or missing based on robots.txt rules.

    Uses case-insensitive matching and falls back to wildcard User-agent: *.
    Implements longest-match (RFC 9309 §2.2.2) and "partial" classification
    when the bot has Disallow: / but also specific Allows (#106).

    Args:
        bot: Bot name (e.g. "GPTBot")
        description: Bot description
        agent_rules: Parsed robots.txt rules
        page_path: Path the bot is judged on. The default "/" keeps the root reading of rubrics v1 to v4, including
            the "partial" status; another path (rubric v5) classifies the bot for that page: blocked or allowed, by
            longest match.
        wildcards: Apply RFC 9309 §2.2.3 (``*`` and ``$``) to the rules

    Returns:
        BotStatus with classification
    """
    # Find matching agent (case-insensitive), fallback to wildcard *
    found_agent = None
    for agent in agent_rules:
        if agent.lower() == bot.lower():
            found_agent = agent
            break

    via_wildcard = False
    if found_agent is None and "*" in agent_rules:
        found_agent = "*"
        via_wildcard = True

    if found_agent is None:
        return BotStatus(bot=bot, description=description, status="missing")

    rules = agent_rules[found_agent]

    if page_path != "/":
        # Rubric v5: judge the bot on the page itself, with RFC 9309 matching. "Partial" is a statement about the
        # whole site (everything blocked except some paths), so it only exists for the root reading below.
        decision = _is_path_allowed(page_path, rules, wildcards=wildcards)
        return BotStatus(
            bot=bot,
            description=description,
            status="blocked" if decision is False else "allowed",
            matched_agent=found_agent,
            disallow_paths=rules.disallow,
            via_wildcard=via_wildcard,
        )

    # Check if the bot is completely blocked (Disallow: / or /*)
    is_blocked_root = any(d in ("/", "/*") for d in rules.disallow)
    has_allow_root = any(a in ("/", "/*") for a in rules.allow)

    # #106 — If Disallow: / but there are specific Allows → classify as "partial"
    if is_blocked_root and not has_allow_root:
        # Check if specific (non-root) Allows exist
        specific_allows = [a for a in rules.allow if a and a not in ("/", "/*")]
        if specific_allows:
            return BotStatus(
                bot=bot,
                description=description,
                status="partial",
                matched_agent=found_agent,
                disallow_paths=rules.disallow,
                via_wildcard=via_wildcard,
            )
        return BotStatus(
            bot=bot,
            description=description,
            status="blocked",
            matched_agent=found_agent,
            disallow_paths=rules.disallow,
            via_wildcard=via_wildcard,
        )
    elif not rules.disallow or all(d == "" for d in rules.disallow):
        return BotStatus(
            bot=bot,
            description=description,
            status="allowed",
            matched_agent=found_agent,
            via_wildcard=via_wildcard,
        )
    else:
        # Use longest-match to check the root path "/"
        # If "/" is allowed, the bot is "allowed"
        decision = _is_path_allowed("/", rules, wildcards=wildcards)
        if decision is False:
            return BotStatus(
                bot=bot,
                description=description,
                status="blocked",
                matched_agent=found_agent,
                disallow_paths=rules.disallow,
                via_wildcard=via_wildcard,
            )
        return BotStatus(
            bot=bot,
            description=description,
            status="allowed",
            matched_agent=found_agent,
            disallow_paths=rules.disallow,
            via_wildcard=via_wildcard,
        )


def usage_group_state(agent_rules: dict[str, AgentRules], group: str) -> str:
    """State of a robots.txt usage group such as ``__usage_ai-training``: "" when absent, else
    "disallow" (whole site refused), "partial" (some paths refused) or "allow".

    The group is looked up by its own name only: the ``*`` group is deliberately not a fallback, because a missing
    usage group means the default (allow), not "same as everyone else".
    """
    if not any(agent.lower() == group.lower() for agent in agent_rules):
        return ""
    status = classify_bot(group, "", {a: r for a, r in agent_rules.items() if a != "*"}).status
    if status == "blocked":
        return "disallow"
    rules = next(r for a, r in agent_rules.items() if a.lower() == group.lower())
    # A bare "/" that classify_bot did not report as blocked was overridden by "Allow: /" (RFC 9309 tie-break):
    # it is not a partial refusal. Any other Disallow path is.
    if status == "partial" or any(d and d != "/" for d in rules.disallow):
        return "partial"
    return "allow"
