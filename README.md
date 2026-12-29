<div align="center">

<img src="assets/geoready-logo.svg" alt="GeoReady GEO Optimizer — Answer Engine Optimization toolkit" width="560"/>

# Your site ranks on Google. Does ChatGPT cite it?

### The open-source **Answer Engine Optimization (AEO)** & **Generative Engine Optimization (GEO)** toolkit.

**GEO Optimizer** (`geo-optimizer-skill`, by Auriti Labs) is the open-source engine behind **[GeoReady](https://geoready.dev/?utm_source=github&utm_medium=readme&utm_campaign=entity)**, the hosted AI visibility audit at geoready.dev. Run it here from the terminal, or in the browser on geoready.dev.

One command scores any website 0–100 on how ready it is for **ChatGPT, Perplexity, Gemini, Claude, and Google AI Overviews** to crawl and read it, then tells you exactly what to fix. The score measures technical readiness, not whether an engine will cite you.

[![PyPI](https://img.shields.io/pypi/v/geo-optimizer-skill?style=flat-square&color=3b82f6)](https://pypi.org/project/geo-optimizer-skill/)
[![Downloads/month](https://static.pepy.tech/badge/geo-optimizer-skill/month)](https://pepy.tech/project/geo-optimizer-skill)
[![GitHub Stars](https://badgen.net/github/stars/auriti-labs/geo-optimizer-skill?icon=github&color=yellow&label=stars)](https://github.com/auriti-labs/geo-optimizer-skill/stargazers)
[![CI](https://github.com/auriti-labs/geo-optimizer-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/auriti-labs/geo-optimizer-skill/actions)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-3776ab?style=flat-square&logo=python&logoColor=white)](https://python.org)
[![License: MIT](https://img.shields.io/badge/license-MIT-22c55e?style=flat-square)](LICENSE)

```bash
uvx --from geo-optimizer-skill geo audit --url https://yoursite.com
```

*No install, no account, no API key. Runs in seconds.*

If this saved you time, [a star on GitHub](https://github.com/auriti-labs/geo-optimizer-skill/stargazers) helps others find it.

**No terminal?** Paste your URL into the browser version instead. Same engine, free, no account:

[![Run the free web audit](https://img.shields.io/badge/Run_the_free_web_audit-geoready.dev-0D9488?style=for-the-badge)](https://geoready.dev/?utm_source=github&utm_medium=readme&utm_campaign=hero)

[![The free web audit on geoready.dev: paste a URL, get a 0–100 GEO score, nine category results and the free fixes. Live run on geoready.dev, 17 October 2026: 94/100, Excellent.](assets/web-audit.gif)](https://geoready.dev/?utm_source=github&utm_medium=readme&utm_campaign=hero-gif)

*The browser audit on geoready.dev: paste a URL, read the score, the nine category results and the free fixes. Live run on geoready.dev itself, 17 October 2026.*

<img src="assets/tui-audit.svg" alt="geo audit terminal dashboard on geoready.dev: 94/100 Excellent, nine categories with per-category scores, extra checks and top fixes" width="800"/>

[Quick Start](#quick-start) · [Free web audit, no account](https://geoready.dev/?utm_source=github&utm_medium=readme&utm_campaign=nav) · [Docs](https://geoready.dev/docs/?utm_source=github&utm_medium=readme&utm_campaign=nav-docs) · [The book](#the-book-behind-the-engine-ai-search-engineering) · [Changelog](CHANGELOG.md)

</div>

---

## What is GEO Optimizer?

**GEO Optimizer audits how ready a website is for AI answer engines** — ChatGPT, Perplexity, Google AI Overviews, Gemini, and Claude: crawler access, structured data, content and discovery signals. It scores the site 0–100 and generates the fixes. It does not observe what those engines say about you. It is free, MIT-licensed, and runs as a CLI, a Python library, an [MCP server](#mcp-server), a [GitHub Action](#cicd--fail-the-build-when-ai-readiness-drops), or an [Astro integration](#astro-integration).

*Also called GEO, AI SEO, or LLM SEO — same problem: an answer engine gives one response and cites a handful of sources. Ranking on Google does not make you one of them. Being reachable, parseable and quotable are conditions for being cited, not a promise of it.*

**20 CLI commands** · **9 scoring categories** · **27 AI crawlers checked** · **47 content checks** · **12 MCP tools** · **8 output formats** · **2,900+ tests**

### What a real audit looks like

Two runs of `geo audit` (engine 4.30.2, rubric v5), 26 November 2026. `example.com` has no robots.txt, no `llms.txt`, and no structured data. `geoready.dev` is built with this engine's own [Astro integration](#astro-integration). Excerpts, condensed from the full text output.

<table>
<tr><th>example.com</th><th>geoready.dev</th></tr>
<tr><td>

```
[███████░░░░░░░░░░░░░] 36/100
⚠️  FOUNDATION — Core elements
   missing, implement priority fixes

📋 PRIORITY NEXT STEPS:
1. [G-CANONICAL] No rel=canonical
2. [G-DATES] No valid publication
   or update date found
3. [G-BYLINE] No author found
4. Publish an optional /llms.txt
   guide for compatible tools
5. Add WebSite and Organization
   JSON-LD schema
```

</td><td>

```
[██████████████████░░] 94/100
🏆 EXCELLENT

✅ All critical citation bots allowed
✅ llms.txt found (~4382 words)
✅ 8 schema types
✅ 0 prompt-injection patterns
✅ 1/4 Knowledge Graph pillars
📋 3 next steps, e.g. more sameAs
   links (Wikipedia, Wikidata,
   LinkedIn, Crunchbase)
```

</td></tr>
</table>

Across 3,200+ sites audited through [GeoReady](https://geoready.dev/state-of-geo/?utm_source=github&utm_medium=readme&utm_campaign=benchmark) (latest audit per domain, as of 24 November 2026), the median score is **65/100**, 61% publish an `llms.txt` and 79% ship JSON-LD structured data. 48% of them land in the Foundation band (36–67), 39% in Good, 9% in Critical and 4% in Excellent. This historical benchmark combines audits performed with rubric v1 (engine 4.13 to 4.18) and v2 (4.19 and later). Scores obtained with rubric v5 are not directly comparable. Use the historical distribution as descriptive context, not as a percentile or performance benchmark for a current audit. The sample is self-selected (people who chose to audit their site), so treat it as directional, not a census of the web.

<img src="assets/benchmark.svg" alt="Chart of 3,200+ audited sites: median GEO score 65 out of 100, average 61.5, 61% publish an llms.txt file, 79% ship JSON-LD structured data. Self-selected sample, 24 November 2026." width="800"/>

<img src="assets/benchmark-bands.svg" alt="Chart of how 3,214 audited sites split across the GEO score bands: Foundation 47.9%, Good 38.9%, Critical 8.9%, Excellent 4.4%. Latest audit per domain, 24 November 2026; self-selected sample." width="800"/>

**Where does your site land?** [Run the free audit](https://geoready.dev/?utm_source=github&utm_medium=readme&utm_campaign=benchmark-chart) or run `geo audit` above.

### Then it writes the fixes

`geo fix` turns the audit into files: robots.txt rules for all 27 AI bots, `llms.txt`, JSON-LD schema, AI discovery endpoints, and meta tags. It previews by default and writes only with `--apply`. The score after fixes is the tool's own estimate, not a measured result.

<img src="assets/fix.svg" alt="geo fix on example.com: 9 fixes planned, estimated score 22/100 to 64/100" width="800"/>

Prefer no terminal? Run the same audit free at [geoready.dev](https://geoready.dev/?utm_source=github&utm_medium=readme&utm_campaign=proof-table) — no account needed.

---

## Quick Start

```bash
# Zero install
uvx --from geo-optimizer-skill geo audit --url https://yoursite.com

# Or install it
pip install -U geo-optimizer-skill

geo audit --url https://yoursite.com                   # score 0–100 + prioritized fixes
geo fix --url https://yoursite.com                     # preview robots.txt, llms.txt, schema, meta (--apply to write)
geo audit --url https://yoursite.com --threshold 70    # exit 1 below 70 — use it as a CI gate
geo citations --brand "Acme" --domain acme.com         # does AI cite you? (bring your own API key)
```

<details>
<summary><b>All 20 commands</b></summary>

```bash
# Audit a full sitemap and surface the weakest pages first
geo audit --sitemap https://yoursite.com/sitemap.xml --max-urls 25

# Compare before/after versions of a page
geo diff --before https://yoursite.com/page-old --after https://yoursite.com/page-new

# Save history, detect regressions, and show the trend
geo audit --url https://yoursite.com --save-history --regression
geo history --url https://yoursite.com

# What changed since the last snapshot? (CI: --fail-on warning)
geo drift --url https://yoursite.com

# Passive AI visibility snapshot for a domain
geo monitor --domain yoursite.com

# Ask real AI engines whether your brand is mentioned and your domain cited.
# AI answers vary run to run — sample each query 8x for a confidence interval.
geo citations --brand "YourBrand" --domain yoursite.com --topic "your product category"  # 8 samples per query by default; --runs 1 for one cheap sample

# Save or query archived AI answer snapshots, and score citation quality in one
geo snapshots --query "best GEO tool" --from 2026-03-01 --to 2026-03-30
geo snapshots --quality --snapshot-id 12 --target-domain yoursite.com

# Recurring monitoring with an HTML trend report
geo track --url https://yoursite.com --report --output ./geo-track-report.html

# Generate llms.txt from the sitemap, or check an existing one for stale URLs (exit 1)
geo llms --base-url https://yoursite.com --output ./public/llms.txt
geo llms --base-url https://yoursite.com --check-drift

# Generate or analyze JSON-LD schema
geo schema --type website --name "Your Site" --url https://yoursite.com
geo schema --file index.html --analyze

# Site-level and diagnostic tools
geo coherence --sitemap https://yoursite.com/sitemap.xml   # cross-page terminology consistency
geo authority --sitemap https://yoursite.com/sitemap.xml   # topical authority: clusters, pillars, depth
geo logs --file access.log                                  # AI crawler activity from server logs
geo access --url https://yoursite.com                       # browser vs AI-bot access simulation
geo perception --url https://yoursite.com                   # what an AI would extract from the page
geo align --url https://yoursite.com --prompts prompts.txt  # how much of each prompt the page text covers (lexical, no LLM)
geo lint --url https://yoursite.com                         # statistics without a source, promises without a caveat (heuristics)
geo fanout --url https://yoursite.com --topic "your product"  # price, comparison, reviews, how-to: which follow-ups the page covers
geo fidelity --answer answer.txt --source https://cited.example/page  # does each cited page carry the words of the sentence it supports
```

Guides for most commands live in [`docs/`](docs/). Provider setup for `geo citations` (Perplexity, OpenAI, Anthropic, Groq, Gemini, MiniMax, DeepSeek, and SerpBase for the real Google SERP + AI Overview): [docs/llm-providers.md](docs/llm-providers.md).

</details>

---

## After the one-shot audit

`geo audit` is a snapshot. It can't tell you that your score dropped after last Tuesday's deploy, or whether citations started appearing once your fixes shipped. `geo history`, `geo drift`, and `geo track` help — but only when someone remembers to run them.

The hosted platform runs the same engine on a schedule, so the watching happens without you:

- **Free plan** — audits, your last 5 reports, and one real AI answer check a week (Perplexity).
- **Pro / Agency, from $19/mo** — weekly score monitoring, regression alerts, multi-site portfolios, client reporting. [Pricing](https://geoready.dev/pricing/?utm_source=github&utm_medium=readme&utm_campaign=bridge).

[**Create a free account**](https://app.geoready.dev/signup/?utm_source=github&utm_medium=readme&utm_campaign=bridge) · [Free web audit, no account](https://geoready.dev/?utm_source=github&utm_medium=readme&utm_campaign=bridge) · [Get the free 160-page GEO Readiness Manual](https://geoready.dev/geo-readiness-manual/?utm_source=github&utm_medium=readme&utm_campaign=bridge)

Same engine everywhere: the platform adds what a local CLI cannot — server-side monitoring, history, and team features.

<details>
<summary><b>Open source vs hosted — the full comparison</b></summary>

| | GEO Optimizer (this repo) | [geoready.dev](https://geoready.dev/?utm_source=github&utm_medium=readme&utm_campaign=comparison-head) Free | GeoReady Pro / Agency |
|---|---|---|---|
| **Access** | MIT, runs locally | Web audit, no account | [Self-serve sign-up](https://app.geoready.dev/signup/?utm_source=github&utm_medium=readme&utm_campaign=comparison) |
| **Best for** | Developers, CI/CD, automation | Quick checks, SEO specialists | Ongoing clients, multi-site portfolios |
| **What you get** | Full engine, JSON output, all 20 commands | Single-URL score, [free tools](https://geoready.dev/tools/llms-txt-generator/?utm_source=github&utm_medium=readme&utm_campaign=comparison-tools) | Monitoring, score history, regression alerts, agency reporting |
| **Price** | Free forever | Free forever | From $19/month — [pricing](https://geoready.dev/pricing/?utm_source=github&utm_medium=readme&utm_campaign=comparison-pricing) |

</details>

---

## Is AI citing you? Ask it directly.

`geo citations` sends the questions your customers ask to real answer engines, then reports whether your brand is mentioned, whether your domain is cited as a source, and which competitors are cited instead.

<img src="assets/citations.gif" alt="geo citations demo — is your brand cited by ChatGPT and Perplexity?" width="800"/>

Two honest caveats, both built into the tool:

- **Answers are not deterministic.** The same question can cite different sources on each run. By default every query is sampled eight times and the report carries a confidence interval instead of a single yes/no; `--runs 1` asks once and costs an eighth.
- **Not every API shows sources.** Perplexity Sonar returns the real source URLs. OpenAI, Anthropic, and Groq only reveal what the model already knows about your brand. Google AI Overviews is a SERP feature, not a model, so `--provider serpbase` observes the real Google results page instead.

---

## What it checks

| Area | Points | What GEO Optimizer looks for |
|------|--------|------------------------------|
| **Google AI readiness** | /20 | Indexing, snippets, canonical, dates, byline, links, viewport, sitemap, and manual generative-AI control |
| **Robots.txt** | /14 | Googlebot and citation-bot access; found 3 + citation bots allowed 11 |
| **Schema JSON-LD** | /14 | Validity, richness, FAQ, Article, Organization, WebSite, and visible name match |
| **Content** | /14 | H1, statistics, links, word count, heading hierarchy, lists/tables, front-loading, image alt coverage |
| **Brand & Entity** | /12 | Brand coherence, Knowledge Graph, about/contact, geo identity, topic authority |
| **Meta Tags** | /11 | Title, description, and Open Graph; canonical is scored by G-CANONICAL |
| **llms.txt** | /6 | Found, sections, links, and llms-full.txt; useful to other AI agents, ignored by Google Search |
| **Signals** | /6 | `<html lang>`, RSS/Atom feed, valid freshness |
| **AI Discovery** | /3 | `ai.txt`, `summary.json`, and markdown negotiation |

**Score bands:** 86–100 Excellent · 68–85 Good · 36–67 Foundation · 0–35 Critical. Rubric v5 is the default (v2 until 4.26.x, so a score from before it is not comparable with one after); use `--score-version 2` for the old default, `--score-version 1` for legacy v1 comparisons, `--score-version 3` for the rubric that scores a missing robots.txt as full access, `--score-version 4` for v3 plus schema points that apply by page type, `--score-version 5` (the default) for v4 plus a robots check judged on the audited page and a stricter schema visibility check, and `--score-version 6` (opt-in) for v5 plus an access gate that caps the score of a page AI crawlers cannot read. Every weight is in [`models/config.py`](src/geo_optimizer/models/config.py). Full rubric: [docs/scoring-rubric.md](docs/scoring-rubric.md).

<details>
<summary><b>Beyond the score: 10 more checks</b></summary>

**Negative Signals** can deduct up to 5 points. The other checks are informational and do not change the score.

| Check | What it detects |
|-------|-----------------|
| **Negative Signals** | 8 anti-citation signals: CTA overload, popups, thin content, empty/placeholder links, keyword stuffing, missing author, boilerplate ratio (`--check-links` also verifies that internal link targets resolve) |
| **CDN Crawler Access** | Does Cloudflare/Akamai/Vercel block GPTBot, ClaudeBot, PerplexityBot? |
| **JS Rendering** | Is content accessible without JavaScript? SPA framework detection |
| **Prompt Injection Detection** | 8 manipulation patterns: hidden text, invisible Unicode, LLM instructions, HTML comment injection, monochrome text, micro-font, data-attr injection, aria-hidden abuse |
| **Trust Stack Score** | 5-layer trust aggregation (Technical, Identity, Social, Academic, Consistency) — grade A–F |
| **RAG Chunk Readiness** | Section word counts, definition openings, heading boundaries, anchor sentences |
| **Content Decay Prediction** | Temporal, statistical, version, event, and price decay patterns — evergreen score 0–100 |
| **Platform Citation Profile** | Per-platform readiness scores for ChatGPT, Perplexity, Google AI |
| **Multimodal Readiness** | Alt coverage, captions, VideoObject/AudioObject schema, subtitle tracks, transcripts |
| **WebMCP Readiness** | WebMCP (W3C draft, Chrome origin trial): `registerTool()` calls, declarative `toolname` attributes (explainer only), `potentialAction` schema |

Plus a separate **Citability Score** (0–100) built from 47 content checks, 9 of them taken directly from the methods tested in the [KDD 2024 GEO paper](https://arxiv.org/abs/2311.09735). Method list: [docs/geo-methods.md](docs/geo-methods.md).

</details>

**Topic authority** — answer engines map entities across a site, not single pages. `geo authority` clusters your pages by topic and scores depth, interlinking, and pillar pages:

<img src="assets/authority.gif" alt="geo authority demo — site-level topical authority score and recommendations" width="800"/>

---

## Show your GEO score

A live badge for your README — like a coverage badge, for AI visibility:

![GEO Score](https://geoready.dev/badge?url=https://geoready.dev)

```markdown
[![GEO Score](https://geoready.dev/badge?url=https://yoursite.com)](https://geoready.dev?utm_source=badge)
```

Re-audited and cached hourly. No account needed. Colors: 86–100 green · 68–85 cyan · 36–67 yellow · 0–35 red.

---

## Integrations

### CI/CD — fail the build when AI-readiness drops

Treat AI visibility like test coverage. The GitHub Action scores your site, fails the build below a threshold, and uploads findings to the Security tab:

```yaml
# .github/workflows/geo.yml
- uses: Auriti-Labs/geo-optimizer-skill@v4.34.1
  with:
    url: https://yoursite.com
    min-score: 70        # fail the build below 70
    format: sarif        # findings in the GitHub Security tab
```

Any CI that runs Python works (GitLab, Jenkins, CircleCI). For longitudinal checks: `geo drift --url … --fail-on warning`. Output formats: `text`, `json`, `rich`, `html`, `pdf`, `sarif`, `junit`, `github`. The JSON format is the stable integration contract — see [docs/json-contract.md](docs/json-contract.md).

`--format html` writes a self-contained report you can hand to a client. This one is the real report for geoready.dev:

<img src="assets/html-report.png" alt="GEO Optimizer HTML report for geoready.dev — score 91/100, per-category results, and recommendations" width="560"/>

### MCP Server

Use GEO Optimizer from Claude, Cursor, Windsurf, or any MCP client:

```bash
pip install "geo-optimizer-skill[mcp]"
claude mcp add geo-optimizer -- geo-mcp
```

Then ask: *"audit my site and fix what's missing."*

#### What runs where

| Where | What it does | What it needs |
|-------|--------------|---------------|
| MCP server (`geo-mcp`) | Audits, content citability, crawler access, schema, comparison and fixes. It does not query answer engines, so it cannot tell you whether a live answer cites you. | Nothing beyond the install |
| CLI `geo citations` | Sends questions to answer engines and reports mentions and cited sources. | Your own provider API key; the provider bills you |
| [GeoReady](https://geoready.dev/?utm_source=github&utm_medium=readme&utm_campaign=limits) (hosted service, separate from this package) | Scheduled monitoring, score history, alerts and several domains in one account. | An account |

#### Claude Code plugin

Installs the skill and the MCP server in one go, no files to copy:

```text
/plugin marketplace add Auriti-Labs/geo-optimizer-skill
/plugin install geo-optimizer@geoready
```

On Claude Code 2.1.275 or later one step is enough: `/plugin install geo-optimizer --marketplace Auriti-Labs/geo-optimizer-skill` (the shell form, `claude plugin install ...`, needs 2.1.292). The plugin starts `geo-mcp` with `uvx`, so [uv](https://docs.astral.sh/uv/) must be on your `PATH`. It does not install the `geo` CLI the skill runs: the skill's preflight asks for it.

<details>
<summary><b>12 MCP tools</b></summary>

| Tool | Purpose |
|------|---------|
| `geo_audit` | Full audit with score + recommendations |
| `geo_fix` | Generate fix files |
| `geo_llms_generate` | Generate llms.txt |
| `geo_citability` | Content citability analysis (47 checks) |
| `geo_schema_validate` | Validate JSON-LD |
| `geo_compare` | Compare multiple sites |
| `geo_gap_analysis` | Explain the gap between two sites and prioritize fixes |
| `geo_ai_discovery` | Check AI discovery endpoints |
| `geo_check_bots` | Check bot access via robots.txt |
| `geo_trust_score` | 5-layer trust signal aggregation |
| `geo_negative_signals` | 8 anti-citation signal detection |
| `geo_factual_accuracy` | Audit unsourced claims, contradictions, and broken citations |

</details>

### Python API

```python
from geo_optimizer import audit            # or audit_async

result = audit("https://example.com")
result.score                    # int, 0–100
result.band                     # "critical" | "foundation" | "good" | "excellent"
result.citability.total_score   # int, 0–100
result.score_breakdown          # {"robots": ..., "llms": ..., ...}
result.recommendations          # list of prioritized fixes
```

### Astro Integration

Generates `llms.txt`, `/.well-known/ai.txt`, and `/ai/summary.json` from your built routes at build time, and never overwrites hand-curated files. geoready.dev builds with it. Install it from npm:

```bash
npm install astro-geoready
```

```js
// astro.config.mjs
import { defineConfig } from 'astro/config';
import geoReady from 'astro-geoready';
export default defineConfig({
  site: 'https://yoursite.com',
  integrations: [geoReady({ siteName: 'Your Site' })],
});
```

### More

- **AI context files** — load GEO expertise into Claude Projects, ChatGPT, Cursor, Windsurf, or Kiro from [`ai-context/`](ai-context/).
- **Plugins** — add custom checks through the `geo_optimizer.checks` entry point. Example: [`examples/example_plugin.py`](examples/example_plugin.py).

---

## Research foundation

| Paper | Venue | What it found |
|-------|-------|---------------|
| [GEO: Generative Engine Optimization](https://arxiv.org/abs/2311.09735) | **KDD 2024** | 9 methods, evaluated on GEO-bench (10,000 queries). The best (citing sources, adding quotations, adding statistics) raised source visibility by up to 40%. Gains were largest for lower-ranked sources. |
| [AutoGEO](https://arxiv.org/abs/2510.11438) | arXiv preprint (2025) | Rules extracted automatically from engine preferences: on average about 36% over the strongest KDD method (about 21% for the smaller AutoGEO-Mini). |
| [C-SEO Bench](https://arxiv.org/abs/2506.11097) | **NeurIPS D&B 2025** | Most content-rewriting tricks do not work. Ranking the source matters more than rewriting it. |

That finding is consistent with how the tool is weighted: GEO Optimizer puts most of its weight on whether crawlers can reach and parse a page (robots.txt, `llms.txt`, schema, meta) and treats content rewriting as the smaller lever. It measures readiness signals; it cannot guarantee that any engine will cite you, and it says so.

The full reasoning behind each signal and weight is written up in the book below.

---

## The book behind the engine: *AI Search Engineering*

**AI Search Engineering — A Technical Guide to Generative Engine Optimization (GEO), AI Citations, and Agent-Ready Websites**
Juan Camilo Auriti · 992 pages · English · 10 September 2026 · ISBN 979-8172934568

**The book explains the reasoning; this engine runs it.** The scoring weights, the eight signal categories, and the evidence classification described in print are rubric v1, still implemented in this repository and available with `--score-version 1`. Rubric v2 adds a Google AI readiness category built on Google's own documentation; rubric v5 is the default since 4.27.1.

It treats GEO as an engineering discipline rather than a collection of tricks, organized around the path a page travels before it can be cited. Each stage maps to something you can run here:

| # | Stage in the book | Where the engine checks it |
|---|-------------------|----------------------------|
| 1 | Discovery | `llms.txt`, sitemap audit, AI discovery endpoints |
| 2 | Crawling | robots.txt (27 bots), CDN access, `geo access`, `geo logs` |
| 3 | Machine understanding | JSON-LD schema, JS rendering, entity signals, `geo perception` |
| 4 | Retrieval | RAG chunk readiness, `geo authority` |
| 5 | Answer generation | Citability score (47 checks) |
| 6 | Citation | `geo citations`, `geo snapshots`, `geo track` |
| 7 | Interaction | `/ai/*.json` endpoints, `.well-known/ai.txt` |
| 8 | Action | WebMCP readiness, prompt-injection detection |

It covers how answer engines discover and use web content — keeping documented behaviour separate from research findings and inference — auditing crawler access, rendering, and entity signals, engineering content for extraction without "AI-friendly" formulas, and operational GEO workflows for teams and agencies. It is written for developers, technical SEOs, consultants, agencies, product teams, and site owners who want to know what can actually be measured, implemented, and defended in AI search — no guarantees, no invented ranking factors, no hype presented as fact. Full stage-by-stage map of the book against the engine:

[**Paperback on Amazon**](https://www.amazon.it/dp/B0HJGLW5NP) · [**Kindle edition**](https://www.amazon.it/dp/B0H8K319JM) · [Book page](https://geoready.dev/book/?utm_source=github&utm_medium=readme&utm_campaign=book-page) · [Free 160-page GEO Readiness Manual](https://geoready.dev/geo-readiness-manual/?utm_source=github&utm_medium=readme&utm_campaign=book)

---

## Optional training

GeoReady Academy — AI Search Audit Sprint shows how to use GEO Optimizer Skill in a repeatable audit: fixed questions, repeated checks, stated denominators, worksheets, and reproducible technical exercises for canonical tags, noindex, and missing content.

The training is optional, for people who want to use the engine in client work. GEO Optimizer Skill stays free under the MIT licence. No feature is locked behind the course, and the Academy is not a paid version of the CLI.

Details and free preview: https://geoready.gumroad.com/l/ai-search-audit-sprint?utm_source=github&utm_medium=readme&utm_campaign=launch

---

## Related tools

GEO Optimizer scores **input-side readiness** — the signals that make a site reachable, parseable, and citable. Outside the lightweight `geo citations` check, it does not observe what engines say about a brand, and it does not cover Chinese answer engines such as Doubao, Qwen, or Yuanbao (DeepSeek is available as a `geo citations` provider).

[**OpenGEO**](https://github.com/cangqiaoGEO) is a complementary open standard focused on **output-side observation**: whether engines actually mention or cite a brand, with a published interchange format. The split — readiness vs. results — is deliberate; see [#534](https://github.com/Auriti-Labs/geo-optimizer-skill/issues/534).

---

## FAQ

**What is Answer Engine Optimization (AEO)?**
AEO is the practice of structuring a website so AI answer engines — ChatGPT, Perplexity, Google AI Overviews, Gemini, Claude — can find, understand, and cite it as the direct answer to a user's question. It is also called Generative Engine Optimization (GEO), AI SEO, LLM SEO, or AI Search Optimization.

**How do I check if ChatGPT or Perplexity cites my website?**
Run `geo citations --brand "Your Brand" --domain yoursite.com` with a Perplexity or OpenAI API key. It asks the engine customer-style questions and reports whether your brand is mentioned, whether your domain is cited as a source, and which competitors are cited instead. Perplexity returns real source URLs, so it is the only LLM provider that can report your domain as cited. OpenAI and Anthropic reveal what the model knows about your brand: a URL in their answer counts as a mention, never as a citation. No account needed for the [free web version](https://geoready.dev/tools/ai-citation-checker/?utm_source=github&utm_medium=readme&utm_campaign=faq).

**How do I improve my site's GEO score?**
Run `geo audit --url https://yoursite.com` and read the priority list, then `geo fix --url https://yoursite.com` to preview the robots.txt rules, `llms.txt`, JSON-LD schema and meta tags it would write (`--apply` writes them), and audit again. Start where the audit shows the most missing points: among the audited sites, the median score is 65/100 (24 November 2026, see the benchmark above). To see your own list without installing anything, [run the free web audit](https://geoready.dev/?utm_source=github&utm_medium=readme&utm_campaign=faq-start), or read the [free 160-page GEO Readiness Manual](https://geoready.dev/geo-readiness-manual/?utm_source=github&utm_medium=readme&utm_campaign=faq-start).

**Does GEO Optimizer guarantee that AI engines will cite my site?**
No. It measures the signals that make a site reachable, parseable, and quotable, and it tells you which ones are missing. Whether an engine cites you also depends on the question, the competition, and the engine itself — and answers change from run to run, which is why `geo citations` has `--runs`.

**Is this an llms.txt generator and checker?**
Yes. `geo llms` generates an `llms.txt` from your sitemap, `--check-drift` flags stale URLs, the audit scores its presence and depth, and the [Astro integration](#astro-integration) creates one at build time. There's also a [free online llms.txt generator](https://geoready.dev/tools/llms-txt-generator/?utm_source=github&utm_medium=readme&utm_campaign=faq).

**What is llms.txt, and does it improve AI citations?**
`llms.txt` is a Markdown file at the root of a site (`/llms.txt`) that gives language models a curated index of its most important pages. It is an organizational signal, not a proven ranking factor: no engine has documented that it improves citations. GEO Optimizer scores it because it is cheap to add and is intended to help AI systems read a site's structure.

**Is it free and open source?**
Yes — MIT licensed, free forever via `pip install geo-optimizer-skill` or `uvx`. The hosted [GeoReady](https://geoready.dev/?utm_source=github&utm_medium=readme&utm_campaign=faq) platform runs the same engine and adds monitoring, score history, and team features.

**Which AI engines does it cover?**
27 AI crawlers, including ChatGPT (GPTBot, OAI-SearchBot), Perplexity (PerplexityBot), Claude (ClaudeBot, Claude-SearchBot), and Google (Googlebot, Google-Extended), plus per-platform readiness profiles for ChatGPT, Perplexity, and Google AI Overviews.

**Is it free for commercial use?**
Yes. The MIT license permits commercial use, modification, and redistribution with no fee and no attribution beyond the license notice. Agencies can run client audits and CI gates with the CLI without any paid plan. The hosted platform is optional and separate.

**Does the CLI send my data anywhere?**
No. The CLI fetches only the URL you audit and any AI provider you configure with your own API key (`geo citations`). There is no telemetry, no phone-home, and no account requirement — the audit runs entirely on your machine.

**How long does an audit take?**
A single-URL audit runs in a few seconds. A sitemap batch depends on size and the `--max-urls` cap (default 25). The full test suite of 2,900+ tests runs in CI on every push across Python 3.10–3.14.

**Can I use it in CI/CD?**
Yes. The GitHub Action fails the build below a score threshold and can emit SARIF findings for the GitHub Security tab. Any CI that runs Python works (GitLab, Jenkins, CircleCI), and `geo drift --fail-on warning` catches regressions between deploys.

**What is the difference between GEO and AEO?**
Nothing in practice — they are two names for the same discipline. AEO (Answer Engine Optimization) emphasizes the answer engine as the target; GEO (Generative Engine Optimization) is the term used in the peer-reviewed research (KDD 2024). This tool uses both terms because its audience searches for both.

**How is it different from a traditional SEO tool?**
Traditional SEO tools optimize for Google rankings and backlinks. GEO Optimizer measures AI *citation readiness* — whether answer engines can crawl, parse, and quote your content — using signals (llms.txt, AI-bot access, schema richness, citability, topical authority) that classic SEO tools don't score. Standard technical SEO checks (meta tags, canonical URLs, Open Graph) are audited alongside them.

**What research is GEO Optimizer based on?**
The *GEO: Generative Engine Optimization* paper (KDD 2024), the *C-SEO Bench* benchmark, the *AutoGEO* preprint (arXiv 2025), plus industry studies for the remaining content checks. Every check lists its source in [docs/geo-methods.md](docs/geo-methods.md).

**Is there a book on Generative Engine Optimization?**
Yes. *AI Search Engineering: A Technical Guide to Generative Engine Optimization (GEO), AI Citations, and Agent-Ready Websites* is a 992-page book by Juan Camilo Auriti, the author of GEO Optimizer, published 10 September 2026 (ISBN 979-8172934568). The scoring model it describes is the one implemented in this engine. See [the book](#the-book-behind-the-engine-ai-search-engineering).

---

## Roadmap

Focused release waves, not noisy patches: 114 releases since February 2026, currently **v4.34.1**. Next up is the v5.0 cycle — signal architecture, retrieval surface analysis, and scoring recalibration. Calendar and direction: [docs/ROADMAP.md](docs/ROADMAP.md).

---

## Contributing

```bash
git clone https://github.com/Auriti-Labs/geo-optimizer-skill.git
cd geo-optimizer-skill && pip install -e ".[dev]"
pytest tests/ -v   # 2,900+ tests, HTTP mocked
```

[Bug reports](https://github.com/Auriti-Labs/geo-optimizer-skill/issues/new?template=bug_report.yml) · [Feature requests](https://github.com/Auriti-Labs/geo-optimizer-skill/issues/new?template=feature_request.yml) · [CONTRIBUTING.md](CONTRIBUTING.md)

**Security:** every URL input is validated against private IP ranges (RFC 1918, loopback, link-local, cloud metadata) with DNS pinning before any request. Report vulnerabilities via [SECURITY.md](SECURITY.md).

---

## Sponsors

GEO Optimizer is MIT-licensed and free to use. Sponsors fund new checks and keep the engine maintained; a sponsorship does not change how any site is scored.

<!-- Sponsor logos go here, one per line, linked to the sponsor's own site. -->
*Sponsor logos: places are open.*

Packages, availability and audience numbers: **[geoready.dev/sponsors](https://geoready.dev/sponsors/)**. You can also use [GitHub Sponsors](https://github.com/sponsors/auriti).

---

## Star History

<a href="https://star-history.com/#Auriti-Labs/geo-optimizer-skill&type=Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=Auriti-Labs/geo-optimizer-skill&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=Auriti-Labs/geo-optimizer-skill&type=Date" />
    <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=Auriti-Labs/geo-optimizer-skill&type=Date" />
  </picture>
</a>

---

<div align="center">

GEO Optimizer is built and maintained by [Juan Camilo Auriti](https://www.linkedin.com/in/juancamiloauriti/) ([@JuanAuriti](https://x.com/JuanAuriti)) under [Auriti Labs](https://github.com/auriti-labs). If it saved you time, a ⭐ helps other people find it, and [GitHub Sponsors](https://github.com/sponsors/auriti) funds new research-backed checks.

[![Star on GitHub](https://img.shields.io/badge/Star_on_GitHub-%E2%98%85-facc15?style=for-the-badge&logo=github&logoColor=black)](https://github.com/auriti-labs/geo-optimizer-skill/stargazers)
[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-db61a2?style=for-the-badge&logo=GitHub-Sponsors&logoColor=white)](https://github.com/sponsors/auriti)
[![Free hosted audit](https://img.shields.io/badge/Free_hosted_audit-geoready.dev-0D9488?style=for-the-badge)](https://geoready.dev/?utm_source=github&utm_medium=readme&utm_campaign=footer)

**MIT License** · [Name and logo policy](TRADEMARKS.md) · The HTML/PDF report embeds the Stack Sans fonts under the [SIL Open Font License 1.1](src/geo_optimizer/cli/report_assets/OFL.txt)

</div>
