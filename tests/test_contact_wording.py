"""The contact line says what is measured: contact details in structured data, not on the page."""

from __future__ import annotations

import pytest

from geo_optimizer.cli.formatters import format_audit_text
from geo_optimizer.models.results import AuditResult, BrandEntityResult


def _text(has_contact_info: bool) -> str:
    result = AuditResult(
        url="https://example.test/contact", brand_entity=BrandEntityResult(has_contact_info=has_contact_info)
    )
    return format_audit_text(result)


def test_a_page_without_contact_schema_is_not_told_it_has_no_contact_details():
    out = _text(False)
    assert "No contact details in structured data" in out
    assert "a visible email or phone number is not read" in out
    assert "Contact information missing" not in out


def test_a_page_with_contact_schema_says_where_the_details_are():
    out = _text(True)
    assert "Contact details in structured data" in out
    assert "No contact details" not in out


def test_the_detection_is_unchanged_a_visible_email_does_not_set_the_flag():
    """The signal is scored in the rubric, so it keeps reading JSON-LD only."""
    from bs4 import BeautifulSoup

    from geo_optimizer.core.audit_brand import audit_brand_entity
    from geo_optimizer.models.results import ContentResult, MetaResult, SchemaResult

    soup = BeautifulSoup(
        '<html><body><a href="mailto:hello@example.test">Write to us</a><p>Call 0117 496 0123</p></body></html>',
        "html.parser",
    )
    result = audit_brand_entity(soup, SchemaResult(), MetaResult(), ContentResult())
    assert result.has_contact_info is False


@pytest.mark.parametrize("field", ["address", "telephone", "email", "contactPoint"])
def test_organization_schema_with_a_contact_field_still_counts(field):
    from bs4 import BeautifulSoup

    from geo_optimizer.core.audit_brand import audit_brand_entity
    from geo_optimizer.models.results import ContentResult, MetaResult, SchemaResult

    schema = SchemaResult(raw_schemas=[{"@type": "Organization", "name": "Acme", field: "x"}])
    result = audit_brand_entity(
        BeautifulSoup("<html><body></body></html>", "html.parser"), schema, MetaResult(), ContentResult()
    )
    assert result.has_contact_info is True
