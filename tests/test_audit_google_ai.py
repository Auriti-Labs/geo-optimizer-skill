from datetime import datetime, timezone

from bs4 import BeautifulSoup

from geo_optimizer.core.audit_google_ai import (
    check_author_entity,
    check_byline,
    check_canonical,
    check_dates,
    check_index,
    check_links,
    check_sitemap,
    check_snippet,
    check_viewport,
    parse_robots_directives,
    run_google_ai_checks,
)
from geo_optimizer.models.results import RobotsResult

NOW = datetime(2026, 10, 9, tzinfo=timezone.utc)


def soup(head="", body="<p>" + "word " * 200 + "</p>"):
    return BeautifulSoup(f"<html><head>{head}</head><body>{body}</body></html>", "html.parser")


def test_directives_merge_meta_googlebot_and_header_but_ignore_other_bots():
    s = soup('<meta name="robots" content="max-snippet:-1"><meta name="googlebot" content="nosnippet">')
    d = parse_robots_directives(s, {"X-Robots-Tag": "otherbot: noindex, googlebot: noarchive"})
    assert "nosnippet" in d and "noarchive" in d and "noindex" not in d


def test_index_fails_on_noindex_status_or_blocked_googlebot():
    ok = RobotsResult(found=True, bots_allowed=["Googlebot"])
    assert check_index(200, set(), ok).status == "pass"
    assert check_index(200, {"noindex"}, ok).status == "fail"
    assert check_index(404, set(), ok).status == "fail"
    assert check_index(200, set(), RobotsResult(found=True, bots_blocked=["Googlebot"])).status == "fail"


def test_snippet_rules():
    assert check_snippet(soup(), set()).status == "pass"
    assert check_snippet(soup(), {"nosnippet"}).status == "fail"
    assert check_snippet(soup(), {"max-snippet:20"}).status == "fail"
    assert check_snippet(soup(), {"max-snippet:-1"}).status == "pass"
    assert check_snippet(soup(), {"max-image-preview:none"}).status == "warn"


def test_data_nosnippet_ratio_and_no_main_and_empty_body():
    covered = soup(body="<div data-nosnippet>" + "x " * 90 + "</div><p>" + "y " * 10 + "</p>")
    assert check_snippet(covered, set()).status == "fail"
    partial = soup(body="<span data-nosnippet>" + "x " * 20 + "</span><p>" + "y " * 80 + "</p>")
    assert check_snippet(partial, set()).status == "warn"
    assert check_snippet(soup(body=""), set()).status == "pass"  # nessuna divisione per zero


def test_canonical():
    url = "https://x.test/page"
    assert check_canonical(soup(f'<link rel="canonical" href="{url}">'), url, set()).status == "pass"
    assert check_canonical(soup(), url, set()).status == "fail"
    two = f'<link rel="canonical" href="{url}"><link rel="canonical" href="https://x.test/b">'
    assert check_canonical(soup(two), url, set()).status == "fail"
    assert check_canonical(soup('<link rel="canonical" href="/page">'), url, set()).status == "warn"
    other = soup('<link rel="canonical" href="https://x.test/other">')
    assert check_canonical(other, url, set()).status == "warn"
    assert check_canonical(soup(f'<link rel="canonical" href="{url}">'), url, {"noindex"}).status == "warn"


def test_canonical_ignores_body_link_and_compares_query():
    url = "https://x.test/page?a=1"
    in_body = soup(body=f'<link rel="canonical" href="{url}"><p>text</p>')
    assert check_canonical(in_body, url, set()).status == "fail"
    other_query = soup('<link rel="canonical" href="https://x.test/page?a=2">')
    assert check_canonical(other_query, url, set()).status == "warn"


def test_data_nosnippet_ratio_ignores_script_text():
    hidden = "<div data-nosnippet>" + "secret " * 30 + "</div>"
    page = soup(body=hidden + "<p>" + "word " * 100 + "</p><script>" + "x " * 500 + "</script>")
    assert check_snippet(page, set()).status == "warn"


def test_dates_mixed_formats_never_raise():
    for val in ("2026-07-10T08:00:00+02:00", "2026-07-10", "July 10, 2026", "garbage", 123, None):
        check_dates(soup(), [{"@type": "Article", "datePublished": val}], NOW)


def test_dates_rules():
    vis = soup(body='<time datetime="2026-07-10">July 10</time>')
    assert check_dates(vis, [{"datePublished": "2026-07-10"}], NOW).status == "pass"
    assert check_dates(soup(), [{"datePublished": "2026-07-10"}], NOW).status == "warn"
    assert check_dates(vis, [{"dateModified": "2027-01-01"}], NOW).status == "fail"
    assert check_dates(soup(), [], NOW).status == "warn"


def test_byline_warn_never_fail():
    assert check_byline(soup(), [{"author": {"name": "Ada"}}]).status == "pass"
    assert check_byline(soup('<meta name="author" content="Ada">'), []).status == "pass"
    assert check_byline(soup(), []).status == "warn"


def test_links_and_viewport():
    assert check_links(soup(body='<a href="/a">a</a>')).status == "pass"
    assert check_links(soup(body='<a href="#/a">a</a><a href="#/b">b</a><a href="/c">c</a>')).status == "fail"
    assert check_links(soup(body="<span onclick='go()'>x</span>")).status == "fail"
    assert check_viewport(soup('<meta name="viewport" content="width=device-width">')).status == "pass"
    assert check_viewport(soup()).status == "fail"


def test_sitemap():
    assert check_sitemap(RobotsResult(found=True, sitemaps=["https://x.test/s.xml"])).status == "pass"
    assert check_sitemap(RobotsResult(found=True)).status == "warn"
    assert check_sitemap(RobotsResult()).status == "fail"


def test_aggregator_points_and_ids():
    s = soup(
        '<link rel="canonical" href="https://x.test/"><meta name="viewport" content="width=device-width">',
        body='<a href="/a">a</a><time datetime="2026-07-10">x</time>' + "<p>" + "w " * 200 + "</p>",
    )
    r = run_google_ai_checks(
        s,
        final_url="https://x.test/",
        http_status=200,
        headers={},
        robots=RobotsResult(found=True, bots_allowed=["Googlebot"], sitemaps=["https://x.test/s.xml"]),
        schemas=[{"datePublished": "2026-07-10", "author": "Ada"}],
        now=NOW,
    )
    assert r.checked and r.max_points == 20 and r.points == 20
    assert [c.id for c in r.checks] == [
        "G-INDEX",
        "G-SNIPPET",
        "G-CANONICAL",
        "G-DATES",
        "G-BYLINE",
        "G-AUTHOR-ENTITY",
        "G-LINKS",
        "G-VIEWPORT",
        "G-SITEMAP",
        "G-GENAI-CONTROL",
    ]


def test_byline_checks_every_author_and_rejects_blank_names():
    from geo_optimizer.core.audit_google_ai import check_byline

    blank = soup(body="<p>text</p>")
    assert check_byline(blank, [{"author": {"name": " "}}]).status == "warn"
    assert check_byline(blank, [{"author": [{"name": ""}, {"name": "Ada"}]}]).status == "pass"


# ─── A date written in the page text counts as a visible date ────────────────

import pytest  # noqa: E402


@pytest.mark.parametrize(
    "text",
    [
        "Published 12 September 2026 by Mei Harding",
        "Updated: 2026-07-10",
        "Last updated March 3, 2026",
        "Posted on 3 Mar 2026",
        "Last modified Sept. 9, 2026",
    ],
)
def test_a_plain_text_date_next_to_a_keyword_is_a_visible_date(text):
    page = soup(body=f"<article><p>{text}</p></article>")
    assert check_dates(page, [{"datePublished": "2026-09-12"}], NOW).status == "pass"


@pytest.mark.parametrize(
    "text",
    [
        "Published by Mei Harding",  # a keyword with no date
        "Meeting on 12 September 2026",  # a date with no keyword
        "Version 2026-09-12 of the policy",  # a date shape with no keyword
    ],
)
def test_text_that_is_not_a_publication_date_does_not_count(text):
    page = soup(body=f"<p>{text}</p>")
    assert check_dates(page, [{"datePublished": "2026-09-12"}], NOW).status == "warn"


def test_a_date_that_only_exists_inside_a_script_does_not_count():
    page = soup(body='<script type="application/ld+json">{"note": "Published 12 September 2026"}</script><p>hello</p>')
    assert check_dates(page, [{"datePublished": "2026-09-12"}], NOW).status == "warn"


def test_a_date_that_only_exists_inside_an_html_comment_does_not_count():
    page = soup(body="<!-- Published 12 September 2026 --><p>hello</p>")
    assert check_dates(page, [{"datePublished": "2026-09-12"}], NOW).status == "warn"


def test_a_visible_date_without_structured_data_is_still_a_warning():
    page = soup(body="<p>Published 12 September 2026</p>")
    assert check_dates(page, [], NOW).status == "warn"


# ─── G-AUTHOR-ENTITY: an Article author that is a Person with a profile link (#714) ─

ADA = {"@type": "Person", "name": "Ada Lovelace", "sameAs": ["https://www.linkedin.com/in/ada"]}


def test_author_entity_passes_on_a_person_object_with_same_as():
    r = check_author_entity([{"@type": "Article", "author": ADA}])
    assert r.status == "pass" and r.points == 0 and r.max_points == 0
    assert r.evidence.startswith("An author entity with a profile link is present")
    assert r.source_url.endswith("/structured-data/article")


def test_author_entity_passes_when_one_author_in_a_list_qualifies():
    authors = ["Bob", {"@type": "Person", "name": "Cy"}, {**ADA, "sameAs": "https://ada.example/about"}]
    assert check_author_entity([{"@type": "BlogPosting", "author": authors}]).status == "pass"


def test_author_entity_resolves_an_id_reference_to_a_person_node():
    person = {**ADA, "@id": "https://x.test/#/schema/person/ada"}
    article = {"@type": "Article", "author": {"@id": "https://x.test/#/schema/person/ada", "name": "Ada Lovelace"}}
    assert check_author_entity([article, person]).status == "pass"


def test_author_entity_warns_on_a_named_person_without_same_as():
    for same_as in (None, [], "ada", "/about/ada", ["mailto:ada@x.test"]):
        r = check_author_entity([{"@type": "Article", "author": {"@type": "Person", "name": "Ada", "sameAs": same_as}}])
        assert r.status == "warn" and "no sameAs" in r.evidence


def test_author_entity_reports_an_unresolved_id_as_partial():
    r = check_author_entity([{"@type": "Article", "author": {"@id": "https://x.test/#/schema/person/missing"}}])
    assert r.status == "warn" and "@id reference" in r.evidence


def test_author_entity_does_not_count_a_plain_string_author():
    r = check_author_entity([{"@type": "Article", "author": "Ada Lovelace"}])
    assert r.status == "warn" and r.evidence_level == "heuristic"


def test_author_entity_warns_without_markup_and_ignores_non_article_nodes():
    assert check_author_entity([]).status == "warn"
    assert check_author_entity([{"@type": "WebPage", "author": ADA}]).status == "warn"
    org = {"@type": "Organization", "name": "Acme", "sameAs": ["https://acme.example"]}
    assert check_author_entity([{"@type": "Article", "author": org}]).status == "warn"
