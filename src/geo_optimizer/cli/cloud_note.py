"""One discreet line after a human-readable report, pointing to the hosted monitoring.

It goes to stderr, only after the ``text`` and ``rich`` formats, and only when someone is looking: a
terminal on stderr, no ``CI`` variable, no ``--output`` file. ``GEO_QUIET=1`` turns it off. Machine formats
(JSON, SARIF, JUnit, GitHub annotations, HTML, PDF) never get it, so parsing is not affected.
"""

from __future__ import annotations

import os
import sys

import click

CLOUD_NOTE = (
    "Want weekly alerts and PDF history for 10 domains without maintaining cron or SQLite? "
    "https://geoready.dev/pricing/?utm_source=cli"
)
_HUMAN_FORMATS = {"text", "rich"}
_TRUE = {"1", "true", "yes", "on"}


def should_show(output_format: str | None, output_file: str | None = None) -> bool:
    """True only for a person reading text or rich output in a terminal."""
    if output_format not in _HUMAN_FORMATS or output_file:
        return False
    if os.environ.get("GEO_QUIET", "").strip().lower() in _TRUE:
        return False
    if os.environ.get("CI", "").strip().lower() in _TRUE:
        return False
    return bool(sys.stderr.isatty())


def emit_cloud_note(output_format: str | None, output_file: str | None = None) -> None:
    """Print the note to stderr when ``should_show`` allows it."""
    if should_show(output_format, output_file):
        click.echo(f"\n{CLOUD_NOTE}", err=True)
