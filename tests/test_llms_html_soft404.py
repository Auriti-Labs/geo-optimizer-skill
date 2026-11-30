"""An HTML page served as /llms.txt with status 200 (soft-404) is not a found llms.txt."""

from unittest.mock import MagicMock, patch

import pytest

from geo_optimizer.core.audit_llms import _audit_llms_from_response, audit_llms_txt

MARKDOWN = "# Site\n\n> A site.\n\n## Docs\n\n- [Home](https://example.com/)\n"
HTML = "<!DOCTYPE html><html><head><title>Not found</title></head><body>404</body></html>"


def _resp(text: str, content_type: str, status: int = 200):
    r = MagicMock()
    r.status_code = status
    r.text = text
    r.headers = {"Content-Type": content_type}
    return r


@pytest.mark.parametrize(
    ("body", "ctype"),
    [
        (HTML, "text/html; charset=utf-8"),
        (HTML, "text/plain"),  # wrong header, HTML body
        ("﻿  <html><body>x</body></html>", "application/octet-stream"),
        ("Not a real file", "text/html"),  # HTML header, no markup in the body
    ],
)
def test_html_answer_is_not_found(body, ctype):
    with patch("geo_optimizer.core.audit_llms.fetch_url", return_value=(_resp(body, ctype), None)) as fetch:
        result = audit_llms_txt("https://example.com")
    assert result.found is False and result.has_h1 is False
    assert fetch.call_count == 1  # llms-full.txt is not requested either


def test_html_answer_is_not_found_on_the_response_path():
    assert _audit_llms_from_response(_resp(HTML, "text/html")).found is False


@pytest.mark.parametrize("ctype", ["text/plain; charset=utf-8", "text/markdown", ""])
def test_real_llms_txt_is_still_found(ctype):
    with patch("geo_optimizer.core.audit_llms.fetch_url", return_value=(_resp(MARKDOWN, ctype), None)):
        assert audit_llms_txt("https://example.com").found is True
    assert _audit_llms_from_response(_resp(MARKDOWN, ctype)).found is True
