"""
Output formatters for the CLI.

Handles text and JSON output of audit results.
Fix #127: _() imported for future use (full localization in v3.2.0).
"""

from __future__ import annotations

import json
from dataclasses import asdict
from html import escape
from typing import Any
from urllib.parse import quote

from geo_optimizer.cli.scoring_helpers import (
    ai_discovery_score as _ai_discovery_score,
)
from geo_optimizer.cli.scoring_helpers import (
    brand_entity_score as _brand_entity_score,
)
from geo_optimizer.cli.scoring_helpers import categories, category_max, category_score
from geo_optimizer.cli.scoring_helpers import (
    content_score as _content_score,
)
from geo_optimizer.cli.scoring_helpers import (
    llms_score as _llms_score,
)
from geo_optimizer.cli.scoring_helpers import (
    meta_score as _meta_score,
)
from geo_optimizer.cli.scoring_helpers import (
    robots_score as _robots_score,
)
from geo_optimizer.cli.scoring_helpers import (
    schema_score as _schema_score,
)
from geo_optimizer.cli.scoring_helpers import (
    signals_score as _signals_score,
)
from geo_optimizer.core.scoring import robots_unavailable
from geo_optimizer.models.config import AI_TRAINING_ROBOTS_GROUP, JSON_SCHEMA_VERSION, SCORE_BANDS
from geo_optimizer.models.results import (
    AnswerSnapshot,
    AnswerSnapshotArchive,
    AuditDiffResult,
    AuditResult,
    BatchAuditResult,
    CitationQualityReport,
    HistoryResult,
    MonitorResult,
)


def format_audit_json(result: AuditResult) -> str:
    """Format AuditResult as JSON string."""
    data: dict[str, Any] = {
        # Same contract version as the web API (docs/json-contract.md); consumers pin this key
        "schema_version": JSON_SCHEMA_VERSION,
        "url": result.url,
        "timestamp": result.timestamp,
        # Same instant as "timestamp" (set when this run's result was built),
        # named explicitly for consumers that store many runs.
        "run_timestamp": result.timestamp,
        "score": result.score,
        "band": result.band,
        # Blocked AI bots and who blocks them: robots_txt, http or both
        "bot_blocks": result.bot_blocks,
        # None on a successful audit; a message (e.g. "Connection failed",
        # "HTTP 503") when the site was unreachable — every check below is
        # then a default-empty AuditResult, not a real "everything failed"
        # result. A script parsing this output must check this field before
        # trusting score/checks.
        "error": result.error,
        "score_version": result.score_version,
        "score_max": {cat: category_max(result, cat) for cat in categories(result)},
        "google_ai": asdict(result.google_ai),
        "checks": {
            "robots_txt": {
                "score": _robots_score(result),
                "max": category_max(result, "robots"),
                "passed": result.robots.citation_bots_ok,
                "details": asdict(result.robots),
            },
            "llms_txt": {
                "score": _llms_score(result),
                "max": category_max(result, "llms"),
                "passed": result.llms.found and result.llms.has_h1,
                "details": asdict(result.llms),
            },
            "schema_jsonld": {
                "score": _schema_score(result),
                "max": category_max(result, "schema"),
                "passed": result.schema.has_website,
                "details": {
                    "has_website": result.schema.has_website,
                    "has_webapp": result.schema.has_webapp,
                    "has_faq": result.schema.has_faq,
                    "has_visible_faq": result.schema.has_visible_faq,
                    "found_types": result.schema.found_types,
                },
            },
            "meta_tags": {
                "score": _meta_score(result),
                "max": category_max(result, "meta"),
                "passed": result.meta.has_title and result.meta.has_description,
                "details": asdict(result.meta),
            },
            "content": {
                "score": _content_score(result),
                "max": category_max(result, "content"),
                "passed": result.content.has_h1,
                "details": asdict(result.content),
            },
            "signals": {
                "score": _signals_score(result),
                "max": category_max(result, "signals"),
                "passed": bool(result.signals and result.signals.has_lang),
                "details": asdict(result.signals) if result.signals else {},
            },
            "ai_discovery": {
                "score": _ai_discovery_score(result),
                "max": category_max(result, "ai_discovery"),
                "passed": bool(result.ai_discovery and result.ai_discovery.endpoints_found >= 1),
                "details": asdict(result.ai_discovery) if result.ai_discovery else {},
            },
            "brand_entity": {
                "score": _brand_entity_score(result),
                "max": category_max(result, "brand_entity"),
                "passed": bool(result.brand_entity and result.brand_entity.brand_name_consistent),
                "details": asdict(result.brand_entity) if result.brand_entity else {},
            },
        },
        "score_breakdown": result.score_breakdown,
        "recommendations": result.recommendations,
        # Additive (same schema): the same strings grouped by the category that produced them
        "recommendations_by_category": result.recommendations_by_category,
    }
    if "google_ai" in result.score_max:
        data["checks"]["google_ai"] = {
            "score": category_score(result, "google_ai"),
            "max": category_max(result, "google_ai"),
            "passed": not any(check.status == "fail" for check in result.google_ai.checks),
            "details": asdict(result.google_ai),
        }

    # WebMCP Readiness (#233) — separate informational section
    if hasattr(result, "webmcp") and result.webmcp.checked:
        data["webmcp"] = {
            "readiness_level": result.webmcp.readiness_level,
            "agent_ready": result.webmcp.agent_ready,
            "has_register_tool": result.webmcp.has_register_tool,
            "has_tool_attributes": result.webmcp.has_tool_attributes,
            "tool_count": result.webmcp.tool_count,
            "has_potential_action": result.webmcp.has_potential_action,
            "potential_actions": result.webmcp.potential_actions,
            "has_labeled_forms": result.webmcp.has_labeled_forms,
            "labeled_forms_count": result.webmcp.labeled_forms_count,
            "has_openapi": result.webmcp.has_openapi,
            "has_webmcp_declaration": result.webmcp.has_webmcp_declaration,
            "declared_tool_count": result.webmcp.declared_tool_count,
        }

    # Negative Signals (v4.3) — separate informational section
    if hasattr(result, "negative_signals") and result.negative_signals.checked:
        data["negative_signals"] = {
            "severity": result.negative_signals.severity,
            "signals_found": result.negative_signals.signals_found,
            "cta_density_high": result.negative_signals.cta_density_high,
            "cta_count": result.negative_signals.cta_count,
            "has_popup_signals": result.negative_signals.has_popup_signals,
            "is_thin_content": result.negative_signals.is_thin_content,
            # Empty/placeholder hrefs — no request was made to any target
            "empty_links_count": result.negative_signals.empty_links_count,
            "has_empty_links": result.negative_signals.has_empty_links,
            # Verified broken targets — null means "not verified" (no --check-links),
            # which is deliberately not the same as 0
            "broken_links_count": result.negative_signals.broken_links_count,
            "has_broken_links": result.negative_signals.has_broken_links,
            "broken_link_samples": result.negative_signals.broken_link_samples,
            "links_checked_count": result.negative_signals.links_checked_count,
            "links_check_truncated": result.negative_signals.links_check_truncated,
            "has_keyword_stuffing": result.negative_signals.has_keyword_stuffing,
            "has_author_signal": result.negative_signals.has_author_signal,
            "boilerplate_ratio": result.negative_signals.boilerplate_ratio,
            "has_mixed_signals": result.negative_signals.has_mixed_signals,
        }

    # Fix #451: CDN AI Crawler check
    if hasattr(result, "cdn_check") and result.cdn_check and result.cdn_check.checked:
        data["cdn_check"] = asdict(result.cdn_check)

    # Fix #451: JS Rendering check
    if hasattr(result, "js_rendering") and result.js_rendering and result.js_rendering.checked:
        data["js_rendering"] = asdict(result.js_rendering)

    # Multimodal readiness (informational)
    if hasattr(result, "multimodal") and result.multimodal and result.multimodal.checked:
        data["multimodal"] = asdict(result.multimodal)

    # Fix #451: Trust Stack score
    if hasattr(result, "trust_stack") and result.trust_stack:
        data["trust_stack"] = asdict(result.trust_stack)

    # Fix #451: Prompt Injection detection
    if hasattr(result, "prompt_injection") and result.prompt_injection and result.prompt_injection.checked:
        data["prompt_injection"] = asdict(result.prompt_injection)

    # v4.7: RAG Chunk Readiness (#353)
    if hasattr(result, "rag_chunk") and result.rag_chunk and result.rag_chunk.checked:
        data["rag_chunk"] = asdict(result.rag_chunk)

    # v4.7: Embedding Proximity Score (#354)
    if hasattr(result, "embedding_proximity") and result.embedding_proximity and result.embedding_proximity.checked:
        data["embedding_proximity"] = asdict(result.embedding_proximity)

    # v4.7: Content Decay Predictor (#383)
    if hasattr(result, "content_decay") and result.content_decay and result.content_decay.checked:
        data["content_decay"] = asdict(result.content_decay)

    # v4.7: Multi-Platform Citation Profile (#228)
    if hasattr(result, "platform_citation") and result.platform_citation and result.platform_citation.checked:
        data["platform_citation"] = asdict(result.platform_citation)

    # v4.7: Brand Sentiment (#378)
    if hasattr(result, "brand_sentiment") and result.brand_sentiment and result.brand_sentiment.checked:
        bs = asdict(result.brand_sentiment)
        bs.pop("raw_response", None)  # exclude verbose raw response from JSON
        data["brand_sentiment"] = bs

    # v4.9: Context Window Optimization (#370)
    if hasattr(result, "context_window") and result.context_window and result.context_window.checked:
        data["context_window"] = asdict(result.context_window)

    # v4.9: Instruction Following Readiness (#371)
    if (
        hasattr(result, "instruction_readiness")
        and result.instruction_readiness
        and result.instruction_readiness.checked
    ):
        data["instruction_readiness"] = asdict(result.instruction_readiness)

    # Metadata
    data["http_status"] = result.http_status
    data["page_size"] = result.page_size
    if result.audit_duration_ms is not None:
        data["audit_duration_ms"] = result.audit_duration_ms

    # Rubric v6 only: v1 to v5 keep exactly the keys they had.
    if result.access_gate.status != "not_evaluated":
        data["access_gate"] = asdict(result.access_gate)
    return json.dumps(data, indent=2)


def format_audit_text(result: AuditResult) -> str:
    """Format AuditResult as human-readable text."""
    lines = []

    lines.append("")
    lines.append("🔍 " * 20)
    lines.append(f"  GEO AUDIT — {result.url}")
    lines.append("  github.com/auriti-labs/geo-optimizer-skill")
    lines.append("🔍 " * 20)
    lines.append("")

    if result.error:
        lines.append(f"❌ AUDIT FAILED: {result.error}")
        lines.append("   The site could not be reached — every check below reflects an")
        lines.append("   empty result, not a real 0. Do not treat this as a real score.")
        lines.append("")

    status_line = f"   Status: {result.http_status} | Size: {result.page_size:,} bytes"
    if result.audit_duration_ms is not None:
        status_line += f" | Duration: {result.audit_duration_ms}ms"
    lines.append(status_line)

    # Robots.txt
    lines.append("")
    lines.append(_section_header("1. ROBOTS.TXT — AI Bot Access"))
    if not result.robots.found:
        if result.score_version >= 3 and robots_unavailable(result.robots):
            lines.append("  ℹ️  robots.txt not found — nothing restricts the crawlers (not penalized in rubric v3)")
        elif result.score_version >= 3:
            lines.append(
                f"  ❌ robots.txt could not be read (HTTP {result.robots.status_code or 'no response'}) — "
                "crawlers treat this as a full block"
            )
        else:
            lines.append("  ❌ robots.txt not found")
    else:
        lines.append("  ✅ robots.txt found")
        for bot in result.robots.bots_allowed:
            lines.append(f"  ✅ {bot} allowed ✓")
        access = {a.bot: a for a in result.robots.bot_access}
        for bot in result.robots.bots_blocked:
            lines.append(f"  ⚠️  {bot} blocked")
            if bot in access:
                lines.append(_access_detail(access[bot]))
        for bot in result.robots.bots_missing:
            lines.append(f"  ⚠️  {bot} not configured")
        if result.robots.citation_bots_ok:
            lines.append("  ✅ All critical CITATION bots are correctly configured")

    # llms.txt
    lines.append("")
    llms_label = "2. LLMS.TXT — AI Index File"
    if result.score_version >= 2:
        llms_label += " (Other AI agents · not used by Google Search)"
    lines.append(_section_header(llms_label))
    if not result.llms.found:
        lines.append("  ❌ llms.txt not found — optional guide for compatible tools")
    else:
        lines.append(f"  ✅ llms.txt found (~{result.llms.word_count} words)")
        if result.llms.has_h1:
            lines.append("  ✅ H1 present")
        else:
            lines.append("  ❌ H1 missing")
        if result.llms.has_sections:
            lines.append("  ✅ H2 sections present")
        if result.llms.has_links:
            lines.append("  ✅ Links found")

    # Schema
    lines.append("")
    lines.append(_section_header("3. SCHEMA JSON-LD — Structured Data"))
    if not result.schema.found_types:
        lines.append("  ❌ No JSON-LD schema found on homepage")
    else:
        for t in result.schema.found_types:
            lines.append(f"  ✅ Schema {t} ✓")
        if not result.schema.has_website:
            lines.append("  ❌ WebSite schema missing")
        if not result.schema.has_faq and (result.score_version < 4 or result.schema.has_visible_faq):
            lines.append("  ⚠️  FAQPage schema missing")

    # Meta
    lines.append("")
    lines.append(_section_header("4. META TAG — SEO & Open Graph"))
    if result.meta.has_title:
        lines.append(f"  ✅ Title: {result.meta.title_text}")
    else:
        lines.append("  ❌ Title missing")
    if result.meta.has_description:
        lines.append(f"  ✅ Meta description ({result.meta.description_length} characters) ✓")
    else:
        lines.append("  ❌ Meta description missing")
    if result.meta.has_canonical:
        lines.append(f"  ✅ Canonical: {result.meta.canonical_url}")
    if result.meta.has_og_title:
        lines.append("  ✅ og:title ✓")
    if result.meta.has_og_description:
        lines.append("  ✅ og:description ✓")
    if result.meta.has_og_image:
        lines.append("  ✅ og:image ✓")

    # Content
    lines.append("")
    lines.append(_section_header("5. CONTENT QUALITY — GEO Best Practices"))
    if result.content.has_h1:
        lines.append(f"  ✅ H1: {result.content.h1_text}")
    else:
        lines.append("  ⚠️  H1 missing on homepage")
    lines.append(f"  {'✅' if result.content.heading_count >= 3 else '⚠️ '} {result.content.heading_count} headings")
    if result.content.has_numbers:
        lines.append(f"  ✅ {result.content.numbers_count} numbers/statistics found ✓")
    else:
        lines.append("  ⚠️  Few numerical data")
    lines.append(f"  {'✅' if result.content.word_count >= 300 else '⚠️ '} ~{result.content.word_count} words")
    if result.content.has_links:
        lines.append(f"  ✅ {result.content.external_links_count} external links ✓")
    else:
        lines.append("  ⚠️  No links to external sources")

    # Signals (v4.0)
    if result.signals:
        lines.append("")
        lines.append(_section_header("6. TECHNICAL SIGNALS"))
        if result.signals.has_lang:
            lines.append(f"  ✅ Language: {result.signals.lang_value}")
        else:
            lines.append("  ⚠️  Missing <html lang> attribute")
        if result.signals.has_rss:
            lines.append("  ✅ RSS/Atom feed found")
        else:
            lines.append("  ⚠️  No RSS/Atom feed")
        if result.signals.has_freshness:
            lines.append(f"  ✅ Freshness signal: {result.signals.freshness_date}")
        else:
            lines.append("  ⚠️  No dateModified signal")

    # AI Discovery
    if result.ai_discovery:
        lines.append("")
        lines.append(_section_header("7. AI DISCOVERY ENDPOINTS"))
        if result.ai_discovery.has_well_known_ai:
            lines.append("  ✅ /.well-known/ai.txt found")
        else:
            lines.append("  ⚠️  /.well-known/ai.txt missing")
        if result.ai_discovery.has_summary and result.ai_discovery.summary_valid:
            lines.append("  ✅ /ai/summary.json valid")
        else:
            lines.append("  ⚠️  /ai/summary.json missing or invalid")
        if result.ai_discovery.has_faq:
            lines.append(f"  ✅ /ai/faq.json ({result.ai_discovery.faq_count} FAQs)")
        else:
            lines.append("  ⚠️  /ai/faq.json missing")

    # Brand & Entity Signals
    if result.brand_entity:
        lines.append("")
        lines.append(_section_header("8. BRAND & ENTITY SIGNALS"))
        be = result.brand_entity
        be_pts = _brand_entity_score(result)
        be_max = category_max(result, "brand_entity")
        bar_filled = int(be_pts / be_max * 5) if be_max else 0
        bar_empty = 5 - bar_filled
        bar = "█" * bar_filled + "░" * bar_empty
        lines.append(f"  [{bar}] {be_pts}/{be_max}")
        if be.brand_name_consistent:
            names = ", ".join(be.names_found[:3]) if be.names_found else ""
            lines.append(f"  ✅ Brand name consistent{f' ({names})' if names else ''}")
        else:
            lines.append("  ⚠️  Brand name inconsistent across schema, meta and content")
        if be.kg_pillar_count > 0:
            lines.append(f"  ✅ {be.kg_pillar_count}/4 Knowledge Graph pillars")
        else:
            lines.append("  ⚠️  No Knowledge Graph links (Wikipedia, Wikidata, LinkedIn)")
        if be.has_about_link:
            lines.append("  ✅ About page linked")
        else:
            lines.append("  ⚠️  About page not detected")
        if be.has_contact_info:
            lines.append("  ✅ Contact details in structured data")
        else:
            lines.append("  ⚠️  No contact details in structured data (a visible email or phone number is not read)")
        if be.faq_depth > 0:
            lines.append(f"  ✅ {be.faq_depth} FAQs found")
        if be.has_recent_articles:
            lines.append("  ✅ Articles with dateModified found")

    # CDN Check
    if result.cdn_check and result.cdn_check.checked:
        lines.append("")
        lines.append(_section_header("9. CDN AI CRAWLER ACCESS"))
        if result.cdn_check.any_blocked:
            lines.append(f"  ❌ AI crawlers blocked by CDN/WAF (pattern: {result.cdn_check.block_pattern})")
            for bot_entry in result.cdn_check.bot_results:
                icon = "✅" if not bot_entry["blocked"] and not bot_entry["challenge_detected"] else "❌"
                lines.append(f"  {icon} {bot_entry['bot']}: HTTP {bot_entry['status']}")
        else:
            lines.append("  ✅ All AI crawlers can access the site")

    # JS Rendering
    if result.js_rendering and result.js_rendering.checked:
        lines.append("")
        lines.append(_section_header("10. JS RENDERING CHECK"))
        if result.js_rendering.js_dependent:
            lines.append(f"  ❌ {result.js_rendering.details}")
        else:
            lines.append(f"  ✅ {result.js_rendering.details}")

    # Prompt Injection Detection (#276)
    if result.prompt_injection and result.prompt_injection.checked:
        lines.append("")
        lines.append(_section_header("11. PROMPT INJECTION DETECTION"))
        pi = result.prompt_injection
        severity_icons = {"clean": "✅", "suspicious": "⚠️ ", "critical": "❌"}
        lines.append(
            f"  {severity_icons.get(pi.severity, '?')} Severity: {pi.severity.upper()} ({pi.patterns_found} pattern)"
        )
        if pi.hidden_text_found:
            lines.append(f"  ❌ Hidden text: {pi.hidden_text_count} element(s)")
        if pi.invisible_unicode_found:
            lines.append(f"  ⚠️  Invisible Unicode: {pi.invisible_unicode_count} char(s)")
        if pi.llm_instruction_found:
            lines.append(f"  ❌ LLM instructions: {pi.llm_instruction_count} found")
        if pi.html_comment_injection_found:
            lines.append(f"  ❌ HTML comment injection: {pi.html_comment_injection_count} found")
        if pi.monochrome_text_found:
            lines.append(f"  ⚠️  Monochrome text: {pi.monochrome_text_count} element(s)")
        if pi.microfont_found:
            lines.append(f"  ⚠️  Micro-font: {pi.microfont_count} element(s)")
        if pi.data_attr_injection_found:
            lines.append(f"  ⚠️  Data attribute injection: {pi.data_attr_injection_count} found")
        if pi.aria_hidden_injection_found:
            lines.append(f"  ❌ aria-hidden injection: {pi.aria_hidden_injection_count} found")
        if pi.ugc_surface_found:
            icon = "❌" if pi.ugc_injection_risk else "ℹ️ "
            note = " — injection found here, may be third-party UGC" if pi.ugc_injection_risk else ""
            lines.append(f"  {icon} UGC injection surface: {', '.join(pi.ugc_surface_samples[:3])}{note}")

    # Trust Stack Score (#273)
    if result.trust_stack and result.trust_stack.checked:
        lines.append("")
        lines.append(_section_header("12. TRUST STACK SCORE"))
        lines.append(_NOT_SCORED)
        ts = result.trust_stack
        lines.append(f"  Grade: {ts.grade} ({ts.composite_score}/25) — Trust level: {ts.trust_level}")
        for layer in [ts.technical, ts.identity, ts.social, ts.academic, ts.consistency]:
            bar_filled = layer.score
            bar_empty = 5 - bar_filled
            bar = "█" * bar_filled + "░" * bar_empty
            lines.append(f"  [{bar}] {layer.label}: {layer.score}/5")

    # RAG Chunk Readiness (#353)
    if result.rag_chunk and result.rag_chunk.checked and result.rag_chunk.total_sections > 0:
        lines.append("")
        lines.append(_section_header("13. RAG CHUNK READINESS"))
        lines.append(_NOT_SCORED)
        rc = result.rag_chunk
        lines.append(f"  Sections: {rc.total_sections} ({rc.sections_in_range} in 100-150 word range)")
        lines.append(f"  Avg section words: {rc.avg_section_words}")
        lines.append(f"  Definition opening: {'✅' if rc.has_definition_opening else '❌'}")
        lines.append(f"  Heading boundaries: {rc.heading_as_boundary_ratio:.0%}")
        lines.append(f"  Anchor sentences: {rc.anchor_sentences}")
        lines.append(f"  Chunk readiness: {rc.chunk_readiness_score}/100")

    # Embedding Proximity (#354)
    # Printed even when skipped (#509): the check needs the optional
    # sentence-transformers extra, and silently omitting the section left a hole in
    # the numbering — 13 followed by 15 — which reads as a bug rather than as a
    # missing optional dependency. The reason is already recorded upstream in
    # audit_embedding.py; this only surfaces it.
    ep = getattr(result, "embedding_proximity", None)
    if ep and ep.checked:
        lines.append("")
        lines.append(_section_header("14. EMBEDDING PROXIMITY"))
        lines.append(_NOT_SCORED)
        if ep.skipped_reason:
            lines.append(f"  ⏭️  Skipped: {ep.skipped_reason}")
        else:
            lines.append(f"  Model: {ep.model_name}")
            lines.append(f"  Avg similarity: {ep.avg_similarity:.4f} | Top: {ep.top_similarity:.4f}")
            lines.append(f"  Retrievable chunks: {ep.retrievable_chunks}/{ep.total_chunks}")

    # Content Decay Predictor (#383)
    cd = getattr(result, "content_decay", None)
    if cd and cd.checked and cd.signals:
        lines.append("")
        lines.append(_section_header("15. CONTENT DECAY PREDICTION"))
        lines.append(_NOT_SCORED)
        risk_icon = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(cd.decay_risk, "⚪")
        lines.append(f"  Risk: {risk_icon} {cd.decay_risk.upper()} | Evergreen: {cd.evergreen_score}/100")
        if cd.earliest_decay_days is not None:
            lines.append(f"  Earliest decay: ~{cd.earliest_decay_days} days")
        for sig in cd.signals[:5]:
            lines.append(f"  [{sig.decay_type}] {sig.text[:80]}")

    # Multi-Platform Citation Profile (#228)
    pc = getattr(result, "platform_citation", None)
    if pc and pc.checked and pc.platforms:
        lines.append("")
        lines.append(_section_header("16. PLATFORM CITATION PROFILE"))
        lines.append(_NOT_SCORED)
        for p in pc.platforms:
            lines.append(f"  {p.platform.upper()}: {p.score}/100")
            for s in p.strengths[:3]:
                lines.append(f"    ✅ {s}")
            for r in p.recommendations[:2]:
                lines.append(f"    💡 {r}")

    # Context Window Optimization (#370)
    cw = getattr(result, "context_window", None)
    if cw and cw.checked and cw.total_words > 0:
        lines.append("")
        lines.append(_section_header("17. CONTEXT WINDOW OPTIMIZATION"))
        lines.append(_NOT_SCORED)
        risk_icon = {"high": "🔴", "medium": "🟡", "low": "🟢", "none": "⚪"}.get(cw.truncation_risk, "⚪")
        lines.append(f"  Tokens: ~{cw.total_tokens_estimate} ({cw.total_words} words)")
        lines.append(f"  Front-loading: {cw.front_loaded_ratio:.0%} | Filler: {cw.filler_ratio:.0%}")
        lines.append(f"  Truncation risk: {risk_icon} {cw.truncation_risk}")
        lines.append(f"  Fits: {', '.join(cw.optimal_for) if cw.optimal_for else 'none'}")
        lines.append(f"  Efficiency: {cw.context_efficiency_score}/100")

    # Instruction Following Readiness (#371)
    ir = getattr(result, "instruction_readiness", None)
    if ir and ir.checked and ir.readiness_level != "none":
        lines.append("")
        lines.append(_section_header("18. INSTRUCTION FOLLOWING READINESS"))
        lines.append(_NOT_SCORED)
        lines.append(
            f"  Actions: {ir.labeled_buttons} labeled, {ir.unlabeled_buttons} unlabeled ({ir.action_clarity_score}/100)"
        )
        lines.append(
            f"  Forms: {ir.labeled_inputs}/{ir.total_inputs} labeled, {ir.typed_inputs} typed ({ir.form_readability_score}/100)"
        )
        lines.append(
            f"  Error recovery: aria-live {'✅' if ir.has_aria_live else '❌'} | roles {'✅' if ir.has_error_roles else '❌'}"
        )
        lines.append(f"  Readiness: {ir.readiness_score}/100 ({ir.readiness_level})")

    # Multimodal readiness (informational)
    mm = getattr(result, "multimodal", None)
    if mm and mm.checked and mm.readiness_level != "none":
        lines.append("")
        lines.append(_section_header("19. MULTIMODAL READINESS"))
        lines.append(_NOT_SCORED)
        if mm.total_images:
            lines.append(
                f"  Images: {mm.images_with_alt}/{mm.total_images} with descriptive alt "
                f"({mm.alt_coverage:.0%}) | captions: {mm.caption_count}"
            )
        if mm.has_video:
            lines.append(
                f"  Video: {mm.video_count} found | VideoObject schema: {'✅' if mm.has_video_schema else '❌'} "
                f"| captions/transcript: {'✅' if (mm.has_video_captions or mm.has_transcript) else '❌'}"
            )
        if mm.has_audio:
            lines.append(
                f"  Audio: present | schema: {'✅' if mm.has_audio_schema else '❌'} "
                f"| transcript: {'✅' if mm.has_transcript else '❌'}"
            )
        lines.append(f"  Readiness: {mm.readiness_level}")

    if result.google_ai.checked:
        lines.append("")
        lines.append(_section_header("GOOGLE AI SEARCH"))
        status_icons = {"pass": "✓", "warn": "⚠", "fail": "✗", "manual": "?"}
        for check in result.google_ai.checks:
            icon = status_icons.get(check.status, "?")
            lines.append(f"  {icon} {check.id}: {check.evidence} ({check.points}/{check.max_points})")
        prefs = result.google_ai.ai_preferences
        if prefs.detected:
            state = [f"legacy: {'/'.join(prefs.legacy_directives)}"] if prefs.legacy_directives else []
            state += [
                f"{k}: {v}" for k, v in (("ai-training", prefs.ai_training), ("ai-grounding", prefs.ai_grounding)) if v
            ]
            if prefs.robots_txt_ai_training:
                state.append(f"robots.txt {AI_TRAINING_ROBOTS_GROUP}: {prefs.robots_txt_ai_training}")
            lines.append(f"  ℹ Bing AI preferences (advisory, not scored): {'; '.join(state)}")
            # The notes are in the recommendations (low priority): not repeated here

    # Score
    lines.append("")
    lines.append(_section_header("📊 FINAL GEO SCORE"))
    bar_filled = int(result.score / 5)
    bar_empty = 20 - bar_filled
    bar = "█" * bar_filled + "░" * bar_empty
    lines.append(f"\n  [{bar}] {result.score}/100")

    # Fix #46: band labels
    band_labels = {
        "excellent": "🏆 EXCELLENT — Site is well optimized for AI search engines!",
        "good": "✅ GOOD — Core optimizations in place, fine-tune content and schema",
        "foundation": "⚠️  FOUNDATION — Core elements missing, implement priority fixes",
        "critical": "❌ CRITICAL — Core signals for AI search are missing",
    }
    lines.append(f"\n  {band_labels.get(result.band, result.band)}")
    gate = getattr(result, "access_gate", None)
    if gate is not None and gate.status == "blocked":
        capped = f"; score capped at {result.score} (was {gate.score_before_cap})" if gate.score_before_cap else ""
        lines.append(f"\n  ⛔ ACCESS GATE: BLOCKED{capped}")
        lines.extend(f"     - {reason}" for reason in gate.reasons)
    elif gate is not None and gate.status == "warn":
        lines.append("\n  ⚠️  ACCESS GATE: warnings")
        lines.extend(f"     - {warning}" for warning in gate.warnings)
    # Fix #442: generazione dinamica delle bande da SCORE_BANDS (non hardcoded)
    _band_order = ["critical", "foundation", "good", "excellent"]
    _band_parts = [f"{SCORE_BANDS[b][0]}–{SCORE_BANDS[b][1]} = {b}" for b in _band_order if b in SCORE_BANDS]
    lines.append(f"\n  Score bands: {' | '.join(_band_parts)}")

    # Recommendations
    lines.append("\n  📋 PRIORITY NEXT STEPS:")
    if not result.recommendations:
        lines.append("  🎉 Excellent! All main optimizations are implemented.")
    else:
        for i, action in enumerate(result.recommendations, 1):
            lines.append(f"  {i}. {action}")

    # CLI→platform funnel: the CLI is one-shot, continuity lives in the platform
    lines.append("")
    lines.append("  💡 One-shot audit. The free plan at https://geoready.dev saves your reports and runs")
    lines.append("     one real AI answer check a week; weekly score monitoring starts on Pro.")
    # Per-run web-report link: the user's own URL, pre-filled in the free web
    # audit page. Printed text only — the CLI never opens a browser and never
    # makes a network call for this (no phone-home: the README FAQ promises it).
    lines.append("")
    lines.append("  → Web report for this URL (free, no account):")
    lines.append(f"     https://geoready.dev/report/audit?url={quote(result.url, safe=':/?&=')}")

    # Badge growth loop: only suggest embedding a score worth showing off (gap #501)
    if result.band in ("excellent", "good"):
        lines.append("")
        lines.append(f"  🏅 {result.score}/100 is embed-worthy. Add it to your README:")
        lines.append(
            f"     [![GEO Score](https://geoready.dev/badge?url={quote(result.url, safe='')})]"
            "(https://geoready.dev?utm_source=badge)"
        )

    lines.append("")
    return "\n".join(lines)


def format_batch_audit_json(result: BatchAuditResult) -> str:
    """Formatta BatchAuditResult come JSON."""
    data = {
        "mode": "batch",
        "sitemap_url": result.sitemap_url,
        "timestamp": result.timestamp,
        "discovered_urls": result.discovered_urls,
        "audited_urls": result.audited_urls,
        "successful_urls": result.successful_urls,
        "failed_urls": result.failed_urls,
        "average_score": result.average_score,
        "average_band": result.average_band,
        "band_counts": result.band_counts,
        "average_score_breakdown": result.average_score_breakdown,
        "top_pages": [asdict(page) for page in result.top_pages],
        "worst_pages": [asdict(page) for page in result.worst_pages],
        "pages": [asdict(page) for page in result.pages],
    }
    # gap #6: include truncation warning when present
    if result.truncated_warning:
        data["truncated_warning"] = result.truncated_warning
    return json.dumps(data, indent=2)


def format_batch_audit_text(result: BatchAuditResult) -> str:
    """Formatta BatchAuditResult come report testuale leggibile."""
    lines = []

    lines.append("")
    lines.append("🔍 " * 20)
    lines.append(f"  GEO BATCH AUDIT — {result.sitemap_url}")
    lines.append("  github.com/auriti-labs/geo-optimizer-skill")
    lines.append("🔍 " * 20)
    lines.append("")
    lines.append(
        "   "
        f"URLs discovered: {result.discovered_urls} | "
        f"Audited: {result.audited_urls} | "
        f"Success: {result.successful_urls} | "
        f"Failed: {result.failed_urls}"
    )
    # gap #6: show truncation warning in text output
    if result.truncated_warning:
        lines.append(f"   WARNING: {result.truncated_warning}")
    lines.append(f"   Average score: {result.average_score:.2f}/100 ({result.average_band.upper()})")

    lines.append("")
    lines.append(_section_header("1. CATEGORY AVERAGES"))
    if result.average_score_breakdown:
        page_reference = next(
            (page for page in result.pages if not page.error), result.pages[0] if result.pages else None
        )
        category_labels = {
            "robots": "Robots.txt",
            "llms": "llms.txt",
            "schema": "Schema",
            "meta": "Meta",
            "content": "Content",
            "signals": "Signals",
            "ai_discovery": "AI Discovery",
            "brand_entity": "Brand & Entity",
            "google_ai": "Google AI Search",
        }
        for category, score in result.average_score_breakdown.items():
            label = category_labels.get(category, category.replace("_", " ").title())
            # I BatchAuditPageResult portano il proprio score_max (per versione
            # di rubrica): si legge direttamente dalla pagina di riferimento.
            max_score = page_reference.score_max.get(category, 0) if page_reference else 0
            suffix = f"/{max_score}" if max_score else ""
            lines.append(f"  • {label}: {score:.2f}{suffix}")
    else:
        lines.append("  ⚠️  No successful page audits available")

    lines.append("")
    lines.append(_section_header("2. WORST PAGES"))
    if result.worst_pages:
        for index, page in enumerate(result.worst_pages, start=1):
            lines.append(f"  {index}. {page.url} — {page.score}/100 ({page.band})")
    else:
        lines.append("  ⚠️  No failing pages identified")

    lines.append("")
    lines.append(_section_header("3. TOP PAGES"))
    if result.top_pages:
        for index, page in enumerate(result.top_pages, start=1):
            lines.append(f"  {index}. {page.url} — {page.score}/100 ({page.band})")
    else:
        lines.append("  ⚠️  No successful pages audited")

    if result.failed_urls:
        lines.append("")
        lines.append(_section_header("4. FAILURES"))
        for page in result.pages:
            if page.error:
                lines.append(f"  • {page.url} — {page.error}")

    return "\n".join(lines)


def format_audit_diff_json(result: AuditDiffResult) -> str:
    """Formatta AuditDiffResult come JSON."""
    data = {
        "mode": "diff",
        "before_url": result.before_url,
        "after_url": result.after_url,
        "timestamp": result.timestamp,
        "before_score": result.before_score,
        "after_score": result.after_score,
        "score_delta": result.score_delta,
        "before_band": result.before_band,
        "after_band": result.after_band,
        "before_http_status": result.before_http_status,
        "after_http_status": result.after_http_status,
        "before_error": result.before_error,
        "after_error": result.after_error,
        "before_recommendations_count": result.before_recommendations_count,
        "after_recommendations_count": result.after_recommendations_count,
        "recommendations_delta": result.recommendations_delta,
        "version_mismatch": result.version_mismatch,
        "category_deltas": [asdict(item) for item in result.category_deltas],
        "improved_categories": [asdict(item) for item in result.improved_categories],
        "regressed_categories": [asdict(item) for item in result.regressed_categories],
        "unchanged_categories": [asdict(item) for item in result.unchanged_categories],
    }
    return json.dumps(data, indent=2)


def format_audit_diff_text(result: AuditDiffResult) -> str:
    """Formatta AuditDiffResult come confronto testuale leggibile."""
    lines = []
    score_sign = "+" if result.score_delta > 0 else ""
    rec_sign = "+" if result.recommendations_delta > 0 else ""

    lines.append("")
    lines.append("🔍 " * 20)
    lines.append("  GEO DIFF — A/B COMPARISON")
    lines.append("  github.com/auriti-labs/geo-optimizer-skill")
    lines.append("🔍 " * 20)
    lines.append("")
    lines.append(f"   Before: {result.before_url}")
    lines.append(f"   After:  {result.after_url}")
    if result.version_mismatch:
        lines.append("   ⚠️  scores use different rubric versions")
    lines.append("")
    lines.append(
        "   "
        f"Score: {result.before_score}/100 ({result.before_band.upper()}) → "
        f"{result.after_score}/100 ({result.after_band.upper()}) "
        f"({score_sign}{result.score_delta})"
    )
    lines.append(
        "   "
        f"Recommendations: {result.before_recommendations_count} → "
        f"{result.after_recommendations_count} ({rec_sign}{result.recommendations_delta})"
    )

    lines.append("")
    lines.append(_section_header("1. CATEGORY DELTAS"))
    for item in result.category_deltas:
        sign = "+" if item.delta > 0 else ""
        suffix = f"/{item.max_score}" if item.max_score else ""
        lines.append(f"  • {item.label}: {item.before_score}{suffix} → {item.after_score}{suffix} ({sign}{item.delta})")

    lines.append("")
    lines.append(_section_header("2. IMPROVEMENTS"))
    if result.improved_categories:
        for item in result.improved_categories[:5]:
            lines.append(f"  • {item.label}: +{item.delta}")
    else:
        lines.append("  • No category improved")

    lines.append("")
    lines.append(_section_header("3. REGRESSIONS"))
    if result.regressed_categories:
        for item in result.regressed_categories[:5]:
            lines.append(f"  • {item.label}: {item.delta}")
    else:
        lines.append("  • No regressions detected")

    if result.before_error or result.after_error:
        lines.append("")
        lines.append(_section_header("4. ERRORS"))
        if result.before_error:
            lines.append(f"  • Before audit error: {result.before_error}")
        if result.after_error:
            lines.append(f"  • After audit error: {result.after_error}")

    return "\n".join(lines)


def format_history_json(result: HistoryResult) -> str:
    """Formatta HistoryResult come JSON."""
    return json.dumps(asdict(result), indent=2)


def format_history_text(result: HistoryResult) -> str:
    """Formatta la history GEO come testo leggibile."""
    lines = []
    lines.append("")
    lines.append("🔍 " * 20)
    lines.append("  GEO HISTORY — SCORE TREND")
    lines.append("  github.com/auriti-labs/geo-optimizer-skill")
    lines.append("🔍 " * 20)
    lines.append("")
    lines.append(f"   URL: {result.url}")
    lines.append(f"   Snapshots: {result.total_snapshots} | Retention: {result.retention_days} days")

    if result.latest_score is None:
        lines.append("")
        lines.append("  No saved snapshots found for this URL.")
        return "\n".join(lines)

    delta_text = "n/a" if result.score_delta is None else f"{result.score_delta:+d}"
    lines.append(
        "   "
        f"Latest: {result.latest_score}/100 ({(result.latest_band or 'critical').upper()}) | "
        f"Delta vs previous: {delta_text}"
    )
    lines.append(f"   Best: {result.best_score}/100 | Worst: {result.worst_score}/100")

    lines.append("")
    lines.append(_section_header("1. TREND"))
    for entry in result.entries:
        delta_text = "—" if entry.delta is None else f"{entry.delta:+d}"
        bar = "█" * max(1, min(25, int(round(entry.score / 4))))
        lines.append(f"  {entry.timestamp[:10]}  {entry.score:>3}/100  {entry.band.upper():<10} {delta_text:>4}  {bar}")

    return "\n".join(lines)


def format_tracking_text(audit_result: AuditResult, history_result: HistoryResult) -> str:
    """Formatta il risultato di `geo track` come testo."""
    lines = []
    lines.append("")
    lines.append("🔍 " * 20)
    lines.append("  GEO TRACK — MONITORING SNAPSHOT")
    lines.append("  github.com/auriti-labs/geo-optimizer-skill")
    lines.append("🔍 " * 20)
    lines.append("")
    lines.append(f"   URL: {audit_result.url}")
    lines.append(f"   Current score: {audit_result.score}/100 ({audit_result.band.upper()})")
    if history_result.score_delta is None:
        lines.append("   Baseline snapshot saved.")
    else:
        lines.append(f"   Delta vs previous snapshot: {history_result.score_delta:+d}")
    lines.append(f"   Snapshots stored: {history_result.total_snapshots}")

    if history_result.entries:
        lines.append("")
        lines.append(_section_header("1. RECENT SNAPSHOTS"))
        for entry in history_result.entries[:5]:
            delta_text = "—" if entry.delta is None else f"{entry.delta:+d}"
            lines.append(f"  • {entry.timestamp[:10]} — {entry.score}/100 ({entry.band}) [{delta_text}]")

    return "\n".join(lines)


def format_tracking_json(audit_result: AuditResult, history_result: HistoryResult) -> str:
    """Formatta il risultato di `geo track` come JSON."""
    data = {
        "audit": json.loads(format_audit_json(audit_result)),
        "history": asdict(history_result),
    }
    return json.dumps(data, indent=2)


def format_history_report_html(result: HistoryResult) -> str:
    """Genera un report HTML minimale con il trend storico GEO."""
    rows = []
    for entry in result.entries:
        width = max(4, min(100, entry.score))
        delta = "—" if entry.delta is None else f"{entry.delta:+d}"
        rows.append(
            "<tr>"
            f"<td>{escape(entry.timestamp[:10])}</td>"
            f"<td>{entry.score}/100</td>"
            f"<td>{escape(entry.band.upper())}</td>"
            f"<td>{escape(delta)}</td>"
            "<td><div class='track'><span class='fill' style='width:"
            f"{width}%'></span></div></td>"
            "</tr>"
        )

    latest = (
        "n/a"
        if result.latest_score is None
        else f"{result.latest_score}/100 ({(result.latest_band or 'critical').upper()})"
    )
    delta = "n/a" if result.score_delta is None else f"{result.score_delta:+d}"
    tbody = "".join(rows) if rows else '<tr><td colspan="5">No snapshots available.</td></tr>'

    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>GEO History Report — {escape(result.url)}</title>"
        "<style>"
        "body{font-family:system-ui,sans-serif;background:#f6f7fb;color:#101828;margin:0;padding:32px;}"
        ".wrap{max-width:960px;margin:0 auto;background:#fff;border:1px solid #d0d5dd;border-radius:20px;padding:32px;}"
        "h1{margin:0 0 8px;font-size:2rem;}p{color:#475467;margin:0 0 20px;}"
        ".meta{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:16px;margin:24px 0;}"
        ".card{background:#f8fafc;border:1px solid #e4e7ec;border-radius:16px;padding:16px;}"
        ".label{font-size:.8rem;text-transform:uppercase;letter-spacing:.08em;color:#667085;}"
        ".value{font-size:1.5rem;font-weight:700;margin-top:6px;}"
        "table{width:100%;border-collapse:collapse;margin-top:16px;}th,td{padding:12px 8px;border-bottom:1px solid #eaecf0;text-align:left;}"
        ".track{width:100%;height:10px;background:#e4e7ec;border-radius:999px;overflow:hidden;}"
        ".fill{display:block;height:100%;background:linear-gradient(90deg,#06b6d4,#22c55e);}"
        "</style></head><body><div class='wrap'>"
        "<h1>GEO History Report</h1>"
        f"<p>{escape(result.url)}</p>"
        "<div class='meta'>"
        f"<div class='card'><div class='label'>Latest</div><div class='value'>{escape(latest)}</div></div>"
        f"<div class='card'><div class='label'>Delta</div><div class='value'>{escape(delta)}</div></div>"
        f"<div class='card'><div class='label'>Snapshots</div><div class='value'>{result.total_snapshots}</div></div>"
        f"<div class='card'><div class='label'>Retention</div><div class='value'>{result.retention_days}d</div></div>"
        "</div>"
        "<table><thead><tr><th>Date</th><th>Score</th><th>Band</th><th>Δ</th><th>Trend</th></tr></thead>"
        f"<tbody>{tbody}</tbody>"
        "</table></div></body></html>"
    )


def format_monitor_json(result: MonitorResult) -> str:
    """Formatta MonitorResult come JSON."""
    return json.dumps(asdict(result), indent=2)


def format_monitor_text(result: MonitorResult) -> str:
    """Formatta il monitor passivo della visibilita' AI come testo."""
    lines = []
    lines.append("")
    lines.append("🔍 " * 20)
    lines.append("  GEO MONITOR — PASSIVE AI VISIBILITY")
    lines.append("  github.com/auriti-labs/geo-optimizer-skill")
    lines.append("🔍 " * 20)
    lines.append("")

    if result.error:
        lines.append(f"❌ AUDIT FAILED: {result.error}")
        lines.append("   The site could not be reached — every signal below reflects an")
        lines.append("   empty result, not real visibility data. Do not treat this as real.")
        lines.append("")

    lines.append(f"   Domain: {result.domain}")
    lines.append(f"   Homepage: {result.url}")
    lines.append(f"   Visibility score: {result.visibility_score}/100 ({result.band.upper()}) | Mode: {result.mode}")
    lines.append(
        f"   Latest GEO score: {result.latest_geo_score}/100 ({(result.latest_geo_band or 'critical').upper()})"
    )
    delta_text = "n/a" if result.score_delta is None else f"{result.score_delta:+d}"
    lines.append(f"   Local trend: {delta_text} | Snapshots stored: {result.total_snapshots}")

    lines.append("")
    lines.append(_section_header("1. PASSIVE SIGNALS"))
    for signal in result.signals:
        lines.append(f"  • {signal.label}: {signal.score}/{signal.max_score} [{signal.status.upper()}]")

    lines.append("")
    lines.append(_section_header("2. NEXT ACTIONS"))
    if result.recommendations:
        for item in result.recommendations[:5]:
            lines.append(f"  • {item}")
    else:
        lines.append("  • No immediate action required")

    lines.append("")
    lines.append("  Note: passive mode does not query LLM APIs or verify direct brand mentions in answers.")
    return "\n".join(lines)


def format_snapshot_archive_json(result) -> str:
    """Formatta snapshot singolo o archivio come JSON."""
    return json.dumps(asdict(result), indent=2)


def format_snapshot_saved_text(result: AnswerSnapshot) -> str:
    """Formatta il risultato di salvataggio di uno snapshot."""
    lines = []
    lines.append("")
    lines.append("🔍 " * 20)
    lines.append("  GEO SNAPSHOTS — SAVED ANSWER")
    lines.append("  github.com/auriti-labs/geo-optimizer-skill")
    lines.append("🔍 " * 20)
    lines.append("")
    lines.append(f"   Snapshot ID: {result.snapshot_id}")
    lines.append(f"   Query: {result.query}")
    lines.append(f"   Model: {result.model}" + (f" | Provider: {result.provider}" if result.provider else ""))
    lines.append(f"   Timestamp: {result.recorded_at}")
    lines.append(f"   Citations stored: {len(result.citations)}")
    if result.citations:
        lines.append("")
        lines.append(_section_header("1. CITATIONS"))
        for citation in result.citations[:10]:
            lines.append(f"  • #{citation.position} — {citation.url}")
    return "\n".join(lines)


def format_snapshot_archive_text(result: AnswerSnapshotArchive) -> str:
    """Formatta una query sull'archivio snapshot come testo."""
    lines = []
    lines.append("")
    lines.append("🔍 " * 20)
    lines.append("  GEO SNAPSHOTS — ANSWER ARCHIVE")
    lines.append("  github.com/auriti-labs/geo-optimizer-skill")
    lines.append("🔍 " * 20)
    lines.append("")
    lines.append(f"   Query: {result.query or 'all'}")
    lines.append(f"   Range: {result.date_from or 'beginning'} → {result.date_to or 'now'}")
    lines.append(f"   Snapshots: {result.total_snapshots}")

    if not result.entries:
        lines.append("")
        lines.append("  No saved answer snapshots found for these filters.")
        return "\n".join(lines)

    lines.append("")
    lines.append(_section_header("1. SNAPSHOTS"))
    for entry in result.entries:
        lines.append(
            f"  • #{entry.snapshot_id} — {entry.recorded_at[:19]} | {entry.model} | citations: {len(entry.citations)}"
        )
        lines.append(f"    Query: {entry.query}")
        preview = entry.answer_text.replace("\n", " ").strip()
        if len(preview) > 120:
            preview = preview[:117].rstrip() + "..."
        lines.append(f"    Answer: {preview}")

    return "\n".join(lines)


def format_citation_quality_json(result: CitationQualityReport) -> str:
    """Formatta il report di quality score come JSON."""
    return json.dumps(asdict(result), indent=2)


def format_citation_quality_text(result: CitationQualityReport) -> str:
    """Formatta il report di quality score come testo leggibile."""
    lines = []
    lines.append("")
    lines.append("🔍 " * 20)
    lines.append("  GEO CITATION QUALITY — SNAPSHOT ANALYSIS")
    lines.append("  github.com/auriti-labs/geo-optimizer-skill")
    lines.append("🔍 " * 20)
    lines.append("")
    lines.append(f"   Snapshot ID: {result.snapshot_id}")
    lines.append(f"   Query: {result.query}")
    lines.append(f"   Model: {result.model}" + (f" | Provider: {result.provider}" if result.provider else ""))
    lines.append(f"   Recorded at: {result.recorded_at}")
    if result.target_domain:
        lines.append(f"   Target domain: {result.target_domain}")
    lines.append(f"   Citations analyzed: {result.analyzed_citations}/{result.total_citations}")

    if not result.entries:
        lines.append("")
        lines.append("  No citations matched the selected filters.")
        return "\n".join(lines)

    lines.append("")
    lines.append(_section_header("1. CITATION TIERS"))
    for entry in result.entries:
        cue = f" | cue: {entry.cue}" if entry.cue else ""
        lines.append(
            f"  • #{entry.position} — T{entry.tier} {entry.tier_label.upper()} | "
            f"score {entry.overall_score} | pos {entry.position_score}{cue}"
        )
        lines.append(f"    {entry.url}")
        lines.append(f"    {entry.context_snippet}")

    return "\n".join(lines)


# Sections 12-19 are diagnostics. Readers took a high "Chunk readiness" next to
# the total as part of it, so each one says it is outside the score.
_NOT_SCORED = "  ℹ️  Diagnostic only: not part of the 0-100 GEO score"


def _access_detail(entry: Any) -> str:
    """One indented line under a blocked crawler: who decided and which rule (informational, not scored)."""
    rule = f"{entry.directive}: {entry.pattern}".strip(": ") if entry.pattern else ""
    where = f", line {entry.rule_line}" if entry.rule_line else ""
    group = f"User-agent: {entry.matched_group}" if entry.matched_group else ""
    source = f" [{group}; {rule}{where}]" if group and rule else ""
    return f"     {entry.summary}{source}"


def _section_header(text: str) -> str:
    width = 60
    return f"{'=' * width}\n  {text}\n{'=' * width}"


# Functions _robots_score, _llms_score, _schema_score, _meta_score, _content_score
# are imported from scoring_helpers (fix #77 — removed duplication)
