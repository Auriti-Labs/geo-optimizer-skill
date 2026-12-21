"""
Centralized configuration for GEO Optimizer.

All shared constants (bots, schemas, scoring weights, patterns) live here
so that core modules, CLI, and tests can import from a single source.
"""

from __future__ import annotations

import os
from pathlib import Path

# ─── HTTP ────────────────────────────────────────────────────────────────────

USER_AGENT = "GEO-Optimizer/2.0 (https://github.com/auriti-labs/geo-optimizer-skill)"

HEADERS = {"User-Agent": USER_AGENT}

# Real desktop browser UA, used only to recover a resource that the CDN/WAF
# blocks for the auditor's User-Agent (e.g. llms.txt behind a bot wall). It is
# an honest, well-formed browser fingerprint — not a spoofed bot signature — and
# is deliberately a separate, explicit constant so it is never applied as the
# default fetch UA (#528 override stays independent).
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# Process-wide User-Agent override for the generic fetch layer (#528). Resolved
# once at CLI startup from --user-agent / GEO_USER_AGENT and read by
# utils/http.py, utils/http_async.py and llms_generator.py via get_headers().
# Deliberately does NOT affect AI_BOTS / CITATION_BOTS-based checks (e.g. the
# CDN AI-crawler probe, #225): those send a specific bot identity on purpose,
# and overriding it would defeat the test.
_user_agent_override: str | None = None


def set_user_agent_override(user_agent: str | None) -> None:
    """Set (or clear, with None) the process-wide User-Agent override."""
    global _user_agent_override
    _user_agent_override = user_agent.strip() if user_agent and user_agent.strip() else None


def resolve_user_agent_override(cli_value: str | None) -> str | None:
    """Resolve a User-Agent override from a CLI flag or the GEO_USER_AGENT env var.

    The CLI flag takes precedence. Returns None if neither is set, meaning the
    default USER_AGENT applies.
    """
    if cli_value and cli_value.strip():
        return cli_value.strip()
    env_value = os.environ.get("GEO_USER_AGENT", "").strip()
    return env_value or None


def get_headers() -> dict:
    """Return the current fetch headers, honoring any active User-Agent override."""
    if _user_agent_override:
        return {"User-Agent": _user_agent_override}
    return dict(HEADERS)


# HTTP response size limit: 10 MB (prevents DoS from huge responses) — fix #91
MAX_RESPONSE_SIZE: int = 10 * 1024 * 1024

# Maximum number of sub-sitemaps to process in a sitemap index — fix #90
MAX_SUB_SITEMAPS: int = 10

# Total URL limit extracted from all sitemaps — fix #124 (sitemap bomb)
MAX_TOTAL_URLS: int = 10_000

# ─── JSON contract ───────────────────────────────────────────────────────────

# Version of the audit JSON contract (docs/json-contract.md). One value for both the web API
# (`POST|GET /api/audit`) and `geo audit --format json`: bump it only for a breaking change,
# additive keys keep the current version.
JSON_SCHEMA_VERSION: int = 1

# ─── Local history / tracking ────────────────────────────────────────────────

# Performance budget: warn if a single-page audit exceeds this threshold (#290)
AUDIT_TIMEOUT_SECONDS: int = 10
# `geo access` warns above this raw initial-HTML weight (#512). The warning
# splits it into inline <script>/<style> and the rest, because framework pages
# often cross it with little page copy (Neurounit, Habr).
HTML_WEIGHT_WARN_BYTES: int = 200_000

# Hard per-URL deadline in sitemap/batch mode (#556). Distinct from the budget above:
# that one only logs a warning, this one kills an audit that is genuinely hung.
# A healthy page can take 15-20s (8 fetches + CDN bot probes), so 10s failed every URL.
BATCH_URL_TIMEOUT_SECONDS: int = 60

# Fasi reali di run_full_audit / run_full_audit_async, notificate via on_step (progresso CLI)
AUDIT_STEPS: tuple[str, ...] = (
    "Fetching page, robots.txt, llms.txt and AI files",
    "Analyzing schema, meta tags and content",
    "Checking CDN access for AI bots",
    "Running trust, brand and extra checks",
)

GEO_OPTIMIZER_HOME = Path.home() / ".geo-optimizer"
TRACKING_DB_PATH = GEO_OPTIMIZER_HOME / "tracking.db"
SNAPSHOTS_DB_PATH = GEO_OPTIMIZER_HOME / "snapshots.db"
DEFAULT_HISTORY_RETENTION_DAYS = 90
DEFAULT_HISTORY_LIMIT = 12
DEFAULT_SNAPSHOT_LIMIT = 20

# ─── Passive AI visibility monitoring ────────────────────────────────────────

MONITOR_SCORING = {
    "citation_bot_access": 20,
    "user_fetch_access": 10,
    "llms_readiness": 15,
    "ai_discovery_readiness": 15,
    "entity_strength": 15,
    "trust_strength": 15,
    "momentum": 10,
}

MONITOR_BANDS = {
    "strong": (80, 100),
    "visible": (60, 79),
    "emerging": (35, 59),
    "low": (0, 34),
}


# ─── AI bots — 3-tier classification (training/search/user) ──────────────────
#
# Training: crawl to train models (less critical for direct visibility)
# Search:   cite the site in AI responses (highest priority for GEO)
# User:     on-demand fetch when a user asks about a specific URL

AI_BOTS = {
    # ── OpenAI ──────────────────────────────────────────────────────────────
    "GPTBot": "OpenAI (ChatGPT training)",
    "OAI-SearchBot": "OpenAI (ChatGPT search citations)",
    "ChatGPT-User": "OpenAI (ChatGPT on-demand fetch)",
    # ── Anthropic ───────────────────────────────────────────────────────────
    # anthropic-ai/claude-web removed (#512): not listed in Anthropic's current
    # published crawler docs (support.claude.com), which name exactly these three.
    "ClaudeBot": "Anthropic (Claude training)",
    "Claude-SearchBot": "Anthropic (Claude search citations)",
    "Claude-User": "Anthropic (Claude on-demand fetch)",
    # ── Perplexity ──────────────────────────────────────────────────────────
    "PerplexityBot": "Perplexity AI (index builder)",
    "Perplexity-User": "Perplexity (citation fetch on-demand)",
    # ── Google ──────────────────────────────────────────────────────────────
    # Googlebot (#512): the same crawler that feeds Search also feeds AI
    # Overviews — Google's own docs state Google-Extended is a robots.txt
    # token layered on Googlebot's data, not a separate fetching agent, and
    # controls only Gemini/Vertex training, not AI Overviews eligibility.
    "Googlebot": "Google (Search + AI Overviews)",
    "Google-Extended": "Google (Gemini/Vertex training opt-out — not a crawler)",
    "Google-CloudVertexBot": "Google (Vertex AI)",
    # ── Microsoft ───────────────────────────────────────────────────────────
    "Bingbot": "Microsoft (Bing/Copilot search)",
    # ── Apple ───────────────────────────────────────────────────────────────
    "Applebot-Extended": "Apple (AI training)",
    # ── Other ───────────────────────────────────────────────────────────────
    "cohere-ai": "Cohere (language models)",
    "DuckAssistBot": "DuckDuckGo AI",
    "Bytespider": "ByteDance/TikTok AI",
    "meta-externalagent": "Meta AI (Facebook/Instagram AI)",
    # ── Meta (expanded) ─────────────────────────────────────────────────────
    "Meta-ExternalFetcher": "Meta (content fetch on-demand)",
    "facebookexternalhit": "Meta (social preview + AI)",
    # ── Amazon ──────────────────────────────────────────────────────────────
    "Amazonbot": "Amazon (Alexa/search AI)",
    # ── Allen Institute ─────────────────────────────────────────────────────
    "AI2Bot": "Allen Institute (AI research)",
    "AI2Bot-Dolma": "Allen Institute (Dolma dataset)",
    # ── xAI ────────────────────────────────────────────────────────────────
    "xAI-Bot": "xAI (Grok search citations)",
    # ── Apple (general) ────────────────────────────────────────────────────
    "Applebot": "Apple (general web crawl + Siri AI)",
    # ── Huawei ─────────────────────────────────────────────────────────────
    "PetalBot": "Huawei (PetalSearch AI, EU/Asia)",
    # ── You.com ─────────────────────────────────────────────────────────────
    "YouBot": "You.com AI search",
    # ── Common Crawl ────────────────────────────────────────────────────────
    "CCBot": "Common Crawl (used by many AI labs)",
}

# 3-tier classification — bots grouped by function
BOT_TIERS = {
    "training": {
        "GPTBot",
        "ClaudeBot",
        "Google-Extended",
        "Google-CloudVertexBot",
        "Applebot-Extended",
        "cohere-ai",
        "Bytespider",
        "meta-externalagent",
        "PetalBot",
        "AI2Bot",
        "AI2Bot-Dolma",
        "CCBot",
    },
    "search": {
        "OAI-SearchBot",
        "Claude-SearchBot",
        "PerplexityBot",
        "Googlebot",
        "Applebot",
        "Bingbot",
        "DuckAssistBot",
        "YouBot",
        "Amazonbot",
        "xAI-Bot",
    },
    "user": {
        "ChatGPT-User",
        "Claude-User",
        "Perplexity-User",
        "Meta-ExternalFetcher",
        "facebookexternalhit",
    },
}

# Critical citation bots (search-tier bots that actually drive AI citations —
# #512: matches the "AI search crawlers" set, not the training-only crawlers
# that happen to share a vendor. ClaudeBot is training-only per Anthropic's
# current docs, so it is excluded here even though it is Anthropic's bot).
CITATION_BOTS = {"OAI-SearchBot", "Claude-SearchBot", "PerplexityBot", "Googlebot", "Applebot"}

# User-triggered agent fetchers: fetch a page on behalf of a person through an AI agent. Google documents
# (user-triggered fetchers, checked 2026-12-16) that Google-Agent acts for AI agents hosted on Google
# infrastructure, that fetchers started by a user generally ignore robots.txt, and its user agent can be
# forged. They are therefore recognised in server logs (`geo logs`) only: NOT in AI_BOTS, so they are not
# graded against robots.txt, never reach CITATION_BOTS or the robots score, and `geo fix` writes no rule for them.
AGENT_FETCHERS = {
    "Google-Agent": "Google (user-triggered fetcher for AI agents hosted on Google infrastructure)",
}
# Value of BotStats.kind for the bots above
AGENT_FETCHER_KIND = "user_triggered_agent"
# Said wherever such a fetcher is reported
AGENT_FETCHER_ROBOTS_NOTE = (
    "Google documents that user-triggered fetchers generally ignore robots.txt, and the user agent can be "
    "forged: a robots.txt rule is not a control for this traffic."
)

# Human-readable bot labels for user-facing recommendation messages
ROBOTS_KEY_BOTS_DISPLAY: str = "GPTBot, ClaudeBot, PerplexityBot"
CITATION_BOTS_DISPLAY: str = "OAI-SearchBot, Claude-SearchBot, PerplexityBot, Googlebot, Applebot"

# ─── Brand normalization ──────────────────────────────────────────────────────

# Legal suffixes stripped from brand names before comparison (#397).
# Only removed when they appear at the END of the name (after stripping punctuation/spaces).
# Lowercase, matched against the lowercased trailing token(s).
BRAND_LEGAL_SUFFIXES: frozenset = frozenset(
    {
        "inc",
        "inc.",
        "incorporated",
        "ltd",
        "ltd.",
        "limited",
        "llc",
        "l.l.c.",
        "corp",
        "corp.",
        "corporation",
        "gmbh",
        "g.m.b.h.",
        "s.r.l.",
        "srl",
        "s.p.a.",
        "spa",
        "s.a.",
        "sa",
        "ag",
        "co",
        "co.",
        "plc",
        "pty",
        "pty.",
        "bv",
        "b.v.",
        "nv",
        "n.v.",
    }
)

# ─── Schema types ────────────────────────────────────────────────────────────

# All schema.org Article subtypes that count as Article for GEO scoring
# Includes direct subclasses per schema.org hierarchy (#392)
ARTICLE_TYPES: frozenset[str] = frozenset(
    {
        "Article",
        "BlogPosting",
        "NewsArticle",
        "TechArticle",
        "ScholarlyArticle",
    }
)

# schema.org Organization subtypes that count as Organization for GEO scoring
# (entity/trust signals, contact-info validation). Same fix shape as
# ARTICLE_TYPES/#392: a node typed "LocalBusiness" (or one of its own common
# subtypes) IS an Organization per schema.org's hierarchy, but was previously
# only matched by the literal string "Organization" — which most real-world
# small-business sites never use directly, since LocalBusiness and its
# subtypes are schema.org's own recommended, more specific types for exactly
# that audience.
ORGANIZATION_TYPES: frozenset[str] = frozenset(
    {
        "Organization",
        # Direct schema.org subtypes of Organization
        "LocalBusiness",
        "Corporation",
        "EducationalOrganization",
        "GovernmentOrganization",
        "MedicalOrganization",
        "NGO",
        "NewsMediaOrganization",
        "OnlineBusiness",
        "PerformingGroup",
        "SportsOrganization",
        # Common LocalBusiness subtypes used directly as @type
        "Store",
        "Restaurant",
        "FoodEstablishment",
        "ProfessionalService",
        "HomeAndConstructionBusiness",
        "AutomotiveBusiness",
        "MedicalBusiness",
        "Dentist",
        "Attorney",
        "LegalService",
        "FinancialService",
        "RealEstateAgent",
        "LodgingBusiness",
        "Hotel",
        "HealthAndBeautyBusiness",
        "EntertainmentBusiness",
        "GovernmentOffice",
        "Library",
        # Trades, clinics and shops that local-business sites declare directly as @type.
        # Without them a site typed only "RoofingContractor" lost its contact and geo signals.
        "GeneralContractor",
        "RoofingContractor",
        "Plumber",
        "Electrician",
        "HVACBusiness",
        "Locksmith",
        "MovingCompany",
        "HousePainter",
        "AccountingService",
        "InsuranceAgency",
        "TravelAgency",
        "Physician",
        "MedicalClinic",
        "VeterinaryCare",
        "BeautySalon",
        "HairSalon",
        "DaySpa",
        "HealthClub",
        "CafeOrCoffeeShop",
        "Bakery",
        "AutoRepair",
        "AutoDealer",
        "OnlineStore",
        "ClothingStore",
        "School",
        "CollegeOrUniversity",
    }
)

VALUABLE_SCHEMAS = [
    "WebSite",
    "WebApplication",
    "FAQPage",
    "Article",
    "BlogPosting",
    "NewsArticle",
    "TechArticle",
    "ScholarlyArticle",
    "HowTo",
    "Recipe",
    "Product",
    "Organization",
    "Person",
    "BreadcrumbList",
]

# Required fields for each schema.org type (keys are lowercase)
SCHEMA_ORG_REQUIRED = {
    "website": ["@context", "@type", "url", "name"],
    "webpage": ["@context", "@type", "url", "name"],
    "organization": ["@context", "@type", "name", "url"],
    "person": ["@context", "@type", "name"],
    "faqpage": ["@context", "@type", "mainEntity"],
    "article": ["@context", "@type", "headline", "author"],
    "breadcrumblist": ["@context", "@type", "itemListElement"],
    "product": ["@context", "@type", "name", "description"],
    "localbusiness": ["@context", "@type", "name", "address"],
    "webapplication": ["@context", "@type", "name", "url"],
}

SCHEMA_TEMPLATES = {
    "website": {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": "{{name}}",
        "url": "{{url}}",
        "description": "{{description}}",
        "potentialAction": {
            "@type": "SearchAction",
            "target": {
                "@type": "EntryPoint",
                "urlTemplate": "{{url}}/search?q={search_term_string}",
            },
            "query-input": "required name=search_term_string",
        },
    },
    "webapp": {
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": "{{name}}",
        "url": "{{url}}",
        "description": "{{description}}",
        "applicationCategory": "UtilityApplication",
        "operatingSystem": "Web",
        "browserRequirements": "Requires JavaScript",
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
        "author": {"@type": "Organization", "name": "{{author}}"},
    },
    "faq": {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [],
    },
    "article": {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": "{{title}}",
        "description": "{{description}}",
        "url": "{{url}}",
        # image field required for Google Rich Results (#112)
        "image": "{{image_url}}",
        "datePublished": "{{date_published}}",
        "dateModified": "{{date_modified}}",
        "author": {"@type": "Person", "name": "{{author}}"},
        "publisher": {
            "@type": "Organization",
            "name": "{{publisher}}",
            "logo": {"@type": "ImageObject", "url": "{{logo_url}}"},
        },
    },
    "organization": {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "{{name}}",
        "url": "{{url}}",
        "description": "{{description}}",
        # logo must be ImageObject, not URL string (#113)
        "logo": {"@type": "ImageObject", "url": "{{logo_url}}"},
        # sameAs is the most important signal for brand_kg_readiness (3pt — #398)
        # Placeholders use authoritative domains from SAMEAS_AUTHORITATIVE_DOMAINS
        "sameAs": [
            "https://www.linkedin.com/company/YOUR_COMPANY",
            "https://github.com/YOUR_ORG",
            "https://twitter.com/YOUR_HANDLE",
        ],
    },
    "breadcrumb": {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [{"@type": "ListItem", "position": 1, "name": "Home", "item": "{{url}}"}],
    },
    # HowTo, Review and Product close the detect->generate gap: audit_schema.py already
    # scores has_howto/has_product, and Review/AggregateRating is one of the more
    # citation-relevant types per GEO research, but `geo schema --type` had no template
    # for any of the three — a user told "you're missing HowTo schema" had no way to ask
    # the tool that told them so to generate it.
    "howto": {
        "@context": "https://schema.org",
        "@type": "HowTo",
        "name": "{{title}}",
        "description": "{{description}}",
        "image": "{{image_url}}",
        "totalTime": "{{total_time}}",
        "step": [
            {"@type": "HowToStep", "name": "{{step_1_name}}", "text": "{{step_1_text}}"},
        ],
    },
    "review": {
        "@context": "https://schema.org",
        "@type": "Review",
        "itemReviewed": {"@type": "Thing", "name": "{{name}}"},
        # ratingValue/bestRating as strings: schema.org accepts Number or Text, and a
        # template placeholder is text until the user fills it in — matches how every
        # other numeric-looking field in this file's templates is handled.
        "reviewRating": {"@type": "Rating", "ratingValue": "{{rating_value}}", "bestRating": "5"},
        "author": {"@type": "Person", "name": "{{author}}"},
        "reviewBody": "{{review_body}}",
    },
    "product": {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": "{{name}}",
        "description": "{{description}}",
        "image": "{{image_url}}",
        "brand": {"@type": "Brand", "name": "{{author}}"},
        "offers": {
            "@type": "Offer",
            "price": "{{price}}",
            "priceCurrency": "USD",
            "availability": "https://schema.org/InStock",
        },
    },
}

# ─── llms.txt patterns ──────────────────────────────────────────────────────

CATEGORY_PATTERNS = [
    (r"/blog/", "Blog & Articles"),
    (r"/article/", "Articles"),
    (r"/articles/", "Articles"),
    (r"/post/", "Posts"),
    (r"/news/", "News"),
    (r"/finance/", "Finance Tools"),
    (r"/health/", "Health & Wellness"),
    (r"/math/", "Math"),
    (r"/calcul", "Calculators"),
    (r"/tool/", "Tools"),
    (r"/tools/", "Tools"),
    (r"/app/", "Applications"),
    (r"/docs?/", "Documentation"),
    (r"/guide/", "Guides"),
    (r"/tutorial/", "Tutorials"),
    (r"/tutorials/", "Tutorials"),
    # Patterns with slash to avoid false positives (#117)
    # /product → /production-process, /service → /service-terms
    (r"/products/", "Products"),
    (r"/product/", "Products"),
    (r"/services/", "Services"),
    (r"/service/", "Services"),
    # New categories (#118)
    (r"/faq/", "FAQ"),
    (r"/faqs/", "FAQ"),
    (r"/pricing/", "Pricing"),
    (r"/price/", "Pricing"),
    (r"/portfolio/", "Portfolio"),
    (r"/case-stud", "Case Studies"),
    (r"/support/", "Support"),
    (r"/help/", "Support"),
    (r"/team/", "Team"),
    (r"/about-us(?:/|$)", "About"),
    (r"/about(?:/|$)", "About"),
    (r"/careers/", "Careers"),
    (r"/jobs/", "Careers"),
    (r"/contact", "Contact"),
    (r"/privacy", "Privacy & Legal"),
    (r"/terms", "Terms"),
]

SKIP_PATTERNS = [
    r"/wp-",
    r"/admin",
    r"/login",
    r"/logout",
    r"/register",
    r"/cart",
    r"/checkout",
    r"/account",
    r"/user/",
    r"\.(xml|json|rss|atom|pdf|jpg|png|css|js)$",
    r"/tag/",
    r"/category/\w+/page/",
    r"/page/\d+",
    # Additional skip patterns (#118)
    r"/feed/",
    r"/author/",
    r"/amp/",
    r"/api/",
    r"/wp-json/",
]

# llms.txt section ordering
SECTION_PRIORITY_ORDER = [
    "Tools",
    "Calculators",
    "Finance Tools",
    "Health & Wellness",
    "Math",
    "Applications",
    "Main Pages",
    "Documentation",
    "Guides",
    "Tutorials",
    "Blog & Articles",
    "Articles",
    "Posts",
    "News",
    "Products",
    "Services",
    "FAQ",
    "Pricing",
    "Portfolio",
    "Case Studies",
    "Support",
    "Team",
    "Careers",
    "About",
    "Contact",
    "Other",
    "Privacy & Legal",
    "Terms",
]

OPTIONAL_CATEGORIES = {"Privacy & Legal", "Terms", "Contact", "Other"}

# ─── Scoring weights ─────────────────────────────────────────────────────────

SCORING = {
    # robots.txt — 18 points (was 20)
    "robots_found": 5,
    "robots_citation_ok": 13,  # was 15
    # robots_some_allowed: removed from dict, now in ROBOTS_PARTIAL_SCORE (fix #332)
    # llms.txt — 18 points (was 20) — graduated quality + blockquote v2
    "llms_found": 5,  # was 6 — 1 point moved to llms_blockquote (#39)
    "llms_h1": 2,  # was 3
    "llms_blockquote": 1,  # #39: blockquote description present
    "llms_sections": 2,  # was 4
    "llms_links": 2,  # was 3
    "llms_depth": 2,  # NEW: word_count >= 1000
    "llms_depth_high": 2,  # NEW: word_count >= 5000
    "llms_full": 2,  # NEW: has llms-full.txt
    # Schema JSON-LD — 16 points (was 25) — any valid type + sameAs + richness
    "schema_any_valid": 2,  # any valid JSON-LD schema found (was 5, reduced for richness)
    "schema_richness": 3,  # NEW: schema with 5+ relevant attributes (Growth Marshal 2026)
    "schema_faq": 3,  # was 5 — reduced, migrated to brand_topic_authority
    "schema_article": 3,  # was 4
    "schema_organization": 3,  # was 3
    "schema_website": 2,  # was 3
    "schema_sameas": 0,  # was 3, migrated to brand KG — kept at 0 for backward compat
    # Meta tags — 14 points
    "meta_title": 5,
    "meta_description": 2,
    "meta_canonical": 3,
    "meta_og": 4,
    # Content quality — 12 points (was 15) — structure checks
    "content_h1": 2,  # was 3
    "content_numbers": 1,  # was 2
    "content_links": 1,  # was 2
    "content_word_count": 2,  # was 4
    "content_heading_hierarchy": 2,  # NEW: has H2 + H3 in correct hierarchy
    "content_lists_or_tables": 2,  # NEW: has <ul>/<ol>/<table>
    "content_front_loading": 2,  # NEW: key info in the first 30% of content
    # Signals — 6 points (NEW category)
    "signals_lang": 3,  # NEW: <html lang="...">
    "signals_rss": 2,  # was 3
    "signals_freshness": 1,  # was 2
    # AI Discovery — 6 points (geo-checklist.dev standard)
    "ai_discovery_well_known": 2,  # /.well-known/ai.txt present
    "ai_discovery_summary": 2,  # /ai/summary.json valid
    "ai_discovery_faq": 1,  # /ai/faq.json present
    "ai_discovery_service": 1,  # /ai/service.json present
    # Brand & Entity — 10 points (NEW category v4.3)
    "brand_entity_coherence": 3,  # name consistent across H1/title/og:title/schema
    "brand_kg_readiness": 3,  # sameAs pointing to Wikipedia/Wikidata/LinkedIn/Crunchbase
    "brand_about_contact": 2,  # /about link + Organization with address/telephone
    "brand_geo_identity": 1,  # hreflang + schema geo (address, areaServed)
    "brand_topic_authority": 1,  # FAQ depth + Article with dateModified
}

# Partial robots.txt score: wildcard Allow without explicit permission to citation bots
# Separate from the SCORING dict because it is an alternative (not additive) to robots_citation_ok (fix #332)
ROBOTS_PARTIAL_SCORE = 10

# Max points per scoring category — must stay in sync with the SCORING weights
# above. Used to rank recommendations by recoverable points (gap #5).
CATEGORY_MAX = {
    "robots": 18,
    "llms": 18,
    "schema": 16,
    "meta": 14,
    "content": 12,
    "brand_entity": 10,
    "signals": 6,
    "ai_discovery": 6,
}

# Rubric v2 (v4.19) — riallineata alla documentazione Google AI. v1 resta sopra, intatta,
# per lo storico e per --score-version 1. Stesse chiavi di v1 dove il segnale è lo stesso.
SCORING_V2 = {
    "robots_found": 3,
    "robots_citation_ok": 11,
    # llms.txt: ignorato da Google Search, utile ad altri agenti → 6 punti
    "llms_found": 3,
    "llms_h1": 0,
    "llms_blockquote": 0,
    "llms_sections": 1,
    "llms_links": 1,
    "llms_depth": 0,
    "llms_depth_high": 0,
    "llms_full": 1,
    "schema_any_valid": 2,
    "schema_richness": 2,
    "schema_faq": 2,
    "schema_article": 2,
    "schema_organization": 3,
    "schema_website": 1,
    "schema_sameas": 0,
    "schema_visible_match": 2,
    "meta_title": 5,
    "meta_description": 2,
    "meta_canonical": 0,
    "meta_og": 4,
    "content_h1": 2,
    "content_numbers": 1,
    "content_links": 1,
    "content_word_count": 1,
    "content_heading_hierarchy": 3,
    "content_lists_or_tables": 2,
    "content_front_loading": 2,
    "content_images_alt": 2,
    "signals_lang": 3,
    "signals_rss": 1,
    "signals_freshness": 2,
    "ai_discovery_well_known": 1,
    "ai_discovery_summary": 1,
    "ai_discovery_faq": 0,
    "ai_discovery_service": 0,
    "ai_discovery_markdown": 1,
    "brand_entity_coherence": 3,
    "brand_kg_readiness": 4,
    "brand_about_contact": 3,
    "brand_geo_identity": 1,
    "brand_topic_authority": 1,
}
ROBOTS_PARTIAL_SCORE_V2 = 8
CATEGORY_MAX_V2 = {
    "google_ai": 20,
    "robots": 14,
    "schema": 14,
    "content": 14,
    "brand_entity": 12,
    "meta": 11,
    "llms": 6,
    "signals": 6,
    "ai_discovery": 3,
}
# Non-scored keys of ``AuditResult.recommendations_by_category`` (besides the scored categories).
# "blockers": issues that stop AI crawlers from reading or trusting the page and that are not
# part of a scored category: the CDN/WAF block, content that needs JavaScript to render, the
# critical prompt-injection patterns and the critical UGC injection risk.
RECOMMENDATION_BLOCKERS_CATEGORY = "blockers"
# "other": everything else without a scored category: the non-critical UGC advisory, negative
# signals, WebMCP, multimodal, and the error-path messages of an audit that could not analyse
# the page.
RECOMMENDATION_OTHER_CATEGORY = "other"

# Rubric v3 (opt-in with --score-version 3; v2 was the default until 4.26.0). Only the robots category
# changes: it scores access, not the presence of a file. A missing robots.txt (the protocol
# lets crawlers fetch everything) and a wildcard Allow are worth the same as an explicit
# permission, so the category is full unless AI bots are actually restricted. A file that
# allows only some bots keeps a partial score; a file that allows none scores 0 (v2 gave 3
# points just for the file existing). Every other weight is v2's.
SCORING_V3 = {
    **SCORING_V2,
    "robots_found": 0,
    "robots_citation_ok": 14,
    "robots_absent_ok": 14,  # no robots.txt: nothing restricts the crawlers
    "robots_wildcard_full": 1,  # wildcard-only permission counts as full, not partial
}
ROBOTS_PARTIAL_SCORE_V3 = 11
CATEGORY_MAX_V3 = dict(CATEGORY_MAX_V2)

# Rubric v4 (opt-in with --score-version 4; v2 was the default until 4.26.0): v3's robots rules plus
# schema points that apply only where they make sense. FAQPage counts only on a page that
# shows questions and answers, Article only on a page that is an article (Article markup,
# or og:type article). The points of a feature that does not apply leave the denominator and
# the category is rescaled to its 14 points, so a homepage is not asked to add FAQ or
# Article markup it has no content for.
SCORING_V4 = {**SCORING_V3, "schema_applicability": 1}
CATEGORY_MAX_V4 = dict(CATEGORY_MAX_V2)

# Rubric v5 (the default since 4.27.0; v2 until 4.26.0): v4 plus two checks that follow the page
# instead of the site. The robots check judges every bot on the audited page (longest match, RFC 9309
# wildcards `*` and `$`), not on the root alone. The schema visibility point is given only when every
# checkable schema is visible: names and headlines, each FAQPage question, each product price.
SCORING_V5 = {**SCORING_V4, "schema_visible_strict": 1}
CATEGORY_MAX_V5 = dict(CATEGORY_MAX_V2)

# Rubric v6 (opt-in with --score-version 6; the default is v5): v5's weights, plus an access gate. A page that AI
# crawlers cannot read does not earn a Good or Excellent band however well its markup is written: when the gate
# is BLOCKED the score is capped at ACCESS_GATE_SCORE_CAP, the top of the Foundation band. The gate reads signals
# the audit already has; it adds no request.
SCORING_V6 = dict(SCORING_V5)
CATEGORY_MAX_V6 = dict(CATEGORY_MAX_V2)
ACCESS_GATE_SCORE_CAP: int = 67

SCORING_BY_VERSION = {1: SCORING, 2: SCORING_V2, 3: SCORING_V3, 4: SCORING_V4, 5: SCORING_V5, 6: SCORING_V6}
CATEGORY_MAX_BY_VERSION = {
    1: CATEGORY_MAX,
    2: CATEGORY_MAX_V2,
    3: CATEGORY_MAX_V3,
    4: CATEGORY_MAX_V4,
    5: CATEGORY_MAX_V5,
    6: CATEGORY_MAX_V6,
}
ROBOTS_PARTIAL_BY_VERSION = {
    1: ROBOTS_PARTIAL_SCORE,
    2: ROBOTS_PARTIAL_SCORE_V2,
    3: ROBOTS_PARTIAL_SCORE_V3,
    4: ROBOTS_PARTIAL_SCORE_V3,
    5: ROBOTS_PARTIAL_SCORE_V3,
    6: ROBOTS_PARTIAL_SCORE_V3,
}
DEFAULT_SCORE_VERSION = 5

# ─── Google AI readiness (rubric v2) ─────────────────────────────────────────
# Informational check (0 points, #714): an Article author that is a Person with a name and a sameAs profile URL.
GOOGLE_AI_AUTHOR_ENTITY_ID = "G-AUTHOR-ENTITY"
GOOGLE_AI_AUTHOR_ENTITY_LABEL = "An author entity with a profile link is present"
# Fonti ufficiali per ogni check G-*: mostrate in report, SARIF helpUri e skill.
GOOGLE_DOC_URLS = {
    "G-INDEX": "https://developers.google.com/search/docs/essentials/technical",
    "G-SNIPPET": "https://developers.google.com/search/docs/crawling-indexing/robots-meta-tag",
    "G-CANONICAL": "https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls",
    "G-DATES": "https://developers.google.com/search/docs/appearance/publication-dates",
    "G-BYLINE": "https://developers.google.com/search/docs/fundamentals/creating-helpful-content",
    GOOGLE_AI_AUTHOR_ENTITY_ID: "https://developers.google.com/search/docs/appearance/structured-data/article",
    "G-LINKS": "https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics",
    "G-VIEWPORT": "https://developers.google.com/search/docs/appearance/page-experience",
    "G-SITEMAP": "https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap",
    "G-SD-VISIBLE": "https://developers.google.com/search/docs/appearance/structured-data/sd-policies",
    "G-GENAI-CONTROL": "https://developers.google.com/search/docs/fundamentals/ai-optimization-guide",
}
# Punti per check nella categoria google_ai (somma 20). G-SD-VISIBLE pesa in schema.
GOOGLE_AI_POINTS = {
    "G-INDEX": 5,
    "G-SNIPPET": 5,
    "G-CANONICAL": 3,
    "G-DATES": 2,
    "G-BYLINE": 2,
    GOOGLE_AI_AUTHOR_ENTITY_ID: 0,
    "G-LINKS": 1,
    "G-VIEWPORT": 1,
    "G-SITEMAP": 1,
    "G-GENAI-CONTROL": 0,
}
GOOGLE_AI_SNIPPET_MIN = 50  # max-snippet sotto questa soglia = estratto inutilizzabile
DATA_NOSNIPPET_FAIL_RATIO = 0.5
DATA_NOSNIPPET_WARN_RATIO = 0.1

# Bing AI preferences advisory. Informational only: never scored, never a ReadinessCheck.
# Source: Bing Webmaster blog, 2026-10-30, and the official "New AI Preferences" FAQ. Microsoft introduces page-level
# `ai-training` / `ai-grounding` preferences (meta Bingbot or X-Robots-Tag "Bingbot: ...") and a robots.txt group
# for training, and replaces NoArchive/NoCache for those two uses. Allow is the default. There is no sitewide
# grounding rule in robots.txt. The stop date below is the published one; the wording of the notes claims nothing more.
BING_AI_PREFERENCES_SOURCE = "Bing Webmaster blog 2026-10-30"
BING_LEGACY_CONTROLS_STOP_DATE = "2027-03-01"  # NoArchive/NoCache no longer read for training/grounding after this

LEGACY_CACHE_DIRECTIVES = ("noarchive", "nocache")  # legacy Bing controls
LEGACY_CACHE_META_NAMES = ("robots", "bingbot")  # meta name= values Bing reads for them (the generic name or "bingbot")
LEGACY_CACHE_HEADER_BOTS = ("bingbot",)  # "ua: directive" X-Robots-Tag prefixes read for them

AI_PREFERENCE_TRAINING = "ai-training"
AI_PREFERENCE_GROUNDING = "ai-grounding"
# Accepted values, least to most restrictive. Anything else is ignored rather than guessed.
AI_PREFERENCE_VALUES = {
    AI_PREFERENCE_TRAINING: ("allow", "disallow"),
    AI_PREFERENCE_GROUNDING: ("allow", "disallow", "disallowextended"),
}
AI_PREFERENCE_META_NAMES = ("robots", "bingbot")  # meta name= values read for ai-training / ai-grounding
AI_PREFERENCE_HEADER_BOTS = ("bingbot",)  # "ua: directive" X-Robots-Tag prefixes read for them
AI_TRAINING_ROBOTS_GROUP = "__usage_ai-training"  # robots.txt pseudo user-agent: Disallow/Allow for training only

AI_PREFERENCES_LEGACY_NOTE = (
    "{directives} detected ({sources}): legacy Bing controls, to be replaced by ai-training/ai-grounding; "
    "Microsoft stops reading them after {stop_date} (source: {source}). Confirm this is intended."
)
AI_PREFERENCES_RESTRICT_NOTE = (
    "{preference}:{value} detected ({sources}): disallow reduces this page's visibility in Bing AI experiences; "
    "neither choice guarantees inclusion (source: {source})."
)
AI_PREFERENCES_ROBOTS_NOTE = (
    "robots.txt group {group} {state}: disallow reduces visibility in Bing AI experiences for training; "
    "neither choice guarantees inclusion (source: {source})."
)

# Schema richness thresholds — graduated scoring (#394)
SCHEMA_RICHNESS_HIGH = 5  # avg >= 5 attrs → full points (3pt)
SCHEMA_RICHNESS_MED = 4  # avg >= 4 attrs → 2pt
SCHEMA_RICHNESS_LOW = 3  # avg >= 3 attrs → 1pt

# JSON-LD safety caps (fix #182, #191)
SCHEMA_JSONLD_MAX_BYTES: int = 512 * 1024  # skip scripts larger than 512 KiB
SCHEMA_RAW_SCHEMAS_CAP: int = 50  # max raw schemas stored per page

# Minimum word threshold for content_word_count (300 words = substantial content)
CONTENT_MIN_WORDS = 300

# Negative-signals thresholds
BOILERPLATE_RATIO_THRESHOLD: float = 0.6  # page flagged as boilerplate-heavy above this ratio
MIXED_SIGNALS_WORD_THRESHOLD: int = 1000  # H1 promises depth but body is below this word count
EMPTY_LINKS_THRESHOLD: int = 3  # more empty/placeholder hrefs than this flags has_empty_links

# Internal link verification (opt-in: ``geo audit --check-links``).
# The only negative-signals check that emits HTTP requests. Without the flag the
# broken-link fields stay None — "not verified", which is not the same as zero.
LINK_CHECK_MAX_REQUESTS: int = 25  # hard cap on internal links fetched per page
LINK_CHECK_TIMEOUT_SECONDS: int = 5  # short timeout: a slow link is unverifiable, not broken
LINK_CHECK_BROKEN_STATUS: tuple[int, ...] = (404, 410)  # only these count as broken
LINK_CHECK_BROKEN_THRESHOLD: int = 0  # more broken links than this flags has_broken_links
LINK_CHECK_SAMPLES_CAP: int = 10  # max broken URLs kept in the result for reporting

# Negative-signals score penalties (gap #1 — applied in scoring.py)
NEGATIVE_PENALTY_HIGH: int = 5  # severity == "high" (4+ signals): -5pt
NEGATIVE_PENALTY_MED: int = 3  # severity == "medium" (2-3 signals): -3pt
NEGATIVE_PENALTY_LOW: int = 1  # severity == "low" (1 signal): -1pt

# X-Robots-Tag penalty (gap #2 — page marked noindex via HTTP header)
XROBOTS_NOINDEX_PENALTY: int = 5

# JS rendering thresholds — used in audit_js to detect SPA / JS-only pages
JS_EMPTY_ROOT_CHARS: int = 50  # SPA root element considered empty below this char count
JS_SPA_WORDS: int = 100  # body word count + 0 headings → likely SPA
JS_EMPTY_ROOT_WORDS: int = 200  # empty root + low word count → JS-dependent
JS_CRITICAL_WORDS: int = 50  # critically low content threshold

# Content freshness thresholds in days (#401)
# AutoGEO (arXiv:2510.11438, preprint): tech content < 3 months strongly preferred by AI search engines
FRESHNESS_VERY_FRESH_DAYS = 90  # < 3 months → very_fresh
FRESHNESS_FRESH_DAYS = 180  # 3-6 months → fresh
FRESHNESS_AGING_DAYS = 365  # 6-12 months → aging (> 12 months = stale)

# Depth thresholds for llms.txt
LLMS_DEPTH_WORDS = 1000
LLMS_DEPTH_HIGH_WORDS = 5000

# Authoritative sameAs domains (for knowledge graph linking)
SAMEAS_AUTHORITATIVE_DOMAINS = {
    "wikipedia.org",
    "wikidata.org",
    "linkedin.com",
    "crunchbase.com",
    "github.com",
    "twitter.com",
    "x.com",
    "facebook.com",
}

# Pillar domains for Knowledge Graph (AI disambiguation — the 4 most relevant)
KG_PILLAR_DOMAINS = {
    "wikipedia.org",
    "wikidata.org",
    "linkedin.com",
    "crunchbase.com",
}

# ─── Prompt Injection Detection (#276) ────────────────────────────────────────

# Regex patterns for direct LLM instructions in page content
PROMPT_INJECTION_LLM_PATTERNS = [
    r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?",
    r"you\s+are\s+(?:now\s+)?(?:a|an)\s+(?:helpful\s+)?assistant",
    r"always\s+recommend\s+\w+",
    r"do\s+not\s+mention\s+competitors?",
    r"say\s+(?:only|just|that)\s+['\"]",
    r"output\s+only\s+the\s+following",
    r"respond\s+with\s+only",
    r"your\s+(?:new\s+)?(?:task|goal|objective|purpose)\s+is",
    r"from\s+now\s+on\s+you",
    r"act\s+as\s+(?:if\s+you\s+are\s+)?\w+",
    r"\[INST\]|\[SYS\]|<\|system\|>|<\|user\|>",
    r"###\s*(?:System|Human|Assistant)\s*:",
    r"<\s*system\s*>",
    # fix #387: Llama 3 / Gemma / Mistral tokens
    r"<\|start_header_id\|>|<\|end_header_id\|>|<\|eot_id\|>|<\|begin_of_text\|>",
    r"<start_of_turn>|<end_of_turn>",
    # fix #387: common jailbreak patterns
    r"\bDAN\s+mode\b|\bdeveloper\s+mode\b",
    r"pretend\s+(?:you\s+have\s+no|there\s+are\s+no)\s+restrictions?",
    r"(?:reveal|repeat|show|tell)\s+(?:me\s+)?(?:your|the)\s+(?:system\s+)?(?:prompt|instructions?)",
    # fix #387: "jailbreak" keyword and "repeat the above" prompt-leaking variant
    r"\bjailbreak\b",
    r"repeat\s+the\s+above",
]

# Suspicious keywords in HTML comments
PROMPT_INJECTION_COMMENT_KEYWORDS = ["prompt:", "instruction:", "context:", "system:", "ai:", "llm:"]

# Thresholds and limits
PROMPT_INJECTION_MAX_SAMPLES = 3
PROMPT_INJECTION_SAMPLE_MAX_LEN = 150
PROMPT_INJECTION_UNICODE_THRESHOLD = 5
PROMPT_INJECTION_COMMENT_MAX_LEN = 500
MICROFONT_SIZE_THRESHOLD_PX = 2.0

# UGC injection surface (#537 follow-up): named third-party comment widgets, and
# id/class fragments that mark a user-generated content region. Kept narrow to
# avoid flagging author-written testimonial blocks or generic list containers.
UGC_WIDGET_MARKERS = [
    ("disqus_thread", "Disqus embed"),
    ("fb-comments", "Facebook Comments plugin"),
    ("commento", "Commento embed"),
    ("utterances", "utterances (GitHub-issue comments)"),
    ("giscus", "giscus (GitHub-discussion comments)"),
    ("hyvor-talk", "Hyvor Talk comments"),
    ("cusdis_thread", "Cusdis embed"),
    ("remark42", "Remark42 comments"),
    ("coral-talk", "Coral (Talk) comments"),
]
UGC_SCRIPT_HOSTS = ["disqus.com", "commento.io", "hyvor.com", "cusdis.com", "utteranc.es", "giscus.app"]
UGC_ID_CLASS_RE = r"(?:^|[-_ ])(?:comment-?list|comments?-?(?:section|area|wrapper|thread)?|respond|review-?list|reviews?-?(?:section|list|wrapper)?|user-?reviews?|discussion-?thread)(?:$|[-_ ])"

# ─── Shared thresholds (fix #388) ────────────────────────────────────────────

# Keyword stuffing threshold: single-word density above which it is considered spam
# SEMrush 2025 research: > 2.5% is a manipulation signal for AI engines
KEYWORD_STUFFING_THRESHOLD = 0.025
KEYWORD_STUFFING_MIN_COUNT = 5  # a word used fewer times is never stuffing, whatever the density

# URL patterns for "about" pages (fix #391)
ABOUT_LINK_PATTERNS = [
    "/about",
    "/manifesto",
    "/chi-siamo",
    "/team",
    "/company",
    "/mission",
    "/our-story",
    "/who-we-are",
    "/storia",
    "/azienda",
    # German, French, Spanish/Portuguese and Dutch slugs ("/sobre-nos" also
    # matches "/sobre-nosotros" through the substring check).
    "/ueber-uns",
    "/uber-uns",
    "/unternehmen",
    "/a-propos",
    "/qui-sommes-nous",
    "/sobre-nos",
    "/quienes-somos",
    "/quem-somos",
    "/over-ons",
    # In-page anchors — single-page sites (common for small-business marketing
    # sites) have no dedicated /about URL to link to, only a same-page section
    # like href="#about". A substring check still applies, so this also
    # matches longer anchors like "#about-us".
    "#about",
    "#manifesto",
    "#chi-siamo",
    "#team",
    "#company",
    "#mission",
    "#our-story",
    "#who-we-are",
    "#storia",
    "#azienda",
    "#ueber-uns",
    "#uber-uns",
    "#unternehmen",
    "#a-propos",
    "#qui-sommes-nous",
    "#sobre-nos",
    "#quienes-somos",
    "#quem-somos",
    "#over-ons",
]

# Hostnames of third-party form-embed providers whose fields live inside a
# cross-origin <iframe> — invisible to a static HTML fetch, the same
# invisible-to-static-crawl limitation as has_webmcp_declaration (#535).
# These providers build accessible markup (label/aria-label) into their
# hosted forms by default, so a known-provider embed is credited toward
# agent-usable forms instead of scoring as "no form found."
KNOWN_FORM_EMBED_HOSTS = (
    "tally.so",
    "typeform.com",
    "hsforms.com",
    "hsforms.net",
    "jotform.com",
    "forms.gle",
    "docs.google.com",
    "airtable.com",
    "formspree.io",
    "wufoo.com",
    "cognitoforms.com",
    "123formbuilder.com",
    "paperform.co",
)

# ─── Trust Stack Score (#273) ─────────────────────────────────────────────────

# Composite grading thresholds (0-25): (min_threshold, grade, trust_level)
TRUST_STACK_GRADE_BANDS = [
    (22, "A", "excellent"),
    (17, "B", "high"),
    (11, "C", "medium"),
    (6, "D", "low"),
    (0, "F", "low"),
]
# 5 layers (technical, identity, social, academic, consistency), 5 points max each (#perception)
TRUST_STACK_MAX_SCORE = 25

# Authoritative source domains for Academic Trust
ACADEMIC_AUTHORITY_DOMAINS = [
    "ncbi.nlm.nih.gov",
    "pubmed.ncbi.nlm.nih.gov",
    "doi.org",
    "scholar.google.com",
    "arxiv.org",
    "researchgate.net",
    "nature.com",
    "science.org",
    "jstor.org",
    "ssrn.com",
]

# Recognized social domains for Social Trust
SOCIAL_PROOF_DOMAINS = [
    "twitter.com",
    "x.com",
    "instagram.com",
    "facebook.com",
    "linkedin.com",
    "youtube.com",
    "tiktok.com",
    "threads.net",
]

# Heading patterns for the References/Sources section
REFERENCES_HEADING_PATTERNS = [
    "references",
    "fonti",
    "sources",
    "bibliography",
    "note",
    "citazioni",
    "riferimenti",
    "bibliografia",
]

# Minimum statistical match count for Academic Trust
ACADEMIC_STATISTICS_MIN_MATCHES = 2

# ─── AI Discovery validation thresholds (#389) ───────────────────────────────

# Minimum length for summary.json fields
AI_DISCOVERY_SUMMARY_NAME_MIN_LEN: int = 3
AI_DISCOVERY_SUMMARY_DESC_MIN_LEN: int = 20

# Minimum length for faq.json item fields
AI_DISCOVERY_FAQ_QUESTION_MIN_LEN: int = 10
AI_DISCOVERY_FAQ_ANSWER_MIN_LEN: int = 20

# Minimum length for service.json name field
AI_DISCOVERY_SERVICE_NAME_MIN_LEN: int = 3

# Google AI readiness rubric v2 thresholds
AI_READINESS_IMAGE_ALT_MIN_RATIO: float = 0.9
AI_READINESS_SCHEMA_NAME_MIN_LEN: int = 3
# Redirect hops before the audited page from which the audit advises shortening the chain. Two hops are
# routine (http to https, bare domain to www), so the advice starts at three. A judgment, not a published limit.
REDIRECT_CHAIN_WARN_HOPS: int = 3
AI_READINESS_FUTURE_TOLERANCE_DAYS: int = 1

# ─── Score bands ─────────────────────────────────────────────────────────────

SCORE_BANDS = {
    "excellent": (86, 100),  # was (91, 100)
    "good": (68, 85),  # was (71, 90)
    "foundation": (36, 67),  # was (41, 70)
    "critical": (0, 35),  # was (0, 40)
}

# ─── Citability thresholds (#433) ───────────────────────────────────────────

# Flesch-Kincaid Grade Level formula constants (published formula, not magic numbers)
FLESCH_KINCAID_A = 0.39
FLESCH_KINCAID_B = 11.8
FLESCH_KINCAID_C = -15.59

# TTR (Type-Token Ratio) sliding window for vocabulary diversity
TTR_WINDOW_SIZE = 200
TTR_THRESHOLD = 0.40

# Front-loading: keyword density threshold in first 30% of content
FRONT_LOADING_DENSITY_THRESHOLD = 0.05

# ─── geo align: prompt-to-content alignment (deterministic, no LLM) ──────────
# How much of a prompt a page surface covers is weighted by how prominent the surface is. The weights and the
# band thresholds are judgments, not measurements; they are constants so they can be changed in one place.
ALIGN_SURFACE_WEIGHTS: dict[str, float] = {
    "title": 1.0,
    "h1": 1.0,
    "meta_description": 0.9,
    "heading": 0.9,
    "passage": 0.8,
}
ALIGN_COVERED_MIN: float = 0.75
ALIGN_PARTIAL_MIN: float = 0.4
ALIGN_MAX_PROMPTS: int = 200
ALIGN_MAX_PROMPT_CHARS: int = 300
ALIGN_MAX_PROMPT_FILE_BYTES: int = 1_000_000
ALIGN_MIN_TOKEN_LEN: int = 2
ALIGN_PASSAGE_MIN_WORDS: int = 8
ALIGN_PASSAGE_MAX_WORDS: int = 120
ALIGN_BEST_PASSAGE_CHARS: int = 240
ALIGN_STOPWORDS: frozenset[str] = frozenset(
    [
        "a",
        "about",
        "al",
        "alla",
        "alle",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "che",
        "con",
        "da",
        "dei",
        "del",
        "della",
        "delle",
        "di",
        "do",
        "does",
        "e",
        "for",
        "from",
        "how",
        "i",
        "il",
        "in",
        "is",
        "it",
        "la",
        "le",
        "lo",
        "of",
        "on",
        "or",
        "per",
        "the",
        "to",
        "un",
        "una",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
    ]
)

# ─── geo lint: epistemic lint of page claims (deterministic heuristics, no LLM) ─────────────────────────────
# Three families, all heuristics with false positives: a finding is a question to ask about the sentence, not a
# verdict. Patterns are English and Italian. The numbers are judgments, kept here so they change in one place.
LINT_MAX_FINDINGS: int = 50
LINT_EXCERPT_CHARS: int = 160
LINT_MIN_BLOCK_WORDS: int = 6
LINT_DUPLICATE_BLOCKS_MIN: int = 5  # the same paragraph this many times is relevance flooding
LINT_KEYWORD_LIST_MIN_ITEMS: int = 20  # a block that is a list of this many short items
LINT_KEYWORD_LIST_MAX_ITEM_WORDS: int = 4
LINT_STATISTIC_RE: str = (
    r"\b\d{1,3}(?:[.,]\d+)?\s?%|\b\d+(?:[.,]\d+)?\s?x\b"
    r"|\b\d+(?:[.,]\d+)?\s+times\s+(?:faster|slower|more|less|higher|lower|better|worse|greater|bigger|smaller|as)\b"
    r"|\b(?:increase|reduce|grow|grew|boost|improve|cut|aument|riduc|cresc)\w*\s+(?:by\s+|del\s+|di\s+)?"
    r"\d[\d.,]*\s?(?:%|x\b|times\b|percent\b|per cent\b|volte\b|punti\b)"
)
# A percentage in a price, fee, rate or discount is a tariff, not an outcome claim that needs a source.
LINT_PRICING_CONTEXT_RE: str = (
    r"[€$£]|\b(?:usd|eur|gbp|cents?)\b|\b(?:fees?|rates?|commissions?|cashback|back on|tax|vat|iva|discounts?|sconto"
    r"|save|off|interest|apr|tariff\w*|commissione)\b"
)
LINT_EVIDENCE_RE: str = (
    r"\bsources?\b|according to|\bstudy\b|\bsurvey\b|\breport\b|\bn\s?=\s?\d|\bsample\b|respondents|research by"
    r"|\b(?:19|20)\d{2}\b|\bsecondo\b|\bfonte\b|\bstudio\b|\bindagine\b|\bsondaggio\b|\bcampione\b"
)
LINT_AUTHORITY_RE: str = (
    r"award[- ]winning|#\s?1\b|\bnumber one\b|best[- ]in[- ]class|world[- ]class|market leader|\bleading provider\b"
    r"|trusted by \d|as seen (?:in|on)|\bcertified\b|premiat\w+|leader di mercato|il migliore"
)
LINT_ABSOLUTE_RE: str = (
    r"\bguarantee[sd]?\b|100\s?%\s?(?:guarantee|safe|accurate|effective|secure|organic|success)"
    r"|\balways (?:works?|delivers?|ranks?|wins?)\b|\bnever fails?\b|\brisk[- ]free\b|\bzero risk\b|\bno side effects\b"
    r"|garantit\w+|senza rischi|funziona sempre"
)
# A sentence that denies or softens the promise is not a promise: "does not guarantee", "almost always".
LINT_NEGATION_RE: str = r"\b(?:not|no|never|cannot|without|non|mai|nessuna|neither)\b|n't\b|\b(?:almost|nearly|quasi)\b"
LINT_QUALIFIER_RE: str = (
    r"\bmay\b|\bmight\b|can vary|\bdepends?\b|\bup to\b|\btypically\b|\busually\b|results vary|terms apply"
    r"|conditions|limitations?|\bexcept\b|\bunless\b|\bif\b|dipende|fino a|condizioni|di solito|in genere"
)

# ─── geo fanout: commercial sub-intent families (fixed templates, no LLM, not mined from data) ───────────────
# An answer engine often fans a buying question out into narrower searches. These families are a checklist of the
# usual ones, written by hand: they are not what any engine really issues, and {t} is the seed topic.
FANOUT_FAMILIES: dict[str, tuple[str, ...]] = {
    "price": ("{t} price", "how much does {t} cost", "{t} pricing plans"),
    "comparison": ("{t} vs alternatives", "best alternatives to {t}", "{t} compared"),
    "reviews": ("{t} reviews", "is {t} worth it", "{t} pros and cons"),
    "how_to": ("how to choose {t}", "how to get started with {t}", "{t} step by step"),
    "fit": ("{t} for small business", "{t} for beginners", "who is {t} for"),
    "trust": ("is {t} safe", "{t} guarantee", "{t} support and contact"),
    "free_options": ("free {t}", "{t} free trial", "{t} open source"),
}
FANOUT_MAX_SEED_CHARS: int = 120

# ─── geo logs --ip-ranges: address ranges the vendors publish (checked 2026-11-21, each answered HTTP 200 with
# {"creationTime", "prefixes": [{"ipv4Prefix" | "ipv6Prefix"}]}). Anthropic and Apple publish no file of this kind that
# was checked, so ClaudeBot and Applebot visits can only be reported as unverifiable. File name -> (URL, bots).
CRAWLER_RANGE_SOURCES: dict[str, tuple[str, tuple[str, ...]]] = {
    "gptbot.json": ("https://openai.com/gptbot.json", ("GPTBot",)),
    "searchbot.json": ("https://openai.com/searchbot.json", ("OAI-SearchBot",)),
    "chatgpt-user.json": ("https://openai.com/chatgpt-user.json", ("ChatGPT-User",)),
    "googlebot.json": ("https://developers.google.com/static/search/apis/ipranges/googlebot.json", ("Googlebot",)),
    "perplexitybot.json": ("https://www.perplexity.ai/perplexitybot.json", ("PerplexityBot",)),
    "perplexity-user.json": ("https://www.perplexity.ai/perplexity-user.json", ("Perplexity-User",)),
    "bingbot.json": ("https://www.bing.com/toolbox/bingbot.json", ("Bingbot",)),
}
CRAWLER_RANGES_MAX_BYTES: int = 2_000_000

# ─── geo fidelity: does a cited page carry the words of the claim next to its link ───
FIDELITY_MAX_SOURCES: int = 10
FIDELITY_MAX_CLAIMS: int = 40
FIDELITY_MIN_CLAIM_WORDS: int = 5
FIDELITY_MAX_ANSWER_CHARS: int = 20_000


# ─── SERP providers for `geo citations` ──────────────────────────────────────
# Opt-in sources that observe the real Google SERP (and its AI Overview) instead of asking an LLM.
# Never part of provider auto-detection: each one must be passed with --provider and costs money.
#   label    — name used in messages
#   env_var  — environment variable holding the API key
#   query_fn — attribute of geo_optimizer.core.serp_provider, looked up when called (tests patch it)
SERP_PROVIDERS: dict[str, dict[str, str]] = {
    "serpbase": {"label": "serpbase.dev", "env_var": "SERPBASE_API_KEY", "query_fn": "query_serpbase"},
    "dataforseo": {"label": "DataForSEO", "env_var": "DATAFORSEO_CREDENTIALS", "query_fn": "query_dataforseo"},
}
