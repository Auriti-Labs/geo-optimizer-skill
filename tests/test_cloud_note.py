"""The hosted-monitoring note: stderr only, human formats only, never in CI or when GEO_QUIET is set."""

from __future__ import annotations

import click
import pytest
from click.testing import CliRunner

from geo_optimizer.cli import cloud_note
from geo_optimizer.cli.cloud_note import CLOUD_NOTE, emit_cloud_note, should_show


@pytest.fixture()
def tty(monkeypatch):
    """A terminal on stderr, no CI and no GEO_QUIET."""
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GEO_QUIET", raising=False)
    monkeypatch.setattr(cloud_note.sys.stderr, "isatty", lambda: True, raising=False)


@pytest.mark.parametrize("fmt", ["text", "rich"])
def test_shown_after_human_formats_in_a_terminal(tty, fmt):
    assert should_show(fmt) is True


@pytest.mark.parametrize("fmt", ["json", "sarif", "junit", "github", "html", "pdf", None])
def test_never_shown_for_machine_formats(tty, fmt):
    assert should_show(fmt) is False


def test_not_shown_when_the_report_goes_to_a_file(tty):
    assert should_show("text", "report.txt") is False


@pytest.mark.parametrize("value", ["1", "true", "YES", "on"])
def test_geo_quiet_turns_it_off(tty, monkeypatch, value):
    monkeypatch.setenv("GEO_QUIET", value)
    assert should_show("text") is False


def test_not_shown_in_ci(tty, monkeypatch):
    monkeypatch.setenv("CI", "true")
    assert should_show("text") is False


def test_not_shown_without_a_terminal(monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GEO_QUIET", raising=False)
    monkeypatch.setattr(cloud_note.sys.stderr, "isatty", lambda: False, raising=False)
    assert should_show("text") is False


def test_the_note_goes_to_stderr_and_leaves_stdout_untouched(monkeypatch):
    # CliRunner swaps sys.stderr, so the terminal check is stubbed here and covered by the tests above.
    monkeypatch.setattr(cloud_note, "should_show", lambda *_a, **_k: True)

    @click.command()
    def cmd():
        click.echo('{"score": 1}')
        emit_cloud_note("text")

    try:
        runner = CliRunner(mix_stderr=False)  # click < 8.2 mixes stderr into stdout by default
    except TypeError:  # click >= 8.2 removed the argument: the streams are always separate
        runner = CliRunner()
    result = runner.invoke(cmd)
    assert result.stdout == '{"score": 1}\n'
    assert CLOUD_NOTE in result.stderr


def test_the_note_text_is_one_line_with_the_utm_source():
    assert "\n" not in CLOUD_NOTE
    assert CLOUD_NOTE.endswith("?utm_source=cli")
