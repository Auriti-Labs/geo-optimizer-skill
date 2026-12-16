"""Gaps in the independent evaluation scenarios (docs/evaluation.md: E09, E10, E12). Offline, no network."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from click.testing import CliRunner

from geo_optimizer.cli.main import cli
from geo_optimizer.core.registry import CheckRegistry, server_plugins_enabled
from tests.test_fix import _make_result

_FIX_PATCHES = (
    "geo_optimizer.core.llms_generator.discover_sitemap",
    "geo_optimizer.core.llms_generator.fetch_sitemap",
)


def _invoke_fix(args: list[str]):
    with (
        patch("geo_optimizer.cli.fix_cmd.validate_public_url", return_value=(True, None)),
        patch("geo_optimizer.core.audit.run_full_audit", return_value=_make_result()),
        patch(_FIX_PATCHES[0], return_value=None),
        patch(_FIX_PATCHES[1], return_value=[]),
    ):
        return CliRunner().invoke(cli, ["fix", "--url", "https://example.com", *args])


def test_e09_fix_preview_writes_nothing(tmp_path, monkeypatch):
    """Without --apply the working directory stays exactly as it was."""
    monkeypatch.chdir(tmp_path)
    result = _invoke_fix([])
    assert result.exit_code == 0
    assert list(tmp_path.iterdir()) == []


def test_e10_fix_apply_writes_only_inside_the_requested_directory(tmp_path, monkeypatch):
    """With --apply every file lands under --output-dir; nothing else in the working directory changes."""
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    out = tmp_path / "chosen"
    result = _invoke_fix(["--apply", "--output-dir", str(out)])
    assert result.exit_code == 0
    written = [p for p in out.rglob("*") if p.is_file()]
    assert written, "expected at least one generated file"
    assert all(out.resolve() in p.resolve().parents for p in written)
    assert list(work.iterdir()) == []
    assert not any(Path(tmp_path, n).exists() for n in ("geo-fixes", "robots.txt", "llms.txt"))


def test_e12_no_plugins_wins_over_the_server_opt_in(monkeypatch):
    """GEO_ENABLE_PLUGINS=1 turns the server opt-in on, GEO_NO_PLUGINS=1 still keeps entry points from loading."""
    entry_point = MagicMock()
    entry_point.name = "fake_plugin"
    monkeypatch.setenv("GEO_ENABLE_PLUGINS", "1")
    monkeypatch.setenv("GEO_NO_PLUGINS", "1")
    assert server_plugins_enabled() is True
    with patch("importlib.metadata.entry_points", return_value=[entry_point]):
        assert CheckRegistry.load_entry_points() == 0
    entry_point.load.assert_not_called()
