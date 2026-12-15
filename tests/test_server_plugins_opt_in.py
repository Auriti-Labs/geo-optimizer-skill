"""Third-party check plugins are opt-in for the MCP server and geo-web (GEO_ENABLE_PLUGINS)."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from geo_optimizer.core.registry import server_plugins_enabled


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, False), ("", False), ("0", False), ("no", False), ("1", True), ("true", True), (" On ", True)],
)
def test_server_plugins_enabled_reads_the_env(monkeypatch, value, expected):
    """Plugins stay off unless GEO_ENABLE_PLUGINS is explicitly truthy."""
    monkeypatch.delenv("GEO_ENABLE_PLUGINS", raising=False)
    if value is not None:
        monkeypatch.setenv("GEO_ENABLE_PLUGINS", value)
    assert server_plugins_enabled() is expected


def test_mcp_geo_audit_does_not_load_plugins_by_default(monkeypatch):
    """geo_audit passes load_plugins=False to the engine unless the operator opted in."""
    pytest.importorskip("mcp")
    from geo_optimizer.mcp.server import geo_audit

    monkeypatch.delenv("GEO_ENABLE_PLUGINS", raising=False)
    result = MagicMock()
    with (
        patch("geo_optimizer.core.audit.run_full_audit", return_value=result) as audit,
        patch("geo_optimizer.mcp.server._to_json", return_value=json.dumps({"ok": True})),
    ):
        geo_audit("https://example.com")
    assert audit.call_args.kwargs["load_plugins"] is False

    monkeypatch.setenv("GEO_ENABLE_PLUGINS", "1")
    with (
        patch("geo_optimizer.core.audit.run_full_audit", return_value=result) as audit,
        patch("geo_optimizer.mcp.server._to_json", return_value=json.dumps({"ok": True})),
    ):
        geo_audit("https://example.com")
    assert audit.call_args.kwargs["load_plugins"] is True


def test_web_audit_does_not_load_plugins_by_default(monkeypatch):
    """POST /api/audit runs the engine with load_plugins=False unless the operator opted in."""
    pytest.importorskip("starlette")
    pytest.importorskip("fastapi")
    from starlette.testclient import TestClient

    from geo_optimizer.web.app import _audit_cache, _rate_limit_store, app
    from tests.test_web_app import _make_mock_audit_result

    monkeypatch.delenv("GEO_ENABLE_PLUGINS", raising=False)
    _audit_cache.clear()
    _rate_limit_store.clear()
    with patch("geo_optimizer.core.audit.run_full_audit", return_value=_make_mock_audit_result()) as audit:
        TestClient(app).post("/api/audit", json={"url": "https://example.com"})
    assert audit.call_args.kwargs["load_plugins"] is False


# ─── Entry points that reach the audit through another function ──────────────────────────────────
# geo_fix, geo_gap_analysis and the competitive narrative start their own audits. They must carry
# the operator's opt-in down to run_full_audit instead of falling back to the engine default.


class _Stop(Exception):
    """Raised by the patched audit so a test can read the call without running the rest."""


def test_run_all_fixes_forwards_load_plugins():
    from geo_optimizer.core.fixer import run_all_fixes

    for flag in (False, True):
        with patch("geo_optimizer.core.audit.run_full_audit", side_effect=_Stop) as audit, pytest.raises(_Stop):
            run_all_fixes("https://example.com", load_plugins=flag)
        assert audit.call_args.kwargs["load_plugins"] is flag


def test_run_gap_analysis_forwards_load_plugins():
    from geo_optimizer.core.gap_analysis import run_gap_analysis

    for flag in (False, True):
        with patch("geo_optimizer.core.gap_analysis.run_full_audit", side_effect=_Stop) as audit, pytest.raises(_Stop):
            run_gap_analysis("https://a.example", "https://b.example", load_plugins=flag)
        assert audit.call_args.kwargs["load_plugins"] is flag


def test_competitive_narrative_forwards_load_plugins():
    from geo_optimizer.core.competitive_narrative import run_competitive_narrative_analysis

    for flag in (False, True):
        with (
            patch("geo_optimizer.core.competitive_narrative.run_full_audit", side_effect=_Stop) as audit,
            patch("geo_optimizer.utils.validators.validate_public_url", return_value=(True, "")),
        ):
            run_competitive_narrative_analysis("https://a.example", ["https://b.example"], load_plugins=flag)
        assert audit.call_args.kwargs["load_plugins"] is flag


def test_the_python_api_still_loads_plugins_by_default():
    """Backward compatibility: only the server entry points opt out."""
    import inspect

    from geo_optimizer.core.competitive_narrative import run_competitive_narrative_analysis
    from geo_optimizer.core.fixer import run_all_fixes
    from geo_optimizer.core.gap_analysis import run_gap_analysis

    for fn in (run_all_fixes, run_gap_analysis, run_competitive_narrative_analysis):
        assert inspect.signature(fn).parameters["load_plugins"].default is True


def test_mcp_geo_fix_and_gap_analysis_follow_the_opt_in(monkeypatch):
    pytest.importorskip("mcp")
    from geo_optimizer.mcp.server import geo_fix, geo_gap_analysis

    for env, expected in ((None, False), ("1", True)):
        monkeypatch.delenv("GEO_ENABLE_PLUGINS", raising=False)
        if env:
            monkeypatch.setenv("GEO_ENABLE_PLUGINS", env)
        with (
            patch("geo_optimizer.utils.validators.validate_public_url", return_value=(True, "")),
            patch("geo_optimizer.mcp.server._to_json", return_value="{}"),
            patch("geo_optimizer.core.fixer.run_all_fixes") as fixes,
            patch("geo_optimizer.core.gap_analysis.run_gap_analysis") as gap,
        ):
            geo_fix("https://example.com")
            geo_gap_analysis("https://a.example", "https://b.example")
        assert fixes.call_args.kwargs["load_plugins"] is expected
        assert gap.call_args.kwargs["load_plugins"] is expected


def test_web_gap_analysis_does_not_load_plugins_by_default(monkeypatch):
    pytest.importorskip("starlette")
    pytest.importorskip("fastapi")
    from starlette.testclient import TestClient

    from geo_optimizer.web.app import _rate_limit_store, app

    monkeypatch.delenv("GEO_ENABLE_PLUGINS", raising=False)
    _rate_limit_store.clear()
    client = TestClient(app)
    with (
        patch("geo_optimizer.utils.validators.validate_public_url", return_value=(True, "")),
        patch("geo_optimizer.core.audit.run_full_audit", side_effect=_Stop) as audit,
    ):
        client.post("/api/gap-analysis", json={"url1": "https://a.example", "url2": "https://b.example"})
    audit.assert_called()
    assert audit.call_args.kwargs["load_plugins"] is False


def test_web_gap_analysis_resolves_url_validator_without_stats_url(monkeypatch):
    """N11: without GEO_STATS_API_URL the handler must not raise NameError on validate_public_url."""
    pytest.importorskip("starlette")
    pytest.importorskip("fastapi")
    from starlette.testclient import TestClient

    from geo_optimizer.web.app import _rate_limit_store, app

    monkeypatch.delenv("GEO_STATS_API_URL", raising=False)
    _rate_limit_store.clear()
    # Private address: the real validator must reject it with a 400, not crash with a 500.
    response = TestClient(app).post(
        "/api/gap-analysis", json={"url1": "http://127.0.0.1/", "url2": "http://127.0.0.1/"}
    )
    assert response.status_code == 400
