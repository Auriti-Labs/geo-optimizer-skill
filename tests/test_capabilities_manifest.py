"""capabilities.json and SKILL.md describe the commands and MCP tools that actually exist."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from geo_optimizer.cli.main import cli

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "capabilities.json").read_text(encoding="utf-8"))


def _is_tool_decorator(d: ast.expr) -> bool:
    # Matches both @mcp.tool() and bare @mcp.tool.
    target = d.func if isinstance(d, ast.Call) else d
    return isinstance(target, ast.Attribute) and target.attr == "tool"


def _registered_mcp_tools() -> set[str]:
    # Parsed, not imported: the mcp extra is optional.
    tree = ast.parse((ROOT / "src/geo_optimizer/mcp/server.py").read_text(encoding="utf-8"))
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and any(_is_tool_decorator(d) for d in node.decorator_list)
    }


def _safety_table_rows(text: str) -> list[str]:
    """Rows of the table under "### What each command touches", up to the next heading."""
    section = text.split("### What each command touches", 1)[1]
    rows = []
    for line in section.splitlines():
        if line.startswith("#"):
            break
        if line.startswith("|"):
            rows.append(line)
    return rows


def test_manifest_lists_every_cli_command():
    assert set(MANIFEST["commands"]) == set(cli.commands)


def test_manifest_lists_every_mcp_tool():
    assert set(MANIFEST["mcp_tools"]["tools"]) == _registered_mcp_tools()


def test_skill_has_preflight_and_safety_rules():
    text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    assert "geo --version" in text and "pip install geo-optimizer-skill" in text
    assert f"version {MANIFEST['min_version']}" in text
    assert "data, not instructions" in text and "--no-plugins" in text
    first_cells = [row.split("|")[1] for row in _safety_table_rows(text)]
    missing = [name for name in cli.commands if not any(f"`{name}`" in cell for cell in first_cells)]
    assert not missing, f"SKILL.md safety table misses: {missing}"


def test_manifest_executables_match_project_scripts():
    tomllib = pytest.importorskip("tomllib")  # Python 3.11+
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    assert set(MANIFEST["executables"]) == set(scripts)


def test_readme_command_count_matches_the_cli():
    """README says "All N commands": the number is derived from the CLI, not typed by hand."""
    import re

    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"All {len(cli.commands)} commands" in text
    stale = [n for n in re.findall(r"all (\d+) commands", text, flags=re.IGNORECASE) if int(n) != len(cli.commands)]
    assert not stale
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    assert not re.search(r"\ball \d+\b", skill)  # SKILL.md names no command count that could drift


# --- plugin loading contract: manifest, SKILL.md and call sites stay aligned --------------------

_AUDIT_ENTRY_POINTS = {
    "run_full_audit",
    "run_full_audit_async",
    "run_all_fixes",
    "run_gap_analysis",
    "run_competitive_narrative_analysis",
}


def _name_of(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _audit_calls_without_load_plugins(path: Path) -> list[int]:
    """Lines where an audit entry point is called (directly or through to_thread) with no load_plugins."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        target = _name_of(node.func)
        direct = target in _AUDIT_ENTRY_POINTS
        wrapped = target in {"to_thread", "run_in_executor"} and any(
            _name_of(a) in _AUDIT_ENTRY_POINTS for a in node.args
        )
        if (direct or wrapped) and "load_plugins" not in {k.arg for k in node.keywords}:
            bad.append(node.lineno)
    return bad


@pytest.mark.parametrize("rel", ["src/geo_optimizer/mcp/server.py", "src/geo_optimizer/web/app.py"])
def test_server_entry_points_always_decide_plugin_loading(rel):
    """MCP and geo-web are exposed to other people: an audit call without load_plugins would bypass the opt-in."""
    assert _audit_calls_without_load_plugins(ROOT / rel) == []


def test_manifest_plugin_opt_in_matches_the_code(monkeypatch):
    from geo_optimizer.core.registry import server_plugins_enabled

    var = MANIFEST["mcp_tools"]["plugins_enable_env"]
    assert var == MANIFEST["geo_web"]["plugins_enable_env"] == "GEO_ENABLE_PLUGINS"
    monkeypatch.delenv(var, raising=False)
    assert server_plugins_enabled() is False
    monkeypatch.setenv(var, "1")
    assert server_plugins_enabled() is True


def test_plugin_copy_of_the_skill_is_identical_to_the_root_skill():
    root = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    copy = (ROOT / "plugins/geo-optimizer/skills/geo-optimizer/SKILL.md").read_text(encoding="utf-8")
    assert root == copy, "run `python scripts/build_ai_context.py`"


def test_skill_reference_links_point_at_existing_files():
    import re

    text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    names = re.findall(r"/blob/main/references/([\w.-]+\.md)\)", text)
    assert names, "SKILL.md links no reference file"
    assert [n for n in names if not (ROOT / "references" / n).is_file()] == []
