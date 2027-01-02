"""Per-crawler robots.txt access with its provenance: named, generic rule, dated allowlist, partial, undetermined.

Synthetic robots.txt files only (no real site). The reading is informational: no score reads ``bot_access``.
"""

from __future__ import annotations

from dataclasses import asdict

import pytest

from geo_optimizer.cli.formatters import _access_detail
from geo_optimizer.core.audit_robots import _audit_robots_from_response
from geo_optimizer.core.robots_access import bot_access_for, tier_of
from geo_optimizer.core.scoring import _score_robots
from geo_optimizer.models.config import AI_BOTS, ROBOTS_PARTIAL_BY_VERSION, SCORING_BY_VERSION
from geo_optimizer.models.results import BotAccess, RobotsResult
from geo_optimizer.utils.robots_parser import parse_robots_txt


class _Resp:
    def __init__(self, text: str, status: int = 200) -> None:
        self.text, self.status_code = text, status

    def __bool__(self) -> bool:  # requests.Response is falsy for 4xx and 5xx
        return self.status_code < 400


def _access(robots: str, bot: str = "OAI-SearchBot", **kw) -> BotAccess:
    result = _audit_robots_from_response(_Resp(robots), **kw)
    return next(a for a in result.bot_access if a.bot == bot)


def test_the_crawlers_named_in_the_brief_are_tracked() -> None:
    for bot in ("OAI-SearchBot", "Claude-SearchBot", "PerplexityBot"):
        assert bot in AI_BOTS and tier_of(bot) == "search"


def test_allowed_by_its_own_group() -> None:
    a = _access("User-agent: OAI-SearchBot\nAllow: /\n")
    assert (a.access, a.matched_group, a.via_wildcard) == ("allowed", "OAI-SearchBot", False)
    assert a.summary.startswith("Allowed: the group for this crawler permits it")


def test_blocked_by_name_records_group_rule_and_lines() -> None:
    a = _access("# x\nUser-agent: OAI-SearchBot\nDisallow: /\n")
    assert a.access == "blocked_explicit" and a.via_wildcard is False
    assert (a.matched_group, a.directive, a.pattern) == ("OAI-SearchBot", "Disallow", "/")
    assert (a.group_line, a.rule_line) == (2, 3)
    assert a.paths == ["/"]
    assert a.summary == "Blocked by name: the robots.txt group for this crawler refuses it."


def test_blocked_implicitly_by_a_generic_rule_when_nothing_is_named() -> None:
    a = _access("User-agent: *\nDisallow: /\n")
    assert a.access == "blocked_wildcard" and a.via_wildcard is True and a.matched_group == "*"
    assert a.named_allowed == []
    assert a.summary == "Blocked implicitly by a generic robots.txt rule; this crawler is not named."
    assert (a.rule_line, a.group_line) == (2, 1)


def test_dated_allowlist_two_named_agents_allowed_and_everyone_else_refused() -> None:
    robots = "User-agent: Googlebot\nAllow: /\n\nUser-agent: Bingbot\nAllow: /\n\nUser-agent: *\nDisallow: /\n"
    a = _access(robots)
    assert a.access == "blocked_allowlist" and a.named_allowed == ["Bingbot", "Googlebot"]
    assert "allowlist" in a.summary and "not named" not in a.summary.split("Blocked implicitly:")[0]
    # the named agents themselves are plainly allowed
    assert _access(robots, "Googlebot").access == "allowed"


def test_one_named_agent_is_undetermined_and_says_why() -> None:
    a = _access("User-agent: Googlebot\nAllow: /\n\nUser-agent: *\nDisallow: /\n")
    assert a.access == "undetermined" and a.named_allowed == ["Googlebot"]
    assert "one other agent is named and allowed (Googlebot)" in a.reason
    assert a.summary.startswith("Blocked by a generic rule;")


def test_partial_block_keeps_the_allowed_paths_out_of_the_block() -> None:
    a = _access("User-agent: PerplexityBot\nDisallow: /\nAllow: /public/\n", "PerplexityBot")
    assert a.access == "partial" and a.via_wildcard is False and a.paths == ["/"]
    w = _access("User-agent: *\nDisallow: /\nAllow: /public/\n", "PerplexityBot")
    assert w.access == "partial" and w.via_wildcard is True and "generic rule" in w.summary


def test_allowed_by_the_generic_rule_and_by_default() -> None:
    assert _access("User-agent: *\nDisallow: /private/\n").summary.startswith("Allowed by the generic rule")
    none = _access("User-agent: GPTBot\nDisallow: /\n")  # a record for another crawler, no generic rule
    assert none.access == "allowed" and none.matched_group is None
    assert none.summary.startswith("Allowed: no rule in robots.txt names or refuses")


def test_page_reading_of_rubric_v5_names_the_decisive_pattern() -> None:
    a = _access("User-agent: *\nDisallow: /blog/\n", page_path="/blog/post", wildcards=True)
    assert a.access == "blocked_wildcard" and (a.pattern, a.rule_line) == ("/blog/", 2)


def test_training_only_block_is_separated_from_search_and_does_not_change_the_score() -> None:
    result = _audit_robots_from_response(_Resp("User-agent: GPTBot\nDisallow: /\n\nUser-agent: CCBot\nDisallow: /\n"))
    by_bot = {a.bot: a for a in result.bot_access}
    assert (by_bot["GPTBot"].tier, by_bot["GPTBot"].access) == ("training", "blocked_explicit")
    assert (by_bot["CCBot"].tier, by_bot["CCBot"].access) == ("training", "blocked_explicit")
    assert by_bot["OAI-SearchBot"].tier == "search" and by_bot["OAI-SearchBot"].access == "allowed"
    # the score reads the name lists only: dropping the provenance changes nothing, in every rubric version
    bare = RobotsResult(**{**asdict(result), "bot_access": []})
    for version, weights in SCORING_BY_VERSION.items():
        partial = ROBOTS_PARTIAL_BY_VERSION[version]
        assert _score_robots(result, weights, partial) == _score_robots(bare, weights, partial)


@pytest.mark.parametrize(
    ("status", "access", "needle"),
    [
        (404, "allowed", "no robots.txt (HTTP 404)"),
        (503, "undetermined", "HTTP 503"),
        (429, "undetermined", "HTTP 429"),
        (0, "undetermined", "no response"),
    ],
)
def test_absent_or_unreadable_robots_txt(status: int, access: str, needle: str) -> None:
    result = _audit_robots_from_response(_Resp("", status) if status else None)
    assert len(result.bot_access) == len(AI_BOTS) and result.found is False
    assert {a.access for a in result.bot_access} == {access}
    assert needle in result.bot_access[0].summary


def test_classification_matches_the_name_lists_the_score_uses() -> None:
    robots = "User-agent: GPTBot\nDisallow: /\nUser-agent: PerplexityBot\nDisallow: /\nAllow: /a/\nUser-agent: *\nDisallow: /x/\n"
    result = _audit_robots_from_response(_Resp(robots))
    blocked = {a.bot for a in result.bot_access if a.access.startswith("blocked")}
    partial = {a.bot for a in result.bot_access if a.access == "partial"}
    assert blocked == set(result.bots_blocked) and partial == set(result.bots_partial)


def test_field_defaults_and_cache_round_trip() -> None:
    pytest.importorskip("fastapi")  # the web extra
    from geo_optimizer.web.app import _cached_bot_access

    assert asdict(RobotsResult())["bot_access"] == []
    result = _audit_robots_from_response(_Resp("User-agent: *\nDisallow: /\n"))
    rebuilt = _cached_bot_access({"bot_access": [asdict(a) for a in result.bot_access]})
    assert rebuilt == result.bot_access
    assert _cached_bot_access({"bot_access": [{"nonsense": 1}, "x"]}) == []  # a malformed cache entry is dropped
    assert _cached_bot_access(None) == []


def test_text_detail_line_names_the_group_and_the_rule() -> None:
    a = bot_access_for("OAI-SearchBot", "", parse_robots_txt("User-agent: *\nDisallow: /\n"))
    line = _access_detail(a)
    assert "Blocked implicitly by a generic robots.txt rule; this crawler is not named." in line
    assert "[User-agent: *; Disallow: /, line 2]" in line


def test_the_url_based_audit_fills_bot_access_on_every_path(monkeypatch) -> None:
    from geo_optimizer.core import audit_robots as mod

    monkeypatch.setattr(mod, "fetch_url", lambda url: (_Resp("User-agent: OAI-SearchBot\nDisallow: /\n"), None))
    found = mod.audit_robots_txt("https://example.test/")
    assert next(a for a in found.bot_access if a.bot == "OAI-SearchBot").access == "blocked_explicit"

    monkeypatch.setattr(mod, "fetch_url", lambda url: (None, "timeout"))
    down = mod.audit_robots_txt("https://example.test/")
    assert down.found is False and {a.access for a in down.bot_access} == {"undetermined"}

    monkeypatch.setattr(mod, "fetch_url", lambda url: (_Resp("", 403), None))
    refused = mod.audit_robots_txt("https://example.test/")
    assert {a.access for a in refused.bot_access} == {"allowed"}  # a 4xx is "no robots.txt": nothing is restricted
