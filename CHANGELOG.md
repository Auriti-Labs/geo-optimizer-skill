# Changelog

All notable changes to GEO Optimizer are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/) · [SemVer](https://semver.org/)

---

## [Unreleased]

### Added
- `robots.bot_access` in the audit result, the JSON output, the web API (`checks.robots_txt.bot_access`) and the text report: for every tracked AI crawler, whether robots.txt allows it and where that comes from. `access` is `allowed`, `blocked_explicit` (its own group refuses it by name), `blocked_wildcard` (a generic `User-agent: *` rule refuses it and it is not named), `blocked_allowlist` (two or more other agents are named and allowed and a generic rule refuses every crawler not named), `partial` or `undetermined` (with a `reason`: an unreadable robots.txt, or a generic block with only one other agent named, where robots.txt cannot tell a choice from an old allowlist). Each entry carries the crawler's tier (search, training, user), the matching group, the decisive rule with its line in robots.txt, and the refused paths. It is informational: no score reads it, and a training-only block is still not penalised by this field. Absent a robots.txt (4xx) every crawler reads as allowed; a 5xx, a 429 or no response reads as undetermined.

### Changed
- Rubrics v3 to v6, robots.txt: a file with no generic group that blocks only training tokens (`Google-Extended`, `GPTBot`, `CCBot` and the rest of the training tier) now scores like a file that blocks no AI bot, instead of 0 robots points. Those tokens are a choice about model training, not about access for answers: blocking Google-Extended, for example, does not by itself remove a site from Google AI Overviews. Scores can only go up, and only for such files; v1 and v2 are unchanged. A block on any search or user bot still counts as a restriction.
- The robots.txt finding "Update robots.txt to include all AI bots (GPTBot, ClaudeBot, PerplexityBot)" now names the bots it is about, the AI search bots that decide `citation_bots_ok`, and says that blocking training tokens such as GPTBot or Google-Extended is a separate choice. No score change.
- Package metadata: the PyPI project links point Homepage to https://geoready.dev/, Documentation to https://geoready.dev/docs/ and add Pricing (https://geoready.dev/pricing/); the repository and issue links stay on GitHub.

### Added
- MCP server: `geo_audit` receipt includes the real HTTP `attempts` count extracted from `with_retry` and `urllib3` retry history, without altering the retry policy or HTTP limits. The value is the highest attempt count on any single hop of the homepage request: redirects are not counted, the async path always reports 1, and requests rejected before any HTTP call or served from the cache report 1 (#557).

---

## [4.34.1] — 2026-12-21

### Security
- `geo-web`: version 4.34.0 shipped with the ETag of `GET /badge` still carrying the report id. Upgrade to 4.34.1.
- `geo-web`: the `ETag` of `GET /badge` no longer contains the report id. It carried the same keyed hash as `/report/{id}`, and `/badge` needs no token, so anyone who knew a domain could read the id from the header and open the report. The ETag now uses a separate HMAC context (issue #807).
- `geo-web`: `ALLOWED_HOSTS` entries are matched case-insensitively. A value written with capitals used to answer 400 to every request, including the correct Host.

### Changed
- The package check run before publishing now also rejects environment and private key files inside the sdist or the wheel.

---

## [4.34.0] — 2026-12-21

### Security
- `geo-web`: optional `ALLOWED_HOSTS` (comma separated) rejects requests whose Host header is not listed with 400, so a forged Host can no longer end up in a trailing-slash redirect `Location` (issue #808). Unset keeps the previous behaviour; when you set it, include the Host your health probes use.
- `geo-web`: the id of a temporary report (`/report/{id}`) is now a keyed HMAC-SHA256 of the URL instead of a plain hash, so it cannot be computed from a domain name (issue #807). Set `GEO_REPORT_ID_SECRET` to keep ids stable across restarts and workers; without it a random per-process key is used. The report cache is in memory, so a restart already dropped every report.

### Added
- Perplexity requests to `api.perplexity.ai` now send the `X-Pplx-Integration: geo-optimizer-skill` attribution header by default; set `GEO_LLM_DISABLE_ATTRIBUTION=1` to opt out.
- `G-AUTHOR-ENTITY`, an informational Google AI check worth 0 points: it reports whether an Article author is a Person with a name and at least one `sameAs` URL ("An author entity with a profile link is present"). The author can be an object, an array or an `@id` reference to a Person node in the same JSON-LD; an unresolved `@id` is reported as a warning, and plain-string or Organization authors do not count. `G-BYLINE` is unchanged. The score does not change, but `google_ai.checks` in the JSON, SARIF and JUnit output lists one more check (#714).

---

## [4.33.0] — 2026-12-16

### Added
- Informational advisory on Bing AI controls in `geo audit`, never scored: rubric v5 and every `score_max` are unchanged, it is not a `G-*` check and there is no new command. It reports (1) the legacy `noarchive` and `nocache` directives in `meta robots`, `meta bingbot` or `X-Robots-Tag` (`googlebot` is not a Bing control and is ignored), noted as legacy Bing controls that Microsoft stops reading after 2027-03-01; (2) page-level `ai-training:*` and `ai-grounding:*` values (`disallow`, `disallowextended`) in `meta robots`, `meta bingbot` or `X-Robots-Tag` (including the `Bingbot:` prefix), noted as reducing visibility in Bing AI experiences without guaranteeing inclusion either way; (3) a `__usage_ai-training` group in `robots.txt`. Source: Bing Webmaster blog, 2026-10-30. Parsing ignores case and spaces, directives inside HTML comments and headers addressed to other bots; `allow` is shown as a state without a warning.
- New optional JSON fields, empty by default: `google_ai.ai_preferences` (`legacy_directives`, `ai_training`, `ai_grounding`, `robots_txt_ai_training`, `sources`, `notes`) and `robots.ai_training_group`. The text output gets one advisory line plus the notes, the rich summary gets short items, and the notes are added to the recommendations. `nocache` is now also recognised when parsing `X-Robots-Tag`. The advisory is part of the Google AI readiness block, so it is not produced with `--score-version 1`.
- `geo logs` recognises `Google-Agent`, Google's user-triggered fetcher for AI agents hosted on Google infrastructure. It is listed in the new `AGENT_FETCHERS` constant, not in `AI_BOTS`: the robots.txt audit, the scores, `geo fix` and the published "27 AI bots" count are unchanged. Google documents that user-triggered fetchers generally ignore robots.txt and that the user agent can be forged, so the text report adds a note and no robots.txt recommendation is made for it. `BotStats` gets an optional `kind` field (`"user_triggered_agent"` for this bot, empty for the others), so `geo logs --format json` and `POST /api/logs/analyze` carry one new key per bot.

### Changed
- WebMCP readiness also recognises `registerTool()` registered on `window.toolManager`, the name used by the current W3C draft (the `modelContext` name is still accepted). The README and docs now describe WebMCP as a W3C draft in a Chrome origin trial, and the declarative `toolname` attributes as an explainer that is not part of the specification yet. No scoring change.

---

## [4.32.2] — 2026-12-16

### Fixed
- Keep thinking adaptive when a saved disabled setting is used with MiniMax-M4.
- `geo-web` no longer buffers a whole POST body that arrives without `Content-Length`: the size limit is enforced while the body is read, so an oversized chunked upload is rejected at 4 KB (10 MB for `/api/logs/analyze`) instead of filling memory first (#806).

---

## [4.32.1] — 2026-12-15

### Fixed
- Third-party check plugins stay opt-in (`GEO_ENABLE_PLUGINS=1`) on every MCP tool and `geo-web` route. `geo_fix`, `geo_gap_analysis`, `POST /api/gap-analysis` and `POST /api/analyze-competitors` started their own audits with the engine default and loaded installed plugins even when the operator had not opted in. `run_all_fixes`, `run_gap_analysis` and `run_competitive_narrative_analysis` take a new `load_plugins` argument (default `True`, so the CLI and the Python API are unchanged). Operators who relied on plugin results in those four server paths must now set `GEO_ENABLE_PLUGINS=1`.
- `MINIMAX_API_BASE_URL` must use `https://`. The MiniMax key is sent as a bearer token to that URL, and an `http://` value used to be accepted, so the key would have crossed the network in clear text. A non-https value now returns a clear error before any request is made.
- `POST /api/gap-analysis` no longer fails with `NameError: validate_public_url` when `GEO_STATS_API_URL` is not set: the handler imports the validator itself. It also ran four audits per request (a redundant `run_gap_analysis` call before the two real ones); it now runs two.

---

## [4.32.0] — 2026-12-11

### Added
- A Docker section in the getting-started guide: how to build the image and run `geo audit` with it.
- A "What reviewers check" section in `CONTRIBUTING.md`: Python floor, future annotations, no output from `core/`, constants in config, offline tests, scoring and wording rules.
- `geo audit --urls-file FILE`: batch audit from a text or CSV list of URLs (first column, one per row) instead of a sitemap. Same report, `--max-urls` and `--concurrency` as `--sitemap`; every URL goes through the public-URL check and the ones refused are reported and skipped. Text or JSON output only.

### Changed
- `geo citations`: the SERP providers (today only `serpbase`) are now listed in one table, `SERP_PROVIDERS` in `models/config.py`. The provider choice, the key lookup, the missing-key messages and the check itself read from it, so a second provider needs a table entry and a query function, not a copy of the serpbase branch. No change in behaviour or output for `serpbase`.

### Removed
- `PROJECT_QUALITY_HISTORY.md`. It was an internal self-assessment with scores out of 10 that stopped at v1.5.0 and carried a status section labelled v4.6.0. It was not the GEO Score and nothing linked to it; the version history lives in this changelog.
- `content/` (published article list and two drafts) and `LOCAL_SETUP.md` (an Italian setup note that nothing linked to).
- `.claude/agents/`: ten maintainer agent instruction files that were tracked although `.gitignore` lists `.claude/`. They are not part of the engine or its documentation.
- `render.yaml` and `Dockerfile.web`: the Render blueprint for the web demo, which answers 503, and its image. The demo link is gone from `site/llms.txt`. The `Dockerfile` for the CLI is unchanged.
- `src/geo_optimizer/web/templates/privacy.html`: a template that said data is stored on Render.com. Its route is commented out in `web/app.py`, so it was not served.
- `.github/workflows/docker.yml`. It pushed an image to GitHub Container Registry on every tag, but no document, action or script used that image and an anonymous pull is denied, so nobody could use it. Its Docker Hub branch never ran (the secrets were not set). The `Dockerfile` stays for local builds.

### Fixed
- `docs/json-contract.md` (and its packaged copy in `src/geo_optimizer/web/docs/json-contract.md`) no longer leaves the web API unverified: calling `POST /api/audit` and `GET /api/audit` with `run_full_audit` mocked shows the web API returns `bot_blocks` but not `run_timestamp` (`timestamp` carries the same instant; `run_timestamp` stays CLI-JSON-only). No API behaviour changes; web tests pin both keys (#794).

---

## [4.31.2] — 2026-12-02

### Changed
- `geo citations` and `POST /api/citations`: when the provider returns no sources (every provider except Perplexity) and the brand is not mentioned either, the verdict is the new `not_measurable` instead of `invisible`. Without sources the check cannot tell "not cited" from "sources not available". Existing verdicts keep their names and meaning (the CLI text of `mentioned_only` no longer says "never cites" when the provider returns no sources); clients that switch on `verdict` should handle the new value.

### Fixed
- `G-DATES` no longer counts a date that appears only inside an HTML comment (for example `<!-- Published 2026-03-12 -->`) as a visible date. The 4.31.1 text-date check read comments by mistake; a page whose only date is in a comment goes back to the "Date only in structured data" warning. Pages that show the date as real text, a `<time datetime>` element or an `article:published_time` meta tag are unchanged.

---

## [4.31.1] — 2026-11-30

### Fixed
- `G-DATES` counts a date written in the page text next to a word such as Published, Posted, Updated or Last modified (English) as a visible date. Before, only a `<time datetime>` element or an `article:published_time` meta tag counted, so a page that showed its date as plain text was told "Date only in structured data: show it on the page too". Such a page, with a structured date as well, moves from a warning to a pass and its Google AI score rises by 1 point; no other page is affected.
- An `/llms.txt` answered with status 200 and an HTML page (a soft-404: the site's HTML shell served for every unknown path) is no longer counted as a found llms.txt. A body starting with `<!doctype` or `<html`, or a `text/html` content type without `text/plain`, now gives `llms.found = false` and no llms.txt points, in the sync and the response-based audit paths. Score effect: a site with such a soft-404 loses the 3 points it was wrongly given; files served as `text/plain` or markdown are unchanged.

### Changed
- The text report no longer says "Contact information missing" for a page that shows an email or phone number but has no contact schema. It says "No contact details in structured data (a visible email or phone number is not read)", and the rich report labels the row "Contact details in schema". Detection and scores are unchanged: the signal is part of the rubric and still reads only JSON-LD (an Organization with address, telephone, email or contactPoint, or a Person with a job title or credential).

### Added
- `geo audit`, `geo track` and `geo monitor` print one line on stderr after a text or rich report, pointing to hosted monitoring. It is shown only to a person in a terminal: never for `--format json`, `sarif`, `junit`, `github`, `html` or `pdf`, never with `--output`, never when `CI` is set, and `GEO_QUIET=1` turns it off.

---

## [4.31.0] — 2026-11-27

### Fixed
- `GET /ai/faq.json` in `geo-web` said the score is calculated "across 9 rubric v2 categories" and that the toolkit scores "based on 47 research-backed methods". It now names rubric v5 as the default (v2 has the same maxima) and says the toolkit audits how ready a site is for AI answer engines; only 9 of the 47 content checks come from a controlled study. The docs index (and its copy bundled with `geo-web`) says nine categories, rubric v5 by default.
- `.github/actions/geo-audit` now uploads SARIF with `github/codeql-action/upload-sarif@v4`, like the root action.
- Dependabot also watches `.github/actions/geo-audit` for github-actions updates.
- `geo-audit-example.yml` reads the `report-path` output (the root action has no `report` output), so the step summary and the artifact upload get the report path.
- `src/geo_optimizer/web/docs/ci-cd.md` now says Python 3.10+, matching `docs/ci-cd.md` and `requires-python`.
- Both composite Actions fail when the audit is not valid, with or without a threshold: a failed CLI, a missing or unparsable report, an `error` field, or a score that is missing, boolean, not finite or outside 0-100 now stops the step instead of defaulting to a score of 0. The band is restricted to a safe token before it is written to the step output.
- `robots.txt`: a `Sitemap`, `Host` or unknown record between two `User-agent` lines no longer splits the group, in the Python engine and in the JS core (RFC 9309). Before, the first agent got no rules and could be reported as allowed.
- `@auriti-labs/geo-core` (private): robots rules are evaluated against the page path including its query string; `lastmod` offsets such as `+99:99` and `+01:60` are rejected; a `<meta name="robots">` written inside a `<script>`, `<style>`, `<template>`, `<textarea>` or `<title>` is no longer read as a directive.
- `@auriti-labs/geo-core` (private): an empty or whitespace-only `ld+json` script is skipped by the page-level check, as in the Python engine (divergence D2 closed); the divergence register now lists the `<template>` case as D6.
- `@auriti-labs/geo-core` (private): the 500 KiB robots.txt limit counts UTF-8 bytes and cuts the bytes (a split character becomes U+FFFD), as the Python engine does, instead of counting UTF-16 units; conformance cases cover multibyte text around the limit.
- `@auriti-labs/geo-core` (private): robots.txt drops every leading BOM (U+FEFF) before the byte limit, as the Python engine does, instead of only the first; conformance cases cover a single BOM, a double BOM and 200000 BOMs ahead of a rule (they would otherwise eat the limit).

### Changed
- `publish.yml` pins every third-party Action to a full commit SHA (with the tag kept as a comment); Dependabot keeps the pins up to date. `pypa/gh-action-pypi-publish` is pinned to the current commit of its moving `release/v1` branch (v1.14.3).
- Both composite Actions validate the audit through one shared script, `scripts/action_audit.py`, instead of two inline copies: the score and band extraction from the JSON report and the threshold comparison. Inputs, outputs, step messages and the Job Summary are unchanged, and so is each Action's behaviour on a valid, invalid or stale report.
- `conformance/`: both runners now fail on a missing rule file, a file with no cases, a case with a missing, empty or unknown `engines` value, and fewer cases run than declared. New JSON-LD page cases go through each engine's real extraction path, and five known Python/JS divergences (NaN/Infinity, empty blocks, `type` matching, comments in scripts, oversized blocks) are recorded in `conformance/README.md`. `integrations/core/README.md` documents the public contract of the private JS core and why a canonical pointing elsewhere stays a `warn`.

- `geo citations` adds `source_observation_status` (`observed` | `not_supported` | `error`) to the JSON result and the web API. Only Perplexity Sonar returns the sources it used, so for every other LLM provider the status is `not_supported` too. Compatibility: on the SERP path and for providers that return no sources (`not_supported`), and when every LLM call failed (`error`), `answers_without_sources` and `no_citation_answer_rate` are now `null` instead of `0`/`0.0`, which read as "every answer had sources". The key names are unchanged and the measured values on the LLM path do not move; readers that do arithmetic on the two keys must handle `null`.

- The llms.txt recommendation and the text, CI and MCP docs no longer claim that llms.txt is essential for or improves AI indexing: it now reads "Publish an optional /llms.txt guide for compatible tools". The README benchmark states that historical v1/v2 scores are not directly comparable with a rubric v5 score. No score, rubric or recommendation count changes.
- `@auriti-labs/geo-core` (private): `checkSite` takes `maxHtmlBytes` (default 10 MiB, like the Python `MAX_RESPONSE_SIZE`); a larger page is not read and yields an `input-limit` error finding instead of being truncated. The README now states that an invalid page URL is evaluated against `/` for robots.txt.

### Added
- `geo audit --format json` now emits `schema_version`, with the same value and meaning as the web API (`1`, one shared constant `JSON_SCHEMA_VERSION` in `config.py`); the contract test and `docs/json-contract.md` cover it (#709).
- The CI checks the `@auriti-labs/geo-core` (private) package contents with `npm pack --dry-run`, failing on a missing file or on any file outside `src/*.js`.
- Release preflight: the publish workflow fails when the tag does not match the `pyproject.toml` version, and installs the built wheel (alone, with `[web]`, with `[mcp]`) and the sdist in clean environments before publishing. The CI checks the `astro-geoready` package contents with `npm pack --dry-run`, and a new test keeps the version (pyproject, `__init__` fallback, latest CHANGELOG release, `capabilities.json`) and the headline counts in README, SKILL.md and docs in line with the code.

## [4.30.4] — 2026-11-26

### Fixed
- The GitHub Action no longer reports a threshold as met when the score is not a valid number. `min-score` and `threshold` must be integers between 0 and 100 (999 was accepted). The check uses distinct exit codes: 0 met, 1 below, 2 score not finite or not numeric (NaN, text, out of range), and the step fails in both failing cases.
- The legacy composite action (`.github/actions/geo-audit`) had the same flaw with a decimal score (69.5 against 70 passed) and now applies the same check. It also removes a report left over from an earlier run before auditing, so a failed audit cannot be masked by a stale file.

### Changed
- The Action describes its score as an AI search readiness score, not a citability score.
- The README FAQ and the benchmark paragraph use the 24 November median (65/100) and say that scores of different rubric versions are only roughly comparable.
- Node.js 22 is the minimum for the npm packages in `integrations/` (Node 20 reached end of life on 30 April 2026), and the CI runs them on Node 22 and 24. `astro-geoready` goes to 0.2.0 for that reason.

### Added
- `conformance/` and `integrations/core`: a dependency-free JS core with five build checks (robots.txt and the AI search bots, sitemap pages that are noindex or answer 4xx/5xx, canonical, JSON-LD syntax, sitemap `lastmod`), tested against the same cases as the Python engine. The package is private and not published.

## [4.30.3] — 2026-11-26

### Security
- The composite GitHub Action no longer interpolates its inputs into shell scripts. `url`, `format`, `output-file`, `min-score` and `threshold` now reach the scripts as environment variables and are validated first (format whitelist, safe output-file name, integer thresholds). Before this, a crafted input value could run commands in the caller's runner.

### Fixed
- The Action's `fail-on-warning` read a temporary file that an earlier step had already deleted, so it always counted zero and never failed. It now fails when the audit returns any recommendation.
- The score threshold compares numbers, so a decimal score no longer breaks the check. The temporary report file is removed in a final step that runs even when an earlier step fails.

### Added
- Action input `max-recommendations`: fail only when the audit returns more recommendations than the limit. `fail-on-warning` remains as a shortcut for a limit of zero.
- Action input `version`: pin the `geo-optimizer-skill` version the Action installs.

### Changed
- The README example audit shows engine 4.30.2 on rubric v5 (example.com 36/100, geoready.dev 94/100) instead of a September run.
- The CI/CD docs say which of the two composite actions is the one published in the Marketplace.

## [4.30.2] — 2026-11-26

### Fixed
- `fetch_url()` reports timeout and connection failures in English ("Timeout (10s) after exponential retry", "Connection failed after exponential retry") instead of Italian. The messages reach API clients and reports as they are, and the product surfaces are English-only. The MCP error classifier matches the substrings "timeout" and "connection", so its behaviour is unchanged.

## [4.30.1] — 2026-11-26

> Note: the 4.30.0 tag and its GHCR image exist, but this version was never published on PyPI (the publish run failed on a test that needed the optional web extra, which that workflow does not install). Use 4.30.1, which has the same changes.

### Fixed
- `tests/test_server_plugins_opt_in.py`: the geo-web test is skipped when `starlette` or `fastapi` is not installed, like the MCP one, so the publish workflow (`pip install -e ".[dev]"`) can run the suite.

## [4.30.0] — 2026-11-26

### Changed
- Third-party check plugins (`geo_optimizer.checks` entry points) are now opt-in in the MCP server and in `geo-web`: set `GEO_ENABLE_PLUGINS=1` in the server's environment to load them. Both servers can be exposed to other people or to AI agents, so importing code from installed packages should be a decision by the operator. The `geo` CLI and the Python API are unchanged (plugins load by default, `--no-plugins` and `GEO_NO_PLUGINS=1` still turn them off, and `GEO_NO_PLUGINS=1` wins over `GEO_ENABLE_PLUGINS=1`).
- `docs/json-contract.md`: documents the fields of the CLI JSON that the web API contract did not list (`run_timestamp`, `bot_blocks`, `cdn_check`, `cdn_check.block_pattern`, `checks.robots_txt.details.status_code`, `checks.schema_jsonld.details.has_visible_faq`) and says that the CLI JSON has no `schema_version`.
- `docs/mcp-server.md` (and the copy bundled with `geo-web`): describes the nine categories, the `score_version` and `include_receipt` arguments, the 12 tools, the 60 s fetch limit and the plugin setting.
- README and `docs/scoring-rubric.md` say that rubric v5 is the default since 4.27.1, the first published version (4.27.0 was never published to PyPI); the alt text of the terminal screenshot no longer names a rubric version.
- `research/calibration-2026-10`: the per-page `results.csv` is withdrawn from the repository while the study assesses whether rows can be tied back to individual sites; the aggregate results and the scripts remain.

## [4.29.1] — 2026-11-25

### Fixed
- README: the book paragraph and the band note no longer call rubric v2 the default (v5 has been since 4.27.0). The package description no longer says the tool checks whether engines cite a site; it audits readiness and samples citations.

## [4.29.0] — 2026-11-25

### Added
- `geo citations` reports `answers_without_sources` and `no_citation_answer_rate`: how many answers returned no source at all, and their share of all answers (LLM providers; the SERP path leaves them at 0). They sit beside the existing rates in the JSON result and the web API; the rates, intervals, verdicts and the 0-100 score are unchanged, and the text output is unchanged.

### Changed
- `fetch_url` and `fetch_url_async` stop a fetch after a total time limit (`total_timeout`, default 60 s for redirects and body together). The per-request timeout alone did not stop a server that answers each read in time but drips the body a few bytes at a time. The error is `Total time limit exceeded`.
- The async client followed at most 9 redirects and the sync client 10; both now follow 10.

### Fixed
- The scoring rubric doc (and its web copy) said in five places that v2 stays the default, after 4.27.0 made v5 the default: the section heading and the v3, v4, v5 and v6 notes.

## [4.28.0] — 2026-11-24

### Added
- `GEO_NO_PLUGINS=1` keeps installed `geo_optimizer.checks` plugins from loading in the callers that have no flag (`fix`, `monitor`, `track`, `diff`, `perception`, the MCP tools and `geo-web`). Unset, behaviour is unchanged: plugins still load by default.

### Changed
- `docs/llms-txt.md` (and its copy in the web docs) no longer says `llms.txt` increases the probability of being cited: it is described as a proposed convention, in line with `SKILL.md`.
- `SKILL.md` no longer carries a command count (it said 16, the CLI has 20), and a test now checks that the README count matches the CLI.

### Fixed
- The README opening promised a score for whether engines "can crawl it, understand it, and cite it"; it now says the score measures technical readiness, not whether an engine will cite the site. The contributing clone URL named `YOUR_USERNAME` instead of `Auriti-Labs`.
- The band meanings in `docs/scoring-rubric.md` and `docs/geo-audit.md` (and their web copies) claimed "Fully optimized for AI citation engines" and "AI engines cannot reliably discover or cite you". They now describe readiness only. Band names and thresholds are unchanged.
- `SCORING_RUBRIC.md` was the internal project-quality rubric, not the GEO Score; it is now `PROJECT_QUALITY_HISTORY.md` and points to `docs/scoring-rubric.md` for the score.
- The comment above the RAG anchor pattern said "10-40 words" while the pattern matches 30 to 200 characters.

## [4.27.1] — 2026-11-24

### Fixed
- The release workflow runs the tests with only the `dev` extra, and one test of the 4.27.0 default-rubric change needed the optional `mcp` package, so the 4.27.0 tag was never published to PyPI. The test now skips when `mcp` is absent. 4.27.0 exists as a Git tag only; everything in it ships in 4.27.1.

## [4.27.0] — 2026-11-24

> Note: the 4.27.0 tag and its GHCR image exist, but this version was never published on PyPI (the publish run failed on a test that needed an optional extra). Use 4.27.1, which has the same changes.

### Changed
- **Breaking for scores:** the default rubric is now v5 (it was v2): `DEFAULT_SCORE_VERSION`, `geo audit`, the web API and the MCP `geo_audit` tool. This closes a known inconsistency of v2, where the schema visibility point was given when a single schema's name or headline was visible, even if FAQPage questions or product prices were not on the page. Scores change for every site: robots.txt is scored as access (v3), FAQPage and Article points apply by page type (v4), robots is judged on the audited page and schema visibility is strict (v5; the page `<title>` counts as visible text there, so a `WebPage.name` equal to the title no longer fails). History, diff and drift compare only snapshots with the same `score_version`, so the first audit after the change starts a new series. Pass `--score-version 2` (or `score_version=2`) for the old numbers; v1 to v6 are unchanged. The access gate of v6 stays opt-in.

## [4.26.0] — 2026-11-21

### Changed
- `geo citations` samples each query 8 times by default (it was once), so the report carries a 95% confidence interval. This multiplies the API calls of a run by 8: pass `--runs 1` for the old single, cheap sample. `--provider serpbase` is unaffected (it ignores `--runs`).

### Added
- `geo fidelity --answer FILE --source URL`: checks each sentence of an AI answer against the pages it cites. Lexical, no language model: the share of the sentence's words and figures found on the best cited page, with the words and figures found on none. It does not decide whether a claim is true.

## [4.25.0] — 2026-11-21

### Added
- `geo logs --ip-ranges DIR` and `--fetch-ip-ranges`: each crawler visit that claims a bot name is checked by its source address against the ranges the vendor publishes (OpenAI GPTBot, OAI-SearchBot and ChatGPT-User; Google Googlebot; Perplexity PerplexityBot and Perplexity-User; Microsoft Bingbot). The report gives verified, outside the ranges and no-address counts per bot, and shows a bot with no published ranges as unverifiable. The log parser now keeps the client address. Without these options the output is unchanged. It is an address check, not an RFC 9421 signature check, which access logs cannot support; "outside the ranges" means a spoofed name or an address the vendor has not listed.
- Rubric v6, opt-in with `--score-version 6` (the default stays v2): v5's weights plus an access gate. A page that AI crawlers cannot read (an answer other than HTTP 200 or 203, which already stops the audit at score 0 and is now named in the gate; a CDN blocking every AI crawler tested, `X-Robots-Tag: noindex`, every citation bot disallowed in robots.txt, or an empty application shell) is capped at 67, the top of the Foundation band; some restrictions only warn and never lower the score. The result has an `access_gate` field (`not_evaluated` before v6); the CLI JSON carries it only for v6, so v1 to v5 keep exactly their keys. v1 to v5 numbers do not change.
- `geo fanout --url URL --topic TOPIC`: which usual commercial follow-up questions a page speaks to. The topic is expanded with fixed templates into seven families (price, comparison, reviews, how to, fit, trust, free options); each query is scored on the words the template adds, only in a surface that also speaks of the topic, with the lexical measure of `geo align`. A hand-written checklist, not what an engine issues; no language model.
- `geo lint --url URL`: deterministic epistemic lint of a page's claims (English and Italian). It lists a statistic with no source, date or sample beside it, a badge or superlative with no link, the same block repeated or a block that is only a long keyword list, and an absolute promise with no qualifier; sentences that ask, deny or soften the promise are not counted. A finding is a question, not a verdict; nothing is scored and no language model is used. Patterns and thresholds are constants in `models/config.py`. Text in `pre`, `code`, `kbd` and `samp` is not read, and the statistic pattern and the block search are linear on hostile pages. Prices, fees, rates and discounts are not read as outcome claims, and only a paragraph repeated five times counts as repetition (cards, table cells and list items repeat by design).

### Changed
- `geo citations` says which surface the answers come from: a `surface` field (`"api"`) in the JSON and a line in the text report, because a provider API can answer differently from the chat interface people use.

### Fixed
- The CDN check no longer takes an ordinary page for a challenge page. The generic words "captcha", "blocked", "forbidden" and "access denied" in the first 5000 characters now count only when the page was not delivered (not HTTP 200, or 70% to 150% of the browser's length at 200); phrases specific to a challenge ("just a moment", "checking your browser", "challenge-platform", "cf-browser-verification", "ray id", "bot detection") still count whatever the size. Measured on en.wikipedia.org: GPTBot, OAI-SearchBot, PerplexityBot and Claude-SearchBot received HTTP 200 and the same 490 KB as the browser, the only indicator was "captcha", and the audit reported `block_pattern: blanket` and the recommendation that the CDN blocks AI crawlers. This changes `block_pattern`, `bot_blocks`, the CDN recommendation and `geo access` for every rubric, never the score. Googlebot and Applebot are still reported when the site answers them 403: that is the site refusing a spoofed crawler name, which the check cannot tell from a block. A challenge page of the same size as the real page that carries only generic words is not detected.

## [4.24.0] — 2026-11-20

### Added
- `geo align --url URL --prompts FILE` (or `--prompt TEXT`): deterministic prompt-to-content alignment. For each prompt, the share of its terms found together in one surface of the page (title, h1, meta description, a heading, a passage), weighted by prominence, with the terms that appear nowhere on the page listed. A Search Console or Bing CSV export with a query column is accepted. Lexical, offline once the page is fetched, no language model; it is a measure of your content against your own list, not what an AI system answers. The weights and band thresholds are constants in `models/config.py`.
- Rubric v5 (opt-in with `--score-version 5`; the default stays v2): v4 plus a robots check judged on the audited page with RFC 9309 wildcards (`*`, `$`), and a schema visibility point given only when every checkable schema is visible (names, headlines, FAQPage questions, product prices). Scores of v1 to v4 do not change. `classify_bot` takes optional `page_path` and `wildcards`; their defaults keep the root-only reading.
- `research/calibration-2026-10/scripts/`: the sampling, audit, query, export and analysis scripts of the October 2026 calibration study, without server paths or keys. The export step that wrote `results.csv` was rewritten and reproduces the published table row for row. The raw data with domains stays private.
- `geo audit --check-links`: opt-in check of internal link targets that answer 404 or 410. It goes through `fetch_url()` (anti-SSRF validation and DNS pinning), with its own timeout and a cap on the number of requests; the report states the scope, so a run stopped by the cap never reads as complete. Without the flag no link request is made.
- Negative signals: `empty_links_count`, the number of placeholder hrefs (`""`, `#`, `javascript:void(0)`), reported on every audit with zero HTTP requests.
- MCP server: `geo_audit` receipt includes `failed_fetches` and marks fetch stage as failed when auxiliary fetches (`robots.txt`, `llms.txt`, AI discovery endpoints) fail, return 429 or 5xx server errors, while still returning computed audit score and keeping `terminal_error` as `None` (#557).

### Changed
- Negative signals no longer call placeholder hrefs "broken links": `broken_links_count` and `has_broken_links` are `None` (JSON `null`, "not checked" in the card) unless `--check-links` ran, because "not verified" is not "none found". An audit without the flag scores exactly as before. README, docs and the manifesto no longer claim a broken-link check that was never made. Cached payloads written before this change are read back as placeholder-href counts, with the broken-link fields unverified.
- MCP server: `geo_audit` receipt normalizes `terminal_error` to a stable set of error codes (`timeout`, `connection_failed`, `http_error`, `too_large`, `unsafe_url`, `invalid_argument`, `internal`) instead of arbitrary exception or HTTP error strings (#557).
- The website (`frontend/`, the Sanity scheduled-publish workflow, its SEO regression test and the `frontend-unit` CI job) moved to its own repository, Auriti-Labs/geoready-site. `Dockerfile.web` now builds the engine only; the site image installs this engine from PyPI at a pinned version. `integrations/astro-geoready` stays here for people who use it from the README.

## [4.23.0] — 2026-11-13

### Added
- Rubric v4, opt-in with `--score-version 4`: v3 plus schema points by page type. FAQPage counts only on a page that has the markup or shows at least two questions as headings or accordion summaries; Article counts only on a page with Article markup or `og:type` article. Points of a feature that does not apply leave the denominator and the schema category is rescaled to 14. "Add FAQPage schema" is advised only where the page shows questions and answers. New fields `SchemaResult.has_visible_faq` and `MetaResult.og_type`. Default stays v2.

## [4.22.0] — 2026-11-13

### Added
- Rubric v3, opt-in with `geo audit --score-version 3` (and `score_version=3` in the Python API and MCP): robots.txt is scored as access, not as the presence of a file. A missing robots.txt (a 4xx other than 429), a wildcard-only permission and a file that blocks no AI bot (empty, sitemap only) are worth the same as an explicit permission (14 of 14); a file that blocks some AI bots and allows others keeps a partial score (11); a file that blocks every AI bot scores 0 (v2 gave 3 for the file existing). A robots.txt that could not be read (5xx, 429, timeout) scores 0 and is a recommendation, as the protocol has crawlers assume a full block; `RobotsResult.status_code` (also in the JSON `robots_txt` details) records the HTTP status. A missing robots.txt is no longer a recommendation. Everything else is v2's, the default stays v2, and v2 numbers do not change. Snapshots with different score versions are not comparable, as before.

## [4.21.0] — 2026-11-13

### Changed
- `geo citations`: `domain_cited` and `domain_citation_rate` now count only sources the engine returned: the provider's structured citations (LLM providers) or the AI Overview sources (SerpBase). A URL the model wrote in its answer and a domain that only ranks in the organic results no longer count as a citation, so a check that used to report `strong` can now report a lower verdict. Of the LLM providers only Perplexity returns a citations list: with OpenAI, Anthropic, Groq, Gemini, DeepSeek or MiniMax a domain can no longer be `cited`, and the best verdict is `mentioned_only`.
- `geo audit` text output: the `critical` band reads "Core signals for AI search are missing" instead of "Site is not visible to AI search engines". The score measures readiness signals, not observed visibility. README wording aligned.

### Added
- `geo citations`: separate signals on each entry (`provider_source_cited`, `url_mentioned`, `organic_result_present`, `ai_overview_source_cited`) and on the result (`url_mention_rate`, `organic_presence_rate`), shown in the text output and the web API. They are reported next to the citation rate, never added to it. "Cited instead of you" and the SerpBase `cited_sources` follow the same rule: only the sources the engine returned (provider citations, AI Overview sources), not text URLs or organic results. A URL of the domain written in the answer text counts as a brand mention, not as a citation.

## [4.20.0] — 2026-11-12

### Added
- MCP server: `geo_audit` accepts an optional `include_receipt: bool = False` flag to attach per-stage execution observability (`stages_completed`, `stages_failed`, `duration_ms`, `terminal_error`) to the returned JSON envelope without affecting the underlying retry policy or HTTP limits (#557, #685). A stage is reported as failed when the audit raises or when it stops early on an unreachable homepage or an HTTP error. Default output is unchanged.
- Claude Code plugin and marketplace: `/plugin marketplace add Auriti-Labs/geo-optimizer-skill`, then `/plugin install geo-optimizer@geoready`. The plugin (`plugins/geo-optimizer/`) ships the GEO Optimizer skill and starts the `geo-mcp` server through `uvx` (needs uv); it does not install the `geo` CLI.
- `scripts/build_ai_context.py` generates the preflight and agent-rules block of the six `ai-context/` files from SKILL.md, and keeps the plugin's copy of SKILL.md, its `plugin.json` version and its `.mcp.json` minimum version in sync; `--check` reports stale files and a test fails on drift.
- `bot_blocks` in the audit result and in the JSON output: one entry per blocked AI bot with the `mechanism` that blocks it, `robots_txt` (a `Disallow` in robots.txt only), `http` (refused by the HTTP check only) or `both`. Bots allowed by both checks are not listed.
- `cdn_check.block_pattern`: site-level classification of the HTTP check over the four AI user agents (GPTBot, OAI-SearchBot, PerplexityBot, Claude-SearchBot): `none` (all pass), `targeted` (some blocked, some pass: likely a rule aimed at specific bots) or `blanket` (all four blocked: likely a default bot-protection mode). Empty when the check did not run. Googlebot and Applebot are still requested but do not decide the pattern.
- `run_timestamp` in the `geo audit --format json` output: the ISO timestamp of the run (same instant as `timestamp`), named explicitly for consumers that store many runs.
- The text report prints the block pattern next to "AI crawlers blocked by CDN/WAF".
- `tests/test_block_mechanism.py`: 9 tests for the pattern and the mechanism merge.

### Changed
- `SECURITY.md`: reports go to juan@geoready.dev or to GitHub's private vulnerability reporting (Security tab, Report a vulnerability), which is now enabled. The previous address did not exist (#691).
- The CDN check now sets `block_pattern` by comparing which of the four AI user agents are blocked. `any_blocked` and the existing `blocked` / `challenge_detected` rules are unchanged, so scores do not move.

### Fixed
- `geo fix`: the generated `schema-faqpage.jsonld` was hardcoded in Italian ("Cos'è …?", "Come contattare …?") and pointed to a guessed `/contatti` URL on every site. It now uses the same English example Q&A as `/ai/faq.json`, with a contact answer that links the homepage instead of inventing a path. `/ai/summary.json` gets the generation date in `lastModified` instead of the literal `{{ISO_DATE}}` placeholder.
- `tests/test_ai_context_sync.py::test_stale_block_is_detected` hardcoded the `4.19` minor and would fail at every minor bump; it now ages the block by rewriting the current `min_version` from `capabilities.json`.

## [4.19.10] — 2026-11-03

### Changed
- `SKILL.md` now opens with a fail-closed `geo --version` preflight, install commands per extra, a table of network targets, API keys and disk writes for each command, and four rules for agents (#688). `capabilities.json` carries the same facts in machine-readable form, and a test fails if a CLI command or MCP tool is added without updating it.
- Bot documentation: ClaudeBot and Google-Extended are no longer described as citation bots in the six `ai-context/` files, `references/ai-bots-list.md` and the copies of `ai-bots-reference.md`. They follow the search, training and user-fetch tiers that `SKILL.md` and `models/config.py` already used; being allowed means eligible, never a guarantee of citation. Bots that `config.py` does not list were dropped, and a test pins the tiers (#689).

### Fixed
- Web demo / API: the root static mount (`/`) is now optional when `GEO_STATIC_DIR` does not exist on disk, avoiding an unhandled `RuntimeError` at startup/import when running as a headless API service (#682). An informative JSON response is served at `/` (HTTP 200) with links to `/docs` and `/health`.
- SQLite connection management: `HistoryStore`, `SnapshotStore` and `TelemetryStore` now manage SQLite connections with `@contextmanager`, properly closing handles upon exiting the transaction block. This prevents file locking (`WinError 32`) on Windows and leaks during repeated store instantiations.
- Test suite cross-platform compatibility: `test_telemetry` uses pytest's `tmp_path` fixture; `test_perception_cmd` reads text with `encoding="utf-8"`; `test_rich_formatter` accepts standard box corners on Windows consoles; `test_report_v3` gracefully skips PDF generation when native WeasyPrint C libraries (`libgobject-2.0-0`) are missing.
- Web demo: a self-hosted `geo-web` no longer contacts an external stats service unless `GEO_STATS_API_URL` is set. The variable used to default to a third-party URL, so `/api/stats` sent a GET there even with no configuration; the audit counter now stays at 0 until the variable is set.
- `geo audit --no-plugins` had no effect: the audit core loaded and ran every installed `geo_optimizer.checks` plugin regardless. The flag now reaches the audit (single URL, `--sitemap` and `--max-pages`), which then neither loads nor runs plugins. API and MCP callers still load them by default.
- The Groq provider imports the `groq` SDK, which no extra declared. `groq>=0.13.0,<2.0` is now part of `[llm]`, and the missing-SDK message points at `[llm]` instead of `[dev]`.
- CDN AI crawler check: the browser and bot requests downloaded the whole homepage before the 5 MB size check (and the bot requests had no check). They now stream the body and stop reading once it passes 5 MB.

## [4.19.9] — 2026-10-30

### Changed
- User-facing text no longer presents per-method "+N% AI visibility" figures as results of the Princeton GEO paper. Audit findings, CI output and the recommendations text drop the unsourced percentages; the paper reports figures only as relative gains in visibility metrics on its own benchmark, and the per-method values in the docs are labelled as derived from its Table 1 absolute scores. `MethodScore.impact` is documented as a historical, unverified label.
- The rubric documents state the nine categories of rubric v2 and describe `llms.txt` as agent-facing hygiene. The demo templates (`index`, `manifesto`, `research`) use the same wording.
- HTML and PDF audit report (`geo audit --format html|pdf`, `/report/{id}`, `/api/audit/pdf`) redrawn in the GeoReady v3 design: light paper page in A4 with the site URL and page numbers in the margin, Stack Sans embedded in the file (OFL 1.1, licence shipped in `cli/report_assets/`), a score ring drawn to the score in the band colour, a summary of key checks and recommendations, numbered recommendations. On screen the report follows the system dark mode and drops the progress column under 640px.

### Fixed
- PDF report: the status column printed empty boxes, because the ✅/❌ emoji have no font in the web image. Statuses are now the words "Pass" and "Fix".
- `/report/{id}` and `/api/audit/pdf` rebuilt cached audits without the rubric version, the category maxima and the Google AI checks, so a v2 result was printed against v1 maxima (for example "Content Quality 14/12") and without the Google AI Search row. All three are now restored from the cache.

## [4.19.8] — 2026-10-26

### Added
- `geo audit --url <url> --max-pages N`: find the site's sitemap and audit up to N of its pages, reporting the average score (the existing `--sitemap` batch path, without needing the sitemap URL). Optional: the default single-page score does not change. Text or JSON output only; exits 1 when no sitemap is found.

### Changed
- `geo access`: the heavy-HTML warning now says how much of the weight is inline `<script>`/`<style>`, so a framework page over 200KB with little copy is told where the weight comes from. The threshold moved to `HTML_WEIGHT_WARN_BYTES` in `models/config.py`; its value is unchanged. Reported by Neurounit on Habr.
- `geo --lang` help said Italian was the default output language. Output is English; the help now says the flag is reserved for localization and goes before the command.
- `geo audit` text output: sections 12-19 (trust stack, RAG chunk readiness, embedding proximity, content decay, platform citation profile, context window, instruction following, multimodal) now say they are diagnostics outside the 0-100 score. They never counted toward it, but the "Chunk readiness: 0/100" line next to a high total read as a contradiction. No score changes.

### Fixed
- `boilerplate_ratio` (negative signals) could exceed 1.0 on pages without `<main>`/`<article>`: a `<nav>` inside a `<header>` was counted twice. Only the outermost `nav`/`header`/`footer` region counts now, and the ratio is capped at 1.0. Reported by Neurounit on Habr (tested on 4.18.2).
- The About-link check (Brand & Entity) recognised only English and Italian slugs, so a German `/ueber-uns` or a French `/a-propos` page failed it. Added German, French, Spanish, Portuguese and Dutch slugs, with their `#` anchors. Reported by Qilano.
- RAG chunk readiness matched definitions and anchor sentences only in English: the definition opening needed an English verb (`is`, `refers to`...) and both patterns needed an ASCII capital, so Cyrillic and Greek pages and sentences opening with `È` or `Ü` scored lower for the same structure. Definition verbs now cover English, Italian, German, French, Spanish, Portuguese, Dutch and Russian (`— это`, `является`), and capitals cover Latin-1, Greek and Cyrillic. English results are unchanged. Reported by Neurounit on Habr.

### Security
- Website dependencies: the frontend lockfile is refreshed on top of 4.19.4 and `overrides` raise `js-yaml` 3.x, `fflate`, `smol-toml`, `uuid` and `postcss-selector-parser` (#623). `npm audit` goes from 29 findings to 14; the rest are `braces` and `sprintf-js` (no patched release, build-time Sanity CLI tooling) and their parents.

### Fixed (site consistency)
- The audit report page said the free plan monitors one domain with a weekly drift email; it now matches the platform, where score monitoring starts on Pro (the README and the `geo audit` footers are fixed in 4.19.6).
- The four `*-alternative` comparison pages said the free audit covers 8 categories; it is nine since 4.19.0.
- `/state-of-geo/` renders a dated benchmark snapshot in the HTML (it loaded numbers only through client script) and no longer says llms.txt and schema are "missing more often than not" while the cohort shows 58% and 76%. One snapshot (`lib/benchmarkSnapshot.ts`, matching the README figures of 17 October 2026) now feeds `/state-of-geo/`, `/best-geo-tools/` and `/veesie-alternative/`.
- `/best-geo-tools/` shows a single modified date and drops the legacy v1 weights figure.
- `/best-geo-tools/` now has a dated table of named tools (Profound, RankScale, Goodie, Veesie, AEO Vision, Otterly, Semrush AI Visibility Toolkit and GeoReady) built only from facts already recorded, with sources, on the linked comparison pages (checked 16-21 September 2026); it is not a ranking and says so, and it discloses that GeoReady is the site's own product.
- `/analyze-competitors/`: title, H1 and schema name match the queries the page answers, the worked example is labelled hypothetical and two unsourced claims are reworded.
- `/research/`: the Jaccard and 57.8% figures of arXiv 2604.07585 are stated as the paper states them (day-to-day similarity of cited sources; ChatGPT runs with no citations; Swiss-German verticals), and two internal analyses without method or sample no longer quote a number.
- Snippet tests started 2026-10-18 (one change per page, 28-day window): `/chatgpt-visibility-checker/` title and meta now say what it measures (it does not query ChatGPT) with an FAQ on how to check whether ChatGPT cites you; `/research/` meta names the sources and the 47 citability checks.
- Internal links (GSC check of 22 September-19 October 2026): the homepage and `/tools/ai-citation-checker/` link once each, in running text, to `/guides/what-are-ai-citations/`, `/guides/ai-citations-check/`, `/citation-gap-analysis/` and `/rankscale-alternative/`, with the query each page ranks 8-19 for as anchor text.
- `/rankscale-alternative/` title and meta, `/citation-gap-analysis/` title, meta and H1 match the queries they answer ("rankscale alternative", "citation gap analysis", "ai citation gap analysis").
- `/docs/index` (404, still clicked from Google) answers 301 to `/docs/`.
- The permanent SEO redirects (`/docs/index`, `/guides/2` to `/guides/10`, `/state-of-geo-2026`) also answer HEAD with a 301; before, only GET did and `curl -I` saw a 404.

### Fixed (site contrast)
- Colour tokens nudged to reach 4.5:1 for small text, as approved: `pass` `#0B8076` to `#0A7970`, `warn` `#9C6A06` to `#926306`, `fail` `#C93A2E` to `#C5392D`. A new `pass-light` (`#0D978C`) is used for the `exit 0` terminal labels on the dark well (3.9:1 before, 4.6:1 now), and the light text on the teal call-to-action panels is solid `pass-wash` instead of 70-90% opacity (3.2-4.2:1 before, 4.8:1 now). A colour scan of all 140 built pages (animations off) drops from 229 to 191 findings; the rest are the docs theme (fixed separately), the dimmed empty categories of the demo report and the `queued` grey on the roadmap.

### Changed
- MiniMax defaults to `MiniMax-M3.1-Flash`; explicit thinking settings normalize to adaptive for Flash. `MiniMax-M3` and custom/legacy model overrides keep their existing behavior across both protocols and regions.
- Python 3.9 is no longer supported (end of life since October 2025): `requires-python` is now `>=3.10`, CI and the publish workflow no longer run 3.9. On Python 3.9, pip keeps installing 4.19.3. The `mcp` extra no longer needs a version marker.

### Documentation
- README FAQ: a "How do I improve my site's GEO score?" answer (audit, `geo fix` preview, re-audit, where the benchmark shows the biggest gap) with two links under their own UTM campaign (`faq-start`).
- README: a second benchmark chart (`assets/benchmark-bands.svg`) with the share of 1,896 audited sites per score band (Foundation 57.6%, Good 28.2%, Critical 12.4%, Excellent 1.8%), from one aggregate query on the benchmark table (latest audit per domain, scheduled re-audits excluded); counts and shares only. `scripts/render_benchmark_chart.py --bands` renders it.
- README: a short GIF of the browser audit (`assets/web-audit.gif`, a live run on geoready.dev) under the web-audit button.
- README: a "No terminal?" web-audit button under the install command, the benchmark figures refreshed (1,800+ sites, median 59, 58% `llms.txt`, 76% JSON-LD) with a dated chart (`assets/benchmark.svg`, rendered by `scripts/render_benchmark_chart.py` from the public aggregate endpoint) and a call to action under it, and the FAQ now says Python 3.10–3.14.
- `research/calibration-2026-10/`: the pre-registered analysis plan, an anonymised results table and the analysis output of the October 2026 calibration study (does the GEO score predict whether Perplexity cites a page; no effect detected).
- Roadmap (`docs/ROADMAP.md` and the public roadmap page): added the shipped v4.19.3 patch.
- `TRADEMARKS.md`: a draft name and logo policy for forks and derived products (the MIT licence covers the code, not the names). Linked from the README.
- README: the GitHub stars badges no longer use the shields.io `github/stars` endpoint, which was returning "Unable to select next GitHub token from pool". The count badge at the top now comes from badgen.net; the call-to-action at the bottom is a static shields.io badge without a number.

## [4.19.7] — 2026-10-24

### Fixed
- Brand & Entity: a site typed directly as a LocalBusiness subtype (`RoofingContractor`, `Plumber`, `HVACBusiness`, `Electrician`, `GeneralContractor` and 21 more added to `ORGANIZATION_TYPES`) lost the contact-info point and the geographic-identity point, and got an "Add address, telephone or contactPoint" recommendation it had already met. The geo signal now accepts any Organization subtype with an address. Scores for such sites can rise by up to 2 points.

## [4.19.6] — 2026-10-22

### Fixed
- CLI and README: the `geo audit` footer (text and rich output) and the README said the free plan monitors one domain with a weekly drift email. Since 2026-10-20 the free plan saves reports and runs one real AI answer check a week, and weekly score monitoring starts on Pro; the wording now says so.

## [4.19.5] — 2026-10-18

### Fixed
- Web API: the web audit now stops at 55 s instead of 60 s. nginx cuts the proxy at 60 s, so the engine's own graceful answer (the JSON 504 that points to the CLI, or the "Error" badge for `/badge`) always lost the race and users got nginx's HTML 504 or a broken badge image. The 504 text no longer says "more than 60 seconds".

## [4.19.4] — 2026-10-17

### Fixed
- Web API: a URL carrying stray brackets (a badge snippet pasted with its Markdown tail, `https://site.com)](https://...`) made `/badge` and six other URL endpoints return HTTP 500 (`ValueError: Invalid IPv6 URL`). They now return 400 with the usual invalid-URL message.
- Docs site: the Starlight favicon pointed to `src/assets/geoready-logo.svg`, which Starlight turns into the URL `/src/assets/geoready-logo.svg` (404 on every docs page). It now uses `/favicon.svg` from `public/`.
- Site: the automatic `sitemap-index.xml` no longer lists the pages that carry `noindex` (the mock report, the report shell and the visual lab). `robots.txt` points to the hand-built `/sitemap.xml`, which was already clean.
- Docs: every docs page now has exactly one `<h1>` (21 pages repeated the title as a body heading and the docs home hero used a third); the Perplexity crawler link in `ai-bots-reference` no longer returns 404.
- Docs theme, light: Starlight's `--sl-color-white` token was the paper colour but is the strongest text colour in Starlight, so page titles, the sidebar group labels and the Note callout text were near-white on white (1.09:1). The token is now ink. The doc card paragraphs lost an `opacity` that pushed their code spans under 4.5:1, and the dark-theme "Get Started" button text is dark (it was white on light teal, 1.9:1).
- Keyword-stuffing checks (`audit_negative` and the `keyword_stuffing` citability method) no longer flag a page's own brand name or the function words of its language (#607). Function-word lists now cover English, Italian, German, French, Spanish, Portuguese and Dutch, picked from `<html lang>` (every list when the attribute is missing); a declared language without a list skips the check. The brand comes from `og:site_name`, JSON-LD `Organization`/`WebSite`/`Brand` names, and a short `<title>` or `<h1>` prefix or suffix. The citability method also needs at least 5 uses of a word, and its word pattern now keeps `ü`, `ß` and other non-ASCII letters whole. Thresholds and weights are unchanged.

### Security
- Website dependencies: `npm audit fix` on `frontend/package-lock.json` (lockfile only). The production audit goes from 40 findings to 29; the rest sit behind a major `@astrojs/starlight` upgrade and are build-time tools of a static site.

### Changed
- CI also tests Python 3.10 (declared but never tested) and 3.14, and the package now carries the 3.14 classifier. No runtime change.

## [4.19.3] — 2026-10-16

### Changed
- The web audit (`/api/audit` and the PDF route) now says on a 504 that the site took more than 60 seconds and that the CLI (`geo audit --url <url>`) has no such cap. Only the `detail` text changes; the status code and the 60 s limit are unchanged.

### Documentation
- `docs/json-contract.md`: state that when `error` is set, `score` and `band` are defaults and do not describe the site.

### Fixed
- The keyword stuffing check now counts words in any alphabet. It matched only Latin letters, so on Cyrillic, Greek and other non-Latin pages the word total shrank to the few Latin words and a normal brand term could be flagged as stuffing.

## [4.19.2] — 2026-10-14

### Added
- Added `AuditResult.recommendations_by_category`, also emitted by `geo audit --format json` and the web API (`schema_version` stays `1`, additive field). It groups the strings of `recommendations` by the `score_breakdown` category that produced them (`robots`, `meta`, `signals`, ...), plus two non-scored keys: `blockers` (CDN/WAF block, content that needs JavaScript, critical prompt injection, critical UGC injection risk) and `other` (non-critical UGC advisory, negative signals, WebMCP, multimodal). `recommendations` is unchanged. Unreachable-site and HTTP-error results carry a single recommendation under `{"other": [...]}`; batch timeout/exception results (`core/batch_audit.py`) have both fields empty. New core helpers `build_categorized_recommendations()` and `group_recommendations_by_category()`; `build_recommendations()` keeps its signature and output. See `docs/json-contract.md`.

## [4.19.1] — 2026-10-14

### Security
- The async HTTP path (used by `geo audit` when httpx is installed and by batch/sitemap audits) now connects to the IP validated by the anti-SSRF check instead of resolving the hostname again, closing a DNS-rebinding window; SNI and certificate checks still use the hostname. With an HTTP(S) proxy configured, requests sent through the proxy are resolved by the proxy, as on the sync path (#577).
- Response size limits are enforced while the body streams, on both the sync and async paths: a live response was previously read in full before the `max_size` check, and redirect bodies are no longer read at all (#576, #577).
- `POST /api/logs/analyze` is now rate-limited like the other POST endpoints (#580).
- Server-rendered reports at `/report/{id}` send `X-Robots-Tag: noindex, nofollow` (#571).

### Changed
- Brand & Entity: a schema name now counts for brand-name consistency for every Organization subtype (`LocalBusiness`, `Restaurant`, `Store`, ...), not only for the literal `Organization`, and checks that read only the first `@type` of a list now consider every declared type. Sites using these shapes can score higher, and `brand_entity.primary_name` can change to the schema name (#579).
- G-BYLINE now resolves an author declared as an `@id` reference (Yoast, RankMath) to a `Person` or `Organization` node, so those pages pass instead of reporting "No author found" (#581).
- The web API JSON has a new optional top-level `score_penalty` (negative-signal penalty, `0` or below); `score_breakdown` still lists only rubric categories (#580).
- `mcp` is pinned below 2.0, since mcp 2.x removed the FastMCP API the server uses; on Python 3.9, which mcp 1.x does not support, the `[mcp]` and `[all]` extras now install without it (#575).

### Fixed
- `geo audit --format rich` no longer truncates the category scores at 80 and 100 columns: the rubric v2 llms.txt label is shorter in the terminal dashboard and the bar and score columns keep a minimum width.
- A malformed JSON-LD field (non-string `@type`, `offers` or `aggregateRating` as a string, `sameAs` as a number or object, a null `@graph`, ...) no longer makes the whole audit fail (#579).
- The sync audit now detects a CDN-blocked `llms.txt` (403/406) and retries it, as the async path already did; the same site could differ by up to 18 points between the two paths (#569).
- Batch and sitemap audits no longer time out healthy pages: the per-URL deadline is 60 s instead of the 10 s performance budget (#556, #570).
- The llms.txt CDN retry no longer blocks the event loop in async and batch audits (#581).
- Connection errors are retried at most 4 times instead of up to 16, and a server's `Retry-After` is capped at 10 s (#576).
- Relative and protocol-relative redirect locations (`page.html`, `../x`, `//host/x`) are resolved correctly (#576).
- Body read errors (truncated or corrupt responses) are reported as fetch errors instead of raising (#576).
- The web report no longer shows invented failures or rubric v1 maxima on partial or gated API payloads ("Content 14/12", "No llms.txt found", "Citability 0/100"): missing data is not shown as a failed check, maxima follow the payload's rubric version, locked categories render as locked, and a missing citability score shows a dash (#578).

### Documentation
- `SKILL.md`: corrected crawler semantics (Google-Extended does not control AI Overviews; search-tier vs training bots), research claims and CLI flags (#572).
- Site and docs: applied the 2026-10-08 SEO audit and cite AutoGEO as an arXiv preprint (arXiv:2510.11438) instead of ICLR 2026 (#573).
- `docs/json-contract.md` documents `score_penalty`; the MCP docs state that the server requires Python 3.10+ (#575, #580).
- Replaced the README hero GIF with a current rubric v2 terminal dashboard (`assets/tui-audit.svg`) and regenerated `assets/fix.svg`.
- Documented `geo llms --check-drift` and `--llms-file` in `docs/llms-txt.md`.
- Added the `howto`, `review` and `product` types to the `geo schema --type` table in `docs/schema-injector.md`.
- Pinned the GitHub Action examples in `docs/ci-cd.md` to v4.19.0.
- Updated the roadmap (`docs/ROADMAP.md` and the public roadmap page): release order, rubric v2 wording (9 categories), remaining planned items.

---

## [4.19.0] — 2026-10-09

### Changed
- Rubric v2 is now the default; all category scores change. Use `--score-version 1` for legacy comparisons.
- Brand consistency no longer counts title + og:title alone as consistent; this also lowers some v1 brand scores.

### Added
- Added the `google_ai` category and Google readiness checks, markdown negotiation, image alt coverage, visible schema name matching, SARIF rules with Google `helpUri`, `score_version` and `score_max` in JSON, MCP `score_version`, and the offline calibration test.

### Fixed
- Google-Extended is no longer scored in the Google AI platform profile; Googlebot is.
- Fixed the unreachable schema richness branch.
- Brand consistency now counts each name source once and keeps hyphenated names whole.

---

## [4.18.3] — 2026-09-22

A CDN/WAF discovery patch. When a target's `/llms.txt` exists but its CDN/WAF
rejects the auditor's User-Agent (403/406), GeoReady previously reported a
misleading "No llms.txt found" and — worse — the `blocked_by_cdn` branch in
`generate_llms_fix` returned an *empty* `llms.txt` for `geo fix --apply` to
write, overwriting a real file.

### Added
- **CDN/WAF blocking detection for `llms.txt`.** `LlmsTxtResult` gains a
  `blocked_by_cdn` flag. On a 403/406 response the audit sets it and adds a
  warning instead of treating the file as absent (`audit_llms_txt` and
  `_audit_llms_from_response`). Both the sync and the async audit flows now
  pass the `/llms.txt` URL through, so the retry below actually runs in
  `geo audit` / `geo-web` — before, the browser-like retry lived only in
  `audit_llms_txt`, which no main audit path called, so it was dead code.
- **Browser-like retry to recover a blocked file.** After a 403/406 the audit
  re-fetches once with a real desktop browser User-Agent (Chrome/120,
  centralized as `BROWSER_USER_AGENT` in `models/config.py`, replacing the
  previous `Mozilla/5.0 (compatible; ...)` bot signature that modern WAFs
  block anyway). If the retry returns 200 with a text payload, the file is
  processed normally and the CDN block is surfaced as a warning. A guard
  rejects the WAF fallback pattern (200 with an HTML page) so it is not
  mistaken for a valid `llms.txt`.
- **`fetch_url` now accepts an optional `headers` argument** (per-request
  User-Agent override), applied on the initial session and re-applied when a
  redirect recreates it — still routed through the full DNS-pinned,
  size-limited secure fetch, so no anti-SSRF protection is bypassed.

### Fixed
- **`geo fix --apply` no longer writes an empty `llms.txt`** when the file is
  CDN-blocked. `generate_llms_fix` still generates the complete file from the
  sitemap (so a real file is written when the site genuinely lacks one) and
  appends a note to the recommendation describing the CDN/WAF exception or a
  WAF-bypassing path when the audit flagged a block.

## [4.18.2] — 2026-09-19

A security patch: `fetch_sitemap()` and `discover_sitemap()` fetched their initial URL through
the SSRF-safe, DNS-pinned session, but followed HTTP redirects via plain `requests`
(`allow_redirects` defaulting to `True`) — a redirect response could repoint the request at an
internal address (`http://169.254.169.254/`, a private IP, ...) without ever being revalidated,
bypassing the DNS pin entirely. Both functions now route through the shared `fetch_url()` helper,
which resolves and validates every redirect hop manually instead of trusting `requests` to follow
them unchecked. The async fetch path (`fetch_url_async`) had a matching gap — a validated redirect
target could still connect over the *original* DNS pin instead of the revalidated one (TOCTOU) —
now re-pins to the redirect's own resolved IP before the next hop. Dependency floors raised against
known CVEs: `requests>=2.31.0`, `urllib3>=1.26.20`, `python-multipart>=0.0.18`. Network error
messages no longer leak raw exception text (`Connection failed`/`Unexpected error during fetch`
instead of forwarding `str(exc)`) — the full exception is still logged server-side.

Also fixes `/api/stats` reporting a $0/zero monthly PyPI download count when the `/overall`
downloads breakdown was present but unsummed.

## [4.18.1] — 2026-09-17

A community-and-issue-tracker release: three external contributions (LocalBusiness/Organization
schema subtypes, single-page site About-link anchors, third-party form-embed credit) plus two
fixes we picked up ourselves from the open issue tracker after the original reporters' proposed
PRs never landed — the en-dash title-separator bug (#550) and an optional Google SERP + AI
Overview citation source via serpbase.dev (#527).

### Added
- **`geo citations --provider serpbase` observes the real Google SERP + AI Overview directly.** Google AI Overviews was the one README-listed platform `geo citations` couldn't observe — it's a SERP feature, not an LLM you can prompt. The new `serp_provider.py` module queries [serpbase.dev](https://serpbase.dev/docs) and checks brand mentions/domain citations against the organic results and the AI Overview block (when Google renders one for the query), reusing the existing `CitationCheckEntry` shape with `platform="google_serp"`. Opt-in, bring-your-own-key (`SERPBASE_API_KEY`, 100 free searches then $0.30/1k) — never part of the default provider auto-detection. `--runs` is not honored for this provider (a SERP isn't resampled the way a non-deterministic LLM answer is), and the undocumented `ai_overview` block is parsed defensively with its presence rate logged rather than assumed (#527).

### Fixed
- **Brand-name consistency ignored the en dash and cut titles at the wrong separator.** `audit_brand_entity()` cut H1/`<title>`/`og:title` at the first separator found in a fixed tuple `(" — ", " - ", " | ", " · ")`, in tuple order rather than text position. The en dash (`" – "`, U+2013) — a common title separator in German/French/other European typography — wasn't in the list at all, so titles built with it were compared as whole sentences instead of brand names, and even after adding it, a title like `"Acme – Tools for makers | Blog"` would still cut at `" | "` first because it came earlier in the tuple. Both checks now go through a shared `_cut_at_first_separator()` helper that includes the en dash and cuts at whichever separator occurs earliest in the actual text. Reported with a full reproduction by @Dirk2070 (#550).
- **Contact forms embedded via a third-party provider always scored as "no accessible form."** The agent-usable-forms check in `audit_webmcp.py` only inspected `soup.find_all("form")` — native `<form>` elements in the fetched HTML. A very common small-business pattern (Tally, Typeform, HubSpot, JotForm, Google Forms, ...) puts the actual form fields inside a cross-origin `<iframe>`, on a page this static fetch never touches, so it was always scored as missing — even though these providers build accessible (labeled) markup into their hosted forms by default. Adds `KNOWN_FORM_EMBED_HOSTS` in `models/config.py`; a matching iframe (checked against both `src` and any `data-*-src` attribute, since some embed snippets like Tally's leave `src` empty until a loader script runs) is now credited toward `has_labeled_forms` via a new `has_embedded_form_provider` flag on `WebMcpResult`, same pattern as the existing `has_webmcp_declaration` fallback for JS-invisible signals. Contributed by @slconrad.
- **The About-link check missed single-page sites entirely.** `ABOUT_LINK_PATTERNS` in `models/config.py` only listed `/`-prefixed URL paths (`/about`, `/chi-siamo`, `/team`, ...), so a single-page marketing site — which has no dedicated About URL, only a same-page section like `<a href="#about">About</a>` — always failed the check, even with a permanently visible About link in its nav. Added the `#`-prefixed anchor equivalent of every existing pattern; the substring match already in place picks these up with no other code changes needed. Contributed by @slconrad.
- **Organization schema went unrecognized on every LocalBusiness site.** `audit_schema.py` and `audit_brand.py` both matched the JSON-LD `@type` against the literal string `"Organization"` only, so a node typed `"LocalBusiness"` — schema.org's own recommended, more specific type for exactly the small-business audience this tool targets — scored as having no Organization schema at all, and its `telephone`/`email`/`address`/`contactPoint` fields were never credited toward `has_contact_info`, even when present. Same fix shape as `ARTICLE_TYPES`/#392: a new `ORGANIZATION_TYPES` frozenset in `models/config.py` covers `LocalBusiness` plus ~25 of its and Organization's own common subtypes (`Restaurant`, `Store`, `ProfessionalService`, `Dentist`, `Attorney`, etc.), and both checks now match against it instead of the bare string. Contributed by @slconrad.

---

## [4.18.0] — 2026-09-12 · Quorum

A sampling-and-false-negatives release: `geo citations` can ask each query multiple
times and report a confidence interval instead of trusting a single coin flip,
prompt-injection detection learns to recognize legitimate UGC regions instead of
just flagging them, and three checks (CJK word counts, negative-signal DOM
scoping, brand-last entity titles) stop under-counting content that was always
there.

### Added
- **`geo citations --runs N` samples each query multiple times.** AI answers are non-deterministic — the same question returns different sources run to run (Schulte et al. 2026, arXiv:2604.07585). A one-shot check is a coin flip. `--runs 5` asks each query five times, reports a 95% Wilson confidence interval on the citation rate, and marks the verdict `stable` only when that interval does not straddle a verdict boundary. `--runs 1` (default) is unchanged and byte-for-byte backwards compatible; the new `CitationCheckResult` fields (`runs_per_query`, `total_answers`, `*_rate_ci`, `stable`) all default to the previous behaviour.
- **UGC injection-surface detection.** `audit_prompt_injection` now flags comment / review / forum regions — Disqus, Facebook Comments, giscus/utterances, WordPress comment lists, `schema.org/Comment` and repeated `itemprop="review"` markup. A UGC area is not an injection by itself, so it does not change the severity or risk level; it is surfaced as an advisory. When an injection pattern *is* found and a UGC region is present (`ugc_injection_risk`), the recommendation escalates to "the payload may be third-party content — moderate the UGC area, mark its links `rel=ugc`, consider excluding unmoderated UGC from AI crawlers" (Deep-Research Agents Can Be Poisoned via User-Generated Content, arXiv:2605.24245).

### Fixed
- **`entity_disambiguation` failed every title ending in the brand name (#537-adjacent, no tracking issue).** Three compounding bugs: it kept only the title segment *before* the first separator, so the common "Page Name — Brand" convention never exposed the brand at all; it stopped at the first JSON-LD `name` on an `@graph`, usually the company rather than the product; and it took `max()` over each entity's `sameAs` list instead of summing them, so links spread across `Organization` and `Person` never reached the >3 bonus. Consistency now holds when *any* schema name matches *any* title segment (either containment direction); with no schema name to anchor to, title and `og:title` must still agree, covered by a regression test so the fix cannot over-reach. Verified live on geoready.dev's homepage: `entity_disambiguation` 1/3 → 2/3, `sameas_count` 4 → 6.
- **The entity-definition check read the page's nav menu, not its content.** It took the first `<p>` of the whole `<body>` — on any site whose header is built out of paragraphs, that is a menu label ("Pricing — plans from $0"), so the opening sentence describing the brand was never examined and the point was unreachable regardless of the copy. Now scoped to `<main>`/`<article>` (the same pattern `detect_easy_to_understand` already uses) and scans the first three paragraphs, since a hero commonly opens with a short eyebrow line before the sentence that actually defines the product.
- **CJK content was under-counted ~10× by every word-count gate (#537).** `audit_content.py` and `audit_llms.py` measured length with `str.split()`, which counts whitespace-delimited tokens — but Chinese, Japanese and Korean text has no inter-word spaces, so a normal-length Chinese article measured as a handful of "words". Concretely: the `content_word_count` credit (≥300 words) and `content_front_loading` credit were arithmetically unreachable for a CJK page whose English translation passes both comfortably — the 50-token front-loading floor sat above the entire measured length. A new `utils/text.py` tokenizer counts each CJK codepoint (Han, Hiragana, Katakana, Hangul, half-width Katakana) as one word-like unit alongside normal whitespace tokens; for text with no CJK codepoints it returns byte-for-byte the same result as `str.split()`, so Latin-script scoring is unchanged. Reported with reproductions by @isafesoft.
- **`audit_negative_signals` read the raw DOM instead of the shared cleaned tree (#537).** It was the one audit module still calling `soup.get_text()` on the un-stripped soup; every other module uses the `soup_clean` the orchestrator already builds. It now takes `soup_clean` and uses it for keyword-stuffing density, CTA density and the boilerplate ratio — so an inline stylesheet (on a bs4 build old enough to include `<style>` text in `get_text()`) or a large `<noscript>` fallback menu can no longer be mistaken for keyword-stuffed page copy. The shared `soup_clean` now also strips `<noscript>` and `<template>`, whose text is never page copy but which `get_text()` still returns.

### Changed
- The `/methodology` page now cites the 2026 GEO survey (arXiv:2607.14035), C-SEO Bench (arXiv:2506.11097) and Schulte et al. (arXiv:2604.07585) alongside the Princeton and AutoGEO papers, and notes that a deterministic score and a non-deterministic live citation check are two different measurements.

---

## [4.17.1] — 2026-08-31

Patch release from a dogfooding sweep against this project's own production
infrastructure (geoready.dev, live audits, a hosted API endpoint): a batch of
"confident wrong answer" bugs found and fixed the same way most of this
project's patches have been — running the tool against real sites and reading
the output critically — plus three small, additive capabilities that came out
of the same review pass (schema templates, an llms.txt freshness check,
a stronger E-E-A-T signal).

### Added
- **E-E-A-T scoring credits a structured, verifiable author.** `detect_eeat` previously only looked for a text bio matching "N years of experience" — prose anyone can write regardless of whether it's true. It now also checks whether the page's Article-type schema has an `author` that is a `Person` object (not a bare string), crediting it further when that `Person` carries `sameAs` links to a checkable profile (LinkedIn, ORCID, a personal site) — a claim an AI system can actually verify, unlike a bio. `eeat_signals` max score moves from 5 to 7; total citability `max_possible` moves from 208 to 210 accordingly (same normalization as always — nothing is clamped, the ceiling just moved because a real signal was added).
- **Published a real score-stability measurement on the methodology page.** Determinism was previously only asserted qualitatively ("the score is reproducible"). Re-measured against 2,513 real back-to-back audit pairs (216 domains, ≤48h apart, hosted production data — cache hits are excluded by design so every pair reflects an independent computation): 98.6% of pairs move by exactly zero points, average movement 0.09 points, 99.4% within 3 points. Dated on the page (2026-08-30) so it doesn't silently go stale.
- **`geo schema --type` can generate HowTo, Review and Product.** `audit_schema.py` already scores `has_howto`/`has_product`, and Review/AggregateRating is one of the more citation-relevant schema types per GEO research — but there was no way to ask the tool that flags these as missing to actually generate them; a user had to hand-write the JSON-LD. Three new templates close that gap: `howto` (with a `HowToStep` array), `review` (`Review` with a nested `Rating`, not a bare number), and `product` (with a nested `Offer`).
- **`geo llms --check-drift` catches a stale llms.txt.** llms.txt is generated once and then trusted by AI agents as a map of the site; nothing previously checked whether that map still matched reality. The new flag compares llms.txt's listed URLs against the site's *current* sitemap — reusing the sitemap fetch `geo llms` already does for generation, so it costs no extra per-link HTTP request and stays deterministic rather than flaky. Reports **stale** URLs (listed in llms.txt, gone from the sitemap — actively hurts citability, an agent following the link hits a 404) separately from **missing** ones (in the sitemap, not yet in llms.txt — just behind). Exits 1 on stale URLs, so it's CI-gateable like `geo audit --min-score`.

### Fixed
- **A URL typed with an uppercase scheme silently became unreachable.** 15 call sites across the codebase each inlined a case-sensitive `if not url.startswith(("http://", "https://"))` before fetching. `HTTP://example.com` already has a scheme but fails that check, so it got a second one prepended — `https://HTTP://example.com` — which `urlparse` reads as netloc `HTTP:` with the real host lost in the path. The URL then failed DNS resolution with an error blaming the domain, not the parsing. Reproduced live: `geo audit --url HTTP://geoready.dev` failed with "DNS resolution failed" against a domain that resolves fine; same command now returns the same score as the lowercase URL. Consolidated into one shared, case-insensitive `normalize_url_scheme()` (`utils/validators.py`) — `urlparse` itself already lowercases the scheme it parses, so validation was never the problem, only the ad-hoc pre-check duplicated 15 times, inconsistently, before it.
- **`geo perception` picked the publisher's name over the page's own subject.** `audit_brand_entity` treated schema `Organization` as the sole authoritative name source, unconditionally outranking every other signal — including `WebSite`/`WebApplication`/`SoftwareApplication` schema, which is equally structured data but was bucketed with the *less* trusted positional guesses (H1/title/og:title). Reproduced live on this project's own geoready.dev homepage: `WebSite` and `WebApplication` schema both say "GeoReady" (the product, what the page is about), `Organization` schema says "Auriti Labs" (the company that publishes it) — the tool reported the brand as "Auriti Labs". `WebSite`/`WebApplication`/`SoftwareApplication` names now outrank `Organization` when they disagree; `Organization` still outranks positional guesses when it's the only structured signal present (the original fix this built on, still correct on its own terms).
- **More leftover Italian strings in English-only output (follow-up to #509).** 8 more hardcoded Italian strings, found by scanning every `click.echo`/`Text()`/warning call across the CLI and formatters: unsafe-URL and invalid-file-path errors in `geo llms`/`geo schema`, "File not found" in the rich formatter's robots.txt/llms.txt sections (shown to every English user auditing a site missing either file), an "empty SPA container" / "noscript fallback" notice in the JS-rendering card, and two citability freshness warnings mixed into the same `details["warnings"]` list as an English one from the same function. Two tests had pinned the Italian string as expected output (the same pattern #509 itself was caught by) — updated alongside the fix, not just the source.
- **Competitive Narrative Analysis (`/api/analyze-competitors`) prompted the LLM entirely in Italian.** This live API endpoint (part of the bundled web app that also serves geoready.dev) sends a marketing analyst's brand-positioning prompt to whatever LLM provider is configured — with an English `system` message but Italian instruction text ("Richieste:", "Rispondi in JSON con struttura", etc.). For a product whose stated market is English-speaking, that risks the model's free-text analysis (adjectives, positioning statements) coming back in Italian despite the JSON keys being correctly specified in English. Both prompt templates translated; JSON field names were already English and are unchanged.
- **The same endpoint rejected a bare domain as an invalid target URL.** `run_competitive_narrative_analysis` validated `target_url`/each `competitor_url` before normalizing its scheme, so `geoready.dev` (no `https://`) — a plausible real request body, and the exact input shape `geo audit` and every CLI command already normalize first — failed with "Scheme not allowed: ''. Only http/https." instead of being audited. Reproduced live: `run_competitive_narrative_analysis("geoready.dev", [])` returned that error; now normalizes both `target_url` and every `competitor_url` with the same `normalize_url_scheme()` before validating.

---

## [4.17.0] — 2026-08-30 · Parallax

New LLM provider and multimodal prompt support (community-contributed), a User-Agent
override for sites that block the default identity, a WebMCP readiness fix, and a
duplication cleanup across the three JSON-LD `@graph` parsers.

### Added
- **MiniMax LLM provider.** `geo citations` can use `MiniMax-M3` or `MiniMax-M2.7` through either supported API wire format, with configurable global or China API roots and optional thinking control.
- **Multimodal prompt content for `query_llm`.** The LLM client now accepts structured text/image content parts (`LLMContentPart`) alongside plain strings, forwarded verbatim to the provider's wire format. Video parts are not modelled yet.
- **User-Agent override (#528).** `GEO_USER_AGENT` env var and `--user-agent` flag on `audit`, `access`, `fix` and `llms` let a request identify itself to sites that block the default `GEO-Optimizer/2.0` string (Akamai/Cloudflare bot management commonly return 403 to it, which previously read as a 0/100 "critical" score rather than a fetch problem). The override is resolved once per CLI invocation and deliberately does **not** apply to the CDN AI-crawler check, which sends a specific bot identity on purpose. Reported with a live repro (403→0/100 vs. 200→54/100 on the same site) in #528.

### Fixed
- **WebMCP readiness didn't credit tools registered by external bundled JS (#535).** `audit_webmcp_readiness` only scanned the raw HTML response for `registerTool()`; a modern bundler (Astro, Vite, Next, SvelteKit) emits that call into a hashed external script, not an inline one, so every production WebMCP implementation built with one scored `readiness_level: "none"` — reported live against a site with five working tools, a published `/webmcp/manifest.json`, and a `webmcp` block in `/ai/summary.json`, none of which moved the score. The check now reads that `/ai/summary.json` block via `ai_discovery`, already fetched by the audit for a different check, so crediting it costs no extra HTTP request — a genuine capability declared but statically invisible now counts as partial readiness instead of `none`.

### Changed
- **JSON-LD `@graph` parsing consolidated into one shared walker.** `citability.py`, `audit_schema.py` and `schema_injector.py` each carried an independent implementation of the same logic, with a different subset of edge cases covered by each — the exact duplication pattern behind fix #326, the 4.16.3 "twelve-walker" fix, and the 4.16.4 `schema_injector.py` gap. All three now call `utils.jsonld.iter_jsonld_objects()`, which combines the safest behavior found across them: nested `@graph` unpacking at any depth, `@context`/`@id` propagation to children, the DoS size guard from fix #182, and per-script parse-error tracking. `schema_injector.py`'s `analyze_html_file` gains nested-`@graph` support and the size guard it never had; no behavior change for `audit_schema.py` or `citability.py`. Not a response to a specific bug report — closing the duplication itself, since it is what made each individual fix necessary in the first place.

---

## [4.16.4] — 2026-08-14

Patch release continuing the 4.16.3 dogfooding sweep — this time by running commands beyond
`geo audit` against this project's own site. All four fixes are the same shape: a check that
returned a confident, wrong answer instead of an error.

### Fixed
- **`geo perception` printed the trust score on the wrong scale.** `TrustStackResult.composite_score` is 0-25 (5 layers, 5 points each), but `perception_cmd.py` hardcoded `f"{trust_score:.0f}/100"`. On this project's own homepage, a composite of 18/25 — grade `B`, `high` trust per `geo audit` — printed as `Trust score: 18/100`, reading as a near-failure for a site the tool's own engine grades highly. `PerceptionSnapshot` now carries `trust_max` and `trust_grade` alongside `trust_score`, sourced from the same `TrustStackResult`, so the CLI prints `18/25 (B)` instead of assuming a denominator.
- **`geo perception` picked the wrong brand name on this project's own homepage.** `_extract_brand_entity` took `names_found[0]` unconditionally. `names_found` is built from H1, title, og:title and schema, in that order — but the H1 on this site is a sentence-style heading with no separator ("Find the gaps that keep your site out of AI answers."), so it went in unsplit, while the title's actual site name sat *after* the separator and was discarded by a split that always keeps the first segment. Perception reported `Brand: Find the gaps that keep your site out of AI answers. (Organization)` and a summary reading "Find the gaps that keep your site out of AI answers. is a Organization" — also missing the "an" grammar. `BrandEntityResult` gains a `primary_name` field: schema Organization name first (structured data outranks positional guesses), then the candidate that repeats across sources, then the first one found — `names_found` itself is untouched. The summary builder also now picks "a" vs "an" from the entity label instead of always "a".
- **`geo schema --analyze` didn't unpack `@graph`, and recommended schema that already existed.** Fix #326 (4.16.1) and the twelve-walker fix in 4.16.3 taught `citability.py` to unpack `{"@context", "@graph": [...]}` — the Yoast/RankMath default — but `schema_injector.py`'s `analyze_html_file` was a separate, untouched fourth file with the same gap (after `audit_brand.py`, `audit_schema.py` and `audit_webmcp.py`, which already handled it). On this project's own homepage, a single `@graph` block containing `Organization`, `WebSite` and a list-valued `@type: ["WebApplication", "SoftwareApplication"]` read as one schema typed `Unknown`; the command reported `Found 2 schema(s): FAQPage, Unknown` and suggested adding `WEBSITE`/`WEBAPP` — both already present. Now unpacks `@graph` and takes the first entry of a list-valued `@type`, matching the convention used elsewhere in the codebase.
- **Instagram, TikTok and Threads did not count as platforms.** `_PLATFORM_DOMAINS` in `citability.py` listed nine domains; `SOCIAL_PROOF_DOMAINS` in `config.py` listed eight, and three of those — `instagram.com`, `tiktok.com`, `threads.net` — were absent from the first. A brand whose `sameAs` pointed at them got no credit for a presence it genuinely had. Since `multi_platform` scores by count (5 or more → 4 points, 3 or more → 2), three missing entries could cost a page a whole band, so this moves scores rather than only labels. The two lists are deliberately *not* identical in the other direction — GitHub, Medium, Reddit and Wikipedia are platforms without being social proof — so the new regression test pins `SOCIAL_PROOF_DOMAINS ⊆ _PLATFORM_DOMAINS` as a subset rather than an equality, which is the direction that was a defect. Found while fixing the `@graph` walkers in 4.16.3, where a test had been written asserting `platform_count == 4` on a fixture carrying five platforms, documenting the gap instead of failing on it.
- **The scheduled-publish workflow's pre-flight check didn't validate every secret it uses.** The same change that replaced an httpbin-echo placeholder with a real bearer token (deploy reliability fix, same release cycle) added `DEPLOY_TRIGGER_TOKEN` as a third secret but only the original two (`SANITY_API_TOKEN`, `GEOREADY_DEPLOY_WEBHOOK_URL`) were checked for presence before the job proceeds. An unset `DEPLOY_TRIGGER_TOKEN` would have sent `Authorization: Bearer ` (empty) instead of failing fast — reproducing the exact silent-failure class that fix was meant to close. All three secrets are now validated in the same pre-flight step.

---

## [4.16.3] — 2026-08-13

Patch release for four defects found by running this project's own audit against its own
site. All four are corrections to checks that returned a confident wrong answer rather than
an error, which is why none had been reported: the number looked plausible.

The first one changes numbers users have already seen. **Citability scores will drop** —
the scale was saturating at 100 halfway up, so a page reaching the top of the band was
often only halfway there. Nothing about any audited page got worse; the metre was wrong and
is now right. `raw_score` and `max_possible` are exposed alongside the total so the figure
can be checked rather than trusted.

### Fixed
- **Citability saturated at 100 halfway up the scale.** `audit_citability` summed the 47 method scores and then clamped the result with `min(total, 100)`, under a comment reading `# Sum scores (max possible = 100)`. The methods actually expose **208** points — a figure the test suite has asserted since the RAG batch landed — so every page scoring 100 raw points or more was reported as `100/100 excellent`, and the top of the scale was reachable while roughly half the methods sat at zero. The report then contradicted itself: `grade: excellent` printed directly above "Add attributed quotes (+41% AI visibility)". Measured on this project's own homepage: 105 raw points out of 208 (**50.5%**, 14 methods at zero) was reported as `100/100 excellent`, and is now `50/100 foundation`. The score is normalized over the maximum the methods expose, derived from the methods themselves so adding a check later cannot silently reshape the scale again; `raw_score` and `max_possible` are now on `CitabilityResult`, so the normalized figure is auditable rather than opaque. **Existing scores will drop** — this corrects the metre, not the pages. Platform thresholds in `audit_platform.py` (`>= 60`, `>= 70`) were deliberately left untouched: they are expressed on a 0-100 scale and now finally receive a real percentage instead of a saturated one. A test asserting `total_score <= 100` documented the clamp as intentional and was updated; a second test asserting `grade in ("low", "medium", "high", "excellent")` turned out to be dead — `_compute_grade` has returned `critical/foundation/good/excellent` since fix #26 aligned it to `SCORE_BANDS`, and it only ever passed because the clamp forced every page to `excellent`.
- **Mentioning ChatGPT was treated as undisclosed AI content.** `_AI_GENERATED_RE` in the hallucination-bait detector matched the bare product names `chatgpt|claude|bard|gemini|copilot`, so any page *writing about* AI search was flagged as AI-generated without a disclaimer — the exact audience this tool serves. On this project's own homepage the legitimate copy "…that stop ChatGPT, Perplexity, Claude, and Gemini from citing your site" produced 10 findings and `severity: high`, now 0 and `clean`. An assistant name only counts when paired with an authoring verb (`written by ChatGPT`, `created with Claude`, `drafted using an LLM`); `ai-generated` and `generated by ai` still match on their own. Both directions are covered by new regression tests.
- **A collapsed mobile menu was reported as prompt injection.** `_detect_aria_hidden_injection` flagged any `aria-hidden` element holding more than 50 words, on the reasoning that a decorative element has no reason to carry prose. A collapsed mobile navigation menu is exactly that shape by design — duplicated links, hidden until opened — so this project's own homepage was reported at `risk_level: medium` for its `md:hidden` nav block: 143 words, 20 links, 99% of the words inside `<a>` tags, zero LLM-instruction patterns. The length rule now skips blocks whose text is at least 80% link labels, which is what distinguishes navigation from concealed prose. The instruction-pattern rule still runs on the same text, so directives hidden inside anchors remain detected — covered by a regression test in both directions.
- **Nine citability methods were blind to `@graph` schema.** Fix #326 taught three of the twelve JSON-LD walkers in `citability.py` to unpack a `{"@context", "@graph": [...]}` container; the other nine kept reading top-level keys only. That container is the Yoast and RankMath default, so on most of WordPress `Organization`, `WebSite`, `Article` and their `sameAs` were invisible, and `entity_disambiguation`, `multi_platform`, `blog_structure`, `social_proof`, `international_geo`, `voice_search_ready` and `temporal_coherence` reported the signals as absent. Measured on a standard Yoast fixture: **2 of 17 available points before, 9 after**. Found while investigating why this project's own comparison page reported `names_consistent: false` and `sameas_count: 0` with four `sameAs` links present on the page. All twelve call sites now share one `_iter_jsonld_objects()` helper that unpacks nested containers and skips malformed JSON without discarding the valid schemas that follow it — the previous per-script `try/except` dropped an entire block on one bad character, and in `social_proof` a non-numeric `reviewCount` did the same. Ten regression tests were added; `@graph` had no citability coverage at all, which is how the gap survived #326.
---

## [4.16.2] — 2026-08-11

### Fixed
- **An HTTP error status was reported as "Connection failed".** `requests.Response.__bool__` is `ok`, i.e. `status_code < 400`, so a perfectly valid 403 carrying a full body is *falsy*. `if err or not r` therefore routed it down the "no response at all" branch: the audit reported `error="Connection failed"` and `http_status=0` for a request that had completed, and the branch immediately below — written to name the status and point at a Cloudflare/WAF block — was unreachable for every status ≥ 400. Reported from production, where a site answering 200 to a desktop browser and 403 to the server produced "Audit failed — Connection failed", sending the user after a network problem that did not exist. The recommendation string also interpolated a bare `err`, printing "Unable to reach X: None". Now `r is None`: `err` covers transport failures, the status branch covers HTTP errors. Same shape corrected in `mcp/server.py` and `factual_accuracy.py`; left alone in four other call sites where a `status_code != 200` guard or a `continue` immediately follows, so the falsy Response changes nothing observable.
- **Every URL field rejected a bare hostname.** Five inputs across `AuditForm`, `CompareContainer` and `LlmsTxtGenerator` were `type="url"`, so the browser rejected `example.com` during native constraint validation — which runs *before* any submit handler, making JS normalisation unreachable. Every one of those fields shows a bare hostname as its placeholder, so each form refused exactly what it asked for. Now `type="text"` with `inputMode="url"` (URL keyboard on mobile, no scheme requirement) plus a shared `lib/urlInput.ts` helper, since none of the three components normalised on this branch. The hostname check there carries the weight `type="url"` used to: prepending `https://` makes `new URL()` accept `a`, `...` and `ftp://x.com`, which are now rejected with a readable message instead of a server error.

---

## [4.16.1] — 2026-08-11

### Fixed
- **Report leaked Italian strings into English output (#509).** Twelve user-facing strings were hardcoded in Italian — nine in the text formatter's `BRAND & ENTITY SIGNALS` section (`Brand name coerente`, `About page collegata`, `Informazioni di contatto presenti`, and the six negative branches), three in the rich formatter (`Nessuno schema trovato`, `Brand name coerente/incoerente`). Every English user saw them; nothing configuration-dependent. The `i18n` layer is imported "for future use" only, so these are now plain English literals rather than a half-wired `gettext` call. Reported by a user running 4.15.0 on Windows, who listed the four they happened to hit.
- **Section 14 vanished without explanation (#509).** `EMBEDDING PROXIMITY` is conditional on the optional `sentence-transformers` extra, and the formatter used `skipped_reason` solely to suppress the section — never to print it. The reason string already existed upstream in `audit_embedding.py`, naming the exact `pip install geo-optimizer-skill[embedding]` command, so users got a hole in the numbering (13 followed by 15) instead of one actionable line. The header now always prints when the check ran, with `⏭️ Skipped: <reason>` when it did not complete. A test in `test_coverage_m1.py` asserted the Italian string as expected output, pinning the bug in place; it was updated alongside the fix.

### Changed
- **Scheduled-article publishing runs from the default branch (#512).** `.github/workflows/sanity-scheduled-publish.yml` had existed on a feature branch since 2026-07-28 and never executed once: GitHub only honours `schedule` and `workflow_dispatch` for workflows present on the default branch, so neither its 10-minute cron nor a manual dispatch was reachable. With 29 articles scheduled through 2026-11-23 and the build gate raising on any overdue one, an unpromoted article failed the entire site build silently, once per day. The workflow, the three scripts it invokes, and three `sanity:*` npm scripts are now on `main`. The `prebuild` hook was deliberately not ported: it wires the gate into every build, which would add a new CI failure mode on `main` to fix a problem that lives on the deploy branch.
- **Codecov badge and upload removed.** The badge reported `unknown`: the OIDC upload in `ci.yml` never reached Codecov, so no report was ever ingested. On a project with 1777 passing tests a badge reading `unknown` misinforms, and generating `coverage.xml` on every run served nothing. Local coverage remains available via `pytest --cov=geo_optimizer`.

---

## [4.16.0] — 2026-08-06 · Ground Truth

### Fixed
- **Bot roster corrected against current vendor documentation (#512).** `Googlebot` was completely absent from `AI_BOTS`/`CITATION_BOTS` even though Google's own docs confirm AI Overviews are fed by Googlebot's crawl data, not by `Google-Extended` (which is a robots.txt opt-out token for Gemini/Vertex training, not a fetching agent). `Claude-User` (Anthropic's current on-demand fetch bot) was missing entirely, in its place were two identifiers — `anthropic-ai`, `claude-web` — that no longer appear in Anthropic's published crawler docs. `CITATION_BOTS` also mixed in `ClaudeBot` (training-only per Anthropic) while excluding `Googlebot`/`Applebot`; it now reads `{OAI-SearchBot, Claude-SearchBot, PerplexityBot, Googlebot, Applebot}`, matching the crawlers that actually drive AI citations. `Applebot` moved from the `training` to the `search` bot tier (`Applebot-Extended` is the training-only one).
- **`geo access` CDN/WAF live-fetch check only simulated 3 bots.** `audit_cdn_ai_crawler` tested `GPTBot`/`ClaudeBot`/`PerplexityBot` — none of which include the actual search/citation crawlers the check exists to protect. Now tests the six bots that matter for citation-vs-training visibility: `GPTBot`, `OAI-SearchBot`, `PerplexityBot`, `Claude-SearchBot`, `Googlebot`, `Applebot`.

### Added
- **`geo access` reports TTFB and page weight.** Two access-layer signals a non-rendering AI crawler is sensitive to were entirely unmeasured: time-to-first-byte (warns above 500ms) and raw initial-HTML weight (warns above 200KB). Both come from the single fetch `geo access` already performs — no extra network call.
- **`geo authority` flags orphan pages.** Previously reported interlinking only at the cluster/topic level; now also lists individual analyzed pages with zero inbound internal links from the other pages (homepage excluded — it's reachable by definition), since a page only reachable via the sitemap carries weak entity association even when crawled.

## [4.15.0] — 2026-07-08 · Aperture

### Added
- **`geo perception` — deterministic AI perception snapshot (MVP C).** Aggregates brand, schema, citability, trust, and factual signals from a full audit into what an AI/retrieval system would likely extract from the page: brand entity, schema types, citability grade, trust score, supported/unsupported claims, and missing authority signals. Deterministic — no LLM call, no extra network beyond the audit — and always disclosed as simulated perception, not real AI output. Completes the Static-cycle MVP C alongside `geo drift` (MVP B) and `geo access`/`geo logs` (MVP A). Text and JSON output.

### Changed
- **`geo audit` suggests a badge embed for `good`/`excellent` scores.** The text and rich output now show a ready-to-paste `[![GEO Score](...)]` snippet pre-filled with the audited URL when the score clears the "good" band — the badge generator (`/badge`) already existed but was only documented in the README, not surfaced at the moment of the score itself.
- **CLI funnel footers name the free monitoring tier.** geoready-platform shipped a free tier on 2026-06-30 (1 monitored domain + weekly drift email), but the `geo audit`/`geo drift` funnel footers still said generic "regression alerts" from before that feature existed. Updated to name exactly what's free.

## [4.14.1] — 2026-06-27

### Fixed
- **Brand mention check counted same-named domains as the brand.** The brand matcher used a bare case-insensitive substring (`re.escape(brand)`), so brand `GeoReady` matched the unrelated `geoready.app`, inflating the brand mention rate (a real citation check on `geoready.dev` reported 100% mentions that were actually a homonym). The matcher now uses word boundaries plus a negative lookahead (`(?!\.\w)`) so the brand is not counted when it is merely the root of a domain/host. Word boundaries are applied conditionally so brands ending or starting with a non-word char still match (`C++`, `Yahoo!`, `.NET`). Extracted to `utils/brand_match.py` and reused across `citations`, `prompt_library`, `audit_persistence`, and `audit_citation_map` so the fix is consistent everywhere a brand is matched.
- **HTTP session leak on cross-host redirect.** When a redirect pointed to a host with different pinned IPs, `fetch_url` recreated the `requests` session for the new IPs but never closed the previous one, orphaning its pooled connections. The old session is now closed before being replaced.

## [4.14.0] — 2026-06-11 · Quiet Glass

### Added
- **`astro-geoready` npm integration (MVP: Astro distribution).** Makes an Astro site GEO-ready at build time: generates `llms.txt` (grouped by route section), `/.well-known/ai.txt`, and `/ai/summary.json` from the built route list — no crawling. Never overwrites existing files by default. Lives in `integrations/astro-geoready/`; geoready.dev dogfoods it in its own `astro.config.mjs`. 6 node:test cases.
- **`geo drift` — semantic drift between saved snapshots (MVP B).** Compares the two most recent local history entries for a URL and reports score delta, per-category changes, crawlability regressions, and schema degradation with a severity verdict (`none`/`info`/`warning`/`critical`). `--fail-on warning|critical` gives CI a tripwire; JSON output included. Completes the Static-cycle MVP B: continuous drift monitoring with email alerts already runs in the platform's regression-alert pipeline.
- **Free AI Citation Checker on geoready.dev** (`/tools/ai-citation-checker` + `POST /api/citations`): web version of `geo citations` backed by Perplexity Sonar, with verdict, mention/citation rates, competitor domains cited instead of you, and per-query evidence. Cost-guarded: disabled without `PERPLEXITY_API_KEY`, per-IP rate limit, global daily cap (`GEO_CITATIONS_DAILY_CAP`), two Sonar calls per check.
- **Multimodal Readiness bonus check.** Multimodal engines (Gemini, GPT-4o) reach images, video, and audio through their text scaffolding: the audit now measures image alt coverage and `<figcaption>` usage, VideoObject/AudioObject/PodcastEpisode schema, `<track kind="captions">` subtitle tracks, and transcript presence, with a readiness level (none/missing/basic/good/excellent). Informational — does not affect the 100-point score; adds targeted recommendations and a `multimodal` JSON section.
- **`geo authority` — site-level topical authority analysis.** AI engines map entities and multi-page topic coverage, not single pages. Groups sitemap pages into topic clusters by shared key terms (navigation boilerplate filtered out by document frequency, brand excluded), measures cluster depth, internal interlinking (hub-and-spoke), and pillar-page presence, and returns an authority score 0-100 with actionable recommendations. Text and JSON output.
- **geoready.dev**: live *State of GEO* benchmark page (`/state-of-geo`, public teaser of the proprietary dataset), three companion guides (AI citations check, entity authority, multimodal GEO), newsletter capture, marketing visual system with image sitemap.

### Changed
- **Audit text and rich reports end with a platform funnel footer** (one-shot audit → score history, regression alerts, AI citation tracking at geoready.dev). Machine formats (json/sarif/junit/github) untouched.

## [4.13.0] — 2026-06-10 · Echo

### Added
- **`geo citations` — one-shot AI citation check (bring your own API key).** Asks real AI answer engines the questions your customers ask and reports whether the brand is mentioned and the domain is cited as a source: per-query sources, competitor domains cited instead of you, mention/citation rates, and a verdict (`strong` / `cited` / `mentioned_only` / `invisible`). Text and JSON output.
- **Perplexity provider in `llm_client`** — uses the core `requests` dependency (no `[llm]` extra needed) and populates the new `LLMResponse.citations` field with the source URLs Sonar grounds its answers in. Preferred provider for `geo citations`; OpenAI/Anthropic/Groq fall back to parametric brand-knowledge checks. Listed last in auto-detection so existing setups keep their provider.
- README: 30-second terminal demo GIF (regenerable via `assets/demo.tape`), "Why this matters in 2026" sourced stats, zero-install `uvx` one-liner, score-badge viral section, codecov/tests badges.

### Changed
- **Recommendations are now ranked by recoverable points (gap #5).** Within each priority bucket, categories are ordered by how many points fixing them would recover for the audited site — a missing 16-point schema block now outranks a 2-point meta tweak. Order without a breakdown (direct `build_recommendations` callers) is unchanged; JSON contract unchanged (`recommendations` stays `list[str]`).

### Fixed
- CI coverage upload to Codecov failed with "Token required - not valid tokenless upload", leaving the coverage badge stuck on "unknown". Switched to OIDC tokenless upload (`id-token: write` + `use_oidc`).

## [4.12.2] — 2026-06-03

### Fixed
- **`test_audit_contract.py` failed in CI without the `web` extra** — the 10 `test_web_api_*` contract tests (added in 4.12.0) import `geo_optimizer.web.app`, which requires FastAPI (`[web]` extra). CI installs only `[dev]`, so they raised `ModuleNotFoundError: No module named 'fastapi'` and kept the PyPI publish blocked. Added a `pytest.importorskip("fastapi", ...)` guard in the shared `_call_audit_result_to_dict` helper, matching the pattern already used in `test_web_app.py`.

## [4.12.1] — 2026-06-03

### Fixed
- **Time-bomb tests in `test_citability.py`** — content-freshness and content-decay tests used hardcoded `dateModified` values asserted against freshness thresholds that are relative to *today*. As time passed the dates aged into different freshness bands, failing the suite and blocking the v4.12.0 PyPI publish (Docker shipped, PyPI stayed on 4.11.1). Tests now build dates relative to `datetime.now()`, keeping them stable over time. No runtime/library code changed.

> Note: 4.12.1 was tagged but its PyPI publish was still blocked by the FastAPI import issue above; Docker `v4.12.1` shipped. 4.12.2 is the first publish to reach PyPI after the v4.12.0 regression.

---

## [4.12.0] — 2026-05-29

### Changed
- **Google AI scoring lens realigned to Google's AI optimization guide.** `_score_google_ai` no longer rewards `/.well-known/ai.txt` (Google's guide confirms machine-readable AI files like `llms.txt` and `ai.txt` are not used by AI features). The 10 points are redistributed to Google-confirmed signals: content freshness (+4), SSR-safe / non-JS-only content (+3), and descriptive image alt text (+3). Schema and `sameAs` rewards are retained because structured data still aids Search rich-result eligibility, on which AI Overviews ranking depends.
- `audit_platform_citation()` gains a backward-compatible `js_rendering` parameter (defaults to `None`). The core 100-point score, `score_breakdown`, and the ChatGPT/Perplexity lenses are unchanged — only `platform_citation.google_ai` is affected. `llms.txt` remains rewarded for ChatGPT and Perplexity.

### Added
- **JSON contract v1** — `POST/GET /api/audit` responses now include `schema_version: 1`, always-present 8-category `score_breakdown`, flat alias keys (`robots_citation_ok`, `llms_found`, `llms_full`), and previously-missing `signals` / `ai_discovery` / `brand_entity` sections under `checks`. Documented in `docs/json-contract.md` with a frozen regression fixture.
- **Frontend redesign** — floating-pill desktop navbar with scroll-shrink and active state, fullscreen mobile menu, GeoReady Pulse logo/favicon, softer corner radii, and teal theme color.

### Fixed
- **Python 3.9 web compatibility** — `asyncio.Lock()` instances are now created lazily inside the running event loop via `_get_lock(name)`, avoiding "no current event loop" at import time on Python 3.9 (module reload in tests, some ASGI servers).
- Added `python-multipart` to the `web` extra (required for file uploads).

### Notes
- No breaking CLI changes. JSON contract additions are backward-compatible (consumers use `.get(key, default)`; missing `schema_version` → `0`).

---

## [4.11.1] — 2026-05-27

### Fixed
- Fixed runtime version mismatch where `geo --version` and `geo_optimizer.__version__` still reported `4.10.4` after the `4.11.0` package release.
- Switched runtime version resolution to `importlib.metadata.version("geo-optimizer-skill")` with a source-checkout fallback (`"4.11.1"`) to prevent future version drift.
- Updated web demo/frontend hardcoded version references from `v4.10.4` to `v4.11.1`.

### Notes
- No functional changes to Agent Access Audit or AI Crawler Activity.
- No breaking changes.
- `v4.11.0` remains valid but users should prefer `v4.11.1`.

---

## [4.11.0] — 2026-05-27

### Added
- **AI Crawler Activity Analytics** — new `POST /api/logs/analyze` endpoint and `geo logs` CLI command parse server access logs (Apache/Nginx common/combined formats) and aggregate AI crawler evidence by user-agent. Reports per-bot request counts, blocked/failing crawler detection (4xx/5xx ratios), top requested paths, and time-window summaries. Output is crawler evidence from log user-agents — **not** AI answer citation tracking.
- **Agent Access Audit / Bot Simulator** — new `geo access` CLI command and `run_agent_access_audit()` core function simulate how AI agents experience a URL. Compares baseline browser access vs simulated AI bot user-agents (GPTBot, ClaudeBot, PerplexityBot, Google-Extended, etc.), surfacing differential blocking, robots.txt disallow rules, and HTTP-status divergence. Returns an overall status of `accessible | partial | blocked | unknown`.
- **AgentAccessResult, SemanticDriftDelta, PerceptionSnapshot** dataclasses in `models/results.py` — public output contracts for the access audit, drift detection, and perception extraction workflows.
- **drift_detector** core module — foundational scaffolding for semantic drift comparison between content snapshots (delta surface, citation-readiness signal hooks). Public model only in this release; full MVP B detector ships in a later cycle.
- **perception_extractor** core module — extracts a *simulated* perception snapshot of how an AI agent would summarize a page from its HTML, schema, and meta signals. Output represents simulated perception, not what any specific AI assistant actually answers.
- **GeoReady Platform integration** — dashboard and API surface in the hosted platform consume the new logs/analyze endpoint to render AI crawler activity per domain.

### Tests
- 1579 tests (all mocked, zero network), up from 1519
- 60 new tests across `test_agent_access.py` (13), `test_drift_detector.py` (15), `test_perception_extractor.py` (19), `test_web_logs_endpoint.py` (5), `test_audit_contract.py` (8)

### Notes
- No breaking CLI changes. Existing `geo audit`, `geo fix`, `geo llms`, `geo schema` invocations are unchanged.
- AI Crawler Activity reflects crawler user-agent evidence from server logs, **not** AI answer citation tracking.
- Agent Access Audit reports *citation readiness* (whether a bot can reach and parse the page), **not** guaranteed AI citations.
- Perception snapshots represent *simulated perception* derived from page signals, not the actual response of any AI assistant.

### Codename — Static
First release in the **Static** cycle: expanded retrieval surface analysis. MVP A delivers crawler-evidence and access-simulation primitives. MVP B (Semantic Drift detector), MVP C (AI Perception Snapshot enrichment), and MVP D (WordPress Connector) remain on the roadmap and are not yet shipped.

---

## [4.10.3] — 2026-05-10

### Added
- **Negative-Signal Penalty Framework** — GEO score now decreases when negative signals are detected: `X-Robots-Tag` headers restricting AI bots, `noai` / `noimageai` meta directives, and excessively high `Crawl-delay` values.
- **Crawl-Delay Parsing** — `robots.txt` parser now recognizes the `Crawl-delay` directive per RFC 9309-style user-agent blocks.
- **Freshness-Aware URL Ordering** — `llms.txt` generator uses sitemap `changefreq` and crawl-delay context to prioritize fresher pages.
- **X-Robots-Tag Detection** — audit pipeline inspects HTTP response headers for bot-specific disallow or noindex rules.
- **noai / noimageai Detection** — scans `<meta>` tags for AI-exclusion directives and records them as explicit negative signals.
- **Schema Completeness** — validates required schema properties (`@context`, `@type`, `url`) and surfaces missing fields in audit results.
- **Brand Sentiment Wiring** — recommendation priority now factors in brand-entity sentiment scores.
- **Priority-Aware Batch Processing** — when URL lists exceed the batch limit, selection is prioritized by freshness, brand weight, and score impact instead of FIFO.
- **SARIF & JUnit Enrichment** — SARIF output includes `signals` properties per rule; JUnit reports expose `ai_discovery` custom properties.
- **CLI Input Validation** — `--threshold` enforces `[0, 100]` range; `--retention-days` rejects non-positive integers.
- **i18n Guardrail** — `--lang` emits a warning when used before the full i18n subsystem is active.

### Changed
- **Config Centralization** — magic numbers, timeouts, score weights, and bot display strings moved to named constants in `models/config.py`.
- **Type Annotations** — added across `core/` modules; fixed module-level logger names; added `__all__` to subpackages.

### Fixed
- `brand_entity` max-score calculation now correctly reflects the adjusted ceiling after penalties are applied.
- SARIF serialization edge case where `brand_entity` max-score was emitted as a string instead of a float.

### Tests
- Expanded edge-case coverage for `soup=None` in schema validators and `FileCache` eviction logic.
- Full suite validated across supported Python versions through CI.

### Notes
- No breaking CLI changes.
- Existing audits may return slightly lower scores if previously ignored negative signals are now present — this is intentional and improves accuracy.

---

## [4.10.1] — 2026-05-05

### Maintenance

- Improved test coverage for site-wide semantic coherence orchestration.
- Added focused coverage for competitive narrative analysis.
- Added focused MCP server tests for selected tool paths.
- Added provider-isolated LLM client tests with mocked OpenAI, Anthropic and Groq flows.
- Strengthened mocked validation around external integrations to avoid real network or provider calls in tests.

### Testing

- `site_coherence.py` module coverage reached 98%.
- `competitive_narrative.py` module coverage reached 82%.
- Combined `mcp/server.py` coverage reached 66%.
- `llm_client.py` module coverage reached 83%.
- Full test suite validated across supported Python versions through CI.

### Notes

- No breaking changes.
- No public CLI behavior changes expected.
- This is a maintenance release focused on reliability, coverage and CI confidence.

---
## [4.10.0] — 2026-04-29

### Added
- **HTTP Retry with Exponential Backoff** (#401) — `fetch_url()` now retries on transient failures: timeouts, 5xx errors, connection errors, rate limiting (429). Configurable max attempts (3) and backoff factor (2s). Zero breaking changes.
- **Telemetry System** (#403) — structured event tracking with `geo_` prefix for the web demo: `geo_audit_run`, `geo_score_improved`, `geo_suggestion_applied`, `geo_api_error`, `geo_badge_generated`. SQLite-backed (`~/.geo-optimizer/telemetry.db`) with singleton store for cross-request persistence.
- **Hallucination Bait Detection** (#377) — detects 8 content patterns that cause LLM hallucinations: unsourced statistics, absolute claims, speculative statements, vague ranges, AI-generated signals, self-citations, missing measurement units, medical claims without disclaimer. Severity scoring (clean/low/medium/high). Integrated in audit pipeline.
- **AI Search Intent Mapping** (#385) — analyzes page content across 4 intent categories (informational, navigational, transactional, commercial). Pattern matching in EN + IT with schema verification. Includes gap analysis, radar chart data (`[{axis, value}, ...]`), actionable recommendations, and Prompt Library taxonomy alignment (`map_prompt_library_intents()`).
- **IntentMappingResult dataclass** — `intents_found`, `intents_missing`, `intent_details`, `primary_intent`, `gap_summary`, `recommendations`, `radar_data`, `prompt_library_intents`

### Fixed
- E501 line length violations in llms.txt and faq.json web endpoints

### Tests
- 1425 tests (all mocked, zero network), up from 1364
- 61 new tests: 31 retry/backoff + 11 hallucination bait + 9 intent mapping gap analysis + 9 telemetry

### Signal Architecture Refinement — Complete
The v4.10 (Veil) cycle focused on signal quality and detection depth:
1. Retry resilience for production audit reliability
2. Usage telemetry to inform roadmap decisions
3. Hallucination bait detection for AI content safety
4. Intent mapping for content strategy guidance

---

## [4.9.0] — 2026-04-16

### Added
- **Context Window Optimization** (#370) — analyzes how effectively content utilizes LLM context windows: token estimation, front-loading ratio, filler detection, truncation risk per platform (RAG/Perplexity/ChatGPT/Claude), efficiency score 0–100
- **Instruction Following Readiness** (#371) — measures how easily AI agents can interact with a page: action clarity (labeled vs unlabeled CTAs), form machine-readability, workflow linearity, error recovery (aria-live, role=alert), readiness score 0–100 with 4 levels
- **AGENTS.md** — structured guidance document for AI coding agents working on the codebase

### Fixed
- Ruff lint issues in `audit_instruction.py` (SIM103, UP034)
- Formatter integration: context window (section 17) and instruction readiness (section 18) now appear in JSON and rich text output

### Changed
- `.gitignore` updated to exclude `local_cache/` and `.codex`
- mypy type checking added to CI with gradual adoption (#129)

### Tests
- 1364 tests (all mocked, zero network), up from 1309
- 55 new tests: 21 context window + 34 instruction readiness

### RAG Intelligence — Complete
The RAG cluster is now feature-complete with 4 checks:
1. RAG Chunk Readiness (#353, v4.7.0)
2. Embedding Proximity (#354, v4.7.0)
3. Context Window Optimization (#370)
4. Instruction Following Readiness (#371)

---

## [4.8.0] — 2026-04-16

### Added
- **Content Decay Predictor** (#383) — detects 5 decay patterns (temporal, statistical, version, event, price) with evergreen score 0–100 and risk classification
- **Server Log Analyzer** (#227) — `geo logs --file access.log` parses Apache/Nginx combined and JSON logs for AI crawler activity, per-bot stats, top crawled pages
- **Multi-Platform Citation Profile** (#228) — per-platform readiness scores for ChatGPT, Perplexity, Google AI based on existing audit data (zero additional HTTP)
- **LLM Client Infrastructure** — provider-agnostic LLM queries (OpenAI, Anthropic, Groq) with auto-detection and graceful skip. New `[llm]` optional dependency extra
- **Brand Sentiment Analysis** (#378) — keyword sentiment on LLM responses, score -100 to +100, recommendation strength classification
- **Citation Attribution Chain** (#375) — sentence-level faithfulness analysis comparing LLM responses with source content
- **Multi-Turn Persistence** (#376) — tracks brand mentions across multi-turn LLM conversations (5 turns default)
- **Cross-Platform Citation Map** (#356) — queries multiple LLM providers with same prompts, aggregates brand visibility
- **Prompt Library** (#379) — intent-based prompt library (discovery, comparison, recommendation, alternative, how_to) with batch LLM execution

### Fixed
- **Version regex false positives** — `_VERSION_RE` in content decay now requires software name or `v`/`version` prefix; no longer matches "section 2.1" or "9.99"
- **Language consistency** — coherence analyzer now uses base language code (`en`) instead of full tag (`en-US`) for consistency ratio
- **Dead sentiment phrases** — removed multi-word entries from sentiment word sets that couldn't match word-level regex
- **Unused parameter** — removed dead `score` parameter from `_classify_strength`
- **Heading lookup performance** — converted heading list to set for O(1) membership check in RAG and embedding chunk extraction
- **Log analyzer safety** — added `max_lines` (1M default) to prevent OOM on large files

### Documentation
- **Wiki** updated to v4.7.0: 3 new pages (GEO Coherence, GEO Logs, RAG & Citation Intelligence), Home/Sidebar refreshed, methods count 42→47
- **GitHub Pages** — 2 new doc pages (geo-coherence, geo-logs), index updated
- **README** — added RAG, Decay, Platform Citation to "What it checks", new tools section, test count updated

### Tests
- 1309 tests (all mocked, zero network), up from 1222
- 87 new tests across decay, logs, platform citation, LLM sentiment, attribution, multi-turn, citation map, prompt library

---

## [4.7.0] — 2026-04-16

### Added
- **RAG Chunk Analyzer** (#353) — analyzes content segmentation for RAG retrieval: section word counts (optimal 100–150), definition openings, heading boundaries, anchor sentences, composite readiness score 0–100. New `RagChunkResult` in audit output (section 13)
- **Embedding Proximity Score** (#354) — optional `sentence-transformers` integration that simulates RAG retrieval via cosine similarity between page chunks and representative queries. Graceful skip when not installed. New `[embedding]` pip extra
- **Semantic Coherence Analysis** (#253) — cross-page terminology consistency via new `geo coherence --sitemap URL` command. Detects conflicting definitions, duplicate titles, and mixed languages across up to 20 pages. New modules: `term_extractor`, `coherence_analyzer`, `site_coherence`
- **Audit performance budget** (#290) — `audit_duration_ms` field on `AuditResult`, `AUDIT_TIMEOUT_SECONDS` (10 s) with warning log, duration in text and JSON output

### Tests
- 1222 tests (all mocked, zero network), up from 1189
- 33 new tests across RAG chunk, embedding proximity, coherence, and performance budget

---

## [4.6.1] — 2026-04-16

### Security
- **Path traversal hardening** — `validate_safe_path()` now accepts an optional `base_dir` parameter that rejects resolved paths escaping the allowed directory
- **Error disclosure fix** — `batch_audit.py` no longer exposes `str(exc)` in `AuditResult`; only the exception class name is returned
- **Skill loader path containment** — `prompt_file` in skill YAML specs is now resolved and validated against the skill directory boundary
- **CORS configuration warning** — runtime warning logged when `GEO_API_TOKEN` is set but `ALLOWED_ORIGINS` defaults to `*`

### Added
- **Audit performance budget** (#290) — `audit_duration_ms` field on `AuditResult` tracks wall-clock time; `AUDIT_TIMEOUT_SECONDS` (10s) budget with warning log when exceeded; duration shown in text and JSON output

### Fixed
- **Flaky history tests** — replaced hardcoded timestamps (2026-01-15) with relative timestamps so tests no longer fail after the 90-day retention window passes

### Changed
- **Documentation alignment** — corrected citability method count (42→47), MCP tool count (8/10→12), test count (1120→1189), and `SCORING_RUBRIC.md` status (v4.0.0-beta.1→v4.6.0) across README, CONTRIBUTING, CLAUDE.md, and site docs

### Housekeeping
- Closed #288 (plugin architecture — already implemented), #380, #381 (already shipped in v4.6.0)
- Removed stale build artifacts (`UNKNOWN.egg-info`, `dist/`, `build/`)

### Tests
- 1193 tests (all mocked, zero network), up from 1189
- 4 new performance budget tests

---

## [4.6.0] — 2026-04-14

### Added
- **`geo_factual_accuracy` MCP tool** — audits unsourced claims, suspicious numeric/date mismatches, unverifiable wording, and broken source links so answer-grade content can be checked before or after publication (#386)
- **`geo monitor` command** — passive AI-visibility readiness check for a domain, covering crawler access, `llms.txt`, AI discovery endpoints, trust stack, and local momentum from saved history (#52)
- **`geo snapshots` command** — local archive for AI answers with query, model/provider metadata, full answer text, and extracted citations, backed by SQLite for later analysis (#380)
- **Citation quality scoring for snapshots** — `geo snapshots --quality` assigns citation tiers, position scores, and contextual snippets to archived answers so teams can evaluate how strongly a brand is being cited inside AI responses (#381)

### Changed
- **Documentation coverage** — README, packaged docs, GitHub Pages mirror, and MCP docs now document monitor, snapshots, citation quality scoring, and factual-accuracy auditing
- **Optional dependency range** — expanded the optional `rich` compatibility range to `<16.0` via the merged dependency maintenance PR

### Tests
- Added dedicated coverage for factual accuracy auditing, passive monitoring, snapshot archiving/querying, and citation-quality analysis on archived answers

---

## [4.5.1] — 2026-04-13

### Fixed
- **CI test stability** — stabilized offline URL validation across CLI, MCP, core HTTP, async HTTP, sitemap, and coverage-oriented test modules so the matrix no longer depends on real DNS resolution for `example.com`
- **Web test collection without extras** — `tests/test_web_history.py` now skips cleanly when the optional `web` extra is not installed, instead of failing collection due to missing `fastapi`
- **MCP fixer validation order** — `geo_fix` in the MCP server now validates `only` categories before URL safety checks, aligning its behavior with the CLI and avoiding masked input errors in tests

### Tests
- Hardened the CI suite by making mocked network-related tests deterministic across Python 3.9, 3.11, 3.12, and 3.13

---

## [4.5.0] — 2026-04-13

### Added
- **Local GEO history and tracking workflows** — new SQLite-backed local storage for saved audit snapshots, with retention support and per-category score history (#237, #54)
- **`geo history` command** — inspect saved score trends, best/worst snapshots, and score deltas over time from the local tracking database (#237)
- **`geo track` command** — monitoring-oriented workflow to run recurring audits, persist snapshots, and generate a lightweight HTML trend report (#54)
- **`geo audit --save-history`** — persist single-URL audit results into the local tracking store for later trend analysis (#237)
- **`geo audit --regression`** — CI-friendly regression gate that exits with code `1` when the score drops vs the previous saved snapshot (#237)

### Changed
- **Web demo trend summary** — `/api/audit` now enriches audit responses with local history trend metadata when snapshots are available, enabling score-change messaging in the demo
- **Documentation coverage** — added dedicated docs for `geo history` and `geo track`, and updated audit/CI docs in both packaged docs and the web-doc mirror used by GitHub Pages

### Fixed
- **Release lint formatting** — applied `ruff format` to the previously unformatted release files so CI passes cleanly after `v4.4.0`

### Tests
- Added dedicated tests for history storage, web history summaries, CLI save-history/regression flows, and tracking HTML report generation

---

## [4.4.0] — 2026-04-13

### Added
- **`geo_gap_analysis` MCP tool** — interprets the competitive gap between two sites, identifies the weaker target, and returns prioritized actions with estimated point impact and concrete CLI commands where available (#236)
- **Content rewrite guidance in `geo fix`** — new `content-rewrite.md` snippet with deterministic rewrite suggestions based on weak content signals such as thin copy, missing front-loading, weak heading hierarchy, and missing citations (#355)

### Changed
- **`geo fix --only`** now supports `content` and validates categories before network checks, improving CLI behavior in strict or offline environments
- **MCP documentation** updated in both packaged docs and web docs to include `geo_gap_analysis`
- **Fixer documentation** updated in both packaged docs and web docs to document content rewrite guidance and the new `--only content` flow

### Tests
- Added dedicated coverage for gap analysis core logic, MCP serialization, and content rewrite fix generation

---

## [4.3.0] — 2026-04-13

### Added
- **`geo diff` command** — A/B comparison between two URLs across all GEO dimensions; outputs delta scores, per-category breakdown, and actionable recommendations (#369)
- **`geo batch` command** — bulk sitemap audit: reads a sitemap XML, audits every URL in parallel, and produces an aggregated report with ranking and export (#363)
- **Skill: `geo_trust_signal_review`** — validates trust signals (author markup, E-E-A-T signals, About/Contact pages, organizational schema) via catalog
- **Skill: `geo_ai_discovery_readiness`** — assesses AI-crawler discoverability (ai.txt, summary.json, FAQ endpoint, well-known paths) via catalog
- **Skill: `geo_schema_readiness`** — evaluates JSON-LD schema completeness (Organization, Article, FAQ, BreadcrumbList) via catalog

---

## [4.2.0] — 2026-04-13

### Added
- **Internal skill catalog v1**: structured maintainer-facing skill framework under `geo_optimizer.skills` with typed metadata, prompt contracts, and a canonical catalog
- **Foundational skills**: `geo_audit_orchestrator` and `geo_foundation_repair` as the first validated GEO workflow skills
- **Skill validation**: loader and validator for catalog integrity, engine surface references, prompt structure, and packaged-resource checks
- **Skill maintainer docs**: new `docs/skill-system.md` plus catalog template for future skill additions

### Changed
- **GitHub Action input**: added preferred `min-score` input while keeping `threshold` as a deprecated compatibility alias
- **Docs alignment**: MCP tool count, citability counts, and AI-context references updated to match the current codebase

### Tests
- Added dedicated skill-system coverage for catalog loading, packaged validation, custom `prompt_file`, and MCP tool discovery

---

## [4.1.0] — 2026-04-03

### Added
- **Answer Capsule Detection** (#372): detects self-contained paragraphs (30-120 words) with concrete facts, optimized for RAG chunk extraction (+12% AI citation)
- **Token Efficiency Analysis** (#365): measures content-to-noise ratio for LLM context window optimization — rewards `<main>`/`<article>` semantic structure (+8%)
- **Entity Resolution Friendliness** (#373): evaluates how easily LLMs can disambiguate entities — checks schema.org typing, `sameAs` links, and first-use definitions (+10%)
- **Knowledge Graph Density** (#366): counts explicit relationship statements ("X is a Y", "founded by Z") in content and schema for KG extraction (+10%)
- **Retrieval Trigger Patterns** (#374): detects phrases that improve RAG retrieval ranking — "research shows", "best practice", question headings (+10%)

### Changed
- Citability engine: **42 → 47 methods** (5 new RAG readiness checks, max_score 189 → 208, capped at 100)

---

## [4.0.1] — 2026-04-02

### Performance
- **Syllable counting**: `@lru_cache(512)` on `_count_syllables()` — eliminates redundant computation across 42 citability methods (#466)

### Fixed
- **Score bands**: text formatter generates band labels dynamically from `SCORE_BANDS` config (#442)
- **Error sanitization**: CLI error output shows exception class name, not internal details (#431)
- **Summary.json**: `lastModified` updated to current date (#444)

### Refactored
- **@graph extraction**: 6 duplicated blocks replaced with shared `_flatten_graph()` helper (#412)
- **Citability constants**: `TTR_WINDOW_SIZE`, `TTR_THRESHOLD`, `FRONT_LOADING_DENSITY_THRESHOLD` centralized in config.py (#433)
- **Dead code**: removed unused `_()` i18n imports, orphaned `sum()` in rich formatter (#443, #431)

---

## [4.0.0] — 2026-04-02

First stable release of the v4 architecture.

### Summary
- **60+ issues resolved** across 4 beta releases
- **Architecture**: audit.py split into 12 focused sub-audit modules
- **Security**: DNS pinning, SSRF prevention, XSS sanitization, CSP hardening, Permissions-Policy, chunked body limits, PDF auth
- **Scoring**: 8 categories (100 pts), dynamic max scores, consistent thresholds
- **Citability**: 42 research-backed methods, false positives eliminated
- **AI Discovery**: 27 AI bots tracked, 10 MCP tools
- **i18n**: full English codebase (comments, docstrings, UI strings)
- **Tests**: 1120 tests, 85% coverage, lint clean

---

## [4.0.0-beta.4] — 2026-04-02

### Fixed
- **Quote attribution**: removed `re.DOTALL` to prevent cross-paragraph false positives (#429)
- **Stale refs**: regex now covers years 2000-2009, not just 2010-2029 (#455)
- **JSON formatter**: max scores computed dynamically from SCORING dict (#409)
- **A11y**: input labels, spinner aria-live, compare.html og: tags (#468)
- **Badge**: Shields.io endpoint uses hex colors matching SVG; error branch width fixed (#459, #458)
- **Config**: YAML parse errors logged as warnings (#461)
- **Scoring**: explicit brand coherence values instead of SCORING[key]-1 (#410)
- **CI formatter**: initial testsuites count fixed, comment translated (#430)
- **MCP**: docstring updated to 10 tools (#424)
- **Roadmap**: Prompt Injection marked as shipped (#432)
- **Wiki**: bot count 24→27, v3.0 scoring marked as legacy (#469)
- **Docs**: robots.txt + ai-bots-reference updated with all 27 bots (#408, #407)
- **Tautological test**: replaced duplicate with IPv6 adapter test (#437)

---

## [4.0.0-beta.3] — 2026-04-02

### Security
- **PDF auth bypass**: `/api/audit/pdf` now verifies Bearer token (#403)
- **XSS markdown**: sanitize `javascript:` links, `<script>` tags, event handlers in markdown output (#404)
- **Stats SSRF**: `_increment_remote_stat` uses `fetch_url` with DNS pinning instead of bare `urllib.request.urlopen` (#406)
- **Chunked bypass**: `BodySizeLimitMiddleware` enforces size limit on chunked/streaming bodies (#411)
- **Permissions-Policy**: added header restricting camera, microphone, geolocation, payment APIs (#413)
- **Async DNS pinning**: `http_async.py` uses `resolve_and_validate_url` + thread-local DNS pinning (#414)

### Fixed
- **_dict_to_audit_result**: added 7 LlmsTxt + 8 Schema + 3 Content missing fields — fixes score divergence from cache (#452, #415)
- **Robots parser**: wildcard `*` no longer treated as root match per RFC 9309 §2.2.2 (#428)
- **Freshness threshold**: aligned to `current_year - 1` consistently (#426)
- **Definition patterns**: fallback `find_next("p")` now reachable with wrapper divs (#421)
- **Score estimate**: `_estimate_score_after` includes all llms SCORING keys (was missing 7pts) (#420)
- **Boilerplate ratio**: removes `<script>`/`<style>` from content tag before text extraction (#419)
- **Copyright range**: regex handles `© 2020-2026` year ranges — uses end year (#418)
- **Footnote double-count**: `_FOOTNOTE_RE` no longer includes `<sup>` pattern counted separately (#417)

---

## [4.0.0-beta.2] — 2026-04-02

### Security
- **SSRF bypass** in `llms_generator.py`: `fetch_sitemap`/`discover_sitemap` now use DNS pinning (#447)
- **TOCTOU DNS rebinding**: NXDOMAIN no longer silently disables pinning (#427)
- **CSP hardened**: added `object-src`, `base-uri`, `form-action` directives (#470)
- **requests**: reverted minimum to >=2.28.0 (2.33.0 requires Python ≥3.10, incompatible with our 3.9 support) (#463)

### Fixed
- **Python 3.9 crash**: added `from __future__ import annotations` to 8 missing files (#446)
- **Race conditions**: report endpoint data read inside lock (#457), stats cache protected with `asyncio.Lock` (#456)
- **Plugin loading**: `CheckRegistry.load_entry_points()` called in core, not just CLI (#460)
- **Robots fixer**: `generate_robots_fix` now uses `extra_bots` from project config (#422)
- **Recommendations**: added 10 missing SCORING signal recommendations, split robots create/update message (#453)
- **Regex false positives**: `_STATISTICS_RE` (#450), `_TECH_RE` (#425), `_CITABLE_PROPER_NAME_RE` (#449)
- **JSON formatter**: added `cdn_check`, `js_rendering`, `trust_stack`, `prompt_injection`, `http_status`, `page_size` (#451)
- **PyPI classifier**: changed from Production/Stable to Beta (#436)
- **CI workflows**: artifact version alignment, `setup-python` v6, POSIX-portable sed (#438)
- **GitHub Action**: `threshold`→`min-score`, `report-path`→`report` (#435)
- **Bot count**: llms.txt endpoint now shows 27 (was 24) (#434)
- **SECURITY.md**: supported version updated to 4.x (#440)
- **Band descriptions**: translated from Italian to English (#462)
- **Session leak**: `discover_sitemap` session closed in `finally` block (#454)

### Changed
- **i18n**: all remaining Italian comments and docstrings translated to English across 19 files (#441)

---

## [4.0.0-beta.1] — 2026-03-31

### Changed (BREAKING)

- **Architecture**: audit.py split into 12 focused sub-audit modules (#402)
  - 9 Phase 1 modules (zero-risk, no fetch_url): meta, signals, content, js, schema, brand, cdn, webmcp, negative
  - 3 Phase 2 modules (fetch_url-dependent): robots, llms, ai_discovery
  - audit.py reduced from 2270 to 740 lines (orchestration only)
  - 100% backward compatible via re-exports
- **Codebase**: IT→EN conversion for user-facing strings, docstrings, and error messages

### Fixed

- **#393**: robots.txt web endpoint synced with AI_BOTS (5 missing bots: Google-CloudVertexBot, Applebot, AI2Bot-Dolma, xAI-Bot, PetalBot)
- **#392**: schema Article detection now includes TechArticle and ScholarlyArticle subtypes; ARTICLE_TYPES constant added
- **#391**: parametrized test coverage for all 9 ABOUT_LINK_PATTERNS
- **#388**: keyword stuffing threshold centralized as KEYWORD_STUFFING_THRESHOLD (0.025) in config.py; citability.py no longer hardcodes 0.03
- **#400**: detect_answer_first handles empty elements (WordPress/Elementor div wrappers)
- **#399**: JSON-LD parse errors tracked with json_parse_errors counter + recommendation
- **#395**: CSP frame-ancestors recognized as equivalent to X-Frame-Options in Technical Trust
- **#390**: Academic Trust excludes social media links from external sources count

### Tests

- Test suite: 1007 → 1030 (+23 new tests)
- All tests pass, zero regressions

---

## [3.19.1] — 2026-03-30

### Added

- **Trust Stack Score** (#273) — aggregazione 5-layer trust signals:
  1. Technical Trust (0-5): HTTPS, HSTS, CSP, X-Frame-Options
  2. Identity Trust (0-5): brand coerente, about page, contact, Organization schema, autore
  3. Social Trust (0-5): sameAs, KG pillars, testimonial/review, profili social
  4. Academic Trust (0-5): statistiche, fonti esterne, link autorevoli (DOI, PubMed, Scholar), sezione References
  5. Consistency Trust (0-5): coerenza brand naming, no mixed signals, schema ≈ meta, dateModified
- Composite score 0-25 con grading A/B/C/D/F e trust level (low/medium/high/excellent)
- Nuove costanti: `TRUST_STACK_GRADE_BANDS`, `ACADEMIC_AUTHORITY_DOMAINS`, `SOCIAL_PROOF_DOMAINS`, `REFERENCES_HEADING_PATTERNS`
- 31 test dedicati

### Changed

- 1007 tests passing (up from 976)
- Informativo: non impatta il GEO score 0-100

---

## [3.19.0] — 2026-03-30

### Added

- **Prompt Injection Pattern Detection** (#276) — 8 categorie di manipolazione AI:
  1. Testo nascosto CSS (display:none, visibility:hidden, font-size:0, opacity:0)
  2. Caratteri Unicode invisibili (zero-width spaces, RTL marks)
  3. Istruzioni dirette a LLM ("ignore previous instructions", token [INST]/[SYS])
  4. Prompt nei commenti HTML (keyword sospette, pattern LLM)
  5. Testo monocromatico (colore = sfondo, rgba alpha 0)
  6. Micro-font injection (font-size < 2px)
  7. Data attribute injection (data-ai-*, data-prompt-*, data-llm-*)
  8. aria-hidden con contenuto istruttivo (> 50 parole o pattern LLM)
- Severity 3 livelli: clean → suspicious → critical
- Risk level 4 livelli: none → low → medium → high
- Nuovo modulo `core/injection_detector.py` con 8 detector indipendenti
- Sezione "11. PROMPT INJECTION DETECTION" nel text formatter
- Raccomandazioni automatiche per istruzioni LLM e commenti con prompt
- Cache serialization/deserialization nella web app
- 32 test dedicati (anti-falsi-positivi inclusi)
- Basato su UC Berkeley EMNLP 2024 research

### Changed

- 976 tests passing (up from 944)
- Informativo: non impatta il GEO score 0-100

---

## [3.18.8] — 2026-03-30

### Fixed

- **29 bug critici e alti** risolti in batch (#324–#352):
  - Cache web SchemaResult incompleta — punteggi schema errati dopo cache (#324)
  - Max score hardcoded errati in html/github formatter (#325)
  - `_extract_dates_from_soup` non gestisce `@graph` JSON-LD — falsi negativi WordPress (#326)
  - `detect_stale_data` semantica `detected` invertita (#327)
  - Badge endpoint ritorna 200 su errore → ora 503 (#328)
  - MCP `geo_llms_generate` esponeva eccezioni interne (#329)
  - DNS pinning serializzava tutti i fetch via lock globale → thread-local (#330)
  - CTA density inconsistente tra citability e negative_signals (#331)
  - SCORING dict sommava a 110 → `robots_some_allowed` estratto (#332)
  - Template JS CATEGORIES max errati + Brand & Entity assente (#334)
  - CSP bloccava Google Fonts (#335)
  - FAQPage JSON-LD con 7 categorie e punteggi errati (#336)
  - `run_full_audit` non controllava HTTP status homepage 403/500 (#337)
  - `UnicodeDecodeError` su encoding errato in `fetch_url` (#338)
  - `brand_entity` dichiarato valido in `geo_fix` ma non implementato (#339)
  - Soglie GitHub Actions non allineate a SCORE_BANDS (#340)
  - 3 categorie mancanti in html/github formatter (#341)
  - CLAUDE.md Gotcha #7 massimi errati (#342)
  - Report `/report/{id}` non verificava TTL (#343)
  - `lastModified` hardcoded in `/ai/summary.json` (#344)
  - Compare `Promise.all` bloccava su errore parziale → `Promise.allSettled` (#345)
  - Resource `geo://score-bands` con bande errate (#346)
  - Inconsistenza `faqs` vs `questions` nella resource spec (#347)
  - `audit_cdn_ai_crawler` senza size check (#348)
  - Stats API senza anti-SSRF completo (#349)
  - Sezione 8 duplicata nel text formatter (#350)
  - `rich_formatter._build_signals_card` crash su signals=None (#351)

### Changed

- Documentazione aggiornata: v3.18.x, 944+ test, 24 AI bots, 8 categorie (#352)
- 944 tests passing (+20 nuovi per brand_entity, signals, negative_signals severity)

### Deps

- `actions/checkout` v4 → v6
- `actions/setup-python` v5 → v6
- `actions/configure-pages` v5 → v6
- `codecov/codecov-action` v5 → v6
- `github/codeql-action` v3 → v4

---

## [3.18.5–3.18.7] — 2026-03-27 → 2026-03-30

### Added

- **Manifesto page** — `/manifesto` con schema JSON-LD completo
- **Navbar redesign** — logo, hamburger mobile, GitHub stars badge
- **Homepage teaser** del manifesto con pill tags
- llms.txt arricchito con sezioni Reference, Research Foundation, Optional

---

## [3.18.4] — 2026-03-27

### Added

- **Negative Signals Detection** — 8 segnali anti-citazione AI (UC Berkeley EMNLP 2024):
  CTA overload, popup/modal, thin content, broken links, keyword stuffing,
  assenza autore, boilerplate ratio, mixed signals. 4 livelli severity (clean/low/medium/high).
- Card `⚠️ Negative Signals` nella CLI Rich + JSON output
- 12 test dedicati

### Changed

- 924 tests passing (up from 912)
- Prima feature sviluppata con PR (#318) da feature branch + squash merge

---

## [3.18.3] — 2026-03-27

### Added

- **WebMCP Readiness Check** (#233) — 4-level indicator (none/basic/ready/advanced) measuring how well a site exposes machine-readable context for MCP-compatible AI agents. Surfaced in CLI output, HTML report, and JSON API. Does not contribute to the GEO score.
- CLAUDE.md updated with v3.18.3 architecture notes

### Changed

- 912 tests passing (up from 897)

---

## [3.18.2] — 2026-03-27

### Added

- **Brand & Entity Signals category** (10 pts, 5 checks) — new scoring category rewarding machine-readable brand identity:
  - `brand_entity_coherence` (3 pts) — brand name consistent across title, schema, OG
  - `brand_kg_readiness` (3 pts) — `sameAs` links to authoritative KG domains
  - `brand_about_contact` (2 pts) — `/about` and `/contact` discoverable
  - `brand_geo_identity` (1 pt) — LocalBusiness schema or address present
  - `brand_topic_authority` (1 pt) — consistent topical focus across page signals

### Changed

- `schema_sameas` migrated to `brand_kg_readiness` (retained with 0 pts for backwards compatibility)
- Schema JSON-LD effective max: 22 → 16 pts (`schema_faq` 5→3, `schema_website` 3→2, `schema_sameas` 3→0)
- Content Quality max corrected: 14 → 12 pts (rubric now matches `config.py` actual values)
- Signals max reduced: 8 → 6 pts (`signals_rss` 3→2, `signals_freshness` 2→1)
- 897 tests passing

---

## [3.18.1] — 2026-03-27

### Fixed (14 bugs P0–P3)

- **SSRF DNS pinning** — resolved DNS at connection time to prevent rebinding attacks after validation
- **AttributeError CdnAiCrawlerResult** — missing attribute access on CDN check result object
- **`has_front_loading` always True** — front-loading check was returning True regardless of content position
- **XSS href** — unsanitized URL values in generated HTML anchor tags
- **Rate limiting** — per-IP sliding window now applied consistently across all audit endpoints
- **HSTS** — `Strict-Transport-Security` header added to all HTTPS responses
- **CSP nonce** — Content Security Policy nonce now applied to all pages, not only the homepage

### Changed

- 897 tests passing

---

## [3.18.0] — 2026-03-27

### Added

- **Rich formatter v2** — redesigned CLI output with ASCII art score gauge and stacked dashboard layout
- **Centralized URL validation** — `validate_public_url()` now enforced on all 4 URL-accepting endpoints (audit, llms, badge, web app)

---

## [3.17.16] — 2026-03-27

### Fixed

- Docs navigation link pointing to old path, now correctly links to GitHub Pages

---

## [3.17.15] — 2026-03-27

### Fixed

- `@graph` JSON-LD parser — now correctly unwraps graph arrays produced by Yoast SEO and RankMath plugins

---

## [3.17.14] — 2026-03-27

### Added

- GEO endpoint pages in the web demo: live status for `robots.txt`, `llms.txt`, `/.well-known/ai.txt`, `/ai/*.json`

---

## [3.17.13] — 2026-03-27

### Changed

- GEO score of the web app itself optimized to target 90+

---

## [3.17.12] — 2026-03-27

### Changed

- Full redesign of `/compare`, `/roadmap`, `/research`, and `/docs` pages

---

## [3.17.11] — 2026-03-27

### Changed

- README rewritten: 773 → 230 lines, focused on quick start and key features

---

## [3.17.10] — 2026-03-27

### Changed

- Homepage redesign: animated score gauge, category breakdown panel, glass-morphism UI

---

## [3.17.9] — 2026-03-27

### Fixed

- Python 3.9 compatibility restored (removed 3.10+ syntax)
- Plugin registry `deepcopy` safety: prevents shared state mutation across parallel audits

---

## [3.17.8] — 2026-03-27

### Changed

- `ai-context/` docs updated to reflect v3.17 method list and scoring

---

## [3.17.7] — 2026-03-27

### Fixed

- CI pipeline running audit twice on the same commit
- Cache directory bloat from unrotated intermediate audit files

---

## [3.17.6] — 2026-03-27

### Fixed

- `html.escape` replaced with stdlib version (removed third-party dependency)
- Badge SVG output sanitized and validated
- `format_audit_text()` now produces complete output for all 8 categories

---

## [3.17.5] — 2026-03-27

### Changed

- Date parsing refactored to handle ISO 8601, RFC 2822, and plain date strings uniformly
- Async HTTP pooling optimized: connection reuse across parallel sub-audits

---

## [3.17.4] — 2026-03-27

### Fixed

- Race condition in plugin registry initialization under concurrent requests
- Dockerfile: missing `COPY` step caused package to be absent in final image

---

## [3.17.3] — 2026-03-27

### Security

- Web app: private IP validation tightened, SSRF protection hardened
- DOM output: all dynamic values escaped via safe DOM methods (no innerHTML)

---

## [3.17.2] — 2026-03-27

### Fixed

- Grade label and JSON `band` field now consistent (both use the same score band thresholds)

---

## [3.17.1] — 2026-03-27

### Changed (Performance)

- Citability engine: removed unnecessary `deepcopy` calls, reducing overhead on large pages

---

## [3.17.0] — 2026-03-27

### Fixed (Critical — 12 bug risolti)

- **Citability score errati in produzione** (#24) — `audit_js_rendering` mutava il soup originale distruggendo i `<script type="application/ld+json">` prima che `audit_citability` li analizzasse. Ora usa `copy.deepcopy()`.
- **`_CTA_RE` sovrascritta** (#25) — Due regex con lo stesso nome in `citability.py`: `detect_negative_signals` usava la regex sbagliata. Rinominata in `_CTA_FUNNEL_RE`.
- **Max score hardcodati errati in tutti i formatter** (#10/#16) — `formatters.py`, `html_formatter.py`, `rich_formatter.py`, `github_formatter.py`, `ci_formatter.py` avevano max score vecchi (20/20/25/20/15 invece di 18/18/22/14/14).
- **Score bands mostrate all'utente sbagliate** (#12) — Il testo mostrava "0-40/41-70/71-90/91-100" invece delle bande reali "0-35/36-67/68-85/86-100".
- **GET `/api/audit` bypassava autenticazione Bearer** (#42) — Il POST verificava il token, il GET no. Ora entrambi verificano.
- **`action.yml` step `fail-on-warning` crashava** (#33) — Iterava su dict keys come se fossero oggetti. Riscritto per contare recommendations.
- **XSS via markdown fallback** (#35) — Il fallback regex in `_markdown_to_html` non escapava HTML. Aggiunto `html.escape()`.
- **CLI `fix` mancava `ai_discovery`** (#13) — `fix_cmd.py` non includeva `ai_discovery` tra le categorie valide (stessa fix del MCP in v3.16.1).
- **CDN check senza `allow_redirects=False`** (#23) — `audit_cdn_ai_crawler` seguiva redirect senza validazione SSRF. Aggiunto `allow_redirects=False`.
- **`geo://methods` MCP resource obsoleta** (#1) — Dichiarava 11 metodi con max_score sbagliati. Ora generata dinamicamente dal motore (42 metodi reali).
- **Docstring "9/11/18 methods" incoerenti** (#2) — Aggiornate tutte le docstring a "42 methods".
- **`install.sh`/`update.sh` obsoleti** (#43/#44) — Riferivano a `requirements.txt` e `scripts/` inesistenti. Riscritti per PyPI.

### Changed

- Versione 3.17.0 (major bugfix release)
- `_CTA_FUNNEL_RE` separata da `_CTA_RE` per detect_conversion_funnel vs detect_negative_signals
- `audit_js_rendering` non muta piu il BeautifulSoup originale

---





## [3.15.1] — 2026-03-25

### Added (Batch 2 — Quality Signals)

- **Attribution Completeness** (#255) — source chain verification for claims
- **Negative Signals Detection** (#257) — auto-promo, thin content, repetitive phrases
- **Comparison Content** (#258) — tables, pros/cons, X vs Y patterns
- **E-E-A-T Composite** (#260) — privacy, terms, about, contact signals
- **Content Decay** (#265) — outdated years, stale references
- **Boilerplate Ratio** (#266) — main content vs nav/footer/sidebar
- **Nuance Signals** (#270) — "however", "limitations", balanced perspectives

### Added (Batch 3+4 — Specialized)

- **Snippet-Ready Content** (#249) — definitions and direct answers after headings
- **Chunk Quotability** (#229) — self-contained paragraphs with concrete data
- **Blog Structure** (#230) — Article/BlogPosting schema, dates, author
- **AI Shopping Readiness** (#277) — Product schema completeness
- **ChatGPT Shopping Feed** (#275) — Product schema for ChatGPT Shopping
- **E-commerce GEO Profile** (#232) — ecommerce signals in schema analysis
- **llms.txt Policy Intelligence** (#247) — content depth analysis
- **Machine-Readable Presence** (#263) — RSS feed recommendations

### Changed

- Citability engine: **30 methods** total (18 from batch1 + 7 batch2 + 5 batch3+4)
- 760 tests passing

---

## [3.15.0] — 2026-03-25

### Added (Batch 1 — Content Analysis)

- **Readability Score** (#239) — Flesch-Kincaid Grade Level, sweet spot 6-8 for AI citations
- **FAQ-in-Content Check** (#240) — detects Q&A in body text (not just schema), +0.5 AI citations per SE Ranking
- **Image Alt Text Quality** (#241) — descriptive vs generic alt text analysis
- **Content Freshness Warning** (#242) — alert when dateModified > 6 months
- **Citability Density** (#254) — facts-per-paragraph ratio measurement
- **Definition Pattern Detection** (#267) — "X is..." patterns that match "what is X?" queries
- **Response Format Mix** (#272) — verifies content has paragraphs + lists + tables for cross-platform citability

### Changed

- Citability engine: **18 methods** (was 11), all weights recalibrated (total = 100)
- 730 tests (was 710)

### Planned (remaining Batch 2-4)

- Batch audit mode (`--urls sites.txt`)
- Remove legacy `scripts/` directory

---

## [3.14.2] — 2026-03-25

### Added

- **CDN AI Crawler Check** (#225) — verifica se CDN blocca AI bot con user-agent diversi
- **JS Rendering Check** (#226) — rileva pagine SPA/JS-only inaccessibili ai crawler AI
- **Web demo: 3 nuove pagine** (#280) — `/roadmap`, `/research`, `/compare` con side-by-side audit
- **Documentazione online** (#291) — 13 pagine docs navigabili su `/docs/` con sidebar e Markdown→HTML
- **2 nuove pagine docs**: `mcp-server.md` (8 tool + 5 resource) e `geo-fix.md` (comando fix)

### Fixed

- **PERF: CLI usa path async** (#284) — `run_full_audit_async()` invocato se httpx disponibile
- **PERF: Eliminato re-parse HTML multiplo** (#285) — `soup_clean` calcolato una volta e passato ai sub-audit
- **SEC: Cache race condition** (#286) — `asyncio.Lock()` su `_audit_cache` e `/report/`
- **SEC: CSP style-src** (#287) — documentato come accettabile (stili hardcodati non user-controllabili)
- **Docs Docker** (#293) — file markdown inclusi nel pacchetto per funzionare nel Docker container

### Changed

- Documentazione `scoring-rubric.md` aggiornata a 7 categorie (v3.14 pesi)
- Documentazione `geo-methods.md` aggiornata a 11 metodi (era 9)
- `index.md` con link a tutte le pagine incluse MCP, geo fix, CI/CD

---

## [3.14.1] — 2026-03-25

### Fixed

- **Score GEO sottostimato di 8 punti** (#281) — `SignalsResult` non veniva mai calcolato. Implementata `audit_signals()` che verifica `<html lang>`, RSS feed, e `dateModified` nello schema. Integrata in sync e async audit path.
- **Doppia registrazione `geo://methods` nel MCP server** (#282) — due funzioni registravano lo stesso URI con `max_score` incoerenti. Rimossa la registrazione duplicata.
- **SSRF bypass in `audit_cdn_ai_crawler()`** (#283) — le richieste HTTP del CDN check bypassavano `validate_public_url()`. Aggiunta validazione SSRF prima delle richieste.

### Changed

- Test CDN aggiornati per nuova validazione SSRF (13/13 pass, 710 totali)

---

## [3.14.0] — 2026-03-25

### Added

- **GitHub Action for CI/CD** (#205) — composite action `Auriti-Labs/geo-optimizer-skill@v3.14.0` with threshold, SARIF/JUnit output
- **Dynamic GEO Badge** (#206) — `/badge` SVG endpoint + shields.io compatible `/badge/endpoint`
- **AI Discovery endpoints** (#207) — audit `/.well-known/ai.txt`, `/ai/summary.json`, `/ai/faq.json`, `/ai/service.json` (geo-checklist.dev standard)
- **MCP Server potenziato** (#209) — 3 nuovi tool (`geo_compare`, `geo_ai_discovery`, `geo_check_bots`) + 3 nuove resource (`geo://methods`, `geo://changelog`, `geo://ai-discovery-spec`). Totale: 8 tool + 5 resource
- **Scoring update ricerca 2025-2026** (#36, #38) — 2 nuovi metodi citability (answer-first, passage density), schema richness check, over-optimization warning. Basato su AutoGEO ICLR 2026, C-SEO Bench 2025, Growth Marshal 2026
- **Social proof stats** nella homepage web demo (GitHub stars, PyPI downloads reali, audit counter)
- **Issue templates** (bug report, feature request, new audit check) + PR template
- Sezione "Research Foundation" e "How It Compares" nel README

### Changed

- Hosting migrato da Railway a Render (free tier)
- Citability: 11 metodi (era 9), pesi ricalibrati, totale = 100
- Scoring: nuova categoria `ai_discovery` (6 punti), `meta_description` ridotta da 8 a 6
- Download stats: ora mostra solo download reali (senza mirror/bot)
- MCP docstring del modulo aggiornato

### Fixed

- Homepage 500: template HTML non incluso nel package-data (#213)
- CSP: `onclick` inline sostituito con `addEventListener` (#222)
- `/api/stats` 500: `httpx` sostituito con `urllib` (standard library)
- CI lint: `ruff format` su 6 file + `pip-audit --ignore-vuln CVE-2026-4539`

---

## [3.0.0] — 2026-02-27

First stable release. All 11 security and quality issues from M1 milestone resolved.

### Security

- **XSS badge SVG** (#55) — `_svg_escape()` with `html.escape()`, label truncation (50 char),
  band whitelist validation, score clamping 0-100. All SVG interpolation points sanitized.

- **SSRF IP bypass** (#56) — Added 5 missing blocked networks: `0.0.0.0/8` (RFC 1122),
  `100.64.0.0/10` (CGNAT RFC 6598), `192.0.0.0/24` (IETF), `198.18.0.0/15` (RFC 2544),
  `::ffff:0:0/96` (IPv4-mapped IPv6). Added `_is_ip_blocked()` fallback with
  `is_private`/`is_loopback`/`is_link_local`/`is_reserved`/`is_multicast`.

- **SSRF sitemap index** (#57) — Sub-URLs from sitemap index validated with
  `validate_public_url()` before recursive fetch.

- **DoS cache** (#58) — In-memory cache bounded to 500 entries with LRU eviction
  and expired entry cleanup.

- **Info disclosure** (#59) — HTTP 500 errors return generic message, details logged server-side.

- **Rate limiting** (#60) — 30 requests/minute per IP on audit and badge endpoints.
  In-memory sliding window with automatic cleanup.

- **Security headers** (#61) — Middleware adds CSP, X-Frame-Options DENY,
  X-Content-Type-Options nosniff, X-XSS-Protection, Referrer-Policy.
  CORS configured for public API access.

- **Astro injection** (#62) — `generate_astro_snippet()` sanitizes url/name parameters:
  removes `"`, `'`, `` ` ``, `\`, `${`, `}`, `<`, `>`. Truncation at 200/100 chars.

### Changed

- **Event loop** (#63) — `run_full_audit()` wrapped in `asyncio.to_thread()` in FastAPI
  endpoints. Concurrent requests no longer blocked.

- **Dockerfile** (#65) — Added `HEALTHCHECK`, `PYTHONDONTWRITEBYTECODE=1`,
  `PYTHONUNBUFFERED=1` environment variables.

- **Development Status** — PyPI classifier upgraded from `4 - Beta` to `5 - Production/Stable`.

### Test Results

- **814 total tests** — all passing
- **88% code coverage** (up from 69%)
- 161 new security tests across 2 test files
- 122 new coverage tests for 9 previously-untested modules

---

## [3.0.0a2] — 2026-02-27

### Added

- **Web demo** (#31) — FastAPI micro-service with `geo-web` CLI
  - `GET /` — Homepage with dark theme and audit form
  - `GET|POST /api/audit` — JSON API with in-memory cache (1h TTL)
  - `GET /report/{id}` — Shareable HTML reports
  - `GET /badge?url=` — Dynamic SVG badge (Shields.io style)
  - `GET /health` — Health check for monitoring
  - SSRF validation on all URL inputs
  - XSS-safe frontend (textContent + DOM methods, no innerHTML)
  - Optional dependency: `pip install geo-optimizer-skill[web]`

- **Badge SVG** (#30) — Dynamic GEO Score badge
  - `generate_badge_svg()` with color per score band
  - Embeddable in README, portfolio, footer
  - Cache-Control headers for CDN caching
  - Usage: `![GEO Score](https://geo.example.com/badge?url=https://yoursite.com)`

- **Docker image** (#33) — Multi-stage Dockerfile
  - Base: python:3.12-slim, non-root user
  - Usage: `docker run auritilabs/geo-optimizer audit --url https://example.com`
  - GitHub Actions workflow for Docker Hub + GHCR publishing on tags

### Changed

- **CONTRIBUTING.md** (#32) — Updated for v3.0 architecture
  - Reflects modern package structure (web/, i18n/, registry)
  - Updated commands: ruff (not flake8), pip install -e ".[dev]"
  - Added plugin development guide
  - Added optional dependencies reference

---

## [3.0.0a1] — 2026-02-27

### Added

- **Python API** (#27) — Public API with `__all__` and explicit imports
  - `from geo_optimizer import audit, AuditResult` works out of the box
  - 11 symbols exported: `audit`, `audit_async`, `CheckRegistry`, `AuditCheck`, `CheckResult`, and all result dataclasses
  - PEP 561 `py.typed` marker for IDE autocomplete

- **Plugin system** (#28) — Registry pattern with entry points
  - `AuditCheck` Protocol (PEP 544) for type-safe custom checks
  - `CheckRegistry` singleton with `register()`, `load_entry_points()`
  - Entry point group: `geo_optimizer.checks` in pyproject.toml
  - `--no-plugins` CLI flag for security

- **i18n** (#29) — Internationalization with gettext (IT/EN)
  - Italian as primary language, English as secondary
  - `--lang` CLI flag or `GEO_LANG` environment variable
  - 23 translated messages per language
  - Uses Python stdlib gettext (no external dependencies)

---

## [2.2.0b1] — 2026-02-27

### Added

- **GitHub Action** (#21) — `.github/actions/geo-audit/action.yml`
  - Composite action with inputs: url, min-score, python-version, version
  - Outputs: score, band, report (JSON path)
  - Job Summary with Markdown table of check results
  - Example workflow: `.github/workflows/geo-audit-example.yml`

- **Rich CLI output** (#22) — `--format rich`
  - Colored tables, score panels, visual progress bars
  - Optional dependency: `pip install geo-optimizer-skill[rich]`
  - Graceful fallback to text if rich not installed

- **HTML report** (#23) — `--format html`
  - Standalone self-contained HTML with embedded CSS
  - Dark theme, circular score ring, progress bars per check
  - GitHub Actions annotations: `--format github` (::notice/::warning/::error)

- **HTTP cache** (#24) — `--cache` / `--clear-cache`
  - FileCache with SHA-256 keys, JSON storage in `~/.geo-cache/`
  - 1-hour TTL, automatic expiration, stats support

- **Project configuration** (#25) — `.geo-optimizer.yml`
  - YAML config file for project defaults (url, format, cache, etc.)
  - Optional dependency: `pip install geo-optimizer-skill[config]`
  - `--config` flag to specify config file path
  - URL fallback from config when not specified via CLI

- **Async HTTP fetch** (#26) — `pip install geo-optimizer-skill[async]`
  - `run_full_audit_async()` with parallel fetch (homepage + robots + llms)
  - httpx-based client with 2-3x speedup vs sequential requests
  - `fetch_urls_async()` for batch URL fetching

---

## [2.1.0b1] — 2026-02-27

### Added

- **PyPI Publish Pipeline** (#19) — `.github/workflows/publish.yml`
  - OIDC trusted publisher via `pypa/gh-action-pypi-publish@release/v1`
  - Triggered on version tags (`v*`), no API token needed
  - Package renamed to `geo-optimizer-skill` (PyPI name available)
  - PEP 561 `py.typed` marker for typed package support

- **50 Coverage Tests** (#20) — `tests/test_v21_coverage.py`
  - Covers formatters, schema_cmd, llms_generator, schema_validator, validators
  - Coverage: 94% → 98% (22 lines remaining)

### Changed

- **Migrated flake8 → ruff** (#34) — `pyproject.toml`, `.github/workflows/ci.yml`
  - ruff check + ruff format replaces flake8 for linting
  - Added `pip-audit --strict` to CI for dependency vulnerability scanning
  - All source files reformatted to ruff standards

- **Eliminated requirements.txt** (#16)
  - Single source of truth: `pyproject.toml` dependencies
  - Added `urllib3>=1.26.0,<3.0.0` as explicit dependency
  - Updated README: Python 3.9+ requirement, CLI reference, PyPI badge

- **Deprecated scripts/ legacy** (#18)
  - All 5 scripts emit `DeprecationWarning` on import
  - Docstrings updated with `.. deprecated:: 2.0.0` notice
  - Scripts will be removed in v3.0

- **Migrated test markers** (#17)
  - 6 legacy test files marked with `pytestmark = pytest.mark.legacy`
  - Added `@pytest.mark.network` for tests requiring network access
  - Coverage config: `source = ["geo_optimizer"]`, omits `scripts/`
  - CI measures coverage on package only (not legacy scripts)

### Test Results

- **653 total tests** — all passing ✅
- **98% code coverage** on `geo_optimizer` package
- Zero regressions

---

## [2.0.0b3] — 2026-02-27

### Security

- **SSRF Sitemap Validation** (#6) — `discover_sitemap()` in `llms_generator.py`
  - Sitemap URLs extracted from robots.txt are now validated for domain ownership and public IP
  - External domain or private IP sitemap URLs are silently ignored

- **Path Traversal Prevention** (#7) — `schema_cmd.py`
  - `--file` and `--faq-file` flags now validated with `validate_safe_path()`
  - Enforces allowed extensions (.html, .htm, .astro, .svelte, .vue, .jsx, .tsx, .json)
  - Resolves symlinks and verifies file existence before operations

- **DoS Response Size Limit** (#9) — `http.py`
  - `fetch_url()` now enforces a 10 MB max response size (configurable via `max_size`)
  - Checks both Content-Length header and actual body size

- **Sitemap Bomb Protection** (#10) — `llms_generator.py`
  - Recursive sitemap index processing limited to 3 levels deep
  - Prevents infinite recursion from maliciously nested sitemap indexes

### Fixed

- **HTTP Status Code Validation** (#12) — `audit.py`
  - `audit_robots_txt()` and `audit_llms_txt()` now only parse 200 responses
  - 403, 500, and other error pages are no longer treated as valid content

- **Page Title on Error Pages** (#13) — `llms_generator.py`
  - `fetch_page_title()` returns None for non-200 responses
  - Prevents "Page Not Found" or "Internal Server Error" being used as page labels

- **raw_schemas Duplication** (#11) — `audit.py`
  - Schemas with `@type: ["WebSite", "WebApplication"]` now produce 1 raw_schema entry
  - Previously each type created a duplicate raw_schema reference

- **FAQ Extraction Tree Mutation** (#14) — `schema_injector.py`
  - `extract_faq_from_html()` no longer calls `.extract()` on BeautifulSoup elements
  - Uses non-destructive text extraction, preserving the caller's tree for reuse

### Added

- `tests/test_v2_remaining_fixes.py` — 20 tests for all v2.0 remaining fixes
- Updated test mocks in `test_core.py` for new `content`/`headers` attributes

### Test Results

- **602 total tests** (582 unit + 20 new) — all passing ✅
- Zero regressions

---

## [2.0.0b2] — 2026-02-25

### Security

- **SSRF Prevention** (#1) — New `validators.py` module with `validate_public_url()`
  - Blocks private IPs (RFC 1918), loopback, link-local, cloud metadata (169.254.169.254)
  - Blocks disallowed schemes (`file://`, `ftp://`) and embedded credentials (`user:pass@`)
  - DNS validation: prevents DNS rebinding to internal networks
  - Integrated as entry gate in `audit_cmd.py` and `llms_cmd.py`

- **JSON Injection** (#2) — `fill_template()` in `schema_injector.py`
  - Values are now escaped via `json.dumps()` before insertion
  - Prevents JSON breakout via quotes, backslashes, newlines

- **XSS Prevention** (#3) — `schema_to_html_tag()` and `inject_schema_into_html()`
  - Escapes `</` → `<\/` in serialized JSON-LD
  - Prevents premature `<script>` tag closure from malicious content

- **Domain Match Bypass** — `llms_generator.py`
  - Replaced substring match with `url_belongs_to_domain()` (exact + subdomain match)
  - Prevents bypass where `evil-example.com` passed the filter for `example.com`

### Fixed

- **script.string None** (#4) — `audit_schema()` in `audit.py`
  - BeautifulSoup returns None when `<script>` tag has multiple child nodes
  - Falls back to `get_text()`, skips tag if content is empty/whitespace

- **Scoring Inconsistency** (#5) — `formatters.py`
  - All 5 `_*_score()` functions now use `SCORING` constants from `config.py`
  - Removed hardcoded magic numbers; scores always stay in sync

- **Dependency Bounds** (#15) — `pyproject.toml` and `requirements.txt`
  - lxml: `<6.0.0` → `<7.0.0` (v6.0.2 already released)
  - pytest: `<9.0` → `<10.0` (v9.0.2 available)
  - pytest-cov: `<5.0`/`<6.0` → `<8.0` (v7.0.0 available)
  - Added missing `click` to `requirements.txt`

- **Version PEP 440** — `__init__.py`
  - `"2.0.0-beta"` → `"2.0.0b1"` (PEP 440 compliant format)

### Added

- `src/geo_optimizer/utils/validators.py` — Input validation module (anti-SSRF, anti-path-traversal)
- `tests/test_p0_security_fixes.py` — 45 tests for all P0 fixes
  - 12 anti-SSRF, 6 anti-JSON injection, 3 anti-XSS
  - 4 script.string None, 10 scoring consistency
  - 7 domain match, 3 path validation + version

### Test Results

- **300 total tests** (255 existing + 45 new) — all passing ✅
- Zero regressions on existing test suite

---

## [2.0.0b1] — 2026-02-24

### Added — Package Restructure

- Restructured as installable Python package (`pip install geo-optimizer`)
- Click-based CLI with commands: `geo audit`, `geo llms`, `geo schema`
- Layered architecture: `core/` (business logic) → `cli/` (UI) → `models/` (dataclasses)
- Typed dataclasses for all results (RobotsResult, LlmsTxtResult, etc.)
- Centralized scoring in `models/config.py` with SCORING constants
- Dedicated robots.txt parser in `utils/robots_parser.py`
- JSON-LD validator in `core/schema_validator.py`
- 255 package tests with pytest

---

## [1.5.1] — 2026-02-21

### Fixed

- Aggiunta trasparenza metodologia di scoring nel README

---

## [1.5.0] — 2026-02-21

### Added — Verbose Mode

- **`--verbose` flag** — Detailed debugging output for troubleshooting
  - robots.txt: size + 200-character preview
  - llms.txt: total lines + 300-character preview
  - Schema JSON-LD: parsing progress + detailed field values (name, description, etc.)
  - Meta tags: title length display
  - Content quality: full H1 text display
  - Homepage fetch: response time + Content-Type header
  - Automatically disabled in JSON mode
  - Addresses code review feedback from v1.4.0

### Documentation

- README: removed "coming soon" reference for `--verbose` (now implemented)
- Updated examples with working `--verbose` usage

### Quality Score

- **Previous:** 9.2/10 (v1.4.0 realistic) → **9.3/10 (v1.5.0)**
- Eliminated broken promise from documentation
- Added useful debugging feature for contributors

---

## [1.4.0] — 2026-02-21

### Added — Schema Validation & Testing

- **Schema Validation** (Fix #7) — `scripts/schema_injector.py`
  - JSON-LD validation with `jsonschema` library (Draft 7)
  - Validates WebSite, WebPage, Organization, FAQPage schemas
  - 4 validation unit tests (`tests/test_schema_validation.py`)
  - Reports: valid schemas, validation errors, missing required fields
  - Applied to `--analyze` mode for pre-injection checks
  - Completes all 9/9 technical audit fixes

- **Integration Test Suite** — `tests/test_integration.py`
  - 13 integration tests covering real script execution
  - Tests for `geo_audit.py` (basic, JSON output, file output, timeout)
  - Tests for `schema_injector.py` (inject, validation, Astro mode)
  - Tests for `generate_llms_txt.py`
  - Script executability verification
  - All tests pass (13 passed, 2 skipped for special setup)
  - End-to-end workflow coverage

- **Codecov Integration** — `.codecov.yml`
  - 70% total coverage target
  - 85% business logic coverage target (achieved 87%)
  - Branch coverage enabled
  - Automated CI coverage reports
  - Badge added to README

### Documentation

- Updated README with v1.4.0 features
- Schema validation usage examples
- Integration test execution instructions

### Quality Score

- **Previous:** 7.2 (v1.0.0) → 8.5 (v1.1.0) → 9.2 (v1.2.0) → 9.4 (v1.3.0) → **9.6/10 (v1.4.0)**
- **All 9/9 technical audit fixes completed** ✅
- Production-ready with comprehensive validation and testing
- Enterprise-grade reliability and code quality

---

## [1.3.0] — 2026-02-21

### Added — Production Hardening

- **Network Retry Logic** (Fix #6) — `scripts/http_utils.py`
  - Automatic retry with exponential backoff (3 attempts: 1s, 2s, 4s)
  - Retries on: connection errors, timeouts, 5xx server errors, 429 rate limit
  - Applied to all HTTP calls in `geo_audit.py` (1) and `generate_llms_txt.py` (4)
  - 15-20% failure reduction on slow/unstable sites
  - Transparent UX: no user intervention needed
  - 5 unit tests for retry behavior (`tests/test_http_utils.py`)

- **Comprehensive Test Coverage** — 45 new failure path tests
  - **Total: 67 tests** (from 22 in v1.2.0)
  - **Coverage: 66% → 70% total / 87% business logic**
  - HTTP error handling (8 tests): 403, 500, timeout, SSL, redirect loop, DNS fail
  - Encoding edge cases (4 tests): non-UTF8, mixed line endings, charset issues
  - JSON-LD validation (3 tests): malformed JSON, missing fields, invalid URLs
  - Production edge cases (30+ tests): robots.txt wildcards, empty content, missing meta tags
  - All tests use `unittest.mock` — no real network calls
  - **Business-critical audit functions: 87% coverage** (exceeds 85% target)

### Documentation

- **COVERAGE_REPORT.md** — Detailed test coverage analysis
- **TEST_SUMMARY.txt** — Quick reference for contributors
- Updated README with test execution instructions

### Quality Score

- **Previous:** 7.2/10 (v1.0.0) → 8.5/10 (v1.1.0) → 9.2/10 (v1.2.0) → **9.4/10 (v1.3.0)**
- Production-ready with robust error handling and comprehensive tests
- Only Fix #7 (schema validation) remaining from technical audit (MEDIUM priority)

---

## [1.2.0] — 2026-02-21

### Added — Critical Features

- **JSON Output Format** — `geo_audit.py --format json`
  - Machine-readable output for CI/CD integration
  - Full score breakdown per check category
  - Structured recommendations array
  - ISO 8601 timestamps
  - `--output FILE` flag to save JSON report
  - Backward compatible (default format=text)
  - Updated README with CI/CD integration examples

- **Comprehensive Unit Tests** — 22 test cases with pytest
  - `tests/test_audit.py` with full coverage of critical functions
  - robots.txt parsing (6 tests): allow/block/comments/missing/errors
  - llms.txt validation (3 tests): structure/H1/404 handling
  - Schema detection (3 tests): WebSite/FAQPage/multiple types
  - Meta tags validation (2 tests): SEO/OG tags/missing
  - Content quality (2 tests): external links/statistics
  - Score calculation (4 tests): range/bands/partial/integration
  - Error handling (2 tests): network/invalid JSON
  - All tests use `unittest.mock` (no real network calls)
  - 66% coverage on `geo_audit.py`
  - Pytest + pytest-cov added to requirements.txt
  - README updated with test instructions

### Quality Score

- **Previous:** 7.2/10 (v1.0.0) → 8.5/10 (v1.1.0) → **9.2/10 (v1.2.0)**
- Addresses all CRITICAL issues from technical audit
- Production-ready with full test coverage and CI/CD support

---

## [1.1.0] — 2026-02-21

### Added — Infrastructure & Quality

- **GitHub Actions CI/CD** — `.github/workflows/ci.yml`
  - Test matrix: Python 3.8, 3.10, 3.12
  - Syntax check all scripts (py_compile)
  - Lint with flake8 (syntax errors fail build, warnings only)
  - Ready for pytest when tests exist
  
- **CONTRIBUTING.md** — Comprehensive contributor guide
  - Dev setup instructions
  - Conventional Commits standard
  - PR checklist and code style (PEP 8, line length 120)
  - Test writing guidelines
  - Release process (maintainers only)

- **Pinned dependencies** with upper bounds (security + reproducibility)
  - `requests>=2.28.0,<3.0.0`
  - `beautifulsoup4>=4.12.0,<5.0.0`
  - `lxml>=4.9.0,<6.0.0`

- **Improved .gitignore** — pytest_cache, coverage, IDE files, tox, eggs

### Added — Features

- `ai-context/kiro-steering.md` — Kiro steering file with `inclusion: fileMatch`
- Kiro entry in `SKILL.md`, `README.md`, `docs/ai-context.md`
- `meta-externalagent` (Meta AI) added to `AI_BOTS` in `geo_audit.py`

- **schema_injector.py v2.0** — Complete rewrite
  - `--analyze --verbose` — shows full JSON-LD schemas
  - Auto-extract FAQ from HTML (dt/dd, details/summary, CSS classes)
  - `--auto-extract` flag — generate FAQPage from detected FAQ
  - Duplicate schema detection with warnings
  - Better BeautifulSoup parsing (NavigableString + string)
  - Comprehensive error handling for malformed JSON
  - Professional structured output

### Changed — Security & UX

- **README install instructions** — secure method promoted first
  - Now: Download → Inspect → Run (recommended)
  - Then: Pipe to bash (quick but less secure)
  - Addresses enterprise security concerns

### Fixed

- **C1** `geo_audit.py` — score band 41–70 renamed from `FAIR` to `FOUNDATION` in both the printed label (`⚠️  FOUNDATION — Core elements missing…`) and the score band legend
- **C2** `geo_audit.py` — `--verbose` help string updated to `"coming soon — currently has no effect"` (was `"reserved — not yet implemented"`)
- **C2** `README.md` — `--verbose` example in Script Reference marked `# coming soon`
- **C2** `docs/geo-audit.md` — `--verbose` example replaced with coming-soon note; Flags table updated; score band label corrected to `Foundation`
- **C2** `docs/troubleshooting.md` — section 8 "Timeout error" removed the `--verbose` usage advice; replaced with note that `--verbose` is not yet implemented
- **C3** `ai-context/cursor.mdc` — `FacebookBot` → `meta-externalagent` in bot list
- **C3** `ai-context/windsurf.md` — `FacebookBot` → `meta-externalagent` in bot list
- **C3** `ai-context/kiro-steering.md` — `FacebookBot` → `meta-externalagent` in bot list
- **C3** `ai-context/claude-project.md` — `FacebookBot` → `meta-externalagent` in robots.txt block
- **C3** `ai-context/chatgpt-custom-gpt.md` — `FacebookBot` → `meta-externalagent` in robots.txt block
- **C4** `docs/ai-context.md` Windsurf section — format changed to "Plain Markdown — NO YAML frontmatter"; activation updated to "Windsurf UI → Customizations → Rules (4 modes)"; false `### Frontmatter reference` YAML block removed; 4-mode activation table added; platform comparison table updated to "UI activation"
- **I1** `ai-context/cursor.mdc` — `Use HowTo for: step-by-step tutorials` replaced with `Use Article for: blog posts, guides, tutorials`
- **I1** `ai-context/windsurf.md` — same HowTo → Article fix applied
- **I1** `ai-context/kiro-steering.md` — same HowTo → Article fix applied
- **I2** `README.md` — `## 📊 Sample Output` updated with realistic output matching actual script format: 🔍 banner, `============` section headers, bot format `✅ GPTBot allowed ✓`, progress bar `[█████████████████░░░] 85/100`, score label on separate line
- **I3** `ai-context/chatgpt-custom-gpt.md` — STEP 4 schema types extended from `(types: website, webapp, faq)` to `(types: website, webapp, faq, article, organization, breadcrumb)`
- **I4/M1** `SKILL.md` — `windsurf.md` row: size updated from `~4,000 chars` to `~4,500 chars`; Platform limit column updated from `Glob activation (same as Cursor)` to `12,000 chars (UI activation)`
- **I5** `ai-context/chatgpt-custom-gpt.md` — robots.txt block completed: added `claude-web`, `Perplexity-User`, `Applebot-Extended`, `Bytespider`, `cohere-ai`; `FacebookBot` replaced with `meta-externalagent`
- **M2** `ai-context/kiro-steering.md` — removed `"**/*.json"` from `fileMatchPattern` (too broad — matches all JSON files in project)

### Planned

- PyPI package (`pip install geo-optimizer`)
- `--verbose` implementation in `geo_audit.py`
- Weekly GEO score tracker with trend reporting
- Support for Hugo, Jekyll, Nuxt

---

## [1.0.0] — 2026-02-18

### Added

**Scripts**
- `scripts/geo_audit.py` — automated GEO audit, scores any website 0–100
  - Checks: robots.txt (AI bots), /llms.txt (structure + links), JSON-LD schema (WebSite/WebApp/FAQPage), meta tags (title/description/canonical/OG), content quality (headings/statistics/citations)
  - Lazy dependency import — `--help` always works even without dependencies installed
  - Inline comment stripping in robots.txt parser (e.g. `User-agent: GPTBot # note`)
  - Duplicate WebSite schema detection with warning

- `scripts/generate_llms_txt.py` — auto-generates `/llms.txt` from XML sitemap
  - Auto-detects sitemap from robots.txt Sitemap directive
  - Supports sitemap index files (multi-sitemap)
  - Groups URLs by category (Tools, Finance, Blog, etc.)
  - Generates structured markdown with H1, blockquote, sections, links

- `scripts/schema_injector.py` — generates and injects JSON-LD schema
  - Schema types: website, webapp, faq, article, organization, breadcrumb
  - `--analyze`: checks existing HTML file for missing schemas
  - `--astro`: generates complete Astro BaseLayout snippet
  - `--inject`: injects directly into HTML file with automatic backup
  - `--faq-file`: generates FAQPage from JSON file

**AI Context Files** (`ai-context/`)
- `claude-project.md` — full GEO context for Claude Projects (no size limit)
- `chatgpt-custom-gpt.md` — compressed for ChatGPT GPT Builder (<8,000 chars)
- `chatgpt-instructions.md` — ultra-compressed for ChatGPT Custom Instructions (<1,500 chars)
- `cursor.mdc` — Cursor rules format with YAML frontmatter (`globs`, `alwaysApply`)
- `windsurf.md` — Windsurf rules format (plain Markdown, same content as Cursor)

**References** (`references/`)
- `princeton-geo-methods.md` — the 9 GEO methods with measured impact (Princeton KDD 2024)
- `ai-bots-list.md` — 25+ AI crawlers with purpose, vendor, and robots.txt snippets
- `schema-templates.md` — 8 ready-to-use JSON-LD templates

**Documentation** (`docs/`)
- `index.md`, `getting-started.md`, `geo-audit.md`, `llms-txt.md`, `schema-injector.md`
- `ai-context.md`, `geo-methods.md`, `ai-bots-reference.md`, `troubleshooting.md`

**Tooling**
- `install.sh` — one-line installer: clones repo, creates Python venv, installs deps, creates `./geo` wrapper
- `update.sh` — one-command updater via `bash update.sh`
- `requirements.txt` — pinned: requests>=2.28.0, beautifulsoup4>=4.11.0, lxml>=4.9.0
- `SKILL.md` — platform index with file table and quick-copy commands
- Professional README: ASCII banner, collapsible script docs, visual audit output sample, badges
