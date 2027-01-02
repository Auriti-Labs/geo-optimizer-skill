"""
Dataclasses for GEO Optimizer results.

All audit functions return these structures instead of printing.
The CLI layer is responsible for formatting and display.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

# ─── HTTP cache ───────────────────────────────────────────────────────────────


@dataclass
class CachedResponse:
    """Synthetic HTTP response built from the on-disk cache (fix #83).

    Used by run_full_audit() when use_cache=True and the response
    is already in the FileCache, avoiding a new HTTP request.
    """

    status_code: int
    text: str
    content: bytes
    headers: dict[str, str] = field(default_factory=dict)


# ─── Robots.txt ──────────────────────────────────────────────────────────────


@dataclass
class BotAccess:
    """How robots.txt treats one AI crawler, and where that treatment comes from. Informational: no score reads it.

    ``access`` is one of ``allowed``, ``blocked_explicit`` (the group for this crawler refuses it by name),
    ``blocked_wildcard`` (a generic ``User-agent: *`` rule refuses it; it is not named), ``blocked_allowlist`` (other
    agents are named and allowed and a generic rule refuses every crawler not named, this one included),
    ``partial`` (some paths refused, the rest allowed) or ``undetermined`` (``reason`` says why).
    """

    bot: str
    tier: str  # "search", "training", "user" or "other" (see BOT_TIERS)
    access: str
    summary: str = ""  # one English sentence for a client or an agency
    matched_group: str | None = None  # the User-agent record that decided: the crawler's own name or "*"
    via_wildcard: bool = False
    directive: str = ""  # "Disallow" or "Allow": the decisive rule
    pattern: str = ""  # its path pattern
    rule_line: int = 0  # 1-based line of the decisive rule in the fetched robots.txt (0 = not recorded)
    group_line: int = 0  # line of the User-agent that opened the matched record
    paths: list[str] = field(default_factory=list)  # paths the matched record refuses
    named_allowed: list[str] = field(default_factory=list)  # other agents named and allowed (allowlist reading)
    reason: str = ""  # why a reading is undetermined


@dataclass
class RobotsResult:
    found: bool = False
    bots_allowed: list[str] = field(default_factory=list)
    bots_missing: list[str] = field(default_factory=list)
    bots_blocked: list[str] = field(default_factory=list)
    # Partially blocked bots (Disallow: / + specific Allows — #106)
    bots_partial: list[str] = field(default_factory=list)
    citation_bots_ok: bool = False
    # gap #8: Crawl-delay directive value for the wildcard (*) agent, in seconds
    crawl_delay: float | None = None
    # True if citation bots are explicitly allowed (not just via wildcard — #111)
    citation_bots_explicit: bool = False
    sitemaps: list[str] = field(default_factory=list)
    # HTTP status of the robots.txt fetch (0 = no response: timeout, DNS or TLS failure). Rubric v3
    # needs it: a 4xx means "no robots.txt" (crawlers may fetch everything, RFC 9309), a 5xx, a 429
    # or no response means the rules could not be read (crawlers assume a full block).
    status_code: int = 0
    # robots.txt group "__usage_ai-training": "" when absent (allow is the default), else "allow", "partial" or
    # "disallow". Informational only: not part of any score.
    ai_training_group: str = ""
    # Per-crawler access with its provenance (explicit, generic rule, dated allowlist): see BotAccess. Empty when
    # no crawler was judged. Informational only: not part of any score.
    bot_access: list[BotAccess] = field(default_factory=list)


# ─── llms.txt ────────────────────────────────────────────────────────────────


@dataclass
class LlmsTxtResult:
    found: bool = False
    has_h1: bool = False
    has_description: bool = False  # alias for has_blockquote, kept for API backward compatibility
    has_sections: bool = False
    has_links: bool = False
    word_count: int = 0
    has_full: bool = False  # /llms-full.txt present
    # #247: llms.txt Policy Intelligence — content analysis
    sections_count: int = 0
    links_count: int = 0
    # #39: llms.txt v2 validation — full spec conformance
    has_blockquote: bool = False  # > blockquote description present
    has_optional_section: bool = False  # ## Optional section present
    companion_files_hint: bool = False  # link to companion .md files
    validation_warnings: list[str] = field(default_factory=list)  # conformance warnings
    # CDN/WAF blocking: /llms.txt may exist but the auditor's User-Agent was
    # rejected (403/406). A second fetch with a browser-like UA may prove it.
    blocked_by_cdn: bool = False


@dataclass
class LlmsDriftResult:
    """Compares an llms.txt's listed URLs against the site's current sitemap.

    llms.txt is generated once and then trusted by AI agents as a map of the
    site — nothing previously checked whether that map still matches reality.
    `stale_urls` (listed in llms.txt, absent from the current sitemap) is the
    signal that actively hurts citability: an agent following those links
    hits 404s or redirects instead of the content it was told to expect.
    `missing_urls` (in the sitemap, not yet in llms.txt) means llms.txt is
    just behind, not wrong.
    """

    checked: bool = False
    llms_txt_url_count: int = 0
    sitemap_url_count: int = 0
    stale_urls: list[str] = field(default_factory=list)  # in llms.txt, gone from the sitemap
    stale_url_count: int = 0
    missing_urls: list[str] = field(default_factory=list)  # in the sitemap, not yet in llms.txt (sample)
    missing_url_count: int = 0
    error: str | None = None


# ─── Schema JSON-LD ──────────────────────────────────────────────────────────


@dataclass
class SchemaResult:
    found_types: list[str] = field(default_factory=list)
    has_website: bool = False
    has_webapp: bool = False
    has_faq: bool = False
    has_article: bool = False
    has_organization: bool = False
    has_howto: bool = False
    has_person: bool = False
    has_product: bool = False
    raw_schemas: list[dict] = field(default_factory=list)
    any_schema_found: bool = False  # True if ANY valid JSON-LD was found
    has_sameas: bool = False  # sameAs property found
    sameas_urls: list[str] = field(default_factory=list)
    has_date_modified: bool = False  # dateModified in any schema
    # Schema richness (Growth Marshal Feb 2026): schema con 5+ attributi rilevanti
    schema_richness_score: int = 0
    avg_attributes_per_schema: float = 0.0
    # #232: E-commerce GEO Profile — analisi ricchezza Product schema
    ecommerce_signals: dict = field(default_factory=dict)
    # Fix #399: conteggio errori di parsing JSON-LD
    json_parse_errors: int = 0
    # Schema completeness: types found but missing required fields (gap #3)
    schema_missing_fields: dict = field(default_factory=dict)
    incomplete_schema_types: list = field(default_factory=list)
    visible_match: bool = False
    visible_match_strict: bool = False  # rubric v5: every checkable schema, FAQ question and product price is visible
    # v4: the page itself shows question-and-answer content (not only FAQPage markup)
    has_visible_faq: bool = False


# ─── Meta tags ───────────────────────────────────────────────────────────────


@dataclass
class MetaResult:
    has_title: bool = False
    has_description: bool = False
    has_canonical: bool = False
    has_og_title: bool = False
    has_og_description: bool = False
    has_og_image: bool = False
    og_type: str = ""  # content of og:type, lower-cased (v4 page-type signal)
    title_text: str = ""
    description_text: str = ""
    description_length: int = 0
    title_length: int = 0
    canonical_url: str = ""
    # X-Robots-Tag HTTP header (gap #2 — blocks AI indexing even when robots.txt allows)
    x_robots_noindex: bool = False
    x_robots_tag: str = ""
    # noai / noimageai in meta[name="robots"] (gap #7 — blocks AI training data use)
    has_noai: bool = False
    noai_value: str = ""


# ─── Content quality ─────────────────────────────────────────────────────────


@dataclass
class ContentResult:
    has_h1: bool = False
    heading_count: int = 0
    has_numbers: bool = False
    has_links: bool = False
    word_count: int = 0
    h1_text: str = ""
    numbers_count: int = 0
    external_links_count: int = 0
    has_heading_hierarchy: bool = False  # H2+H3 present in correct hierarchy
    has_lists_or_tables: bool = False  # <ul>/<ol>/<table> found
    has_front_loading: bool = False  # key info in the first 30%
    images_alt_ok: bool = False


# ─── Signals tecnici (v4.0) ──────────────────────────────────────────────────


@dataclass
class SignalsResult:
    """Technical signals for AI discoverability."""

    has_lang: bool = False
    lang_value: str = ""
    has_rss: bool = False
    rss_url: str = ""
    has_freshness: bool = False
    freshness_date: str = ""
    freshness_valid: bool = False


# ─── Brand & Entity (v4.3) ────────────────────────────────────────────────────


@dataclass
class BrandEntityResult:
    """Brand and entity identity signals for AI perception."""

    # Entity Coherence (3 points)
    brand_name_consistent: bool = False
    names_found: list[str] = field(default_factory=list)
    primary_name: str | None = None  # best single candidate: schema Organization name, else most-frequent
    schema_desc_matches_meta: bool = False

    # Knowledge Graph Readiness (3 points)
    kg_pillar_count: int = 0
    kg_pillar_urls: list[str] = field(default_factory=list)
    has_wikipedia: bool = False
    has_wikidata: bool = False
    has_linkedin: bool = False
    has_crunchbase: bool = False

    # About/Contact Signals (2 points)
    has_about_link: bool = False
    has_contact_info: bool = False  # Organization with address/telephone/email or Person with jobTitle

    # Geographic Identity (1 point)
    has_geo_schema: bool = False  # address/areaServed/LocalBusiness
    has_hreflang: bool = False
    hreflang_count: int = 0

    # Topic Authority (1 point)
    faq_depth: int = 0  # number of FAQs in the FAQPage schema
    has_recent_articles: bool = False  # Article/BlogPosting with dateModified


# ─── Citability (Princeton GEO Methods) ─────────────────────────────────────


@dataclass
class MethodScore:
    """Score for a single Princeton GEO method."""

    name: str  # "cite_sources"
    label: str  # "Cite Sources"
    detected: bool = False
    score: int = 0
    max_score: int = 10
    # Historical label such as "+27%": unverified, not measured on current engines, not used in scoring.
    impact: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class CitabilityResult:
    """Citability analysis result with the 9 Princeton KDD 2024 methods."""

    methods: list[MethodScore] = field(default_factory=list)
    total_score: int = 0  # 0-100 (normalized sum)
    grade: str = "low"  # low/medium/high/excellent
    top_improvements: list[str] = field(default_factory=list)
    # gap #4.16.3: raw points and the reachable maximum behind total_score, so the
    # normalized value stays auditable instead of being an opaque 0-100 figure.
    raw_score: int = 0
    max_possible: int = 0


# ─── AI Discovery (geo-checklist.dev) ────────────────────────────────────────


@dataclass
class AiDiscoveryResult:
    """Result of checking AI discovery endpoints (.well-known/ai.txt, /ai/*.json)."""

    has_well_known_ai: bool = False
    has_summary: bool = False
    has_faq: bool = False
    has_service: bool = False
    summary_valid: bool = False  # ha i campi richiesti (name + description)
    faq_count: int = 0  # number of FAQs found
    endpoints_found: int = 0  # total count of endpoints found (0-4)
    has_webmcp_declaration: bool = False  # /ai/summary.json declares a "webmcp" block (#535)
    webmcp_declared_tool_count: int = 0  # tool names listed in that declaration, if any
    has_markdown: bool = False


# ─── CDN AI Crawler Check (#225) ─────────────────────────────────────────────


@dataclass
class CdnAiCrawlerResult:
    """Result of checking if CDN blocks AI crawler user-agents.

    Simulates requests as the AI bots that drive citations (GPTBot,
    OAI-SearchBot, PerplexityBot, Claude-SearchBot, Googlebot, Applebot) and
    compares status codes + content-length to a normal browser request.
    """

    checked: bool = False
    browser_status: int = 0
    browser_content_length: int = 0
    bot_results: list[dict] = field(default_factory=list)
    # bot_results: [{"bot": "GPTBot", "status": 200, "content_length": 12345,
    #                "blocked": False, "challenge_detected": False}]
    any_blocked: bool = False
    # Site-level pattern over the 4 AI user agents: "none" (all pass), "targeted"
    # (some blocked, some pass: likely a rule aimed at specific bots), "blanket"
    # (all 4 blocked: likely a default bot-protection mode). "" when not checked.
    block_pattern: str = ""
    cdn_detected: str = ""  # "cloudflare", "akamai", "aws", "" if none
    cdn_headers: dict[str, str] = field(default_factory=dict)
    error: str = ""  # fix #304: error message (unsafe URL, timeout, etc.)


# ─── JS Rendering Check (#226) ──────────────────────────────────────────────


@dataclass
class JsRenderingResult:
    """Result of checking if page content is accessible without JavaScript.

    Analyzes raw HTML (no JS execution) for content indicators:
    word count, heading count, SPA framework detection.
    """

    checked: bool = False
    raw_word_count: int = 0
    raw_heading_count: int = 0
    has_empty_root: bool = False  # <div id="root"></div> or id="app"
    has_noscript_content: bool = False
    framework_detected: str = ""  # "react", "vue", "angular", "next", ""
    js_dependent: bool = False  # True if content likely needs JS
    details: str = ""


# ─── WebMCP Readiness Check (#233) ────────────────────────────────────────────


@dataclass
class MultimodalResult:
    """Multimodal readiness — image/video/audio text scaffolding for multimodal AI engines.

    Informational bonus check: multimodal engines (Gemini, GPT-4o) reach
    non-text content through alt text, captions, schema, and transcripts.
    """

    checked: bool = False
    total_images: int = 0
    images_with_alt: int = 0  # images with informative alt (>= 5 chars)
    alt_coverage: float = 0.0  # 0-1
    caption_count: int = 0  # <figcaption> elements
    has_video: bool = False  # <video> or embedded player iframe
    video_count: int = 0
    has_video_schema: bool = False  # VideoObject/Clip/BroadcastEvent JSON-LD
    has_video_captions: bool = False  # <track kind="captions|subtitles">
    has_audio: bool = False
    has_audio_schema: bool = False  # AudioObject/PodcastEpisode JSON-LD
    has_transcript: bool = False  # transcript keyword or schema property
    readiness_level: str = "none"  # none | missing | basic | good | excellent


@dataclass
class WebMcpResult:
    """Checks whether the site is ready for AI agents via WebMCP and related signals."""

    checked: bool = False

    # WebMCP detection
    has_register_tool: bool = False  # registerTool() on window.toolManager / modelContext
    has_tool_attributes: bool = False  # HTML attributes toolname/tooldescription
    tool_count: int = 0  # number of declared tools
    has_webmcp_declaration: bool = False  # webmcp block in /ai/summary.json (#535) — the
    # detectors above only see raw HTML, so registerTool() calls made by an
    # external bundled JS module (any bundler: Astro, Vite, Next, SvelteKit)
    # are invisible without executing JS. A published discovery document is
    # a partial, zero-extra-fetch substitute credited toward readiness.
    declared_tool_count: int = 0

    # Agent-readiness signals
    has_potential_action: bool = False  # schema potentialAction (SearchAction, etc.)
    potential_actions: list[str] = field(default_factory=list)  # action types found
    has_labeled_forms: bool = False  # forms with accessible label + description
    labeled_forms_count: int = 0
    has_embedded_form_provider: bool = False  # form via known third-party embed
    # (Tally, Typeform, etc.) — same invisible-to-static-crawl limitation as
    # has_webmcp_declaration above: the fields live inside a cross-origin
    # <iframe> a static fetch can't see into. Credited toward
    # has_labeled_forms since these providers build accessible markup into
    # their hosted forms by default.
    has_openapi: bool = False  # link to OpenAPI/Swagger spec

    # Summary
    agent_ready: bool = False  # True if at least 1 WebMCP signal or 2+ agent-readiness signals
    readiness_level: str = "none"  # "none", "basic", "ready", "advanced"


# ─── Prompt Injection Detection (#276) ────────────────────────────────────────


@dataclass
class PromptInjectionResult:
    """Detection of prompt injection patterns in web content (v4.4)."""

    checked: bool = False

    # Cat 1: text hidden via inline CSS
    hidden_text_found: bool = False
    hidden_text_count: int = 0
    hidden_text_samples: list[str] = field(default_factory=list)

    # Cat 2: invisible Unicode characters
    invisible_unicode_found: bool = False
    invisible_unicode_count: int = 0

    # Cat 3: direct LLM instructions
    llm_instruction_found: bool = False
    llm_instruction_count: int = 0
    llm_instruction_samples: list[str] = field(default_factory=list)

    # Cat 4: prompt in HTML comments
    html_comment_injection_found: bool = False
    html_comment_injection_count: int = 0
    html_comment_samples: list[str] = field(default_factory=list)

    # Cat 5: monochrome text (color ≈ background)
    monochrome_text_found: bool = False
    monochrome_text_count: int = 0

    # Cat 6: micro-font injection (font-size < 2px)
    microfont_found: bool = False
    microfont_count: int = 0

    # Cat 7: data attribute injection (data-ai-*, data-prompt-*)
    data_attr_injection_found: bool = False
    data_attr_injection_count: int = 0
    data_attr_samples: list[str] = field(default_factory=list)

    # Cat 8: aria-hidden with instructional content
    aria_hidden_injection_found: bool = False
    aria_hidden_injection_count: int = 0
    aria_hidden_samples: list[str] = field(default_factory=list)

    # UGC injection surface: comment/review/forum regions where a third party
    # (not the site owner) can place content an AI crawler will read. Not an
    # injection by itself — an attack surface to moderate. (Deep-Research Agents
    # Can Be Poisoned via User-Generated Content, arXiv:2605.24245)
    ugc_surface_found: bool = False
    ugc_surface_samples: list[str] = field(default_factory=list)
    ugc_injection_risk: bool = False  # an injection pattern was found AND a UGC region is present

    # Summary
    patterns_found: int = 0  # active categories (0-8)
    severity: str = "clean"  # "clean" | "suspicious" | "critical"
    risk_level: str = "none"  # "none" | "low" | "medium" | "high"


# ─── Negative Signals Detection ───────────────────────────────────────────────


@dataclass
class NegativeSignalsResult:
    """Negative signals that reduce the probability of AI citation."""

    checked: bool = False

    # 1. Excessive CTA density (self-promotional)
    cta_density_high: bool = False
    cta_count: int = 0

    # 2. Popup/interstitial in the DOM
    has_popup_signals: bool = False
    popup_indicators: list[str] = field(default_factory=list)

    # 3. Thin content
    is_thin_content: bool = False  # < 300 words with complex H1

    # 4a. Empty/placeholder links — href="", "#", "javascript:void(0)".
    # Zero HTTP requests: this says nothing about whether link targets resolve.
    empty_links_count: int = 0
    has_empty_links: bool = False

    # 4b. Broken internal links — opt-in (``geo audit --check-links``), emits HTTP
    # requests. ``None`` means "not verified", which is different from zero: only a
    # run with the flag can report an integer here.
    broken_links_count: int | None = None
    has_broken_links: bool | None = None
    broken_link_samples: list[str] = field(default_factory=list)
    links_checked_count: int = 0  # internal links actually fetched
    links_check_truncated: bool = False  # cap reached: more internal links were left unchecked

    # 5. Keyword stuffing
    has_keyword_stuffing: bool = False
    stuffed_word: str = ""
    stuffed_density: float = 0.0

    # 6. Missing author signal
    has_author_signal: bool = False  # Person schema, rel=author, class=author

    # 7. Boilerplate ratio
    boilerplate_ratio: float = 0.0  # 0.0-1.0 (nav+footer+sidebar / total)
    boilerplate_high: bool = False  # ratio > 0.6

    # 8. Mixed signals (promise vs content)
    has_mixed_signals: bool = False
    mixed_signal_detail: str = ""

    # Summary
    signals_found: int = 0  # count of negative signals found
    severity: str = "clean"  # "clean", "low", "medium", "high"


# ─── Trust Stack Score (#273) ─────────────────────────────────────────────────


@dataclass
class TrustLayerScore:
    """Score for a single Trust Stack layer."""

    name: str  # "technical", "identity", "social", "academic", "consistency"
    label: str  # "Technical Trust"
    score: int = 0
    max_score: int = 5
    signals_found: list[str] = field(default_factory=list)
    signals_missing: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


def _make_layer(name: str, label: str) -> TrustLayerScore:
    """Factory to create a TrustLayerScore with clean defaults."""
    return TrustLayerScore(name=name, label=label)


@dataclass
class TrustStackResult:
    """5-layer trust signal aggregation (v4.5, #273). Informational — does not affect GEO score."""

    checked: bool = False
    technical: TrustLayerScore = field(default_factory=lambda: _make_layer("technical", "Technical Trust"))
    identity: TrustLayerScore = field(default_factory=lambda: _make_layer("identity", "Identity Trust"))
    social: TrustLayerScore = field(default_factory=lambda: _make_layer("social", "Social Trust"))
    academic: TrustLayerScore = field(default_factory=lambda: _make_layer("academic", "Academic Trust"))
    consistency: TrustLayerScore = field(default_factory=lambda: _make_layer("consistency", "Consistency Trust"))
    composite_score: int = 0  # 0-25
    grade: str = "F"  # A/B/C/D/F
    trust_level: str = "low"  # "low" | "medium" | "high" | "excellent"


# ─── RAG Chunk Readiness (v4.7) ──────────────────────────────────────────────


@dataclass
class RagChunkResult:
    """RAG chunking readiness analysis (#353)."""

    checked: bool = False
    total_sections: int = 0
    sections_in_range: int = 0
    avg_section_words: float = 0.0
    has_definition_opening: bool = False
    heading_as_boundary_ratio: float = 0.0
    anchor_sentences: int = 0
    chunk_readiness_score: int = 0


# ─── Embedding Proximity (v4.7) ─────────────────────────────────────────────


@dataclass
class EmbeddingProximityResult:
    """Embedding-based RAG retrieval simulation (#354)."""

    checked: bool = False
    skipped_reason: str | None = None
    model_name: str = ""
    query_scores: list[dict[str, Any]] = field(default_factory=list)
    avg_similarity: float = 0.0
    top_similarity: float = 0.0
    retrievable_chunks: int = 0
    total_chunks: int = 0


# ─── Semantic Coherence (v4.7) ───────────────────────────────────────────────


@dataclass
class PageTermExtract:
    """Terminology extracted from a single page for cross-page analysis (#253)."""

    url: str = ""
    title: str = ""
    h1: str = ""
    definitions: list[str] = field(default_factory=list)
    key_terms: list[str] = field(default_factory=list)
    language: str = ""


@dataclass
class CoherenceIssue:
    """A single cross-page coherence problem (#253)."""

    issue_type: str = ""  # conflicting_definition | duplicate_title | mixed_language
    severity: str = "low"  # high | medium | low
    description: str = ""
    pages: list[str] = field(default_factory=list)
    terms: list[str] = field(default_factory=list)


@dataclass
class SemanticCoherenceResult:
    """Aggregated cross-page semantic coherence analysis (#253)."""

    checked: bool = False
    pages_analyzed: int = 0
    issues: list[CoherenceIssue] = field(default_factory=list)
    coherence_score: int = 100
    language_consistency: float = 1.0


# ─── Content Decay Prediction (v4.7) ────────────────────────────────────────


@dataclass
class DecaySignal:
    """A single content decay signal (#383)."""

    decay_type: str = ""  # temporal | statistical | version | event | price
    text: str = ""
    estimated_stale_days: int = 0
    suggestion: str = ""


@dataclass
class ContentDecayResult:
    """Content decay prediction for a page (#383)."""

    checked: bool = False
    signals: list[DecaySignal] = field(default_factory=list)
    earliest_decay_days: int | None = None
    decay_risk: str = "low"  # low | medium | high
    evergreen_score: int = 100


# ─── Server Log Analysis (v4.7) ─────────────────────────────────────────────


@dataclass
class BotStats:
    """Statistics for a single AI bot from server logs (#227)."""

    bot_name: str = ""
    visits: int = 0
    unique_pages: int = 0
    first_seen: str = ""
    last_seen: str = ""
    kind: str = ""  # "user_triggered_agent" for AGENT_FETCHERS (e.g. Google-Agent); empty for the other bots


@dataclass
class CrawledPage:
    """A page crawled by AI bots (#227)."""

    path: str = ""
    total_visits: int = 0
    bots: list[str] = field(default_factory=list)


@dataclass
class BotVerification:
    """What the published address ranges say about the visits that claimed one bot name."""

    bot: str
    hits: int = 0
    verified: int = 0  # source address inside a range the vendor publishes for this bot
    outside_ranges: int = 0  # claims the bot, source address outside every published range (spoofed, or not yet listed)
    no_address: int = 0  # the log line carries no usable address
    ranges_available: bool = False  # False: the vendor publishes no machine-readable ranges, nothing can be said


@dataclass
class IpVerification:
    """Verification of crawler visits against the address ranges the vendors publish. Not a signature check."""

    sources: list[dict] = field(default_factory=list)  # {"file"/"url", "bots", "creation_time", "prefixes"}
    bots: list[BotVerification] = field(default_factory=list)
    verified: int = 0
    outside_ranges: int = 0
    unverifiable: int = 0  # hits of bots with no published ranges, or without an address
    note: str = (
        "Checks the source address of each visit against the ranges the vendor publishes. Outside the ranges means a "
        "spoofed name or an address the vendor has not listed (compare the publication dates above with your log "
        "period). It does not check HTTP message signatures (RFC 9421), which standard access logs do not record, and "
        "it cannot speak for a bot whose vendor publishes no ranges."
    )


@dataclass
class LogAnalysisResult:
    """Server log analysis for AI crawler activity (#227)."""

    checked: bool = False
    log_file: str = ""
    total_lines: int = 0
    ai_requests: int = 0
    date_range_start: str = ""
    date_range_end: str = ""
    bots: list[BotStats] = field(default_factory=list)
    top_pages: list[CrawledPage] = field(default_factory=list)
    verification: IpVerification | None = None  # only when address ranges were given


# ─── Multi-Platform Citation Profile (v4.7) ─────────────────────────────────


@dataclass
class PlatformScore:
    """Readiness score for a specific AI platform (#228)."""

    platform: str = ""
    score: int = 0
    strengths: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)


@dataclass
class PlatformCitationResult:
    """Multi-platform citation readiness profile (#228)."""

    checked: bool = False
    platforms: list[PlatformScore] = field(default_factory=list)


# ─── Brand Sentiment Analysis (v4.7) ────────────────────────────────────────


@dataclass
class BrandSentimentResult:
    """Brand sentiment analysis from LLM responses (#378)."""

    checked: bool = False
    skipped_reason: str | None = None
    brand: str = ""
    overall_score: int = 0  # -100 (negative) to +100 (positive)
    sentiment: str = "unknown"  # positive | neutral | negative | unknown
    positive_phrases: list[str] = field(default_factory=list)
    negative_phrases: list[str] = field(default_factory=list)
    recommendation_strength: str = ""  # strongly_recommended | mentioned | neutral | warned_against
    llm_provider: str = ""
    llm_model: str = ""
    raw_response: str = ""


# ─── Citation Attribution Chain (v4.7) ───────────────────────────────────────


@dataclass
class AttributionSegment:
    """A segment of LLM response matched to source content (#375)."""

    llm_text: str = ""
    source_text: str = ""
    similarity: float = 0.0
    faithfulness: str = ""  # faithful | paraphrased | altered | hallucinated


@dataclass
class CitationAttributionResult:
    """Citation attribution chain analysis (#375)."""

    checked: bool = False
    skipped_reason: str | None = None
    query: str = ""
    segments: list[AttributionSegment] = field(default_factory=list)
    faithfulness_score: float = 0.0  # 0-1
    details_lost: list[str] = field(default_factory=list)
    details_added: list[str] = field(default_factory=list)
    llm_provider: str = ""
    llm_model: str = ""


# ─── Multi-Turn Persistence (v4.7) ──────────────────────────────────────────


@dataclass
class TurnResult:
    """Result of a single conversation turn (#376)."""

    turn: int = 0
    query: str = ""
    brand_mentioned: bool = False
    mention_count: int = 0
    response_snippet: str = ""


@dataclass
class MultiTurnResult:
    """Multi-turn conversation persistence analysis (#376)."""

    checked: bool = False
    skipped_reason: str | None = None
    brand: str = ""
    turns: list[TurnResult] = field(default_factory=list)
    persistence_score: int = 0  # 0-100
    last_mentioned_turn: int = 0
    total_turns: int = 0
    llm_provider: str = ""
    llm_model: str = ""


# ─── Cross-Platform Citation Map (v4.7) ─────────────────────────────────────


@dataclass
class CitationMapEntry:
    """A single entry in the cross-platform citation map (#356)."""

    query: str = ""
    platform: str = ""
    brand_mentioned: bool = False
    sentiment: str = ""  # positive | neutral | negative
    faithfulness: float = 0.0
    snippet: str = ""


@dataclass
class CitationMapResult:
    """Cross-platform citation map aggregation (#356)."""

    checked: bool = False
    skipped_reason: str | None = None
    brand: str = ""
    entries: list[CitationMapEntry] = field(default_factory=list)
    platforms_tested: int = 0
    platforms_citing: int = 0
    overall_visibility: float = 0.0  # 0-1


# ─── Topic Authority (geo authority) ─────────────────────────────────────────


@dataclass
class TopicCluster:
    """A group of pages covering the same topic (entity-based authority)."""

    topic: str = ""
    pages: list[str] = field(default_factory=list)
    pages_count: int = 0
    pillar_url: str = ""  # page whose title/H1 states the topic ("" if missing)
    interlink_ratio: float = 0.0  # share of cluster pages linking to another cluster page


@dataclass
class TopicAuthorityResult:
    """Site-level topical authority analysis (`geo authority`).

    AI engines map entities and multi-page topic coverage, not single pages:
    a brand with several interlinked pages covering a topic from multiple
    angles is more visible than a brand with one strong page.
    """

    checked: bool = False
    skipped_reason: str | None = None
    pages_analyzed: int = 0
    clusters: list[TopicCluster] = field(default_factory=list)
    authority_score: int = 0  # 0-100
    recommendations: list[str] = field(default_factory=list)
    # #512: pages with zero inbound internal links from the other analyzed
    # pages — crawlers relying on link-following (not just the sitemap) may
    # never reach them, and they carry weak entity association either way.
    orphan_pages: list[str] = field(default_factory=list)


# ─── AI Citation Check (geo citations) ───────────────────────────────────────


@dataclass
class CitationCheckEntry:
    """A single query result in the AI citation check (aggregated across runs)."""

    query: str = ""
    platform: str = ""
    model: str = ""
    runs: int = 1  # successful answers collected for this query
    mention_runs: int = 0  # of `runs`, how many answers mentioned the brand
    citation_runs: int = 0  # of `runs`, how many answers cited the domain
    brand_mentioned: bool = False  # brand mentioned in at least one run
    # Verified citation: the domain is among the sources the engine itself returned
    # (provider citations list, or an AI Overview source). Alias of
    # provider_source_cited / ai_overview_source_cited, whichever the platform reports.
    domain_cited: bool = False
    provider_source_cited: bool = False  # LLM path: domain in the provider's structured citations
    url_mentioned: bool = False  # LLM path: a URL of the domain is written in the answer text (not a source)
    organic_result_present: bool = False  # SERP path: domain among the organic results
    ai_overview_source_cited: bool = False  # SERP path: domain among the AI Overview sources
    cited_sources: list[str] = field(default_factory=list)  # union of source URLs across runs
    snippet: str = ""
    error: str | None = None


@dataclass
class CitationCheckResult:
    """Aggregated result of `geo citations` — is the brand/domain cited by AI engines?"""

    checked: bool = False
    skipped_reason: str | None = None
    brand: str = ""
    domain: str = ""
    entries: list[CitationCheckEntry] = field(default_factory=list)
    queries_run: int = 0  # distinct queries that returned at least one answer
    runs_per_query: int = 1  # how many times each query was asked
    total_answers: int = 0  # queries_run x runs_per_query, minus failed calls
    brand_mention_rate: float = 0.0  # 0-1, share of answers mentioning the brand
    domain_citation_rate: float = 0.0  # 0-1, share of answers citing the domain as a verified source
    url_mention_rate: float = 0.0  # 0-1, share of answers writing a URL of the domain in the text (LLM path)
    organic_presence_rate: float = 0.0  # 0-1, share of queries with the domain in organic results (SERP path)
    # Whether the run could observe the sources of each answer:
    #   observed      -> LLM path with at least one valid answer; the two fields below are measured
    #   not_supported -> SERP path (or no check run): sources per answer are not observed
    #   error         -> LLM path where every call failed: nothing was measured
    source_observation_status: str = "not_supported"
    # LLM path: answers that returned no source at all, and their share of the valid answers (failed
    # calls are not counted), so a reader can tell "not cited" from "the engine cited nobody".
    # None when source_observation_status is not "observed": not measured, never a zero.
    answers_without_sources: int | None = None
    no_citation_answer_rate: float | None = None
    brand_mention_rate_ci: tuple[float, float] = (0.0, 0.0)  # 95% Wilson interval
    domain_citation_rate_ci: tuple[float, float] = (0.0, 0.0)  # 95% Wilson interval
    stable: bool = False  # True when the CI does not straddle a verdict boundary (needs runs > 1)
    top_cited_domains: list[tuple[str, int]] = field(default_factory=list)  # (domain, count), own domain excluded
    verdict: str = ""  # strong | cited | mentioned_only | invisible | not_measurable
    surface: str = "api"  # answers come from a provider API, which can differ from the chat interface people use


# ─── Prompt Library (v4.7) ───────────────────────────────────────────────────


@dataclass
class PromptResult:
    """Result of executing a single prompt (#379)."""

    intent: str = ""
    prompt: str = ""
    brand_mentioned: bool = False
    mention_count: int = 0
    sentiment: str = ""
    response_snippet: str = ""


@dataclass
class PromptLibraryResult:
    """Batch prompt execution results (#379)."""

    checked: bool = False
    skipped_reason: str | None = None
    brand: str = ""
    results: list[PromptResult] = field(default_factory=list)
    mention_rate: float = 0.0  # 0-1
    avg_sentiment_score: float = 0.0
    llm_provider: str = ""
    llm_model: str = ""


# ─── Context Window Optimization (v4.9) ─────────────────────────────────────


@dataclass
class ContextWindowResult:
    """Context window utilization analysis (#370). Informational — does not affect GEO score."""

    checked: bool = False
    total_words: int = 0
    total_tokens_estimate: int = 0
    front_loaded_ratio: float = 0.0  # % of key info in first 30% of content
    key_info_tokens: int = 0  # tokens containing key information
    filler_ratio: float = 0.0  # % of tokens that are boilerplate/filler
    optimal_for: list[str] = field(default_factory=list)  # ["rag_chunk", "perplexity", "chatgpt", ...]
    truncation_risk: str = "none"  # none | low | medium | high
    context_efficiency_score: int = 0  # 0-100


# ─── Instruction Following Readiness (v4.9) ─────────────────────────────────


@dataclass
class InstructionReadinessResult:
    """AI agent instruction following readiness (#371). Informational — does not affect GEO score."""

    checked: bool = False
    # Action clarity: CTAs with descriptive text
    labeled_buttons: int = 0
    unlabeled_buttons: int = 0
    action_clarity_score: int = 0  # 0-100
    # Form machine-readability
    total_inputs: int = 0
    labeled_inputs: int = 0
    typed_inputs: int = 0  # inputs with explicit type attribute
    form_readability_score: int = 0  # 0-100
    # Workflow linearity: navigation complexity
    nav_links: int = 0
    stateful_urls: bool = False  # URLs with query params or hash fragments
    # Error recovery: machine-readable error patterns
    has_aria_live: bool = False
    has_error_roles: bool = False  # role="alert" or aria-invalid
    # Summary
    readiness_score: int = 0  # 0-100
    readiness_level: str = "none"  # none | basic | ready | advanced


# ─── AI Search Intent Mapping (v4.10) ─────────────────────────────────────────


@dataclass
class IntentMappingResult:
    """AI search intent mapping analysis (#385). Informational — does not affect GEO score."""

    checked: bool = False
    # Intents detected from page content (informational, navigational, transactional, commercial)
    intents_found: list[str] = field(default_factory=list)
    intents_missing: list[str] = field(default_factory=list)
    # Detailed mapping per category
    intent_details: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Coverage score: 0-100 average across detected intent categories
    score: int = 0
    band: str = "critical"  # excellent | good | foundation | critical
    # How many of the detected intents have supporting schema markup
    ai_ready_count: int = 0
    ai_unready_count: int = 0
    total_intents_found: int = 0
    total_intents_missing: int = 0
    # v4.10: gap analysis + radar + recommendations
    primary_intent: str = ""  # strongest intent category
    gap_summary: str = ""  # human-readable one-liner
    recommendations: list[str] = field(default_factory=list)  # actionable fixes
    radar_data: list[dict[str, Any]] = field(default_factory=list)  # [{axis, value}, ...]
    # Prompt library alignment (#385)
    prompt_library_intents: dict[str, str] = field(default_factory=dict)  # {prompt_category: standard_intent}


# ─── Hallucination Bait Detection (v4.10) ────────────────────────────────────


@dataclass
class HallucinationBaitResult:
    """Hallucination bait pattern detection (#377). Informational — does not affect GEO score."""

    checked: bool = False
    total_baits: int = 0
    severity: str = "clean"  # clean | low | medium | high
    # Per-category counts
    unsourced_stats: int = 0
    absolute_claims: int = 0
    speculative_statements: int = 0
    vague_ranges: int = 0
    ai_generated_signals: int = 0
    self_citations: int = 0
    missing_units: int = 0
    medical_claims: int = 0
    # Samples (max 3 per category)
    unsourced_stats_samples: list[str] = field(default_factory=list)
    absolute_claims_samples: list[str] = field(default_factory=list)
    speculative_samples: list[str] = field(default_factory=list)
    vague_range_samples: list[str] = field(default_factory=list)
    ai_generated_samples: list[str] = field(default_factory=list)
    self_citation_samples: list[str] = field(default_factory=list)
    missing_units_samples: list[str] = field(default_factory=list)
    medical_claim_samples: list[str] = field(default_factory=list)
    # Human-readable detail strings
    details: list[str] = field(default_factory=list)


# ─── Google AI readiness ─────────────────────────────────────────────────────


@dataclass
class ReadinessCheck:
    """Esito di un check Google AI con fonte e livello di evidenza."""

    id: str
    status: str
    points: int
    max_points: int
    evidence: str
    source_url: str
    evidence_level: str = "google-official"


@dataclass
class AiPreferencesAdvisory:
    """Bing AI preferences and legacy noarchive/nocache. Informational only: never scored, not a ReadinessCheck."""

    legacy_directives: list[str] = field(default_factory=list)  # subset of ["noarchive", "nocache"], sorted
    ai_training: str = ""  # most restrictive page-level value found: "", "allow" or "disallow"
    ai_grounding: str = ""  # "", "allow", "disallow" or "disallowextended"
    robots_txt_ai_training: str = ""  # robots.txt group __usage_ai-training: "", "allow", "partial" or "disallow"
    sources: dict[str, list[str]] = field(default_factory=dict)  # item -> where it was read, e.g. "meta bingbot"
    notes: list[str] = field(default_factory=list)  # neutral, human-readable; empty when there is nothing to say

    @property
    def detected(self) -> bool:
        return bool(self.legacy_directives or self.ai_training or self.ai_grounding or self.robots_txt_ai_training)


@dataclass
class GoogleAiReadinessResult:
    """Conformità ai requisiti Google per AI Overviews / AI Mode (rubric v2)."""

    checked: bool = False
    points: int = 0
    max_points: int = 0
    final_url: str = ""
    redirect_hops: int = 0  # redirects followed before the audited page; advisory only, never scored
    checks: list[ReadinessCheck] = field(default_factory=list)
    ai_preferences: AiPreferencesAdvisory = field(default_factory=AiPreferencesAdvisory)  # advisory only, never scored


# ─── Full audit ──────────────────────────────────────────────────────────────


@dataclass
class AccessGate:
    """Whether AI crawlers can read the page at all (rubric v6). ``not_evaluated`` for earlier rubrics."""

    status: str = "not_evaluated"  # not_evaluated | pass | warn | blocked
    reasons: list[str] = field(default_factory=list)  # why it is blocked
    warnings: list[str] = field(default_factory=list)  # restrictions that do not block every crawler
    score_before_cap: int | None = None  # set only when the cap lowered the score


@dataclass
class AuditResult:
    url: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    score: int = 0
    band: str = "critical"
    robots: RobotsResult = field(default_factory=RobotsResult)
    llms: LlmsTxtResult = field(default_factory=LlmsTxtResult)
    schema: SchemaResult = field(default_factory=SchemaResult)
    meta: MetaResult = field(default_factory=MetaResult)
    content: ContentResult = field(default_factory=ContentResult)
    recommendations: list[str] = field(default_factory=list)
    http_status: int = 0
    page_size: int = 0
    # Citability: score 0-100 based on the 9 Princeton KDD 2024 methods
    citability: CitabilityResult = field(default_factory=CitabilityResult)
    # Fix #104: CheckRegistry plugin results (do not affect the base score)
    extra_checks: dict[str, Any] = field(default_factory=dict)
    # v4.0: technical signals (lang, RSS, freshness)
    signals: SignalsResult = field(default_factory=SignalsResult)
    # v4.1: AI discovery endpoints (geo-checklist.dev)
    ai_discovery: AiDiscoveryResult = field(default_factory=AiDiscoveryResult)
    # v4.0: score breakdown per category
    score_breakdown: dict[str, int] = field(default_factory=dict)
    # v4.0: connection error message (None = success)
    error: str | None = None
    # v4.2: CDN AI Crawler check (#225)
    cdn_check: CdnAiCrawlerResult = field(default_factory=CdnAiCrawlerResult)
    # One entry per blocked bot, merging robots.txt and the HTTP check:
    # [{"bot": "GPTBot", "mechanism": "robots_txt" | "http" | "both"}]
    bot_blocks: list[dict[str, str]] = field(default_factory=list)
    # v4.2: JS Rendering check (#226)
    js_rendering: JsRenderingResult = field(default_factory=JsRenderingResult)
    # v4.3: Brand & Entity signals
    brand_entity: BrandEntityResult = field(default_factory=BrandEntityResult)
    # v4.3: WebMCP Readiness check (#233)
    webmcp: WebMcpResult = field(default_factory=WebMcpResult)
    # Multimodal readiness — image/video/audio scaffolding (informational)
    multimodal: MultimodalResult = field(default_factory=MultimodalResult)
    # v4.3: Negative Signals detection
    negative_signals: NegativeSignalsResult = field(default_factory=NegativeSignalsResult)
    # v4.4: Prompt Injection Pattern Detection (#276)
    prompt_injection: PromptInjectionResult = field(default_factory=PromptInjectionResult)
    # v4.5: Trust Stack Score — informational, does not affect GEO score (#273)
    trust_stack: TrustStackResult = field(default_factory=TrustStackResult)
    # v4.7: audit wall-clock duration in milliseconds (#290)
    audit_duration_ms: int | None = None
    # v4.7: RAG chunk readiness (#353)
    rag_chunk: RagChunkResult = field(default_factory=RagChunkResult)
    # v4.7: Embedding proximity score (#354)
    embedding_proximity: EmbeddingProximityResult = field(default_factory=EmbeddingProximityResult)
    # v4.7: Content decay prediction (#383)
    content_decay: ContentDecayResult = field(default_factory=ContentDecayResult)
    # v4.7: Multi-platform citation profile (#228)
    platform_citation: PlatformCitationResult = field(default_factory=PlatformCitationResult)
    # v4.7: Brand sentiment analysis (#378) — opt-in, requires LLM API key
    brand_sentiment: BrandSentimentResult = field(default_factory=BrandSentimentResult)
    # v4.9: Context window optimization (#370)
    context_window: ContextWindowResult = field(default_factory=ContextWindowResult)
    # v4.9: Instruction following readiness (#371)
    instruction_readiness: InstructionReadinessResult = field(default_factory=InstructionReadinessResult)
    # v4.10: AI Search Intent Mapping (#385)
    intent_mapping: IntentMappingResult = field(default_factory=IntentMappingResult)
    # v4.10: Hallucination Bait Detection (#377)
    hallucination_bait: HallucinationBaitResult = field(default_factory=HallucinationBaitResult)
    # v4.19: Google AI readiness + rubric versionata
    google_ai: GoogleAiReadinessResult = field(default_factory=GoogleAiReadinessResult)
    score_version: int = 1
    access_gate: AccessGate = field(default_factory=AccessGate)  # rubric v6; "not_evaluated" before
    score_max: dict[str, int] = field(default_factory=dict)
    # Same strings as ``recommendations``, grouped by the category that produced them.
    # Keys are the ``score_breakdown`` categories of the active rubric plus the non-scored
    # "blockers" (RECOMMENDATION_BLOCKERS_CATEGORY) and "other" (RECOMMENDATION_OTHER_CATEGORY);
    # only non-empty groups are present. Each string of
    # ``recommendations`` appears in exactly one group, in the same relative order.
    # Empty dict = category unknown (results built by older code or restored from a
    # cache written before this field existed).
    recommendations_by_category: dict[str, list[str]] = field(default_factory=dict)


# ─── Batch audit ─────────────────────────────────────────────────────────────


@dataclass
class BatchAuditPageResult:
    """Sintesi di un audit pagina all'interno di un audit batch da sitemap."""

    url: str
    score: int = 0
    band: str = "critical"
    http_status: int = 0
    error: str | None = None
    score_breakdown: dict[str, int] = field(default_factory=dict)
    recommendations_count: int = 0
    score_version: int = 1
    score_max: dict[str, int] = field(default_factory=dict)


@dataclass
class BatchAuditResult:
    """Risultato aggregato di un audit batch eseguito su una sitemap."""

    sitemap_url: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    discovered_urls: int = 0
    audited_urls: int = 0
    successful_urls: int = 0
    failed_urls: int = 0
    average_score: float = 0.0
    average_band: str = "critical"
    band_counts: dict[str, int] = field(default_factory=dict)
    average_score_breakdown: dict[str, float] = field(default_factory=dict)
    pages: list[BatchAuditPageResult] = field(default_factory=list)
    top_pages: list[BatchAuditPageResult] = field(default_factory=list)
    worst_pages: list[BatchAuditPageResult] = field(default_factory=list)
    # gap #6: warning when sitemap has more URLs than max_urls cap
    truncated_warning: str = ""


# ─── Audit diff ──────────────────────────────────────────────────────────────


@dataclass
class CategoryDelta:
    """Delta di punteggio per una singola categoria GEO tra due audit."""

    category: str
    label: str
    before_score: int = 0
    after_score: int = 0
    delta: int = 0
    max_score: int = 0


@dataclass
class AuditDiffResult:
    """Confronto A/B tra due audit GEO della stessa o di due diverse pagine."""

    before_url: str
    after_url: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    before_score: int = 0
    after_score: int = 0
    score_delta: int = 0
    before_band: str = "critical"
    after_band: str = "critical"
    before_http_status: int = 0
    after_http_status: int = 0
    before_error: str | None = None
    after_error: str | None = None
    before_recommendations_count: int = 0
    after_recommendations_count: int = 0
    recommendations_delta: int = 0
    category_deltas: list[CategoryDelta] = field(default_factory=list)
    improved_categories: list[CategoryDelta] = field(default_factory=list)
    regressed_categories: list[CategoryDelta] = field(default_factory=list)
    unchanged_categories: list[CategoryDelta] = field(default_factory=list)
    version_mismatch: bool = False


# ─── Gap analysis ────────────────────────────────────────────────────────────


@dataclass
class GapAction:
    """Azione consigliata per colmare un gap GEO rispetto a un competitor."""

    category: str
    title: str
    rationale: str
    impact_points: int = 0
    priority: str = "medium"
    command: str = ""


@dataclass
class GapAnalysisResult:
    """Gap analysis interpretativa tra due siti GEO."""

    weaker_url: str
    stronger_url: str
    weaker_score: int = 0
    stronger_score: int = 0
    score_gap: int = 0
    weaker_band: str = "critical"
    stronger_band: str = "critical"
    category_deltas: list[CategoryDelta] = field(default_factory=list)
    action_plan: list[GapAction] = field(default_factory=list)
    strengths: list[CategoryDelta] = field(default_factory=list)


# ─── Factual accuracy ────────────────────────────────────────────────────────


@dataclass
class FactualAccuracyResult:
    """Audit euristico di claims, fonti e incoerenze fattuali."""

    checked: bool = False
    claims_found: int = 0
    claims_sourced: int = 0
    claims_unsourced: int = 0
    unsourced_claims: list[str] = field(default_factory=list)
    unverifiable_claims: list[str] = field(default_factory=list)
    inconsistencies: list[str] = field(default_factory=list)
    broken_source_links: list[str] = field(default_factory=list)
    source_links_checked: int = 0
    severity: str = "clean"


# ─── Passive monitor ────────────────────────────────────────────────────────


@dataclass
class MonitorSignal:
    """Segnale sintetico per il monitoraggio passivo della visibilita' AI."""

    key: str
    label: str
    score: int = 0
    max_score: int = 0
    status: str = "missing"
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class MonitorResult:
    """Snapshot di visibilita' AI in modalita' passiva per un dominio."""

    domain: str
    url: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    mode: str = "passive"
    direct_mentions_checked: bool = False
    visibility_score: int = 0
    band: str = "low"
    total_snapshots: int = 0
    score_delta: int | None = None
    latest_geo_score: int | None = None
    latest_geo_band: str | None = None
    signals: list[MonitorSignal] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    # None on a successful audit; the underlying AuditResult.error when the
    # site was unreachable — every signal/score above is then computed from
    # a default-empty audit, not a real "no visibility" result.
    error: str | None = None


# ─── Answer snapshots ───────────────────────────────────────────────────────


@dataclass
class AnswerCitation:
    """Citazione estratta o registrata per uno snapshot di risposta AI."""

    url: str
    position: int = 0
    domain: str = ""


@dataclass
class AnswerSnapshot:
    """Snapshot completo di una risposta AI archiviata localmente."""

    snapshot_id: int = 0
    query: str = ""
    prompt: str = ""
    model: str = ""
    provider: str = ""
    answer_text: str = ""
    recorded_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    citations: list[AnswerCitation] = field(default_factory=list)


@dataclass
class AnswerSnapshotArchive:
    """Risultato query sull'archivio locale di snapshot AI."""

    query: str = ""
    date_from: str | None = None
    date_to: str | None = None
    total_snapshots: int = 0
    entries: list[AnswerSnapshot] = field(default_factory=list)


# ─── Citation quality ───────────────────────────────────────────────────────


@dataclass
class CitationQualityResult:
    """Valutazione qualitativa di una singola citazione dentro una risposta AI."""

    url: str
    domain: str = ""
    position: int = 0
    tier: int = 5
    tier_label: str = "mentioned"
    cue: str = ""
    position_score: int = 0
    overall_score: int = 0
    context_snippet: str = ""


@dataclass
class CitationQualityReport:
    """Analisi qualitativa delle citazioni per uno snapshot archiviato."""

    snapshot_id: int = 0
    query: str = ""
    model: str = ""
    provider: str = ""
    recorded_at: str = ""
    target_domain: str = ""
    total_citations: int = 0
    analyzed_citations: int = 0
    entries: list[CitationQualityResult] = field(default_factory=list)


# ─── History / tracking ─────────────────────────────────────────────────────


@dataclass
class HistoryEntry:
    """Snapshot storico di un audit GEO salvato localmente."""

    url: str
    timestamp: str
    score: int = 0
    band: str = "critical"
    http_status: int = 0
    recommendations_count: int = 0
    score_breakdown: dict[str, int] = field(default_factory=dict)
    delta: int | None = None
    score_version: int = 1


@dataclass
class HistoryResult:
    """Serie temporale degli audit GEO salvati per una URL."""

    url: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    retention_days: int = 0
    total_snapshots: int = 0
    latest_score: int | None = None
    latest_band: str | None = None
    previous_score: int | None = None
    score_delta: int | None = None
    regression_detected: bool = False
    best_score: int | None = None
    worst_score: int | None = None
    entries: list[HistoryEntry] = field(default_factory=list)


# ─── Schema analysis ─────────────────────────────────────────────────────────


@dataclass
class SchemaAnalysis:
    found_schemas: list[dict] = field(default_factory=list)
    found_types: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    extracted_faqs: list[dict[str, str]] = field(default_factory=list)
    duplicates: dict[str, int] = field(default_factory=dict)
    has_head: bool = False
    total_scripts: int = 0


# ─── llms.txt generation ─────────────────────────────────────────────────────


@dataclass
class SitemapUrl:
    url: str
    lastmod: str | None = None
    priority: float = 0.5
    title: str | None = None
    # gap #11: changefreq from sitemap XML (always/daily/weekly/monthly/yearly/never)
    changefreq: str | None = None


# ─── Fix plan ───────────────────────────────────────────────────────────────


@dataclass
class FixItem:
    """Single fix generated by geo fix."""

    category: str  # "robots", "llms", "schema", "meta"
    description: str  # "Adds 5 missing AI bots to robots.txt"
    content: str  # Generated content (file text or HTML tag)
    file_name: str  # "robots.txt", "llms.txt", "schema-website.json"
    action: str  # "create", "append", "snippet"


@dataclass
class FixPlan:
    """Complete fix plan generated by geo fix."""

    url: str
    score_before: int = 0
    score_estimated_after: int = 0
    fixes: list[FixItem] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


# ─── Agent Access ─────────────────────────────────────────────────────────────


@dataclass
class AgentAccessResult:
    """Unified result for agent access audit (geo access command).

    Aggregates robots, CDN, JS rendering, noai meta, and AI discovery checks
    into a single actionable result.
    Status values: 'accessible' | 'partial' | 'blocked' | 'unknown'
    """

    url: str = ""
    overall_status: str = "unknown"
    robots_allows_citation_bots: bool = False
    robots_blocks: list[str] = field(default_factory=list)
    cdn_challenge_detected: bool = False
    js_required: bool = False
    noai_meta_present: bool = False
    x_robots_noai: bool = False
    x_robots_noindex: bool = False
    ai_discovery_score: int = 0
    # #512: Time-to-first-byte in ms and raw HTML weight in bytes — access-layer
    # signals a non-rendering AI crawler is sensitive to (slow/heavy pages get
    # less crawl depth and frequency; 0 means not measured, e.g. fetch failed).
    ttfb_ms: float = 0.0
    page_weight_bytes: int = 0
    blocking_issues: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    passing: list[str] = field(default_factory=list)


# ─── Semantic Drift ───────────────────────────────────────────────────────────


@dataclass
class SemanticDriftDelta:
    """Delta between two GEO audit snapshots for drift detection.

    Severity values: 'critical' | 'warning' | 'info' | 'none'
    """

    entity_changed: bool = False
    entity_before: str | None = None
    entity_after: str | None = None
    schema_types_removed: list[str] = field(default_factory=list)
    score_delta: int = 0
    category_deltas: dict[str, int] = field(default_factory=dict)
    topic_changed: bool = False
    canonical_changed: bool = False
    crawlable_before: bool = True
    crawlable_after: bool = True
    blocking_issues_hint: str = ""
    severity: str = "none"
    detected_at: str = ""


# ─── AI Perception ───────────────────────────────────────────────────────────


@dataclass
class PerceptionSnapshot:
    """Deterministic AI perception extraction from an AuditResult.

    Represents what an AI/retrieval system would likely extract from the page.
    Always includes a disclaimer: this is simulated, not real AI output.

    mode values: 'deterministic' | 'llm'
    """

    url: str = ""
    mode: str = "deterministic"
    brand_name: str | None = None
    brand_entity_type: str | None = None
    main_topic: str | None = None
    detected_services: list[str] = field(default_factory=list)
    detected_audience: str | None = None
    evidence_snippets: list[dict] = field(default_factory=list)
    supported_claims: list[str] = field(default_factory=list)
    unsupported_claims: list[str] = field(default_factory=list)
    citation_worthy_facts: list[str] = field(default_factory=list)
    ambiguities: list[str] = field(default_factory=list)
    missing_authority_signals: list[str] = field(default_factory=list)
    ai_readable_summary: str | None = None
    schema_types_present: list[str] = field(default_factory=list)
    trust_score: float | None = None
    trust_max: float | None = None  # trust_score is on this scale, not 0-100 (#perception)
    trust_grade: str | None = None
    citability_grade: str | None = None
    disclaimer: str = "Simulated AI perception based on deterministic analysis. Not a real AI system output."


@dataclass
class AlignItem:
    """Alignment of one prompt with the page."""

    prompt: str
    score: float = 0.0  # 0.0 to 1.0: share of the prompt's terms found in the best surface, weighted by surface
    status: str = "uncovered"  # covered | partial | uncovered
    surface: str = ""  # title | h1 | meta_description | heading | passage; "" when nothing matched
    matched_terms: list[str] = field(default_factory=list)
    missing_terms: list[str] = field(default_factory=list)
    best_text: str = ""  # the heading or passage that matched best, truncated


@dataclass
class AlignResult:
    """Deterministic prompt-to-content alignment of one page. A lexical measure, not what an AI system answers."""

    url: str = ""
    error: str | None = None
    prompts: int = 0
    covered: int = 0
    partial: int = 0
    uncovered: int = 0
    mean_score: float = 0.0
    items: list[AlignItem] = field(default_factory=list)
    skipped_prompts: int = 0  # empty, too long, duplicate or over the cap
    disclaimer: str = (
        "Lexical match between your prompts and the page text (term coverage by surface). "
        "It is not what any AI system would answer, and it uses no language model. English plurals are matched; "
        "other languages match on exact words; text inside images, scripts and navigation is not read."
    )


@dataclass
class LintFinding:
    """One sentence worth a second look."""

    rule: str  # unsourced_statistic | unsupported_authority | duplicate_block | keyword_list | caveat_omitted
    family: str  # authority_laundering | relevance_flooding | caveat_omission
    excerpt: str = ""
    why: str = ""


@dataclass
class LintResult:
    """Epistemic lint of one page: heuristics, with false positives. A finding is a question, not a verdict."""

    url: str = ""
    error: str | None = None
    blocks_checked: int = 0
    findings: list[LintFinding] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)  # per rule, before the cap on listed findings
    truncated: bool = False
    disclaimer: str = (
        "Pattern checks on the page text (English and Italian), not a fact-check. A statistic, a badge or an absolute "
        "promise may be fine when the evidence sits elsewhere on the page or behind a link this check does not follow."
    )


@dataclass
class FanoutFamily:
    """One family of sub-intents and how well the page covers it."""

    family: str
    status: str = "uncovered"  # covered | partial | uncovered, from the mean score of the family's queries
    mean_score: float = 0.0
    items: list[AlignItem] = field(default_factory=list)


@dataclass
class FanoutResult:
    """Sub-intent coverage of one page for one seed topic. Fixed templates, lexical match; not what an engine issues."""

    url: str = ""
    error: str | None = None
    seed: str = ""
    families: list[FanoutFamily] = field(default_factory=list)
    covered: int = 0
    partial: int = 0
    uncovered: int = 0
    disclaimer: str = (
        "The sub-intents are a fixed checklist of common commercial follow-ups, not the searches any engine really "
        "issues, and coverage is a lexical match on the page text. Use it to find gaps, not to predict answers."
    )


# ─── geo fidelity ────────────────────────────────────────────────────────────


@dataclass
class FidelityClaim:
    """One sentence of an AI answer and the cited page that carries most of its words."""

    claim: str
    status: str = "unsupported"  # supported | partial | unsupported (lexical, see FidelityResult.disclaimer)
    score: float = 0.0  # 0.0 to 1.0, as in AlignItem
    best_source: str = ""  # URL of the page with the best match, "" when nothing matched
    missing_terms: list[str] = field(default_factory=list)  # claim terms found on none of the cited pages
    missing_numbers: list[str] = field(default_factory=list)  # figures of the claim absent from the best page


@dataclass
class FidelityResult:
    """Lexical check of an AI answer against the pages it cites. It does not establish that a claim is true."""

    error: str | None = None
    sources: list[str] = field(default_factory=list)  # pages that were read
    unreachable_sources: list[str] = field(default_factory=list)
    claims: list[FidelityClaim] = field(default_factory=list)
    supported: int = 0
    partial: int = 0
    unsupported: int = 0
    support_rate: float = 0.0  # supported / claims
    skipped_sentences: int = 0  # too short, or over the cap
    disclaimer: str = (
        "Lexical check: the share of each sentence's words (and figures) found on the pages the answer cites. "
        "It uses no language model and does not decide whether a claim is true or whether a page endorses it. "
        "A sentence can share every word with a page and still contradict it; a paraphrase can share few."
    )
