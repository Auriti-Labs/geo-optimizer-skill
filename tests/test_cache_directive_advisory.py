"""Bing AI preferences advisory (noarchive/nocache, ai-training, ai-grounding): informational, never scored."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from bs4 import BeautifulSoup

from geo_optimizer.cli.formatters import format_audit_json, format_audit_text
from geo_optimizer.cli.rich_formatter import format_audit_rich
from geo_optimizer.core.audit import build_recommendations
from geo_optimizer.core.audit_google_ai import detect_ai_preferences, run_google_ai_checks
from geo_optimizer.core.audit_robots import _audit_robots_from_response
from geo_optimizer.models.config import (
    BING_AI_PREFERENCES_SOURCE,
    BING_LEGACY_CONTROLS_STOP_DATE,
    GOOGLE_AI_POINTS,
)
from geo_optimizer.models.results import (
    AiPreferencesAdvisory,
    AuditResult,
    ContentResult,
    GoogleAiReadinessResult,
    LlmsTxtResult,
    MetaResult,
    RobotsResult,
    SchemaResult,
)
from geo_optimizer.utils.robots_parser import parse_robots_txt, usage_group_state

NOW = datetime(2026, 10, 9, tzinfo=timezone.utc)


def soup(head="", body="<p>" + "word " * 200 + "</p>"):
    return BeautifulSoup(f"<html><head>{head}</head><body>{body}</body></html>", "html.parser")


def meta(name, content):
    return f'<meta name="{name}" content="{content}">'


def _robots(**kwargs):
    return RobotsResult(found=True, bots_allowed=["Googlebot"], sitemaps=["https://x.test/sitemap.xml"], **kwargs)


def _run(head="", headers=None, robots=None):
    return run_google_ai_checks(
        soup(head),
        final_url="https://x.test/",
        http_status=200,
        headers=headers or {},
        robots=robots or _robots(),
        schemas=[],
        now=NOW,
    )


# -- legacy noarchive / nocache ------------------------------------------------


def test_no_directive_gives_an_empty_advisory():
    adv = detect_ai_preferences(soup(meta("robots", "index, follow")), {})
    assert adv == AiPreferencesAdvisory()
    assert not adv.detected and adv.notes == []


def test_noarchive_only_names_the_legacy_status_and_the_date():
    adv = detect_ai_preferences(soup(meta("robots", "noarchive")), {})
    assert adv.legacy_directives == ["noarchive"]
    assert adv.sources == {"legacy": ["meta robots"]}
    (note,) = adv.notes
    assert "noarchive detected (meta robots)" in note
    assert "legacy Bing controls, to be replaced by ai-training/ai-grounding" in note
    assert BING_LEGACY_CONTROLS_STOP_DATE == "2027-03-01"
    assert "Microsoft stops reading them after 2027-03-01" in note
    assert f"source: {BING_AI_PREFERENCES_SOURCE}" in note
    assert "Bing Webmaster blog 2026-10-30" in note


def test_nocache_only_and_both_sorted():
    assert detect_ai_preferences(soup(meta("robots", "nocache")), {}).legacy_directives == ["nocache"]
    both = detect_ai_preferences(soup(meta("robots", "nocache, noarchive")), {})
    assert both.legacy_directives == ["noarchive", "nocache"]
    assert "noarchive/nocache detected" in both.notes[0]


def test_legacy_reads_only_the_generic_and_bingbot_meta_names():
    # Microsoft: replace name="robots" with name="bingbot" to limit a tag to Bing. googlebot is not a Bing control.
    adv = detect_ai_preferences(soup(meta("bingbot", "noarchive") + meta("robots", "nocache")), {})
    assert adv.legacy_directives == ["noarchive", "nocache"]
    assert sorted(adv.sources["legacy"]) == ["meta bingbot", "meta robots"]
    assert detect_ai_preferences(soup(meta("googlebot", "noarchive")), {}).legacy_directives == []
    assert detect_ai_preferences(soup(meta("otherbot", "noarchive")), {}).legacy_directives == []
    assert detect_ai_preferences(soup(), {"X-Robots-Tag": "googlebot: noarchive"}).legacy_directives == []


def test_header_prefix_that_merely_starts_like_a_directive_is_still_an_agent():
    # "allbot" starts with the directive word "all": it is a user agent, so its tokens are not generic ones
    adv = detect_ai_preferences(soup(), {"X-Robots-Tag": "allbot: noindex, ai-training:disallow"})
    assert adv.ai_training == ""


def test_case_and_spacing_are_normalised():
    adv = detect_ai_preferences(soup('<meta NAME="Robots" content="  NoArchive ,  NOCACHE  ">'), {})
    assert adv.legacy_directives == ["noarchive", "nocache"]
    adv = detect_ai_preferences(
        soup('<meta name="BingBot" content=" AI-Training : DisAllow , AI-Grounding:DisallowExtended ">'), {}
    )
    assert (adv.ai_training, adv.ai_grounding) == ("disallow", "disallowextended")


def test_directives_inside_an_html_comment_do_not_count():
    s = soup(
        '<!-- <meta name="robots" content="noarchive, nocache"> -->'
        '<!-- <meta name="Bingbot" content="ai-training:disallow, ai-grounding:disallow"> -->' + meta("robots", "index")
    )
    assert detect_ai_preferences(s, {}) == AiPreferencesAdvisory()


def test_legacy_in_header_generic_and_prefixed():
    assert detect_ai_preferences(soup(), {"X-Robots-Tag": "noarchive"}).sources == {"legacy": ["X-Robots-Tag"]}
    adv = detect_ai_preferences(soup(), {"x-robots-tag": "otherbot: noarchive, bingbot: nocache"})
    assert adv.legacy_directives == ["nocache"]
    assert adv.sources == {"legacy": ["X-Robots-Tag (bingbot)"]}
    assert detect_ai_preferences(soup(), {"X-Robots-Tag": "otherbot: noarchive, nocache"}).legacy_directives == []


# -- ai-training / ai-grounding ------------------------------------------------


def test_page_level_preferences_in_meta_bingbot_and_robots():
    adv = detect_ai_preferences(soup(meta("Bingbot", "ai-training:disallow")), {})
    assert (adv.ai_training, adv.ai_grounding) == ("disallow", "")
    assert adv.sources == {"ai-training": ["meta bingbot"]}
    (note,) = adv.notes
    assert "ai-training:disallow detected (meta bingbot)" in note
    assert "reduces this page's visibility in Bing AI experiences" in note
    assert "neither choice guarantees inclusion" in note
    adv = detect_ai_preferences(soup(meta("robots", "ai-grounding:disallowextended")), {})
    assert adv.ai_grounding == "disallowextended" and adv.sources == {"ai-grounding": ["meta robots"]}


def test_meta_googlebot_does_not_carry_bing_preferences():
    assert detect_ai_preferences(soup(meta("googlebot", "ai-training:disallow")), {}).ai_training == ""


def test_allow_is_reported_as_state_without_a_warning():
    adv = detect_ai_preferences(soup(meta("bingbot", "ai-training:allow, ai-grounding:allow")), {})
    assert (adv.ai_training, adv.ai_grounding) == ("allow", "allow")
    assert adv.notes == [] and adv.detected


def test_unknown_values_are_ignored():
    adv = detect_ai_preferences(soup(meta("bingbot", "ai-training:maybe, ai-grounding:disallowextended2")), {})
    assert adv == AiPreferencesAdvisory()


def test_header_with_bingbot_prefix_carries_every_following_token():
    adv = detect_ai_preferences(
        soup(), {"X-Robots-Tag": "BingBot: ai-training:disallow, ai-grounding:disallowextended, noarchive"}
    )
    assert (adv.ai_training, adv.ai_grounding) == ("disallow", "disallowextended")
    assert adv.legacy_directives == ["noarchive"]
    assert adv.sources["ai-grounding"] == ["X-Robots-Tag (bingbot)"]


def test_header_for_another_agent_or_googlebot_is_ignored_for_preferences():
    header = {"X-Robots-Tag": "otherbot: ai-training:disallow, googlebot: ai-grounding:disallow"}
    assert detect_ai_preferences(soup(), header) == AiPreferencesAdvisory()
    assert detect_ai_preferences(soup(), {"X-Robots-Tag": "ai-grounding: disallow"}).ai_grounding == "disallow"


def test_most_restrictive_value_wins_across_sources():
    adv = detect_ai_preferences(
        soup(meta("robots", "ai-grounding:disallow") + meta("bingbot", "ai-grounding:disallowextended")), {}
    )
    assert adv.ai_grounding == "disallowextended"
    adv = detect_ai_preferences(
        soup(meta("robots", "ai-training:disallow")), {"X-Robots-Tag": "bingbot: ai-training:allow"}
    )
    assert adv.ai_training == "disallow"


# -- robots.txt __usage_ai-training --------------------------------------------


def test_usage_group_state():
    group = "__usage_ai-training"
    rules = parse_robots_txt("User-agent: *\nDisallow:\n\nUSER-AGENT: __Usage_AI-Training\nDisallow: /\n")
    assert usage_group_state(rules, group) == "disallow"
    assert usage_group_state(parse_robots_txt(f"User-agent: {group}\nDisallow: /private\n"), group) == "partial"
    assert usage_group_state(parse_robots_txt(f"User-agent: {group}\nAllow: /\n"), group) == "allow"
    # no group: the "*" group is not a fallback, and nothing is invented
    assert usage_group_state(parse_robots_txt("User-agent: *\nDisallow: /\n"), group) == ""


def _robots_response(text):
    r = MagicMock()
    r.status_code = 200
    r.text = text
    return r


def test_robots_audit_reads_the_group_without_changing_bot_results():
    plain = _audit_robots_from_response(_robots_response("User-agent: *\nDisallow:\n"))
    with_group = _audit_robots_from_response(
        _robots_response("User-agent: *\nDisallow:\n\nUser-agent: __usage_ai-training\nDisallow: /\n")
    )
    assert plain.ai_training_group == "" and with_group.ai_training_group == "disallow"
    assert (plain.bots_allowed, plain.bots_blocked, plain.citation_bots_ok) == (
        with_group.bots_allowed,
        with_group.bots_blocked,
        with_group.citation_bots_ok,
    )


def test_robots_txt_group_surfaces_in_the_advisory():
    adv = detect_ai_preferences(soup(), {}, RobotsResult(found=True, ai_training_group="disallow"))
    assert adv.robots_txt_ai_training == "disallow"
    assert adv.sources == {"robots.txt": ["robots.txt __usage_ai-training"]}
    (note,) = adv.notes
    assert "__usage_ai-training" in note and "neither choice guarantees inclusion" in note
    allow = detect_ai_preferences(soup(), {}, RobotsResult(found=True, ai_training_group="allow"))
    assert allow.robots_txt_ai_training == "allow" and allow.notes == []
    assert detect_ai_preferences(soup(), {}, MagicMock()).robots_txt_ai_training == ""  # not a real result


# -- scoring is untouched -----------------------------------------------------


def test_score_is_identical_with_and_without_the_signals():
    clean = _run(meta("robots", "index, follow"))
    flagged = _run(
        meta("robots", "noarchive, nocache") + meta("bingbot", "ai-training:disallow, ai-grounding:disallowextended"),
        {"X-Robots-Tag": "bingbot: noarchive"},
        _robots(ai_training_group="disallow"),
    )
    assert flagged.ai_preferences.detected and not clean.ai_preferences.detected
    assert (flagged.points, flagged.max_points) == (clean.points, clean.max_points)
    assert [(c.id, c.status, c.points) for c in flagged.checks] == [(c.id, c.status, c.points) for c in clean.checks]
    assert sum(GOOGLE_AI_POINTS.values()) == 20  # the rubric total is unchanged


# -- exposure -----------------------------------------------------------------


def _recs(advisory: AiPreferencesAdvisory) -> list[str]:
    return build_recommendations(
        "https://x.test/",
        RobotsResult(),
        LlmsTxtResult(),
        SchemaResult(),
        MetaResult(),
        ContentResult(),
        google_ai=GoogleAiReadinessResult(checked=True, ai_preferences=advisory),
    )


def test_recommendations_carry_the_notes_only_when_there_is_something_to_say():
    adv = detect_ai_preferences(soup(meta("robots", "noarchive") + meta("bingbot", "ai-training:disallow")), {})
    recs = _recs(adv)
    assert len(adv.notes) == 2 and all(note in recs for note in adv.notes)
    # Informational: after every scored recommendation, never in the high-priority group
    assert recs[-len(adv.notes) :] == adv.notes
    assert not any("Bing" in r for r in _recs(AiPreferencesAdvisory()))
    allow = detect_ai_preferences(soup(meta("bingbot", "ai-training:allow")), {})
    assert not any("ai-training" in r for r in _recs(allow))


def _audit_result(advisory: AiPreferencesAdvisory) -> AuditResult:
    return AuditResult(
        url="https://x.test/",
        score=50,
        band="foundation",
        google_ai=GoogleAiReadinessResult(checked=True, ai_preferences=advisory),
    )


def test_json_exposes_the_advisory_as_an_additive_field():
    adv = detect_ai_preferences(soup(meta("bingbot", "ai-grounding:disallowextended") + meta("robots", "nocache")), {})
    result = _audit_result(adv)
    result.score_max = {"google_ai": 20}  # as in rubric v2+: the category is then also listed under "checks"
    data = json.loads(format_audit_json(result))
    prefs = data["google_ai"]["ai_preferences"]
    assert prefs["legacy_directives"] == ["nocache"] and prefs["ai_grounding"] == "disallowextended"
    assert prefs["notes"] == adv.notes
    assert data["checks"]["google_ai"]["details"]["ai_preferences"] == prefs
    empty = json.loads(format_audit_json(_audit_result(AiPreferencesAdvisory())))
    assert empty["google_ai"]["ai_preferences"] == {
        "legacy_directives": [],
        "ai_training": "",
        "ai_grounding": "",
        "robots_txt_ai_training": "",
        "sources": {},
        "notes": [],
    }
    assert {"checked", "points", "max_points", "checks", "redirect_hops"} <= set(empty["google_ai"])


def test_robots_result_json_gets_the_group_state_as_an_additive_field():
    from dataclasses import asdict

    assert asdict(RobotsResult())["ai_training_group"] == ""


def test_text_formatter_shows_the_state_line_only_when_detected():
    adv = detect_ai_preferences(soup(meta("robots", "noarchive") + meta("bingbot", "ai-training:disallow")), {})
    text = format_audit_text(_audit_result(adv))
    assert "Bing AI preferences (advisory, not scored): legacy: noarchive; ai-training: disallow" in text
    assert not any(note in text for note in adv.notes)  # the notes live in the recommendations, not repeated
    assert "Bing AI preferences" not in format_audit_text(_audit_result(AiPreferencesAdvisory()))


def test_rich_formatter_lists_the_signals_only_when_detected():
    adv = detect_ai_preferences(
        soup(meta("robots", "noarchive, nocache") + meta("bingbot", "ai-grounding:disallow")),
        {},
        RobotsResult(found=True, ai_training_group="disallow"),
    )
    out = format_audit_rich(_audit_result(adv), width=120)
    assert "noarchive/nocache" in out and "AI-grounding" in out and "Training (robots.txt)" in out
    clean = format_audit_rich(_audit_result(AiPreferencesAdvisory()), width=120)
    assert "noarchive" not in clean and "AI-grounding" not in clean


def test_cache_roundtrip_keeps_the_advisory_and_the_robots_group_state():
    """A report rebuilt from the cached JSON must not lose the informational advisory (security review N1)."""
    from geo_optimizer.models.results import AiPreferencesAdvisory, AuditResult, GoogleAiReadinessResult, RobotsResult

    pytest.importorskip("fastapi")
    from geo_optimizer.web.app import _audit_result_to_dict, _dict_to_audit_result

    result = AuditResult(url="https://example.com")
    result.robots = RobotsResult(ai_training_group="disallow")
    result.google_ai = GoogleAiReadinessResult(
        checked=True,
        ai_preferences=AiPreferencesAdvisory(
            legacy_directives=["noarchive"],
            ai_grounding="disallowextended",
            sources={"legacy": ["meta robots"]},
            notes=["note"],
        ),
    )
    rebuilt = _dict_to_audit_result(_audit_result_to_dict(result))
    assert rebuilt.robots.ai_training_group == "disallow"
    prefs = rebuilt.google_ai.ai_preferences
    assert prefs.legacy_directives == ["noarchive"]
    assert prefs.ai_grounding == "disallowextended"
    assert prefs.sources == {"legacy": ["meta robots"]}
    assert prefs.notes == ["note"]


def test_cache_rebuild_ignores_malformed_advisory_fields():
    from geo_optimizer.models.results import AuditResult

    pytest.importorskip("fastapi")
    from geo_optimizer.web.app import _audit_result_to_dict, _dict_to_audit_result

    data = _audit_result_to_dict(AuditResult(url="https://example.com"))
    data["google_ai"] = {"checked": True, "ai_preferences": {"ai_training": 5, "notes": "x", "bogus": 1}}
    prefs = _dict_to_audit_result(data).google_ai.ai_preferences
    assert prefs.ai_training == "" and prefs.notes == []


def test_robots_group_with_disallow_root_overridden_by_allow_root_is_allow():
    from geo_optimizer.utils.robots_parser import parse_robots_txt, usage_group_state

    rules = parse_robots_txt("User-agent: __usage_ai-training\nDisallow: /\nAllow: /\n")
    assert usage_group_state(rules, "__usage_ai-training") == "allow"
