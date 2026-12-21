"""Schema completeness is judged per entity (same @id and @type), not per JSON-LD fragment.

Synthetic data only, no network."""

import json

import pytest
from bs4 import BeautifulSoup

from geo_optimizer.core.audit_schema import audit_schema

BASE = "https://example.com/"
CTX = "https://schema.org"


def _run(*scripts, url=BASE):
    html = "".join(f'<script type="application/ld+json">{json.dumps(s)}</script>' for s in scripts)
    return audit_schema(BeautifulSoup(html, "html.parser"), url)


def _graph(*nodes):
    return {"@context": CTX, "@graph": list(nodes)}


ORG_FULL = {"@type": "Organization", "@id": BASE + "#org", "name": "Example", "url": BASE}
ORG_PART = {"@type": "Organization", "@id": BASE + "#org", "description": "Example services"}
PAGE_FULL = {"@type": "WebPage", "@id": BASE + "#page", "name": "Home", "url": BASE}
PAGE_PART = {"@type": "WebPage", "@id": BASE + "#page", "isPartOf": {"@id": BASE + "#site"}}


@pytest.mark.parametrize("full,part,kind", [(ORG_FULL, ORG_PART, "Organization"), (PAGE_FULL, PAGE_PART, "WebPage")])
def test_audit_schema_complementary_nodes_of_one_entity_are_complete(full, part, kind):
    for order in ((full, part), (part, full)):  # order of the fragments must not matter
        r = _run(_graph(*order))
        assert kind not in r.incomplete_schema_types and r.schema_missing_fields == {}


@pytest.mark.parametrize("part,kind", [(ORG_PART, "Organization"), (PAGE_PART, "WebPage")])
def test_audit_schema_a_genuinely_incomplete_entity_is_still_reported(part, kind):
    assert kind in _run(_graph(part)).incomplete_schema_types


def test_audit_schema_different_ids_are_different_entities():
    r = _run(_graph(ORG_FULL, {**ORG_PART, "@id": BASE + "#other"}))
    assert r.incomplete_schema_types == ["Organization"]


def test_audit_schema_same_id_under_a_different_type_is_not_combined():
    r = _run(_graph(ORG_FULL, {"@type": "Person", "@id": BASE + "#org", "jobTitle": "x"}))
    assert "Person" in r.incomplete_schema_types and "Organization" not in r.incomplete_schema_types


def test_audit_schema_untyped_reference_and_no_id_nodes_are_unchanged():
    assert _run(_graph(ORG_FULL, {"@id": BASE + "#org"})).incomplete_schema_types == []
    assert _run(_graph(ORG_FULL, {k: v for k, v in ORG_PART.items() if k != "@id"})).incomplete_schema_types == [
        "Organization"
    ]


def test_audit_schema_relative_and_fragment_ids_resolve_against_the_page_url_without_network():
    full = {**ORG_FULL, "@id": "#org"}
    part = {**ORG_PART, "@id": BASE + "#org"}  # same entity, written relative and absolute
    assert _run(_graph(full, part)).incomplete_schema_types == []


def test_audit_schema_nodes_in_separate_scripts_describe_one_entity():
    assert _run(_graph(ORG_FULL), _graph(ORG_PART)).incomplete_schema_types == []


def test_audit_schema_type_list_is_checked_per_type():
    full = {**ORG_FULL, "@type": ["Organization", "LocalBusiness"], "address": "x"}
    part = {**ORG_PART, "@type": ["Organization", "LocalBusiness"]}
    assert _run(_graph(full, part)).incomplete_schema_types == []


def test_audit_schema_blank_nodes_are_never_merged():
    a = {**ORG_FULL, "@id": "_:b0"}
    b = {**ORG_PART, "@id": "_:b0"}
    assert _run(_graph(a, b)).incomplete_schema_types == ["Organization"]


def test_audit_schema_empty_or_non_string_ids_do_not_merge_or_crash():
    for bad in ("", "  ", None, 5, ["x"], {"a": 1}):
        r = _run(_graph(ORG_FULL, {**ORG_PART, "@id": bad}))
        assert r.incomplete_schema_types == ["Organization"]


def test_audit_schema_conflicting_duplicates_do_not_crash_and_presence_is_what_counts():
    r = _run(_graph(ORG_FULL, {**ORG_FULL, "name": "Other name"}, ORG_PART))
    assert r.incomplete_schema_types == []


def test_audit_schema_cyclic_references_are_harmless():
    a = {**ORG_FULL, "parentOrganization": {"@id": BASE + "#org"}}
    assert _run(_graph(a, ORG_PART)).incomplete_schema_types == []


def test_audit_schema_graph_root_id_inherited_by_children_does_not_merge_different_types():
    root = {
        "@context": CTX,
        "@id": BASE + "#doc",
        "@graph": [{"@type": "Organization", "name": "E", "url": BASE}, {"@type": "WebSite", "name": "E"}],
    }
    r = _run(root)
    assert r.incomplete_schema_types == ["WebSite"]  # url missing on WebSite: not borrowed from Organization


def test_audit_schema_many_fragments_stay_bounded():
    nodes = [{**ORG_PART, "description": str(i)} for i in range(5000)]
    r = _run(_graph(ORG_FULL, *nodes))
    assert r.incomplete_schema_types == []
    assert len(r.raw_schemas) <= 50


def test_audit_schema_malformed_id_does_not_crash_the_audit():
    r = _run(_graph({**ORG_PART, "@id": "http://[x"}))
    assert r.incomplete_schema_types == ["Organization"]
