"""Tests for Server Log Analyzer (#227)."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from geo_optimizer.cli.main import cli
from geo_optimizer.core.log_analyzer import _match_bot, _parse_line, analyze_log_file

_COMBINED_LINES = [
    '1.2.3.4 - - [16/Apr/2026:10:00:00 +0200] "GET /blog/guide HTTP/1.1" 200 5432 "-" "Mozilla/5.0 (compatible; GPTBot/1.0)"',
    '5.6.7.8 - - [16/Apr/2026:10:01:00 +0200] "GET /docs/api HTTP/1.1" 200 3210 "-" "ClaudeBot/1.0"',
    '5.6.7.8 - - [16/Apr/2026:10:02:00 +0200] "GET /blog/guide HTTP/1.1" 200 5432 "-" "ClaudeBot/1.0"',
    '9.0.1.2 - - [16/Apr/2026:10:03:00 +0200] "GET / HTTP/1.1" 200 8000 "-" "Mozilla/5.0 (Windows NT 10.0)"',
    '3.4.5.6 - - [17/Apr/2026:10:00:00 +0200] "GET /pricing HTTP/1.1" 200 2000 "-" "PerplexityBot/1.0"',
]

_JSON_LINES = [
    '{"timestamp":"2026-04-16T10:00:00Z","method":"GET","path":"/blog","status":200,"user_agent":"GPTBot/1.0"}',
    '{"timestamp":"2026-04-16T10:01:00Z","method":"GET","path":"/about","status":200,"user_agent":"ClaudeBot/1.0"}',
]


class TestParseLine:
    def test_combined_format(self):
        entry = _parse_line(_COMBINED_LINES[0])
        assert entry is not None
        assert entry["path"] == "/blog/guide"
        assert "GPTBot" in entry["ua"]

    def test_json_format(self):
        entry = _parse_line(_JSON_LINES[0])
        assert entry is not None
        assert entry["path"] == "/blog"
        assert "GPTBot" in entry["ua"]

    def test_empty_line(self):
        assert _parse_line("") is None
        assert _parse_line("   ") is None

    def test_invalid_line(self):
        assert _parse_line("this is not a log line") is None


class TestMatchBot:
    def test_matches_gptbot(self):
        assert _match_bot("Mozilla/5.0 (compatible; GPTBot/1.0)") == "GPTBot"

    def test_matches_claudebot(self):
        assert _match_bot("ClaudeBot/1.0") == "ClaudeBot"

    def test_no_match_regular_browser(self):
        assert _match_bot("Mozilla/5.0 (Windows NT 10.0)") is None

    def test_case_insensitive(self):
        assert _match_bot("gptbot/1.0") == "GPTBot"


class TestAnalyzeLogFile:
    def test_combined_log(self, tmp_path):
        log = tmp_path / "access.log"
        log.write_text("\n".join(_COMBINED_LINES))
        result = analyze_log_file(log)
        assert result.checked is True
        assert result.total_lines == 5
        assert result.ai_requests == 4  # 3 AI bots + 1 regular
        bot_names = [b.bot_name for b in result.bots]
        assert "GPTBot" in bot_names
        assert "ClaudeBot" in bot_names

    def test_json_log(self, tmp_path):
        log = tmp_path / "access.json"
        log.write_text("\n".join(_JSON_LINES))
        result = analyze_log_file(log)
        assert result.ai_requests == 2
        assert len(result.bots) == 2

    def test_top_pages(self, tmp_path):
        log = tmp_path / "access.log"
        log.write_text("\n".join(_COMBINED_LINES))
        result = analyze_log_file(log)
        assert len(result.top_pages) > 0
        assert result.top_pages[0].total_visits >= 1

    def test_missing_file(self, tmp_path):
        result = analyze_log_file(tmp_path / "nonexistent.log")
        assert result.checked is True
        assert result.total_lines == 0

    def test_empty_file(self, tmp_path):
        log = tmp_path / "empty.log"
        log.write_text("")
        result = analyze_log_file(log)
        assert result.ai_requests == 0
        assert result.bots == []

    def test_date_range(self, tmp_path):
        log = tmp_path / "access.log"
        log.write_text("\n".join(_COMBINED_LINES))
        result = analyze_log_file(log)
        assert result.date_range_start != ""
        assert result.date_range_end != ""

    def test_bot_unique_pages(self, tmp_path):
        log = tmp_path / "access.log"
        log.write_text("\n".join(_COMBINED_LINES))
        result = analyze_log_file(log)
        claude = next(b for b in result.bots if b.bot_name == "ClaudeBot")
        assert claude.visits == 2
        assert claude.unique_pages == 2


def _access_line(date, bot="GPTBot"):
    return f'1.2.3.4 - - [{date}] "GET / HTTP/1.1" 200 100 "-" "{bot}/1.0"'


def _json_line(timestamp, bot="GPTBot"):
    return json.dumps({"timestamp": timestamp, "path": "/", "status": 200, "user_agent": f"{bot}/1.0"})


def _write_log(tmp_path, *lines):
    log = tmp_path / "access.log"
    log.write_text("\n".join(lines))
    return log


# Rotated files joined out of order: the lines are not sorted by time.
_MONTH_END_LINES = [
    _access_line("01/Dec/2026:08:00:00 +0000", "GPTBot"),
    _access_line("03/Dec/2026:08:00:00 +0000", "ClaudeBot"),
    _access_line("28/Nov/2026:10:00:00 +0000", "GPTBot"),
    _access_line("30/Nov/2026:23:00:00 +0000", "ClaudeBot"),
]


class TestPeriodOrder:
    """The period follows time, not the alphabetical order of the timestamps."""

    def test_period_month_end_runs_from_november_to_december(self, tmp_path):
        result = analyze_log_file(_write_log(tmp_path, *_MONTH_END_LINES))
        assert result.date_range_start == "28/Nov/2026:10:00:00 +0000"
        assert result.date_range_end == "03/Dec/2026:08:00:00 +0000"
        assert {b.bot_name: (b.first_seen, b.last_seen) for b in result.bots} == {
            "GPTBot": ("28/Nov/2026:10:00:00 +0000", "01/Dec/2026:08:00:00 +0000"),
            "ClaudeBot": ("30/Nov/2026:23:00:00 +0000", "03/Dec/2026:08:00:00 +0000"),
        }

    def test_period_month_end_in_cli_output(self, tmp_path):
        log = str(_write_log(tmp_path, *_MONTH_END_LINES))
        text = CliRunner().invoke(cli, ["logs", "--file", log])
        assert "Period: 28/Nov/2026:10:00:00 +0000 → 03/Dec/2026:08:00:00 +0000" in text.output
        data = json.loads(CliRunner().invoke(cli, ["logs", "--file", log, "--format", "json"]).output)
        assert data["date_range_start"] == "28/Nov/2026:10:00:00 +0000"
        assert data["date_range_end"] == "03/Dec/2026:08:00:00 +0000"

    @pytest.mark.parametrize(
        ("earlier", "later"),
        [
            ("28/Jan/2026", "01/Feb/2026"),
            ("28/Feb/2026", "01/Mar/2026"),
            ("28/Mar/2026", "01/Apr/2026"),
            ("28/Apr/2026", "01/May/2026"),
            ("28/May/2026", "01/Jun/2026"),
            ("28/Jun/2026", "01/Jul/2026"),
            ("28/Jul/2026", "01/Aug/2026"),
            ("28/Aug/2026", "01/Sep/2026"),
            ("28/Sep/2026", "01/Oct/2026"),
            ("28/Oct/2026", "01/Nov/2026"),
            ("28/Nov/2026", "01/Dec/2026"),
            ("31/Dec/2026", "01/Jan/2027"),
        ],
    )
    def test_period_every_month_change(self, tmp_path, earlier, later):
        earlier, later = f"{earlier}:12:00:00 +0000", f"{later}:12:00:00 +0000"
        result = analyze_log_file(_write_log(tmp_path, _access_line(later), _access_line(earlier)))
        assert (result.date_range_start, result.date_range_end) == (earlier, later)

    def test_period_clock_change_uses_the_offset(self, tmp_path):
        # Clocks go back on 25 October: 02:50 +0200 is 00:50 UTC, 02:10 +0100 is 01:10 UTC.
        before, after = "25/Oct/2026:02:50:00 +0200", "25/Oct/2026:02:10:00 +0100"
        result = analyze_log_file(_write_log(tmp_path, _access_line(before), _access_line(after)))
        assert (result.date_range_start, result.date_range_end) == (before, after)

    @pytest.mark.parametrize(
        ("earlier", "later"),
        [
            # 30 Nov 22:30 UTC, 30 Nov 23:00 UTC
            ("2026-12-01T00:30:00+02:00", "2026-11-30T23:00:00Z"),
            # 1 Dec 01:00 UTC, 1 Dec 04:00 UTC
            ("2026-12-01T01:00:00Z", "2026-11-30T23:00:00-0500"),
            # 30 Nov 23:50 UTC, 30 Nov 23:55 UTC
            ("2026-12-01T05:20:00+05:30", "2026-11-30T23:55:00Z"),
            # 1 Dec 07:00 UTC, 1 Dec 08:00 with no offset, read as UTC
            ("2026-12-01T09:00:00+02:00", "2026-12-01 08:00:00"),
            # half a second apart
            ("2026-12-01T08:00:00Z", "2026-12-01T08:00:00.5Z"),
            # a quarter and half a second past
            ("2026-12-01T08:00:00.25Z", "2026-12-01T08:00:00.5Z"),
            # a date alone is its midnight: 1 Dec 00:00 UTC, 1 Dec 04:00 UTC
            ("2026-12-01", "2026-11-30T23:00:00-05:00"),
        ],
    )
    def test_period_iso_timestamps_follow_utc(self, tmp_path, earlier, later):
        result = analyze_log_file(_write_log(tmp_path, _json_line(later), _json_line(earlier)))
        assert (result.date_range_start, result.date_range_end) == (earlier, later)

    def test_period_access_and_json_lines_in_one_file(self, tmp_path):
        access, iso = "01/Dec/2026:08:00:00 +0000", "2026-11-30T08:00:00Z"
        result = analyze_log_file(_write_log(tmp_path, _access_line(access), _json_line(iso, "ClaudeBot")))
        assert (result.date_range_start, result.date_range_end) == (iso, access)

    @pytest.mark.parametrize(
        "unreadable",
        [
            "-",
            "00/Foo/2026:08:00:00 +0000",
            "30/Feb/2026:08:00:00 +0000",
            "0000-00-00 00:00:00",
            "0001-01-01T00:00:00+05:00",
            "zzz",
        ],
    )
    def test_period_leaves_out_unreadable_timestamps(self, tmp_path, unreadable):
        first, last = "28/Nov/2026:10:00:00 +0000", "01/Dec/2026:08:00:00 +0000"
        lines = [_access_line(unreadable), _access_line(last), _access_line(first)]
        result = analyze_log_file(_write_log(tmp_path, *lines, _access_line(unreadable, "ClaudeBot")))
        assert result.ai_requests == 4
        assert (result.date_range_start, result.date_range_end) == (first, last)
        # ClaudeBot has nothing better to show than what the log says
        assert {b.bot_name: (b.first_seen, b.last_seen) for b in result.bots} == {
            "GPTBot": (first, last),
            "ClaudeBot": (unreadable, unreadable),
        }

    def test_period_without_readable_timestamps_keeps_text_order(self, tmp_path):
        # Epoch milliseconds: same width, so text order is time order.
        lines = [_json_line(1796112000000), _json_line(1795856400000), _json_line(1796025600000), _json_line("")]
        result = analyze_log_file(_write_log(tmp_path, *lines))
        assert (result.date_range_start, result.date_range_end) == ("1795856400000", "1796112000000")

    def test_period_without_timestamps_is_empty(self, tmp_path):
        result = analyze_log_file(_write_log(tmp_path, _json_line("")))
        assert result.ai_requests == 1
        assert (result.date_range_start, result.date_range_end) == ("", "")
