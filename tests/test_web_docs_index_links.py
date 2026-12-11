"""Every page linked from the packaged docs index exists in the package."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "src/geo_optimizer/web/docs"
LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def test_packaged_index_links_resolve():
    missing = []
    for target in LINK.findall((DOCS_DIR / "index.md").read_text(encoding="utf-8")):
        path = target.split("#", 1)[0]
        if not path or path.startswith(("..", "http://", "https://", "mailto:", "/")):
            continue
        if path.endswith(".md") and not (DOCS_DIR / path).is_file():
            missing.append(path)
    assert not missing, f"packaged docs index links pages that are not shipped: {missing}"
