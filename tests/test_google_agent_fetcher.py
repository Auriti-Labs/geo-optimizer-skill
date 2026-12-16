"""Google-Agent (user-triggered fetcher): recognised in logs, outside the robots.txt registry. No network."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import Mock

from click.testing import CliRunner

from geo_optimizer.cli.logs_cmd import logs
from geo_optimizer.core.audit_robots import _audit_robots_from_response
from geo_optimizer.core.log_analyzer import _match_bot, analyze_log_file
from geo_optimizer.models.config import (
    AGENT_FETCHER_KIND,
    AGENT_FETCHER_ROBOTS_NOTE,
    AGENT_FETCHERS,
    AI_BOTS,
    BOT_TIERS,
    CITATION_BOTS,
)

ROOT = Path(__file__).resolve().parent.parent
_URL = "+https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent"
_UA_MOBILE = (
    "Mozilla/5.0 (Linux; Android 6.0.1; Nexus 5X Build/MMB29P) AppleWebKit/537.36 (KHTML, like Gecko) "
    f"Chrome/120.0.0.0 Mobile Safari/537.36 (compatible; Google-Agent; {_URL})"
)
_UA_DESKTOP = (
    "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Google-Agent; "
    f"{_URL}) Chrome/120.0.0.0 Safari/537.36"
)


def _line(ip: str, path: str, ua: str) -> str:
    return f'{ip} - - [16/Dec/2026:10:00:00 +0000] "GET {path} HTTP/1.1" 200 1234 "-" "{ua}"'


def _log(tmp_path) -> Path:
    log = tmp_path / "access.log"
    log.write_text(
        "\n".join(
            [
                _line("1.1.1.1", "/a", _UA_MOBILE),
                _line("1.1.1.2", "/b", _UA_DESKTOP),
                _line("2.2.2.2", "/a", "Mozilla/5.0 (compatible; GPTBot/1.0)"),
                _line("3.3.3.3", "/", "Mozilla/5.0 (Windows NT 10.0) Chrome/120"),
            ]
        )
    )
    return log


class TestRegistryBoundaries:
    def test_listed_only_in_agent_fetchers(self):
        assert "Google-Agent" in AGENT_FETCHERS
        assert "Google-Agent" not in AI_BOTS
        assert "Google-Agent" not in CITATION_BOTS
        assert all("Google-Agent" not in bots for bots in BOT_TIERS.values())

    def test_published_bot_count_unchanged(self):
        assert len(AI_BOTS) == 27

    def test_note_says_robots_txt_is_generally_ignored(self):
        assert "ignore robots.txt" in AGENT_FETCHER_ROBOTS_NOTE
        assert "forged" in AGENT_FETCHER_ROBOTS_NOTE


class TestMatching:
    def test_matches_mobile_and_desktop_user_agents(self):
        assert _match_bot(_UA_MOBILE) == "Google-Agent"
        assert _match_bot(_UA_DESKTOP) == "Google-Agent"

    def test_case_insensitive(self):
        assert _match_bot("compatible; google-agent;") == "Google-Agent"

    def test_googlebot_is_not_reclassified(self):
        assert _match_bot("Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)") == "Googlebot"

    def test_plain_browser_is_not_matched(self):
        assert _match_bot("Mozilla/5.0 (Windows NT 10.0) Chrome/120") is None


class TestLogAnalysis:
    def test_visits_counted_and_marked_as_agent(self, tmp_path):
        result = analyze_log_file(_log(tmp_path))
        agent = next(b for b in result.bots if b.bot_name == "Google-Agent")
        assert agent.visits == 2
        assert agent.unique_pages == 2
        assert agent.kind == AGENT_FETCHER_KIND
        assert result.ai_requests == 3

    def test_other_bots_keep_an_empty_kind(self, tmp_path):
        result = analyze_log_file(_log(tmp_path))
        gpt = next(b for b in result.bots if b.bot_name == "GPTBot")
        assert gpt.kind == ""

    def test_unverifiable_without_published_ranges(self, tmp_path):
        result = analyze_log_file(_log(tmp_path), ranges={}, range_sources=[])
        entry = next(b for b in result.verification.bots if b.bot == "Google-Agent")
        assert entry.ranges_available is False
        assert entry.verified == 0 and entry.outside_ranges == 0
        assert result.verification.unverifiable >= 2


class TestCli:
    def test_text_report_has_the_robots_note(self, tmp_path):
        out = CliRunner().invoke(logs, ["--file", str(_log(tmp_path))]).output
        assert "Google-Agent" in out
        assert "generally ignore robots.txt" in out

    def test_no_note_without_the_agent(self, tmp_path):
        log = tmp_path / "a.log"
        log.write_text(_line("2.2.2.2", "/", "GPTBot/1.0"))
        out = CliRunner().invoke(logs, ["--file", str(log)]).output
        assert "robots.txt" not in out

    def test_json_carries_kind(self, tmp_path):
        out = CliRunner().invoke(logs, ["--file", str(_log(tmp_path)), "--format", "json"]).output
        kinds = {b["bot_name"]: b["kind"] for b in json.loads(out)["bots"]}
        assert kinds == {"Google-Agent": AGENT_FETCHER_KIND, "GPTBot": ""}


class TestRobotsAuditUnchanged:
    def test_robots_rule_for_the_agent_does_not_change_the_audit(self):
        base = "User-agent: *\nAllow: /\n"
        blocked = base + "\nUser-agent: Google-Agent\nDisallow: /\n"
        r1 = _audit_robots_from_response(Mock(status_code=200, text=base))
        r2 = _audit_robots_from_response(Mock(status_code=200, text=blocked))
        assert r1.bots_blocked == r2.bots_blocked == []
        assert r1.bots_allowed == r2.bots_allowed
        assert r1.bots_missing == r2.bots_missing
        assert r1.citation_bots_ok == r2.citation_bots_ok

    def test_fix_writes_no_rule_for_the_agent(self):
        from geo_optimizer.core.fixer import generate_robots_fix
        from geo_optimizer.models.results import AuditResult

        item = generate_robots_fix(AuditResult(url="https://example.com"), "https://example.com")
        assert item is not None
        assert "Google-Agent" not in item.content


class TestDocs:
    def test_both_doc_copies_say_robots_txt_is_generally_ignored(self):
        for base in ("docs", "src/geo_optimizer/web/docs"):
            for name in ("ai-bots-reference.md", "geo-logs.md"):
                text = (ROOT / base / name).read_text(encoding="utf-8")
                assert "Google-Agent" in text
                assert "ignore" in text.split("Google-Agent", 1)[1]
