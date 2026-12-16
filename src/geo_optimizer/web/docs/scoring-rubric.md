# GEO Scoring Rubric

How the GEO Score (0–100) is computed. Based on the Princeton KDD 2024 research on Generative Engine Optimization, extended with AutoGEO (arXiv:2510.11438, preprint) and geo-checklist.dev signals.

---

## Score Bands

| Band | Range | Meaning |
|------|-------|---------|
| **Excellent** | 86–100 | Most readiness checks pass, few gaps remain |
| **Good** | 68–85 | Solid technical readiness, some gaps remain |
| **Foundation** | 36–67 | Partial readiness: key signals are missing |
| **Critical** | 0–35 | Core signals for AI search are missing |

---

## Categories and Weights (v2 to v6)

The total score is the sum of all points earned across **9 categories**, capped at 100.

A negative-signal penalty is then subtracted: 1 point when one negative signal is found, 3 for two or three, 5 for four or more (keyword stuffing, high boilerplate ratio, missing author, mixed signals and similar; see `NEGATIVE_PENALTY_*` in `models/config.py`). So a page with every category at its maximum still scores below 100 while a negative signal is active. The result is clamped to 0-100. The penalty is reported as `negative_penalty` in the CLI JSON `score_breakdown` and as `score_penalty` in the web API.

### Rubric versions

Rubric v5 is the default (`score_version: 5`); v2 was the default until 4.26.0, so history deltas never compare across that change. Use `geo audit --score-version 2` for the old default, `--score-version 1` for legacy comparisons, `--score-version 3` for the opt-in robots-as-access rubric and `--score-version 4` for v3 plus schema by page type, `--score-version 5` (the default) for v4 plus a page-aware robots check and strict schema visibility, `--score-version 6` for v5 plus an access gate (all below); history deltas and regressions should compare snapshots with the same score version.

| Category | v1 (legacy) | v2 |
|----------|-------------|----|
| `google_ai` | — | 20 |
| `robots` | 18 | 14 |
| `schema` | 16 | 14 |
| `content` | 12 | 14 |
| `brand_entity` | 10 | 12 |
| `meta` | 14 | 11 |
| `llms` | 18 | 6 |
| `signals` | 6 | 6 |
| `ai_discovery` | 6 | 3 |

#### Rubric v3 (opt-in, `--score-version 3`)

v3 is v2 with one change: `robots` scores access, not the presence of a file. The category budget is the same (14). v3 was opt-in until v5 became the default, and v5 includes this change; history and regression checks compare only snapshots with the same score version.

| robots.txt state | v2 | v3 |
|------------------|----|----|
| Missing (404, other 4xx except 429): the protocol lets crawlers fetch everything | 0 | 14 |
| Could not be read (5xx, 429, timeout, no response): crawlers assume a full block | 0 | 0 |
| Citation bots allowed only through the wildcard | 11 | 14 |
| Citation bots allowed explicitly | 14 | 14 |
| File present but blocking no AI bot (empty, sitemap only) | 3 | 14 |
| Only some AI bots allowed | 11 | 11 |
| File present and every AI bot blocked | 3 | 0 |

A missing robots.txt is no longer a recommendation in v3. Writing explicit rules remains a legitimate choice; it just earns no points of its own. On 1,244 sites audited with v2 in November 2026 (a self-selected sample), the missing-file and wildcard changes alone would have changed the band of 173 sites (14%) and raised the average from 66.9 to 70.0; files with no rule for any AI bot (48 sites in the wider group) were not modelled and also rise. Sites without a robots.txt were 45 of them and were mostly sites with few other signals in place.

#### Rubric v4 (opt-in, `--score-version 4`)

v4 is v3 (robots as access) plus one rule for the schema category: FAQPage and Article points apply only to pages they fit. FAQPage applies when the page already has the markup or shows at least two questions as headings or accordion summaries. Article applies when the page has Article markup or `og:type` is `article`. The points of a feature that does not apply leave the denominator, and the category is rescaled to its 14 points, so a homepage with Organization and WebSite markup, a valid and rich schema and a visible name can reach 14 without FAQ or Article markup. If the feature applies and is missing, it still costs its points. Category budgets are v2's.

Recommendations follow the same rule: FAQPage markup is suggested only where the page shows questions and answers, and v4 words it without a Google promise (Google shows FAQ rich results only for a few authoritative sites, and says AI Overviews and AI Mode need no special markup). Page type is read from `og:type`, Article markup and visible question headings only; a page type this does not recognise is treated as not an article.

Rough estimate on about 1,245 sites audited with v2 in November 2026 (self-selected sample; page type is not recorded there, so this assumes no page shows questions or is an article, and it was not reproduced independently): average 66.9 (v2), 70.0 (v3), about 72 (v4); the band would change for 173 sites with v3 and about 300 with v4. Rescaling raises partial credit too (a schema worth 2 of 10 possible becomes 3 of 14).

#### Rubric v5 (the default, `--score-version 5`)

v5 is v4 plus two checks that follow the audited page instead of the site.

- **Robots.** Each AI bot is judged on the path of the audited URL, by longest match, with RFC 9309 wildcards (`*` matches any run of characters, a final `$` anchors the end). Earlier rubrics judge the root only, so `Disallow: /blog/` still reads as "allowed" there. Auditing `/blog/post` with v5 reports that bot as blocked.
- **Schema visibility.** The visibility point is given only when every checkable schema is visible on the page: each `name` and `headline`, each FAQPage question, each product offer price. Earlier rubrics give it as soon as one name or headline matches. Answers are not compared. A page with no checkable schema does not earn the point.

Scores can go down against v4 where a page blocks a bot on its own path or declares questions or prices it does not show. v5 is the default since 4.27.1; `--score-version 1` to `4` give the earlier numbers unchanged, and history compares only snapshots of the same version.

#### Rubric v6 (opt-in, `--score-version 6`)

v6 has v5's weights and adds an **access gate**: a page that AI crawlers cannot read does not earn a Good or Excellent band however well its markup is written. The gate reads signals the audit already has and adds no request.

It is `blocked` when the page answers anything but HTTP 200 or 203 (the audit stops at that first request and scores 0, and the gate says why); a CDN or firewall blocks every AI crawler tested; `X-Robots-Tag: noindex` is set; robots.txt disallows every citation bot; or the page is an empty application shell: an empty root element, the audit's script-dependence flag, and fewer than 50 words in its raw HTML (`JS_CRITICAL_WORDS`). When it is blocked the score is capped at 67, the top of the Foundation band, and the report says what the score was before the cap. It is `warn` when a restriction does not block every crawler (some citation bots disallowed, a targeted CDN block, little text without JavaScript, `noai`), and `pass` otherwise. A warning never lowers the score.

The result carries `access_gate` with `status`, `reasons`, `warnings` and `score_before_cap` (`not_evaluated` before v6). The cap is a judgment, a constant in `models/config.py`. v6 is opt-in (the default is v5), and v1 to v5 numbers do not change.

### Google AI readiness - max 20 pts (v2)

| Check | Points | One-line check | Source |
|-------|--------|----------------|--------|
| `G-INDEX` | 5 | Final status 200; no noindex in meta robots/googlebot/X-Robots-Tag; Googlebot not blocked by robots.txt. | https://developers.google.com/search/docs/essentials/technical |
| `G-SNIPPET` | 5 | No nosnippet, max-snippet:0, or max-snippet<50; max-image-preview:none warns; data-nosnippet over 50% fails and over 10% warns. | https://developers.google.com/search/docs/crawling-indexing/robots-meta-tag |
| `G-CANONICAL` | 3 | Exactly one absolute canonical in `<head>`, matching the final URL. | https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls |
| `G-DATES` | 2 | Visible date agrees with datePublished/dateModified and is not in the future. | https://developers.google.com/search/docs/appearance/publication-dates |
| `G-BYLINE` | 2 | Visible author or JSON-LD author, ideally linking to an author page. | https://developers.google.com/search/docs/fundamentals/creating-helpful-content |
| `G-AUTHOR-ENTITY` | 0 | An Article author is a Person with a name and at least one `sameAs` URL (object, array or `@id` reference); informational. A `url` without `sameAs` is not enough and gives a warning. | https://developers.google.com/search/docs/appearance/structured-data/article |
| `G-LINKS` | 1 | Internal links are crawlable `<a href>` links, with no `#/` routes. | https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics |
| `G-VIEWPORT` | 1 | Meta viewport is present. | https://developers.google.com/search/docs/appearance/page-experience |
| `G-SITEMAP` | 1 | `Sitemap:` is declared in robots.txt. | https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap |
| `G-SD-VISIBLE` | 2 | JSON-LD `name` or `headline` appears in visible text; scored in Schema JSON-LD. | https://developers.google.com/search/docs/appearance/structured-data/sd-policies |
| `G-GENAI-CONTROL` | 0 | Search Console generative-AI opt-out; manual check. | https://developers.google.com/search/docs/fundamentals/ai-optimization-guide |

`llms.txt` is ignored by Google Search (Google's own guidance says so). It is scored as agent-facing hygiene for other AI agents, with a small weight (6 points), and has no bearing on Google eligibility.

### v2 signal breakdown

| Category | Max | v2 signals |
|----------|-----|------------|
| `google_ai` | 20 | G-INDEX 5, G-SNIPPET 5, G-CANONICAL 3, G-DATES 2, G-BYLINE 2, G-LINKS 1, G-VIEWPORT 1, G-SITEMAP 1, G-AUTHOR-ENTITY 0, G-GENAI-CONTROL 0 |
| `robots` | 14 | found 3, citation bots allowed 11 |
| `schema` | 14 | any valid 2, richness 2, FAQ 2, Article 2, Organization 3, WebSite 1, visible name match (G-SD-VISIBLE) 2 |
| `content` | 14 | H1 2, numbers 1, links 1, word count 1, heading hierarchy 3, lists/tables 2, front-loading 2, image alt coverage 2 |
| `brand_entity` | 12 | coherence 3, KG readiness 4, about/contact 3, geo identity 1, topic authority 1 |
| `meta` | 11 | title 5, description 2, Open Graph 4; canonical moved to G-CANONICAL |
| `llms` | 6 | found 3, sections 1, links 1, llms-full 1; ignored by Google Search |
| `signals` | 6 | lang 3, RSS 1, freshness 2 (valid, not future date) |
| `ai_discovery` | 3 | ai.txt 1, summary.json 1, markdown negotiation 1 |

### 1. robots.txt — max 18 pts (v1 legacy)

| Signal | Points | Condition |
|--------|--------|-----------|
| `robots_found` | 5 | File exists and is reachable |
| `robots_citation_ok` | 13 | All 5 citation bots in `CITATION_BOTS` (OAI-SearchBot, Claude-SearchBot, PerplexityBot, Googlebot, Applebot) allowed by a rule naming them; a partial Allow with some blocked paths also counts. Allowed only via `User-agent: *` gets the partial score instead |
| `robots_some_allowed` | 10 | At least some AI bots allowed (partial credit — **not cumulative** with `citation_ok`) |

> **Citation bots** are the search-tier crawlers the check uses (`CITATION_BOTS`): OAI-SearchBot, Claude-SearchBot, PerplexityBot, Googlebot and Applebot. Allowing them keeps the site eligible for ChatGPT, Claude, Perplexity, Google and Apple search answers; it does not guarantee citation. Training crawlers such as GPTBot and ClaudeBot are not part of the check. The `robots_some_allowed` score is awarded only when citation bots are not fully covered — it acts as partial credit for sites that allow some AI bots via wildcard rules.

### 2. llms.txt — max 18 pts (v1 legacy)

| Signal | Points | Condition |
|--------|--------|-----------|
| `llms_found` | 5 | `/llms.txt` exists at site root |
| `llms_h1` | 2 | File has a top-level H1 heading |
| `llms_blockquote` | 1 | File contains a blockquote (site description) |
| `llms_sections` | 2 | File has H2 content sections |
| `llms_links` | 2 | File contains at least one URL link |
| `llms_depth` | 2 | Word count ≥ 1,000 (substantial index) |
| `llms_depth_high` | 2 | Word count ≥ 5,000 (comprehensive index) |
| `llms_full` | 2 | `llms-full.txt` also exists at site root |

> Quality is graduated: a minimal llms.txt scores 5 pts, but a deep, well-structured file with a blockquote description and companion `llms-full.txt` can earn all 18.

### 3. Schema JSON-LD — max 16 pts effective (v1 legacy)

| Signal | Points | Condition |
|--------|--------|-----------|
| `schema_any_valid` | 2 | Any valid JSON-LD schema found in the page |
| `schema_richness` | 3 | Schema contains 5+ relevant attributes (Growth Marshal 2026) |
| `schema_faq` | 3 | `FAQPage` schema present |
| `schema_article` | 3 | `Article` or `BlogPosting` schema present |
| `schema_organization` | 3 | `Organization` schema present |
| `schema_website` | 2 | `WebSite` schema present |
| `schema_sameas` | 0 | *(migrated to `brand_kg_readiness` in v3.18.2 — retained for backwards compatibility, always 0)* |

> **Note:** The `sameAs` knowledge graph signal has been moved to the **Brand & Entity Signals** category as `brand_kg_readiness` (3 pts). The `schema_sameas` key is kept for compatibility but contributes 0 points. The effective maximum for this category is **16 pts**, not 22.

### 4. Meta Tags — max 14 pts (v1 legacy)

| Signal | Points | Condition |
|--------|--------|-----------|
| `meta_title` | 5 | `<title>` tag present and non-empty |
| `meta_description` | 2 | `<meta name="description">` present |
| `meta_canonical` | 3 | `<link rel="canonical">` present |
| `meta_og` | 4 | Open Graph tags present (`og:title`, `og:description`) |

### 5. Content Quality — max 12 pts (v1 legacy)

| Signal | Points | Condition |
|--------|--------|-----------|
| `content_h1` | 2 | Page has at least one `<h1>` heading |
| `content_numbers` | 1 | Page contains statistics (numbers, percentages) |
| `content_links` | 1 | Page contains external citation links |
| `content_word_count` | 2 | Page has ≥ 300 words of substantive content |
| `content_heading_hierarchy` | 2 | Has H2 + H3 headings in correct hierarchy |
| `content_lists_or_tables` | 2 | Contains `<ul>`, `<ol>`, or `<table>` elements |
| `content_front_loading` | 2 | Key information appears in the first 30% of the content |

> **Note:** The declared category maximum was 14 pts in v3.14, but the real sum of weights has always been 12 pts. The rubric now reflects the actual values from `config.py`.

### 6. Signals — max 6 pts (v1 legacy)

| Signal | Points | Condition |
|--------|--------|-----------|
| `signals_lang` | 3 | `<html lang="...">` attribute is set |
| `signals_rss` | 2 | RSS or Atom feed is discoverable |
| `signals_freshness` | 1 | `dateModified` in schema or `Last-Modified` HTTP header present |

> Reduced from 8 pts in v3.14. `signals_rss` reduced from 3 to 2, `signals_freshness` reduced from 2 to 1, reflecting their relatively lower impact on AI citability.

### 7. AI Discovery — max 6 pts (v1 legacy)

Based on the [geo-checklist.dev](https://geo-checklist.dev) emerging standard.

| Signal | Points | Condition |
|--------|--------|-----------|
| `ai_discovery_well_known` | 2 | `/.well-known/ai.txt` is present |
| `ai_discovery_summary` | 2 | `/ai/summary.json` is present and valid |
| `ai_discovery_faq` | 1 | `/ai/faq.json` is present |
| `ai_discovery_service` | 1 | `/ai/service.json` is present |

### 8. Brand & Entity Signals — max 10 pts (v1 legacy; new in v3.18.2)

Rewards sites that establish a clear, machine-readable brand identity — a key factor in knowledge graph inclusion and AI attribution accuracy.

| Signal | Points | Condition |
|--------|--------|-----------|
| `brand_entity_coherence` | 3 | Brand name is consistent across title, schema, and OG tags |
| `brand_kg_readiness` | 3 | `sameAs` links to authoritative KG domains (Wikipedia, Wikidata, LinkedIn, etc.) |
| `brand_about_contact` | 2 | `/about` and `/contact` (or equivalents) are discoverable |
| `brand_geo_identity` | 1 | Geographic identity signal present (LocalBusiness schema or address) |
| `brand_topic_authority` | 1 | Consistent topical focus across headings, schema, and meta tags |

> Authoritative `sameAs` domains include: wikipedia.org, wikidata.org, linkedin.com, crunchbase.com, github.com, twitter.com / x.com, facebook.com.

---

## Total Points Reference (v1 legacy)

| Category | Max Points | Notes |
|----------|-----------|-------|
| robots.txt | 18 | |
| llms.txt | 18 | |
| Schema JSON-LD | 16 | 22 declared; `schema_sameas` migrated (0 pts) |
| Meta Tags | 14 | |
| Content Quality | 12 | 14 declared in v3.14; actual sum was always 12 |
| Signals | 6 | Reduced from 8 in v3.14 |
| AI Discovery | 6 | |
| Brand & Entity Signals | 10 | New in v3.18.2 |
| **Total** | **100** | |

---

## WebMCP Readiness *(v3.18.3, #233)*

**WebMCP Readiness** measures how well a site exposes machine-readable context for MCP-compatible AI agents. This signal does **not** contribute to the GEO score but is included in the audit report and JSON output as a standalone indicator.

| Level | Value | Meaning |
|-------|-------|---------|
| `none` | No MCP signals detected | Site has no machine-readable AI context endpoints |
| `basic` | Minimal signals present | `/.well-known/ai.txt` or `/ai/summary.json` found, but incomplete |
| `ready` | MCP-compatible | Full AI Discovery suite present and valid (`ai.txt` + `summary.json` + `faq.json`) |
| `advanced` | Full MCP + structured data | All AI Discovery endpoints present plus rich schema and llms.txt with depth |

> WebMCP Readiness is surfaced in the CLI output, HTML report, and JSON API. It helps site owners understand their exposure to next-generation AI agents that consume structured context (not just crawled content) before generating responses.

---

## Changelog

| Version | Change |
|---------|--------|
| Unreleased | Rubric v2 is the default; added Google AI readiness checks and updated category weights. Use `--score-version 1` for legacy comparisons. |
| v3.18.3 | WebMCP Readiness Check (#233): 4-level indicator (none/basic/ready/advanced), exposed in report but excluded from GEO score |
| v3.18.2 | Brand & Entity Signals category added (10 pts, 5 checks); `schema_sameas` migrated to `brand_kg_readiness` (Schema effective max 22→16); Content max corrected 14→12; Signals max reduced 8→6 |
| v3.18.0 | Rich formatter v2 (ASCII art, stacked dashboard), centralized URL validation across 4 endpoints |
| v3.17.x | Mass bugfix series: citability score accuracy, formatter max scores, security hardening (SSRF, XSS, rate limiting), `@graph` JSON-LD parser (Yoast/RankMath), CI fixes |
| v3.14 | 7 categories (added Signals + AI Discovery), `schema_richness` + `schema_sameas`, graduated llms.txt scoring, content structure checks, bands adjusted |
| v3.0.0 | 5 categories, `schema_website` 10 pts, `meta_description` 8 pts |
| v1.5.0 | Original weights |
