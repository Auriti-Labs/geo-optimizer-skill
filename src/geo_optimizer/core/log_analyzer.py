"""
Server log analyzer for AI crawler activity (#227).

Parses Apache/Nginx combined log format and JSON logs to detect
AI bot visits, aggregate statistics, and identify top crawled pages.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from geo_optimizer.core.crawler_ips import verify_visits
from geo_optimizer.models.config import AGENT_FETCHER_KIND, AGENT_FETCHERS, AI_BOTS
from geo_optimizer.models.results import BotStats, CrawledPage, LogAnalysisResult

# Apache/Nginx combined log format:
# 1.2.3.4 - - [16/Apr/2026:10:00:00 +0200] "GET /path HTTP/1.1" 200 1234 "-" "UserAgent"
_COMBINED_RE = re.compile(
    r'^[\d.:a-fA-F]+\s+\S+\s+\S+\s+\[([^\]]+)\]\s+"(\S+)\s+(\S+)\s+[^"]*"\s+(\d+)\s+\S+\s+"[^"]*"\s+"([^"]*)"'
)

_LEADING_ADDRESS_RE = re.compile(r"^([\d.:a-fA-F]+)\s")
_JSON_ADDRESS_KEYS = ("remote_addr", "client_ip", "clientIp", "clientIP", "c-ip", "remote_ip", "ip", "ClientIP")

# Timestamps: access log (16/Apr/2026:10:00:00 +0200) and ISO 8601 (2026-04-16T10:00:00Z, or the date alone).
# Matched here because strptime's %b depends on the locale and Python 3.10's fromisoformat rejects "Z" and "+0200".
_CLOCK = r"(\d{2}):(\d{2}):(\d{2})(?:[.,](\d{1,9}))? ?(?:Z|([+-])(\d{2}):?(\d{2}))?"
_ACCESS_TIME_RE = re.compile(r"(\d{2})/([A-Z][a-z]{2})/(\d{4}):" + _CLOCK)
_ISO_TIME_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:[T ]" + _CLOCK + ")?")
_MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_MONTHS = {name: str(number) for number, name in enumerate(_MONTH_NAMES, start=1)}

_TOP_PAGES_LIMIT = 10
_DEFAULT_MAX_LINES = 1_000_000

# Build lowercase UA fragments for matching
_BOT_UA_FRAGMENTS: dict[str, str] = {}
for bot_name in AI_BOTS:
    _BOT_UA_FRAGMENTS[bot_name.lower()] = bot_name
# User-triggered agent fetchers (Google-Agent): recognised in logs, outside the robots.txt registry
for bot_name in AGENT_FETCHERS:
    _BOT_UA_FRAGMENTS[bot_name.lower()] = bot_name


def analyze_log_file(
    file_path: str | Path,
    *,
    max_lines: int = _DEFAULT_MAX_LINES,
    ranges: dict | None = None,
    range_sources: list[dict] | None = None,
) -> LogAnalysisResult:
    """Analyze a server log file for AI crawler activity.

    Supports Apache/Nginx combined format and JSON lines format.

    Args:
        file_path: Path to the log file.
        ranges: Published address ranges per bot (see ``core.crawler_ips``); when given, each crawler visit is
            checked against them and the result carries a ``verification``.
        range_sources: Where the ranges came from, recorded in the verification.

    Returns:
        LogAnalysisResult with bot stats and top crawled pages.
    """
    path = Path(file_path)
    if not path.is_file():
        return LogAnalysisResult(checked=True, log_file=str(path))

    bot_visits: dict[str, list[dict]] = defaultdict(list)
    total_lines = 0

    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            total_lines += 1
            if total_lines > max_lines:
                break
            entry = _parse_line(line)
            if not entry:
                continue
            bot = _match_bot(entry["ua"])
            if bot:
                bot_visits[bot].append(entry)

    ai_requests = sum(len(v) for v in bot_visits.values())

    bots = _aggregate_bots(bot_visits)
    top_pages = _aggregate_pages(bot_visits)

    date_range_start, date_range_end = _first_and_last(seen for b in bots for seen in (b.first_seen, b.last_seen))
    verification = verify_visits(bot_visits, ranges, range_sources or []) if ranges is not None else None
    return LogAnalysisResult(
        checked=True,
        log_file=str(path),
        total_lines=total_lines,
        ai_requests=ai_requests,
        date_range_start=date_range_start,
        date_range_end=date_range_end,
        bots=bots,
        top_pages=top_pages,
        verification=verification,
    )


def _parse_line(line: str) -> dict | None:
    """Parse a single log line (combined or JSON format)."""
    line = line.strip()
    if not line:
        return None

    # Try JSON first
    if line.startswith("{"):
        return _parse_json_line(line)

    # Try combined format
    m = _COMBINED_RE.match(line)
    if m:
        address = _LEADING_ADDRESS_RE.match(line)
        return {
            "ip": address.group(1) if address else "",
            "date": m.group(1),
            "method": m.group(2),
            "path": m.group(3),
            "status": m.group(4),
            "ua": m.group(5),
        }
    return None


def _parse_json_line(line: str) -> dict | None:
    """Parse a JSON log line (CloudFront, Vercel, etc.)."""
    try:
        obj = json.loads(line)
    except (json.JSONDecodeError, ValueError):
        return None
    ua = obj.get("user_agent") or obj.get("userAgent") or obj.get("http_user_agent") or ""
    path = obj.get("path") or obj.get("uri") or obj.get("url") or ""
    date = obj.get("timestamp") or obj.get("time") or obj.get("date") or ""
    address = next((str(obj[k]) for k in _JSON_ADDRESS_KEYS if obj.get(k)), "")
    return {
        "ip": address,
        "date": str(date),
        "method": obj.get("method", ""),
        "path": str(path),
        "status": str(obj.get("status", "")),
        "ua": str(ua),
    }


def _parse_timestamp(raw: str) -> datetime | None:
    """Return the UTC moment of a log timestamp (UTC assumed without an offset), or None if it cannot be read."""
    if m := _ACCESS_TIME_RE.fullmatch(raw):
        day, month_name, year, *clock = m.groups()
        month = _MONTHS.get(month_name, "0")
    elif m := _ISO_TIME_RE.fullmatch(raw):
        year, month, day, *clock = m.groups()
    else:
        return None
    hour, minute, second, fraction, sign, offset_hours, offset_minutes = clock
    try:
        moment = datetime(
            int(year),
            int(month),
            int(day),
            int(hour or 0),
            int(minute or 0),
            int(second or 0),
            int((fraction or "")[:6].ljust(6, "0")),
            tzinfo=timezone.utc,
        )
        offset = timedelta(hours=int(offset_hours or 0), minutes=int(offset_minutes or 0))
        return moment + offset if sign == "-" else moment - offset
    except (ValueError, OverflowError):
        return None


def _first_and_last(timestamps: Iterable[str]) -> tuple[str, str]:
    """Return the earliest and the latest timestamp, as written in the log.

    Timestamps that cannot be read are left out, unless none can be: then they are compared as text.
    """
    present = {raw for raw in timestamps if raw}
    timed = [(moment, raw) for raw in present if (moment := _parse_timestamp(raw))]
    if timed:
        return min(timed)[1], max(timed)[1]
    return min(present, default=""), max(present, default="")


def _match_bot(ua: str) -> str | None:
    """Match a user-agent string against known AI bots."""
    ua_lower = ua.lower()
    for fragment, name in _BOT_UA_FRAGMENTS.items():
        if fragment in ua_lower:
            return name
    return None


def _aggregate_bots(bot_visits: dict[str, list[dict]]) -> list[BotStats]:
    """Aggregate per-bot statistics."""
    stats: list[BotStats] = []
    for bot_name, visits in sorted(bot_visits.items(), key=lambda x: len(x[1]), reverse=True):
        pages = {v["path"] for v in visits}
        first_seen, last_seen = _first_and_last(v["date"] for v in visits)
        stats.append(
            BotStats(
                bot_name=bot_name,
                visits=len(visits),
                unique_pages=len(pages),
                first_seen=first_seen,
                last_seen=last_seen,
                kind=AGENT_FETCHER_KIND if bot_name in AGENT_FETCHERS else "",
            )
        )
    return stats


def _aggregate_pages(bot_visits: dict[str, list[dict]]) -> list[CrawledPage]:
    """Aggregate top crawled pages across all bots."""
    page_counter: Counter = Counter()
    page_bots: dict[str, set[str]] = defaultdict(set)

    for bot_name, visits in bot_visits.items():
        for v in visits:
            page_counter[v["path"]] += 1
            page_bots[v["path"]].add(bot_name)

    return [
        CrawledPage(path=path, total_visits=count, bots=sorted(page_bots[path]))
        for path, count in page_counter.most_common(_TOP_PAGES_LIMIT)
    ]
