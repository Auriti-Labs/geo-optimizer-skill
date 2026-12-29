"""
GEO Audit business logic.

Extracted from scripts/geo_audit.py. All functions return dataclasses
instead of printing — the CLI layer handles display and formatting.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import time
from collections.abc import Callable, Iterable
from typing import Any
from urllib.parse import urljoin, urlsplit

from geo_optimizer.core.access_gate import apply_access_gate, gate_for_http_status

# ─── Re-exports from split modules (backward compatibility, #402) ────────────
from geo_optimizer.core.audit_ai_discovery import (
    _audit_ai_discovery_from_responses,
    audit_ai_discovery,  # noqa: F401
    check_markdown_negotiation,
    check_markdown_negotiation_async,
)
from geo_optimizer.core.audit_brand import audit_brand_entity  # noqa: F401
from geo_optimizer.core.audit_cdn import audit_cdn_ai_crawler, merge_block_mechanisms  # noqa: F401
from geo_optimizer.core.audit_content import audit_content_quality  # noqa: F401
from geo_optimizer.core.audit_google_ai import run_google_ai_checks
from geo_optimizer.core.audit_js import audit_js_rendering  # noqa: F401
from geo_optimizer.core.audit_llms import (
    _audit_llms_from_response,
    _validate_llms_content,  # noqa: F401
    audit_llms_txt,  # noqa: F401
)
from geo_optimizer.core.audit_meta import audit_meta_tags  # noqa: F401
from geo_optimizer.core.audit_negative import audit_negative_signals  # noqa: F401
from geo_optimizer.core.audit_robots import (
    _audit_robots_from_response,
    audit_robots_txt,  # noqa: F401
)
from geo_optimizer.core.audit_schema import audit_schema  # noqa: F401
from geo_optimizer.core.audit_signals import audit_signals  # noqa: F401
from geo_optimizer.core.audit_webmcp import _extract_actions, audit_webmcp_readiness  # noqa: F401
from geo_optimizer.core.intent_mapping import audit_intent_mapping
from geo_optimizer.core.scoring import (  # noqa: F401 (re-exported for backward compatibility)
    compute_geo_score,
    compute_score_breakdown,
    get_score_band,
    robots_unavailable,
)
from geo_optimizer.models.config import (  # noqa: F401 (VALUABLE_SCHEMAS re-exported)
    ABOUT_LINK_PATTERNS,
    AI_BOTS,
    AUDIT_STEPS,
    AUDIT_TIMEOUT_SECONDS,
    CATEGORY_MAX,
    CATEGORY_MAX_BY_VERSION,
    CITATION_BOTS,
    CITATION_BOTS_DISPLAY,
    CONTENT_MIN_WORDS,
    DEFAULT_SCORE_VERSION,
    KEYWORD_STUFFING_THRESHOLD,
    RECOMMENDATION_BLOCKERS_CATEGORY,
    RECOMMENDATION_OTHER_CATEGORY,
    REDIRECT_CHAIN_WARN_HOPS,
    ROBOTS_KEY_BOTS_DISPLAY,
    SCORE_BANDS,
    SCORING,
    VALUABLE_SCHEMAS,
)
from geo_optimizer.models.results import (
    AiDiscoveryResult,
    AuditResult,
    BrandEntityResult,
    CachedResponse,
    CdnAiCrawlerResult,
    CitabilityResult,
    ContentResult,
    GoogleAiReadinessResult,
    JsRenderingResult,
    LlmsTxtResult,
    MetaResult,
    MultimodalResult,
    NegativeSignalsResult,
    PromptInjectionResult,
    RobotsResult,
    SchemaResult,
    SignalsResult,
    WebMcpResult,
)
from geo_optimizer.utils.http import (
    fetch_url,
    get_response_attempts,
    reset_attempt_recorder,
    set_attempt_recorder,
)
from geo_optimizer.utils.validators import normalize_url_scheme

# Shared by build_recommendations / build_categorized_recommendations: one (category, text) pair per
# recommendation, in final output order.
CategorizedRecommendation = tuple[str, str]


def build_categorized_recommendations(
    base_url: str,
    robots: RobotsResult,
    llms: LlmsTxtResult,
    schema: SchemaResult,
    meta: MetaResult,
    content: ContentResult,
    ai_discovery: AiDiscoveryResult | None = None,
    signals: SignalsResult | None = None,
    brand_entity: BrandEntityResult | None = None,
    webmcp: WebMcpResult | None = None,
    negative_signals: NegativeSignalsResult | None = None,
    prompt_injection: PromptInjectionResult | None = None,
    score_breakdown: dict[str, int] | None = None,
    multimodal: MultimodalResult | None = None,
    google_ai: GoogleAiReadinessResult | None = None,
    category_max: dict | None = None,
    score_version: int = DEFAULT_SCORE_VERSION,
) -> list[CategorizedRecommendation]:
    """Build the prioritized recommendations as ``(category, text)`` pairs (gap #5).

    This is the single source of truth: ``build_recommendations`` returns the texts of this
    list and ``group_recommendations_by_category`` groups it, so the flat list and the
    per-category view can never diverge.

    ``category`` is the ``score_breakdown`` key of the category that produced the
    recommendation (``robots``, ``llms``, ``schema``, ``meta``, ``content``, ``brand_entity``,
    ``signals``, ``ai_discovery``, ``google_ai``), or one of two non-scored keys for
    recommendations with no scored category:

    - ``meta``: the two critical page-level blocks (X-Robots-Tag noindex, ``noai``), because
      ``MetaResult`` detects them and rubric v1 scores the noindex penalty under meta;
    - ``blockers`` (``RECOMMENDATION_BLOCKERS_CATEGORY``): the critical prompt-injection items
      and the critical UGC injection risk produced here; ``_build_audit_result`` adds the CDN/WAF
      block and the JavaScript-rendering warning to the same key;
    - ``other`` (``RECOMMENDATION_OTHER_CATEGORY``): the non-critical UGC advisory, negative
      signals, WebMCP and multimodal readiness.

    Priority buckets are returned in critical, high, medium, and low order.
    Category maxima come from the selected score version and include
    ``google_ai`` when that category is part of the rubric.

    When ``score_breakdown`` (from ``compute_score_breakdown``) is provided,
    categories inside each bucket are reordered by recoverable points
    (category max minus points earned), so the highest-impact fixes come first.
    Without it, the static category order of each bucket is kept.
    """
    # Critical bucket is not reordered, so it is kept as two ordered segments: meta-owned blocks first,
    # then the crawler blockers (same relative order as the pre-categorisation implementation).
    _c_meta: list[str] = []
    _c_blockers: list[str] = []
    _h_robots: list[str] = []
    _h_google_ai: list[str] = []
    _h_llms: list[str] = []
    _h_meta: list[str] = []
    _m_llms: list[str] = []
    _m_meta: list[str] = []
    _m_brand: list[str] = []
    _m_schema: list[str] = []
    _m_content: list[str] = []
    _m_negative: list[str] = []
    _l_signals: list[str] = []
    _l_content: list[str] = []
    _l_ugc: list[str] = []  # UGC advisory: sorted with content, but not a content-scored recommendation
    _l_ai: list[str] = []
    _l_schema: list[str] = []
    _l_webmcp: list[str] = []
    _l_multimodal: list[str] = []
    _l_ai_prefs: list[str] = []  # Bing AI preferences advisory: informational, never a defect

    if google_ai is not None and google_ai.checked:
        for check in google_ai.checks:
            if check.status in ("fail", "warn") and check.max_points:
                _h_google_ai.append(f"[{check.id}] {check.evidence} — {check.source_url}")
        _l_ai_prefs.extend(google_ai.ai_preferences.notes)  # advisory notes: low priority, never scored
        if google_ai.redirect_hops >= REDIRECT_CHAIN_WARN_HOPS:
            _h_google_ai.append(
                f"The audited URL redirects {google_ai.redirect_hops} times before the page loads: link to the "
                "final URL, so crawlers spend one request instead of a chain."
            )

    # ── CRITICAL — blocking signals ─────────────────────────────────────────
    # gap #2: X-Robots-Tag: noindex via HTTP header
    if getattr(meta, "x_robots_noindex", False):
        _c_meta.append(
            f"CRITICAL: X-Robots-Tag: {meta.x_robots_tag} detected in HTTP response headers — "
            "AI crawlers will skip this page entirely. Remove the header or set it to 'all'."
        )
    # gap #7: noai in meta robots
    if getattr(meta, "has_noai", False):
        _c_meta.append(
            f"noai directive detected in meta robots ({meta.noai_value}) — "
            "some AI search engines respect this and may refuse to cite your content. "
            "Remove 'noai' to maximize AI citability."
        )
    # v4.4: Prompt Injection — critical manipulation patterns
    if prompt_injection is not None and prompt_injection.checked and prompt_injection.severity != "clean":
        if prompt_injection.llm_instruction_found:
            _c_blockers.append(
                "⚠️ CRITICAL: LLM prompt instructions detected in page content — "
                "this is a manipulation pattern that AI engines actively penalize"
            )
        if prompt_injection.html_comment_injection_found:
            _c_blockers.append("⚠️ Prompt injection in HTML comments detected — AI crawlers read comments, remove them")
        if prompt_injection.hidden_text_found:
            _c_blockers.append(
                "Hidden text detected (display:none/visibility:hidden with content) — "
                "AI crawlers can read it and may penalize this cloaking pattern"
            )

    # UGC injection surface — advisory, runs regardless of severity
    if prompt_injection is not None and prompt_injection.checked and prompt_injection.ugc_surface_found:
        _surfaces = ", ".join(prompt_injection.ugc_surface_samples[:3])
        if prompt_injection.ugc_injection_risk:
            _c_blockers.append(
                f"Injection pattern found on a page that also exposes user-generated content ({_surfaces}) — "
                "the payload may be a third-party comment/review, not your own markup. Moderate the UGC area, "
                'mark links inside it rel="ugc", and consider excluding unmoderated UGC from AI crawlers.'
            )
        else:
            _l_ugc.append(
                f"This page exposes user-generated content ({_surfaces}). It is an injection surface — a third "
                'party can place text there that AI crawlers read. Keep it moderated and mark its links rel="ugc".'
            )

    # ── HIGH — robots(18pt), llms(18pt), meta title(5pt) ──────────────────
    # Fix #453: split robots recommendation — create vs update
    if not robots.found:
        if score_version < 3:
            _h_robots.append(f"Create robots.txt with Allow rules for AI bots ({ROBOTS_KEY_BOTS_DISPLAY})")
        elif not robots_unavailable(robots):
            # v3 scores access: a missing robots.txt (4xx) is no finding, but one that cannot be read is
            _h_robots.append(
                f"robots.txt could not be read (HTTP {robots.status_code or 'no response'}): crawlers treat a "
                "server error or timeout as a full block, so fix the response before anything else"
            )
    elif not robots.citation_bots_ok:
        # The finding is about the bots that decide citation_bots_ok; training tokens are a separate choice.
        _h_robots.append(
            f"Update robots.txt to allow the AI search bots ({CITATION_BOTS_DISPLAY}); blocking training tokens "
            "such as GPTBot or Google-Extended is a separate choice"
        )
    # gap #8: Crawl-delay slows AI crawlers — flag when > 10s
    _crawl_delay = getattr(robots, "crawl_delay", None)
    if _crawl_delay is not None and _crawl_delay > 10:
        _h_robots.append(
            f"robots.txt Crawl-delay: {int(_crawl_delay)}s is very aggressive — "
            "AI crawlers may skip re-indexing your content. Reduce to ≤5s or remove the directive."
        )
    if not llms.found:
        _h_llms.append(
            f"Publish an optional /llms.txt guide for compatible tools: geo llms --base-url {base_url}. "
            "Note: llms.txt is an organizational signal, not a proven ranking factor. "
            "It helps structure content for AI systems."
        )
    if not meta.has_title:
        _h_meta.append("Add a <title> tag — the strongest on-page signal for AI search (5 pts)")

    # ── MEDIUM — meta(9pt), schema(13pt), brand(10pt), content(12pt), negatives ──
    if llms.found:
        # #247: llms.txt Policy Intelligence — content quality
        if llms.sections_count == 0:
            _m_llms.append(
                "Add H2 sections to llms.txt to organize content by topic (e.g. ## Features, ## Documentation, ## API)"
            )
        if llms.links_count < 3:
            _m_llms.append(
                f"llms.txt has only {llms.links_count} links. "
                "Add more markdown links to your key pages so the guide covers them."
            )
        if hasattr(llms, "validation_warnings"):
            for warning in llms.validation_warnings:
                _m_llms.append(warning)

    # Meta tags (canonical 3pt, og 4pt, description 2pt)
    if not meta.has_canonical:
        _m_meta.append('Add <link rel="canonical"> to prevent duplicate content issues in AI indexing')
    if not meta.has_og_title or not meta.has_og_description:
        _m_meta.append("Add Open Graph tags (og:title, og:description, og:image) for AI and social previews")
    if not meta.has_description:
        _m_meta.append("Add optimized meta description (150-160 characters)")

    # Brand & Entity (up to 10pt)
    if brand_entity is not None:
        if not brand_entity.brand_name_consistent and len(brand_entity.names_found) >= 2:
            _m_brand.append("Use consistent brand name across title, og:title, H1, and schema Organization")
        if brand_entity.kg_pillar_count == 0:
            _m_brand.append(
                "Add sameAs links in Organization schema to Wikipedia, Wikidata, LinkedIn, or Crunchbase "
                "for Knowledge Graph disambiguation"
            )
        elif brand_entity.kg_pillar_count < 3:
            _m_brand.append(
                f"Add more sameAs links to Knowledge Graph pillars "
                f"(currently {brand_entity.kg_pillar_count}/4: Wikipedia, Wikidata, LinkedIn, Crunchbase)"
            )
        if not brand_entity.has_about_link:
            _m_brand.append("Add a visible /about or /chi-siamo link to build trust signals for AI")
        if not brand_entity.has_contact_info:
            _m_brand.append("Add address, telephone or contactPoint to Organization schema for entity validation")

    # Schema JSON-LD (up to 13pt)
    if schema.json_parse_errors > 0:
        _m_schema.append(
            f"Found {schema.json_parse_errors} JSON-LD script(s) with parse errors — validate at schema.org/validator"
        )
    if not schema.has_website:
        _m_schema.append("Add WebSite JSON-LD schema to homepage")
    if not schema.has_organization:
        _m_schema.append("Add Organization JSON-LD schema with name, url, and logo")
    # v4: FAQPage markup is advised only where the page shows questions and answers
    if not schema.has_faq and (score_version < 4 or schema.has_visible_faq):
        if score_version < 4:
            _m_schema.append("Add FAQPage schema with site FAQs")
        else:
            # Google shows FAQ rich results only for a few authoritative sites (since August 2023),
            # so v4 does not present this as a Google gain
            _m_schema.append(
                "This page shows questions and answers: consider FAQPage markup so other engines and tools "
                "can read them (Google shows FAQ rich results only for a few authoritative sites)"
            )
    # gap #3: schema completeness
    for schema_type, missing_fields in getattr(schema, "schema_missing_fields", {}).items():
        _m_schema.append(
            f"Incomplete {schema_type} schema: add required fields {', '.join(missing_fields)} "
            f"(see schema.org/{schema_type} for the full spec)"
        )

    # Content (up to 12pt)
    if not content.has_h1:
        _m_content.append("Add a single H1 heading that clearly states the page topic")
    if content.word_count < CONTENT_MIN_WORDS:
        _m_content.append("Expand content to 300+ words — AI engines need substance to cite")
    if hasattr(content, "has_heading_hierarchy") and not content.has_heading_hierarchy:
        _m_content.append("Add H2/H3 subheadings to structure content for AI extraction")
    if hasattr(content, "has_front_loading") and not content.has_front_loading:
        _m_content.append("Front-load key information in the first 30% of content for AI snippet selection")

    # Negative signals (score penalty reduction)
    if negative_signals is not None and negative_signals.checked:
        if negative_signals.cta_density_high:
            _m_negative.append(
                f"Reduce promotional CTAs ({negative_signals.cta_count} found) "
                "— AI engines deprioritize overly promotional content"
            )
        if negative_signals.is_thin_content:
            _m_negative.append(
                "Content is thin for the topic promised by H1 — expand to 500+ words for AI citation eligibility"
            )
        if negative_signals.has_keyword_stuffing:
            _m_negative.append(
                f"Keyword stuffing detected: '{negative_signals.stuffed_word}' "
                f"at {negative_signals.stuffed_density}% density — diversify vocabulary"
            )
        if negative_signals.boilerplate_high:
            _m_negative.append(
                f"High boilerplate ratio ({int(negative_signals.boilerplate_ratio * 100)}%) "
                "— use <main> tag to help AI extract core content"
            )
        if negative_signals.has_mixed_signals:
            _m_negative.append(f"Mixed signals: {negative_signals.mixed_signal_detail}")

    # ── LOW — signals(6pt), ai_discovery(6pt), content details(2pt), webmcp ──
    # Signals (lang 3pt, rss 2pt)
    if signals is not None and not signals.has_lang:
        _l_signals.append('Add lang attribute to <html> tag (e.g., lang="en") for AI language detection')
    if signals is not None and not signals.has_rss:
        _l_signals.append(
            "Add RSS/Atom feed and link it in <head> with "
            '<link rel="alternate" type="application/rss+xml"> for AI discovery'
        )

    # Content details (numbers 1pt, links 1pt)
    if not content.has_numbers:
        _l_content.append("Add numerical data and concrete statistics")
    if not content.has_links:
        _l_content.append("Cite authoritative sources with external links (increase AI credibility)")

    # AI discovery (up to 6pt)
    if ai_discovery is not None:
        if not ai_discovery.has_well_known_ai:
            _l_ai.append("Create /.well-known/ai.txt to define AI crawler permissions")
        if not ai_discovery.has_summary or not ai_discovery.summary_valid:
            _l_ai.append("Create /ai/summary.json with site name and description for AI engines")
        if not ai_discovery.has_faq:
            _l_ai.append("Create /ai/faq.json with structured FAQ for AI search visibility")
        if not ai_discovery.has_service:
            _l_ai.append("Create /ai/service.json to describe service capabilities for AI")

    # Product schema (informational)
    if schema.has_product and hasattr(schema, "ecommerce_signals"):
        signals_dict = schema.ecommerce_signals
        missing_fields = [k for k, v in signals_dict.items() if not v and k != "complete"]
        if missing_fields:
            _l_schema.append(
                f"Complete Product schema: missing {', '.join(missing_fields)}. "
                "Rich Product schema improves AI shopping visibility."
            )

    # WebMCP (informational)
    if webmcp is not None and webmcp.checked:
        if webmcp.readiness_level == "none":
            _l_webmcp.append("Add potentialAction (SearchAction) to WebSite schema for AI agent discoverability")
        if not webmcp.has_labeled_forms and not webmcp.has_tool_attributes:
            _l_webmcp.append("Add descriptive labels to forms (label, aria-label) to make them usable by AI agents")
        if not webmcp.has_register_tool and not webmcp.has_tool_attributes:
            _l_webmcp.append(
                "Consider adding WebMCP toolname/tooldescription attributes to interactive elements "
                "for Chrome AI agent support"
            )

    # Multimodal readiness (informational) — multimodal engines reach non-text
    # content through its text scaffolding
    if multimodal is not None and multimodal.checked:
        if multimodal.total_images and multimodal.alt_coverage < 0.8:
            missing_alts = multimodal.total_images - multimodal.images_with_alt
            _l_multimodal.append(
                f"{missing_alts} of {multimodal.total_images} images lack descriptive alt text — "
                "multimodal AI engines (Gemini, GPT-4o) read images through their alt text"
            )
        if multimodal.has_video and not multimodal.has_video_schema:
            _l_multimodal.append(
                "Video detected without VideoObject schema — add name, description, thumbnailUrl, "
                "and uploadDate so AI engines can cite your video content"
            )
        if multimodal.has_video and not (multimodal.has_video_captions or multimodal.has_transcript):
            _l_multimodal.append(
                'Video without captions or transcript — add <track kind="captions"> or a text '
                "transcript: AI engines index the transcript, not the pixels"
            )
        if multimodal.has_audio and not (multimodal.has_audio_schema or multimodal.has_transcript):
            _l_multimodal.append(
                "Audio content without AudioObject/PodcastEpisode schema or transcript — "
                "add one to make it citable by AI engines"
            )

    # gap #5: order categories inside each bucket by recoverable points.
    # Each segment is (sort key, output category, recommendations). The sort key drives the
    # recoverable-points ordering (None = never reordered, "negative_penalty" = penalty
    # magnitude); the output category is what ends up in ``recommendations_by_category``.
    other = RECOMMENDATION_OTHER_CATEGORY
    critical_segs: list[tuple[str | None, str, list[str]]] = [
        (None, "meta", _c_meta),
        (None, RECOMMENDATION_BLOCKERS_CATEGORY, _c_blockers),
    ]
    high_segs: list[tuple[str | None, str, list[str]]] = [
        ("google_ai", "google_ai", _h_google_ai),
        ("robots", "robots", _h_robots),
        ("llms", "llms", _h_llms),
        ("meta", "meta", _h_meta),
    ]
    medium_segs: list[tuple[str | None, str, list[str]]] = [
        ("llms", "llms", _m_llms),
        ("meta", "meta", _m_meta),
        ("brand_entity", "brand_entity", _m_brand),
        ("schema", "schema", _m_schema),
        ("content", "content", _m_content),
        ("negative_penalty", other, _m_negative),
    ]
    low_segs: list[tuple[str | None, str, list[str]]] = [
        ("signals", "signals", _l_signals),
        # The UGC advisory shares the content sort key (it stays right before the content items)
        # but is not a content-scored recommendation.
        ("content", other, _l_ugc),
        ("content", "content", _l_content),
        ("ai_discovery", "ai_discovery", _l_ai),
        ("schema", "schema", _l_schema),
        (None, other, _l_webmcp),
        (None, other, _l_multimodal),
        (None, other, _l_ai_prefs),
    ]

    def _recoverable(category: str | None) -> int:
        if score_breakdown is None or category is None:
            return 0
        if category == "negative_penalty":
            # Penalty is stored as a negative value: recoverable = its magnitude
            return -score_breakdown.get(category, 0)
        effective_category_max = category_max if category_max is not None else CATEGORY_MAX
        return effective_category_max.get(category, 0) - max(0, score_breakdown.get(category, 0))

    def _flatten(
        segs: list[tuple[str | None, str, list[str]]], reorder: bool = True
    ) -> list[CategorizedRecommendation]:
        if reorder and score_breakdown is not None:
            # sorted() is stable: ties keep the static category order
            segs = sorted(segs, key=lambda seg: _recoverable(seg[0]), reverse=True)
        return [(category, rec) for _, category, seg in segs for rec in seg]

    return _flatten(critical_segs, reorder=False) + _flatten(high_segs) + _flatten(medium_segs) + _flatten(low_segs)


def group_recommendations_by_category(items: list[CategorizedRecommendation]) -> dict[str, list[str]]:
    """Group ``(category, text)`` pairs into ``{category: [text, ...]}``.

    Lists are filled in input order, so within each category the recommendations keep the
    relative order they have in the flat list. Categories without recommendations are absent.
    """
    grouped: dict[str, list[str]] = {}
    for category, text in items:
        grouped.setdefault(category, []).append(text)
    return grouped


def build_recommendations(
    base_url: str,
    robots: RobotsResult,
    llms: LlmsTxtResult,
    schema: SchemaResult,
    meta: MetaResult,
    content: ContentResult,
    ai_discovery: AiDiscoveryResult | None = None,
    signals: SignalsResult | None = None,
    brand_entity: BrandEntityResult | None = None,
    webmcp: WebMcpResult | None = None,
    negative_signals: NegativeSignalsResult | None = None,
    prompt_injection: PromptInjectionResult | None = None,
    score_breakdown: dict[str, int] | None = None,
    multimodal: MultimodalResult | None = None,
    google_ai: GoogleAiReadinessResult | None = None,
    category_max: dict | None = None,
    score_version: int = DEFAULT_SCORE_VERSION,
) -> list[str]:
    """Build the flat, prioritized list of recommendation texts (backward compatible API).

    Same arguments and same output as before ``recommendations_by_category`` existed. The
    category of each text is available through ``build_categorized_recommendations``; see
    that function for the ordering rules.
    """
    return [
        text
        for _, text in build_categorized_recommendations(
            base_url=base_url,
            robots=robots,
            llms=llms,
            schema=schema,
            meta=meta,
            content=content,
            ai_discovery=ai_discovery,
            signals=signals,
            brand_entity=brand_entity,
            webmcp=webmcp,
            negative_signals=negative_signals,
            prompt_injection=prompt_injection,
            score_breakdown=score_breakdown,
            multimodal=multimodal,
            google_ai=google_ai,
            category_max=category_max,
            score_version=score_version,
        )
    ]


def _build_audit_result(
    base_url: str,
    robots: RobotsResult,
    llms: LlmsTxtResult,
    schema: SchemaResult,
    meta: MetaResult,
    content: ContentResult,
    http_status: int,
    page_size: int,
    soup=None,
    soup_clean=None,  # Fix #285: pre-cleaned soup (without script/style) to avoid re-parsing
    extra_checks: dict | None = None,
    signals: SignalsResult | None = None,  # v4.0: segnali tecnici
    ai_discovery=None,  # Standard AI discovery endpoints (.well-known/ai.txt, ecc.)
    cdn_check=None,  # v4.2: CDN AI Crawler check (#225)
    js_rendering=None,  # v4.2: JS Rendering check (#226)
    brand_entity=None,  # v4.3: Brand & Entity signals
    webmcp=None,  # v4.3: WebMCP Readiness check (#233)
    multimodal=None,  # Multimodal readiness (informational)
    negative_signals=None,  # v4.3: Negative Signals detection
    prompt_injection=None,  # v4.4: Prompt Injection Detection (#276)
    trust_stack=None,  # v4.5: Trust Stack Score (#273)
    rag_chunk=None,  # v4.7: RAG Chunk Readiness (#353)
    embedding_proximity=None,  # v4.7: Embedding Proximity Score (#354)
    content_decay=None,  # v4.7: Content Decay Predictor (#383)
    platform_citation=None,  # v4.7: Multi-Platform Citation Profile (#228)
    context_window=None,  # v4.9: Context Window Optimization (#370)
    instruction_readiness=None,  # v4.9: Instruction Following Readiness (#371)
    intent_mapping=None,  # v4.10: AI Search Intent Mapping (#385)
    hallucination_bait=None,  # v4.10: Hallucination Bait Detection (#377)
    google_ai=None,  # v4.19: Google AI readiness
    score_version: int = DEFAULT_SCORE_VERSION,
    load_plugins: bool = True,
) -> AuditResult:
    """Build AuditResult from sub-audits (fix #97: shared sync/async logic).

    Computes score, band and recommendations, then runs plugins registered
    in CheckRegistry (fix #104). Plugin results do not affect the base score.

    Args:
        base_url: Normalized site URL.
        robots: robots.txt audit result.
        llms: llms.txt audit result.
        schema: JSON-LD schema audit result.
        meta: Meta tag audit result.
        content: Content audit result.
        http_status: HTTP status code of the homepage.
        page_size: Homepage size in bytes.
        soup: BeautifulSoup of the homepage (optional, passed to plugins).
        extra_checks: Dict with pre-computed results (not used internally).
        signals: Technical signals v4.0 (lang, RSS, freshness).
        load_plugins: If False, neither load nor run ``geo_optimizer.checks`` plugins.

    Returns:
        Complete AuditResult with score, band, recommendations and plugins.
    """
    from geo_optimizer.core.registry import CheckRegistry

    # Use empty SignalsResult if not provided
    effective_signals = signals if signals is not None else SignalsResult()

    # Use empty AiDiscoveryResult if not provided

    effective_ai_discovery = ai_discovery if ai_discovery is not None else AiDiscoveryResult()

    # v4.3: use empty BrandEntityResult if not provided
    effective_brand_entity = brand_entity if brand_entity is not None else BrandEntityResult()

    # v4.3: use empty WebMcpResult if not provided (#233)
    effective_webmcp = webmcp if webmcp is not None else WebMcpResult()

    # Multimodal readiness: compute from soup if not provided, else empty
    if multimodal is not None:
        effective_multimodal = multimodal
    elif soup is not None:
        from geo_optimizer.core.audit_multimodal import audit_multimodal_readiness

        effective_multimodal = audit_multimodal_readiness(soup, schema)
    else:
        effective_multimodal = MultimodalResult()

    # v4.3: use empty NegativeSignalsResult if not provided
    effective_negative_signals = negative_signals if negative_signals is not None else NegativeSignalsResult()

    # v4.4: use empty PromptInjectionResult if not provided (#276)
    from geo_optimizer.models.results import PromptInjectionResult

    effective_prompt_injection = prompt_injection if prompt_injection is not None else PromptInjectionResult()

    # v4.5: use empty TrustStackResult if not provided (#273)
    from geo_optimizer.models.results import TrustStackResult

    effective_trust_stack = trust_stack if trust_stack is not None else TrustStackResult()

    # v4.7: RAG Chunk Readiness (#353) — compute if not pre-computed
    if rag_chunk is not None:
        effective_rag_chunk = rag_chunk
    elif soup is not None:
        from geo_optimizer.core.audit_rag import audit_rag_readiness

        effective_rag_chunk = audit_rag_readiness(soup, soup_clean)
    else:
        from geo_optimizer.models.results import RagChunkResult

        effective_rag_chunk = RagChunkResult()

    # v4.7: Embedding Proximity Score (#354) — compute if not pre-computed
    if embedding_proximity is not None:
        effective_embedding = embedding_proximity
    elif soup is not None:
        from geo_optimizer.core.audit_embedding import audit_embedding_proximity

        effective_embedding = audit_embedding_proximity(soup, soup_clean)
    else:
        from geo_optimizer.models.results import EmbeddingProximityResult

        effective_embedding = EmbeddingProximityResult()

    # v4.7: Content Decay Predictor (#383)
    if content_decay is not None:
        effective_decay = content_decay
    elif soup is not None:
        from geo_optimizer.core.audit_decay import audit_content_decay

        effective_decay = audit_content_decay(soup)
    else:
        from geo_optimizer.models.results import ContentDecayResult

        effective_decay = ContentDecayResult()

    # v4.9: Context Window Optimization (#370)
    if context_window is not None:
        effective_context_window = context_window
    elif soup is not None:
        from geo_optimizer.core.audit_context_window import audit_context_window

        effective_context_window = audit_context_window(soup, soup_clean)
    else:
        from geo_optimizer.models.results import ContextWindowResult

        effective_context_window = ContextWindowResult()

    # v4.9: Instruction Following Readiness (#371)
    if instruction_readiness is not None:
        effective_instruction = instruction_readiness
    elif soup is not None:
        from geo_optimizer.core.audit_instruction import audit_instruction_readiness

        effective_instruction = audit_instruction_readiness(soup)
    else:
        from geo_optimizer.models.results import InstructionReadinessResult

        effective_instruction = InstructionReadinessResult()

    # v4.10: AI Search Intent Mapping (#385) — compute if not pre-computed
    if intent_mapping is not None:
        effective_intent = intent_mapping
    elif soup is not None:
        effective_intent = audit_intent_mapping(soup, "", content, meta, schema)
    else:
        from geo_optimizer.models.results import IntentMappingResult

        effective_intent = IntentMappingResult()

    # v4.10: Hallucination Bait Detection (#377) — compute if not pre-computed
    if hallucination_bait is not None:
        effective_hallucination = hallucination_bait
    elif soup is not None:
        from geo_optimizer.core.hallucination_bait import audit_hallucination_bait

        effective_hallucination = audit_hallucination_bait(soup, "", content, meta, schema)
    else:
        from geo_optimizer.models.results import HallucinationBaitResult

        effective_hallucination = HallucinationBaitResult()

    effective_google_ai = google_ai if google_ai is not None else GoogleAiReadinessResult()

    # Compute score, breakdown, and band (v4.0: includes signals, ai_discovery, negative_penalty)
    score = compute_geo_score(
        robots,
        llms,
        schema,
        meta,
        content,
        effective_signals,
        effective_ai_discovery,
        effective_brand_entity,
        effective_negative_signals,
        effective_google_ai,
        score_version,
    )
    breakdown = compute_score_breakdown(
        robots,
        llms,
        schema,
        meta,
        content,
        effective_signals,
        effective_ai_discovery,
        effective_brand_entity,
        effective_negative_signals,
        effective_google_ai,
        score_version,
    )
    band = get_score_band(score)

    # Recommendations
    categorized = build_categorized_recommendations(
        base_url,
        robots,
        llms,
        schema,
        meta,
        content,
        effective_ai_discovery,
        effective_signals,
        effective_brand_entity,
        effective_webmcp,
        effective_negative_signals,
        effective_prompt_injection,
        score_breakdown=breakdown,
        multimodal=effective_multimodal,
        google_ai=effective_google_ai,
        category_max=CATEGORY_MAX_BY_VERSION[score_version],
        score_version=score_version,
    )

    # Fix #460: load entry_point plugins if not already loaded (API + MCP callers)
    if load_plugins:
        CheckRegistry.load_entry_points()

    # Fix #104: run plugins registered in CheckRegistry
    # Their results do not affect the base score
    plugin_results = {}
    if load_plugins and CheckRegistry.all():
        check_results = CheckRegistry.run_all(base_url, soup=soup)
        plugin_results = {
            r.name: {
                "score": r.score,
                "max_score": r.max_score,
                "passed": r.passed,
                "message": r.message,
                "details": r.details,
            }
            for r in check_results
        }

    # Citability Score: content analysis with 47 methods (fix #31)
    # Fix #285: pass pre-computed soup_clean to avoid re-parsing in citability
    from geo_optimizer.core.citability import audit_citability

    citability = audit_citability(soup, base_url, soup_clean=soup_clean) if soup else CitabilityResult()

    # v4.2: CDN + JS rendering checks (#225, #226)
    effective_cdn = cdn_check if cdn_check is not None else CdnAiCrawlerResult()
    effective_js = js_rendering if js_rendering is not None else JsRenderingResult()

    # Add CDN/JS warnings to recommendations
    if effective_cdn.checked and effective_cdn.any_blocked:
        blocked_bots = [b["bot"] for b in effective_cdn.bot_results if b["blocked"] or b["challenge_detected"]]
        cdn_name = effective_cdn.cdn_detected or "CDN/WAF"
        categorized.append(
            (
                RECOMMENDATION_BLOCKERS_CATEGORY,
                f"⚠️ {cdn_name.upper()} blocks AI crawlers: {', '.join(blocked_bots)}. "
                f"Configure your CDN to allow AI bot User-Agents ({ROBOTS_KEY_BOTS_DISPLAY}).",
            )
        )

    if effective_js.checked and effective_js.js_dependent:
        categorized.append(
            (
                RECOMMENDATION_BLOCKERS_CATEGORY,
                f"⚠️ Content requires JavaScript to render ({effective_js.raw_word_count} words in raw HTML). "
                "AI crawlers don't execute JS. Implement SSR, SSG, or pre-rendering.",
            )
        )

    # The flat list and the per-category view are both derived from the same pairs
    recommendations = [text for _, text in categorized]
    recommendations_by_category = group_recommendations_by_category(categorized)

    result = AuditResult(
        url=base_url,
        score=score,
        band=band,
        robots=robots,
        llms=llms,
        schema=schema,
        meta=meta,
        content=content,
        citability=citability,
        recommendations=recommendations,
        recommendations_by_category=recommendations_by_category,
        http_status=http_status,
        page_size=page_size,
        extra_checks=plugin_results,
        signals=effective_signals,
        ai_discovery=effective_ai_discovery,
        score_breakdown=breakdown,
        cdn_check=effective_cdn,
        bot_blocks=merge_block_mechanisms(robots, effective_cdn),
        js_rendering=effective_js,
        brand_entity=effective_brand_entity,
        webmcp=effective_webmcp,
        multimodal=effective_multimodal,
        negative_signals=effective_negative_signals,
        prompt_injection=effective_prompt_injection,
        trust_stack=effective_trust_stack,
        rag_chunk=effective_rag_chunk,
        embedding_proximity=effective_embedding,
        content_decay=effective_decay,
        context_window=effective_context_window,
        instruction_readiness=effective_instruction,
        intent_mapping=effective_intent,
        hallucination_bait=effective_hallucination,
        google_ai=effective_google_ai,
        score_version=score_version,
        score_max=dict(CATEGORY_MAX_BY_VERSION[score_version]),
    )

    if score_version >= 6:
        apply_access_gate(result)

    # v4.7: Multi-Platform Citation Profile (#228) — computed post-construction
    if platform_citation is not None:
        result.platform_citation = platform_citation
    else:
        from geo_optimizer.core.audit_platform import audit_platform_citation

        result.platform_citation = audit_platform_citation(
            robots=robots,
            llms=llms,
            schema=schema,
            meta=meta,
            content=content,
            citability=citability,
            signals=effective_signals,
            ai_discovery=effective_ai_discovery,
            js_rendering=effective_js,
        )

    return result


def _set_error_recommendations(result: AuditResult, recommendations: list[str]) -> None:
    """Set the recommendations of an audit that could not analyse the page.

    No category was audited, so none owns the message: it is filed under
    ``RECOMMENDATION_OTHER_CATEGORY`` to keep ``recommendations_by_category`` consistent
    with ``recommendations`` (same strings, one group).
    """
    result.recommendations = recommendations
    result.recommendations_by_category = {RECOMMENDATION_OTHER_CATEGORY: list(recommendations)}


def _robots_judgement(url: str, score_version: int) -> dict:
    """Keyword arguments that make the robots check page-aware: rubric v5 and later judge the bots on the
    audited page, with RFC 9309 wildcard matching. Earlier rubrics get no arguments and read the root only.

    ``url`` is the URL as requested: the audit trims a trailing slash from its working copy, and
    ``/blog/`` is not ``/blog`` to a ``Disallow: /blog/``.
    """
    if score_version < 5:
        return {}
    parts = urlsplit(normalize_url_scheme(url))
    return {"page_path": (parts.path or "/") + (f"?{parts.query}" if parts.query else ""), "wildcards": True}


def _redirect_hops(response: object) -> int:
    """Redirects the fetch followed before ``response``; 0 when the response carries no count."""
    hops = getattr(response, "redirect_hops", 0)
    return hops if isinstance(hops, int) and not isinstance(hops, bool) else 0


def _notify(on_step: Callable[[str], None] | None, step: str) -> None:
    """Segnala l'inizio di una fase reale al chiamante (la CLI mostra il progresso)."""
    if on_step is not None:
        on_step(step)


def _extract_failed_auxiliary_fetches(
    aux_fetches: Iterable[tuple[str, object | None, str | None]],
) -> list[str]:
    """Identify auxiliary files that failed to fetch (#557).

    Returns a list of fixed file names (e.g. 'robots.txt') that either
    timed out/failed at network level (resp is None with err), returned a 429
    (Too Many Requests), or returned a 5xx server error.
    404 and other 4xx responses (except 429) are expected when optional
    files do not exist and are not considered fetch errors, consistent
    with RFC 9309 and robots_unavailable().
    """
    failed: list[str] = []
    for name, resp, err in aux_fetches:
        if resp is None:
            if err:
                failed.append(name)
        else:
            status_code = getattr(resp, "status_code", None)
            if status_code is not None and (status_code == 429 or status_code >= 500):
                failed.append(name)
    return failed


_audit_telemetry: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "_audit_telemetry", default=None
)


def get_audit_telemetry() -> dict[str, Any]:
    """Return execution telemetry from the most recent audit in current context (#557)."""
    val = _audit_telemetry.get()
    return dict(val) if val is not None else {}


def reset_audit_telemetry() -> None:
    """Reset execution telemetry for current context (#557)."""
    _audit_telemetry.set({})


def run_full_audit(
    url: str,
    use_cache: bool = False,
    project_config=None,
    on_step: Callable[[str], None] | None = None,
    score_version: int = DEFAULT_SCORE_VERSION,
    load_plugins: bool = True,
    check_links: bool = False,
) -> AuditResult:
    """Run complete audit and return AuditResult with all sub-results, score, band, and recommendations.

    Args:
        url: URL of the site to analyze.
        use_cache: If True, use disk cache for HTTP requests.
        project_config: Optional ProjectConfig — if it has extra_bots, merges them with AI_BOTS (fix #120).
        on_step: Optional callback called with the name of each phase (AUDIT_STEPS) as it starts.
        load_plugins: If False, installed ``geo_optimizer.checks`` plugins are neither loaded nor run.
        check_links: If True, internal links are fetched to verify their targets
            (extra HTTP requests, capped at LINK_CHECK_MAX_REQUESTS). Default False
            leaves the broken-link fields unverified (``None``).
    """
    _t0 = time.perf_counter()
    _audit_telemetry.set({"fetch_errors": [], "attempts": 1})
    _notify(on_step, AUDIT_STEPS[0])
    from bs4 import BeautifulSoup

    # Fix #120: if config has extra_bots, merge with AI_BOTS for this audit
    effective_bots = dict(AI_BOTS)
    if project_config is not None and project_config.extra_bots:
        effective_bots.update(project_config.extra_bots)

    # Normalize URL
    base_url = normalize_url_scheme(url.rstrip("/"))

    # Fetch homepage (with optional cache)
    # r is CachedResponse (disk cache hit) or requests.Response (live fetch)
    err: str | None

    def _record_homepage_attempts(attempts: int) -> None:
        telemetry = dict(_audit_telemetry.get() or {})
        telemetry["attempts"] = max(telemetry.get("attempts", 1), attempts)
        _audit_telemetry.set(telemetry)

    token = set_attempt_recorder(_record_homepage_attempts)
    try:
        if use_cache:
            from geo_optimizer.utils.cache import FileCache

            cache = FileCache()
            cached = cache.get(base_url)
            if cached:
                # Build response-like object from cache (fix #83: use dataclass)
                status_code, text, headers = cached
                r = CachedResponse(
                    status_code=status_code,
                    text=text,
                    content=text.encode("utf-8"),
                    headers=headers,
                )
                err = None
                telemetry = dict(_audit_telemetry.get() or {})
                telemetry["attempts"] = 1
                _audit_telemetry.set(telemetry)
            else:
                r, err = fetch_url(base_url)  # type: ignore[assignment]
                if r is not None and not err and r.status_code in (200, 203):
                    cache.put(base_url, r.status_code, r.text, dict(r.headers))
        else:
            r, err = fetch_url(base_url)  # type: ignore[assignment]
    finally:
        reset_attempt_recorder(token)

    if r is not None:
        resp_attempts = get_response_attempts(r)
        telemetry = dict(_audit_telemetry.get() or {})
        telemetry["attempts"] = max(telemetry.get("attempts", 1), resp_attempts)
        _audit_telemetry.set(telemetry)
    # `r is None`, not `not r`: requests.Response.__bool__ is `ok`, so any 4xx/5xx
    # is falsy and would land here — reporting "Connection failed" for a request
    # that succeeded, and skipping the status branch below that exists to name the
    # code and point at a WAF. Fixes the 403 reported as a connection error.
    if err or r is None:
        result = AuditResult(
            url=base_url,
            error=str(err) if err else "Connection failed",
            score_version=score_version,
            score_max=dict(CATEGORY_MAX_BY_VERSION[score_version]),
        )
        _set_error_recommendations(result, [f"Unable to reach {base_url}: {err or 'connection failed'}"])
        result.audit_duration_ms = int((time.perf_counter() - _t0) * 1000)
        return result

    # Fix #337: if homepage returns HTTP error, report it and skip analysis of the error page
    if r.status_code not in (200, 203):
        result = AuditResult(
            url=base_url,
            http_status=r.status_code,
            error=f"HTTP {r.status_code}",
            score_version=score_version,
            score_max=dict(CATEGORY_MAX_BY_VERSION[score_version]),
        )
        if score_version >= 6:
            result.access_gate = gate_for_http_status(r.status_code)
        _set_error_recommendations(
            result, [f"Site returned HTTP {r.status_code}. Check for Cloudflare/WAF blocks or server errors."]
        )
        result.audit_duration_ms = int((time.perf_counter() - _t0) * 1000)
        return result

    import copy

    soup = BeautifulSoup(r.text, "html.parser")

    # Fix #285: compute soup_clean once and pass it to all sub-audits
    # Avoids 3-4 re-parses of the same HTML (saves 50-200ms per page)
    # #537: also strip <noscript>/<template> — their text is not page copy but
    # get_text() still includes <noscript>, inflating word counts and boilerplate.
    soup_clean = copy.deepcopy(soup)
    for tag in soup_clean(["script", "style", "noscript", "template"]):
        tag.decompose()

    # Fetch robots.txt, llms.txt, llms-full.txt and AI discovery with local fetch_url
    # (identical pattern to the async version — allows mocking with patch on audit.fetch_url)
    robots_url_full = urljoin(base_url, "/robots.txt")
    llms_url_full = urljoin(base_url, "/llms.txt")
    llms_full_url = urljoin(base_url, "/llms-full.txt")
    ai_txt_url = urljoin(base_url, "/.well-known/ai.txt")
    ai_summary_url = urljoin(base_url, "/ai/summary.json")
    ai_faq_url = urljoin(base_url, "/ai/faq.json")
    ai_service_url = urljoin(base_url, "/ai/service.json")

    r_robots, err_robots = fetch_url(robots_url_full)
    r_llms, err_llms = fetch_url(llms_url_full)
    r_llms_full, err_llms_full = fetch_url(llms_full_url)
    r_ai_txt, err_ai_txt = fetch_url(ai_txt_url)
    r_ai_summary, err_ai_summary = fetch_url(ai_summary_url)
    r_ai_faq, err_ai_faq = fetch_url(ai_faq_url)
    r_ai_service, err_ai_service = fetch_url(ai_service_url)

    aux_fetches = (
        ("robots.txt", r_robots, err_robots),
        ("llms.txt", r_llms, err_llms),
        ("llms-full.txt", r_llms_full, err_llms_full),
        (".well-known/ai.txt", r_ai_txt, err_ai_txt),
        ("/ai/summary.json", r_ai_summary, err_ai_summary),
        ("/ai/faq.json", r_ai_faq, err_ai_faq),
        ("/ai/service.json", r_ai_service, err_ai_service),
    )
    fetch_errors = _extract_failed_auxiliary_fetches(aux_fetches)
    telemetry = dict(_audit_telemetry.get() or {})
    telemetry["fetch_errors"] = fetch_errors
    _audit_telemetry.set(telemetry)

    _notify(on_step, AUDIT_STEPS[1])
    # Run all sub-audits using the pre-downloaded responses
    # Fix #120: pass effective_bots which includes any extra_bots from project_config
    robots = _audit_robots_from_response(r_robots, bots=effective_bots, **_robots_judgement(url, score_version))
    llms = _audit_llms_from_response(r_llms, r_full=r_llms_full, url=llms_url_full)
    schema = audit_schema(soup, base_url)
    meta = audit_meta_tags(soup, base_url)
    # gap #2: X-Robots-Tag HTTP header — blocks AI indexing even when robots.txt allows it
    try:
        response_headers = dict(r.headers)
    except (TypeError, AttributeError):
        response_headers = {}
    _x_robots = response_headers.get("x-robots-tag") or response_headers.get("X-Robots-Tag") or ""
    if _x_robots:
        meta.x_robots_tag = _x_robots
        if "noindex" in _x_robots.lower():
            meta.x_robots_noindex = True
    # Check Google AI solo se la rubrica li prevede: in v1 non entrano né nello score né negli output
    if "google_ai" in CATEGORY_MAX_BY_VERSION[score_version]:
        google_ai_result = run_google_ai_checks(
            soup,
            final_url=str(getattr(r, "url", "") or base_url),
            http_status=r.status_code,
            headers=response_headers,
            robots=robots,
            schemas=schema.raw_schemas,
        )
    else:
        google_ai_result = GoogleAiReadinessResult()
    google_ai_result.redirect_hops = _redirect_hops(r)
    content = audit_content_quality(soup, base_url, soup_clean=soup_clean)

    # v4.1: AI discovery endpoints audit (usa risposte pre-scaricate)
    ai_disc = _audit_ai_discovery_from_responses(r_ai_txt, r_ai_summary, r_ai_faq, r_ai_service)
    ai_disc.has_markdown = check_markdown_negotiation(base_url)

    # v4.2: CDN AI Crawler check (#225) + JS Rendering check (#226)
    _notify(on_step, AUDIT_STEPS[2])
    cdn_result = audit_cdn_ai_crawler(base_url)
    js_result = audit_js_rendering(soup, r.text)

    # Fix #281: compute technical signals (lang, RSS, freshness)
    _notify(on_step, AUDIT_STEPS[3])
    signals = audit_signals(soup, schema)

    # v4.3: Brand & Entity signals (zero HTTP requests, uses pre-fetched data only)
    brand_entity_result = audit_brand_entity(soup, schema, meta, content)

    # v4.3: WebMCP Readiness check (#233) — zero extra HTTP fetch (#535: ai_disc reused)
    webmcp_result = audit_webmcp_readiness(soup, r.text, schema, ai_disc)

    # v4.3: Negative Signals detection — zero HTTP fetch unless --check-links
    negative_signals_result = audit_negative_signals(
        soup,
        r.text,
        content,
        meta,
        schema,
        soup_clean=soup_clean,
        base_url=base_url,
        check_links=check_links,
    )

    # v4.4: Prompt Injection Pattern Detection (#276) — zero HTTP fetch
    from geo_optimizer.core.injection_detector import audit_prompt_injection

    prompt_injection_result = audit_prompt_injection(soup, r.text)

    # v4.5: Trust Stack Score (#273) — 5-layer aggregation, zero HTTP fetch
    from geo_optimizer.core.trust_stack import audit_trust_stack

    try:
        resp_headers = dict(r.headers)
    except (TypeError, AttributeError):
        resp_headers = {}
    trust_stack_result = audit_trust_stack(
        soup=soup,
        base_url=base_url,
        response_headers=resp_headers,
        brand_entity=brand_entity_result,
        schema=schema,
        meta=meta,
        content=content,
        negative_signals=negative_signals_result,
    )

    # Fix #97 + #104: use _build_audit_result for shared logic and plugin integration
    result = _build_audit_result(
        base_url=base_url,
        robots=robots,
        llms=llms,
        schema=schema,
        meta=meta,
        content=content,
        http_status=r.status_code,
        page_size=len(r.text),
        soup=soup,
        soup_clean=soup_clean,
        ai_discovery=ai_disc,
        cdn_check=cdn_result,
        js_rendering=js_result,
        signals=signals,
        brand_entity=brand_entity_result,
        webmcp=webmcp_result,
        negative_signals=negative_signals_result,
        prompt_injection=prompt_injection_result,
        trust_stack=trust_stack_result,
        google_ai=google_ai_result,
        score_version=score_version,
        load_plugins=load_plugins,
    )

    # gap #10: brand sentiment analysis — opt-in, requires project_config.brand_name
    _brand_name = getattr(project_config, "brand_name", None)
    if _brand_name:
        from geo_optimizer.core.audit_sentiment import audit_brand_sentiment

        result.brand_sentiment = audit_brand_sentiment(
            _brand_name,
            provider=getattr(project_config, "llm_provider", None),
            api_key=getattr(project_config, "llm_api_key", None),
            model=getattr(project_config, "llm_model", None),
        )

    result.audit_duration_ms = int((time.perf_counter() - _t0) * 1000)
    if result.audit_duration_ms > AUDIT_TIMEOUT_SECONDS * 1000:
        logging.getLogger(__name__).warning(
            "Audit exceeded %ds budget: %dms for %s", AUDIT_TIMEOUT_SECONDS, result.audit_duration_ms, base_url
        )
    return result


async def run_full_audit_async(
    url: str,
    project_config=None,
    on_step: Callable[[str], None] | None = None,
    score_version: int = DEFAULT_SCORE_VERSION,
    load_plugins: bool = True,
    check_links: bool = False,
) -> AuditResult:
    """Async variant of the full audit with parallel fetch (httpx).

    Runs homepage, robots.txt and llms.txt in parallel for a
    2-3x speedup compared to the synchronous version.

    Note: disk cache (``use_cache``) is not supported in the async path.
    Use ``run_full_audit(url, use_cache=True)`` when caching is needed.

    Args:
        url: URL of the site to analyze.
        project_config: Optional ProjectConfig — if it has extra_bots, merges them with AI_BOTS.
        on_step: Optional callback called with the name of each phase (AUDIT_STEPS) as it starts.
        load_plugins: If False, installed ``geo_optimizer.checks`` plugins are neither loaded nor run.
        check_links: If True, internal links are fetched to verify their targets.
            The verification itself is synchronous (it reuses the anti-SSRF
            ``fetch_url``), so it is not parallelised with the rest of the audit.

    Requires: pip install geo-optimizer-skill[async]
    """
    _t0 = time.perf_counter()
    _audit_telemetry.set({"fetch_errors": [], "attempts": 1})
    _notify(on_step, AUDIT_STEPS[0])
    from bs4 import BeautifulSoup

    from geo_optimizer.utils.http_async import fetch_urls_async

    # Merge extra_bots from config, same as in the synchronous version
    effective_bots = dict(AI_BOTS)
    if project_config is not None and project_config.extra_bots:
        effective_bots.update(project_config.extra_bots)

    # Normalize URL
    base_url = normalize_url_scheme(url.rstrip("/"))

    # Parallel fetch: homepage + robots.txt + llms.txt + llms-full.txt + AI discovery
    robots_url = urljoin(base_url, "/robots.txt")
    llms_url = urljoin(base_url, "/llms.txt")
    llms_full_url = urljoin(base_url, "/llms-full.txt")
    # v4.1: AI discovery endpoints (geo-checklist.dev)
    ai_txt_url = urljoin(base_url, "/.well-known/ai.txt")
    ai_summary_url = urljoin(base_url, "/ai/summary.json")
    ai_faq_url = urljoin(base_url, "/ai/faq.json")
    ai_service_url = urljoin(base_url, "/ai/service.json")

    responses = await fetch_urls_async(
        [
            base_url,
            robots_url,
            llms_url,
            llms_full_url,
            ai_txt_url,
            ai_summary_url,
            ai_faq_url,
            ai_service_url,
        ]
    )

    # Extract responses
    r_home, err_home = responses.get(base_url, (None, "URL not requested"))
    r_robots, err_robots = responses.get(robots_url, (None, None))
    r_llms, err_llms = responses.get(llms_url, (None, None))
    r_llms_full, err_llms_full = responses.get(llms_full_url, (None, None))
    # AI discovery responses
    r_ai_txt, err_ai_txt = responses.get(ai_txt_url, (None, None))
    r_ai_summary, err_ai_summary = responses.get(ai_summary_url, (None, None))
    r_ai_faq, err_ai_faq = responses.get(ai_faq_url, (None, None))
    r_ai_service, err_ai_service = responses.get(ai_service_url, (None, None))

    aux_fetches_async = (
        ("robots.txt", r_robots, err_robots),
        ("llms.txt", r_llms, err_llms),
        ("llms-full.txt", r_llms_full, err_llms_full),
        (".well-known/ai.txt", r_ai_txt, err_ai_txt),
        ("/ai/summary.json", r_ai_summary, err_ai_summary),
        ("/ai/faq.json", r_ai_faq, err_ai_faq),
        ("/ai/service.json", r_ai_service, err_ai_service),
    )
    fetch_errors_async = _extract_failed_auxiliary_fetches(aux_fetches_async)
    telemetry_async = dict(_audit_telemetry.get() or {})
    telemetry_async["fetch_errors"] = fetch_errors_async
    _audit_telemetry.set(telemetry_async)

    if err_home or r_home is None:
        result = AuditResult(
            url=base_url,
            error=str(err_home) if err_home else "Connection failed",
            score_version=score_version,
            score_max=dict(CATEGORY_MAX_BY_VERSION[score_version]),
        )
        _set_error_recommendations(result, [f"Unable to reach {base_url}: {err_home}"])
        result.audit_duration_ms = int((time.perf_counter() - _t0) * 1000)
        return result

    # Fix #337: if homepage returns HTTP error, report it and skip analysis of the error page
    if r_home.status_code not in (200, 203):
        result = AuditResult(
            url=base_url,
            http_status=r_home.status_code,
            error=f"HTTP {r_home.status_code}",
            score_version=score_version,
            score_max=dict(CATEGORY_MAX_BY_VERSION[score_version]),
        )
        if score_version >= 6:
            result.access_gate = gate_for_http_status(r_home.status_code)
        _set_error_recommendations(
            result, [f"Site returned HTTP {r_home.status_code}. Check for Cloudflare/WAF blocks or server errors."]
        )
        result.audit_duration_ms = int((time.perf_counter() - _t0) * 1000)
        return result

    import copy

    soup = BeautifulSoup(r_home.text, "html.parser")

    # Fix #285: compute soup_clean once for the async path
    # #537: strip <noscript>/<template> too (their text is not page copy)
    soup_clean = copy.deepcopy(soup)
    for tag in soup_clean(["script", "style", "noscript", "template"]):
        tag.decompose()

    _notify(on_step, AUDIT_STEPS[1])
    # Sub-audit robots.txt (uses pre-fetched response with extra_bots)
    robots = _audit_robots_from_response(r_robots, bots=effective_bots, **_robots_judgement(url, score_version))

    # Sub-audit llms.txt (uses pre-fetched response). On a CDN/WAF 403/406 it
    # retries with a browser-like UA through the synchronous fetch_url: run it in
    # a thread so the retry does not block the event loop (batch audits run many
    # of these concurrently, and a blocked loop also stops the per-URL timeout).
    llms = await asyncio.to_thread(_audit_llms_from_response, r_llms, r_full=r_llms_full, url=llms_url)

    # Sub-audits that work on the DOM (no additional fetch required)
    schema = audit_schema(soup, base_url)
    meta = audit_meta_tags(soup, base_url)
    # gap #2: X-Robots-Tag HTTP header — blocks AI indexing even when robots.txt allows it
    try:
        response_headers_async = dict(r_home.headers)
    except (TypeError, AttributeError):
        response_headers_async = {}
    _x_robots_async = response_headers_async.get("x-robots-tag") or response_headers_async.get("X-Robots-Tag") or ""
    if _x_robots_async:
        meta.x_robots_tag = _x_robots_async
        if "noindex" in _x_robots_async.lower():
            meta.x_robots_noindex = True
    # Check Google AI solo se la rubrica li prevede: in v1 non entrano né nello score né negli output
    if "google_ai" in CATEGORY_MAX_BY_VERSION[score_version]:
        google_ai_result = run_google_ai_checks(
            soup,
            final_url=str(getattr(r_home, "url", "") or base_url),
            http_status=r_home.status_code,
            headers=response_headers_async,
            robots=robots,
            schemas=schema.raw_schemas,
        )
    else:
        google_ai_result = GoogleAiReadinessResult()
    google_ai_result.redirect_hops = _redirect_hops(r_home)
    content = audit_content_quality(soup, base_url, soup_clean=soup_clean)

    # v4.1: AI discovery from pre-fetched responses
    ai_disc = _audit_ai_discovery_from_responses(r_ai_txt, r_ai_summary, r_ai_faq, r_ai_service)

    # v4.2: CDN AI Crawler check (#225) + JS Rendering check (#226)
    # Fix: wrap synchronous calls with asyncio.to_thread to avoid blocking the event loop
    _notify(on_step, AUDIT_STEPS[2])
    cdn_result, markdown_ok = await asyncio.gather(
        asyncio.to_thread(audit_cdn_ai_crawler, base_url),
        check_markdown_negotiation_async(None, base_url),
    )
    ai_disc.has_markdown = markdown_ok
    js_result = audit_js_rendering(soup, r_home.text)

    # Fix #281: compute technical signals (lang, RSS, freshness)
    _notify(on_step, AUDIT_STEPS[3])
    signals = audit_signals(soup, schema)

    # v4.3: Brand & Entity signals (zero HTTP requests, uses pre-fetched data only)
    brand_entity_result = audit_brand_entity(soup, schema, meta, content)

    # v4.3: WebMCP Readiness check (#233) — zero extra HTTP fetch (#535: ai_disc reused)
    webmcp_result = audit_webmcp_readiness(soup, r_home.text, schema, ai_disc)

    # v4.3: Negative Signals detection — zero HTTP fetch unless --check-links
    negative_signals_result = audit_negative_signals(
        soup,
        r_home.text,
        content,
        meta,
        schema,
        soup_clean=soup_clean,
        base_url=base_url,
        check_links=check_links,
    )

    # v4.4: Prompt Injection Pattern Detection (#276) — zero HTTP fetch
    from geo_optimizer.core.injection_detector import audit_prompt_injection

    prompt_injection_result = audit_prompt_injection(soup, r_home.text)

    # v4.5: Trust Stack Score (#273) — 5-layer aggregation, zero HTTP fetch
    from geo_optimizer.core.trust_stack import audit_trust_stack

    try:
        resp_headers_async = dict(r_home.headers)
    except (TypeError, AttributeError):
        resp_headers_async = {}
    trust_stack_result = audit_trust_stack(
        soup=soup,
        base_url=base_url,
        response_headers=resp_headers_async,
        brand_entity=brand_entity_result,
        schema=schema,
        meta=meta,
        content=content,
        negative_signals=negative_signals_result,
    )

    # Fix #97 + #104: use _build_audit_result for shared logic and plugin integration
    result = _build_audit_result(
        base_url=base_url,
        robots=robots,
        llms=llms,
        schema=schema,
        meta=meta,
        content=content,
        http_status=r_home.status_code,
        page_size=len(r_home.text),
        soup=soup,
        soup_clean=soup_clean,
        ai_discovery=ai_disc,
        cdn_check=cdn_result,
        js_rendering=js_result,
        signals=signals,
        brand_entity=brand_entity_result,
        webmcp=webmcp_result,
        negative_signals=negative_signals_result,
        prompt_injection=prompt_injection_result,
        trust_stack=trust_stack_result,
        google_ai=google_ai_result,
        score_version=score_version,
        load_plugins=load_plugins,
    )

    # gap #10: brand sentiment analysis — opt-in, requires project_config.brand_name
    _brand_name = getattr(project_config, "brand_name", None)
    if _brand_name:
        from geo_optimizer.core.audit_sentiment import audit_brand_sentiment

        result.brand_sentiment = await asyncio.to_thread(
            audit_brand_sentiment,
            _brand_name,
            provider=getattr(project_config, "llm_provider", None),
            api_key=getattr(project_config, "llm_api_key", None),
            model=getattr(project_config, "llm_model", None),
        )

    result.audit_duration_ms = int((time.perf_counter() - _t0) * 1000)
    if result.audit_duration_ms > AUDIT_TIMEOUT_SECONDS * 1000:
        logging.getLogger(__name__).warning(
            "Audit exceeded %ds budget: %dms for %s", AUDIT_TIMEOUT_SECONDS, result.audit_duration_ms, base_url
        )
    return result
