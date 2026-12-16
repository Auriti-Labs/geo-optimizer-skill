# Getting Started

Get the toolkit installed and run your first GEO audit in under 5 minutes.

---

## 1. What You Need

| Requirement | Version | Notes |
|-------------|---------|-------|
| Python | 3.10+ | [python.org](https://python.org) |
| git | any | [git-scm.com](https://git-scm.com) |
| Website | — | Must be publicly accessible via HTTPS |

Check your Python version:

```bash
python3 --version
```

---

## 2. Install

**One-liner (recommended):**

```bash
curl -sSL https://raw.githubusercontent.com/auriti-labs/geo-optimizer-skill/main/install.sh | bash
```

This script:
1. Clones the repo to `~/geo-optimizer-skill`
2. Creates a Python virtual environment at `~/geo-optimizer-skill/.venv`
3. Installs dependencies (`requests`, `beautifulsoup4`, `lxml`) into the venv
4. Creates a `./geo` wrapper script that activates the venv automatically before running any script

You never need to activate the venv manually — `./geo` handles it.

> **Custom install path?** The `--dir` flag cannot be used with `curl | bash` (the flag is intercepted by `bash`, not the script). Download first, then pass the flag:
> ```bash
> curl -sSL https://raw.githubusercontent.com/auriti-labs/geo-optimizer-skill/main/install.sh -o install.sh
> bash install.sh --dir /custom/path
> ```

**Manual alternative** (if you prefer to inspect first):

```bash
git clone https://github.com/auriti-labs/geo-optimizer-skill.git ~/geo-optimizer-skill
cd ~/geo-optimizer-skill
bash install.sh
```

**Update anytime:**

```bash
bash ~/geo-optimizer-skill/update.sh
```

---

## 3. Your First Audit

```bash
cd ~/geo-optimizer-skill
geo audit --url https://yoursite.com
```

That's it. The script fetches your homepage, `robots.txt`, and checks for Google AI readiness, `/llms.txt`, JSON-LD schema, meta tags, content, entity, signals, and AI discovery.

---

## 4. Reading the Output

The audit output is divided into **9 scored categories** plus bonus checks and a final score.

The v2 categories are: **Google AI readiness** (20pt), **Robots.txt** (14pt), **Schema JSON-LD** (14pt), **Content** (14pt), **Brand & Entity** (12pt), **Meta Tags** (11pt), **llms.txt** (6pt), **Signals** (6pt), **AI Discovery** (3pt).

Each section shows what passed and what's missing:

```
▸ GOOGLE AI READINESS ────────────────── 0 / 20
  ❌ Google AI readiness checks need attention

▸ ROBOTS.TXT ─────────────────────────── 5 / 14
  ✅ robots.txt found
  ❌ OAI-SearchBot   MISSING   ← critical
  ❌ Claude-SearchBot MISSING   ← critical

▸ LLMS.TXT ───────────────────────────── 0 / 6
  ❌ Not found at https://yoursite.com/llms.txt

▸ SCHEMA JSON-LD ─────────────────────── 4 / 14
  ✅ WebSite schema
  ❌ FAQPage schema missing
  ❌ Organization schema missing

▸ META TAGS ──────────────────────────── 11 / 11
  ✅ Title · Meta description · Canonical · OG tags

▸ CONTENT QUALITY ────────────────────── 5 / 14
  ✅ 12 headings · H2+H3 hierarchy
  ❌ 1 statistic (target: 5+) · 0 external citations

▸ BRAND & ENTITY ─────────────────────── 3 / 12
  ✅ Brand name coherent
  ❌ No sameAs Knowledge Graph links

▸ SIGNALS ────────────────────────────── 3 / 6
  ✅ <html lang="en">
  ❌ No RSS/Atom feed

▸ AI DISCOVERY ───────────────────────── 0 / 3
  ❌ No AI discovery endpoints

──────────────────────────────────────────────────────────
  GEO SCORE   [████████░░░░░░░░░░░░]   34 / 100   ❌ CRITICAL
──────────────────────────────────────────────────────────
```

**Score bands:** `0–35` Critical · `36–67` Foundation · `68–85` Good · `86–100` Excellent

---

## 5. What to Fix First

Follow this priority order — an editorial order that starts with what blocks access, then what is cheapest to fix; it is not a measured return:

1. **robots.txt** — Add all 27 AI bots. Takes 5 minutes. Affects whether bots can crawl you at all. → [AI Bots Reference](ai-bots-reference.md)
2. **llms.txt** — Generate it from your sitemap. Takes 2 minutes. → [Generating llms.txt](llms-txt.md)
3. **Schema** — Add WebSite, Organization, FAQPage, Article. → [Schema Injector](schema-injector.md)
4. **Brand & Entity** — Add Knowledge Graph links, about/contact pages, and consistent entity signals. → [Scoring Rubric](scoring-rubric.md)
5. **AI Discovery** — Generate ai.txt and /ai/*.json endpoints. Use `geo fix` to auto-generate.
6. **Content** — Add statistics, external citations, expert quotes. → [47 GEO Methods](geo-methods.md)

---

## 6. Update

```bash
bash ~/geo-optimizer-skill/update.sh
```

Pulls the latest commits, updates dependencies, and keeps your `./geo` wrapper intact.

---

## 7. Docker

The repository has a `Dockerfile` for the command line tool. Build it and pass the same arguments you would give to `geo`:

```bash
docker build -t geo-optimizer .
docker run --rm geo-optimizer audit --url https://example.com
docker run --rm geo-optimizer audit --url https://example.com --format json
```

To keep a report, mount a folder and write into it:

```bash
docker run --rm -v "$(pwd):/output" geo-optimizer audit --url https://example.com --format html --output /output/report.html
```

The image runs as a non-root user and its entry point is `geo`. The project does not publish a prebuilt image, so building it from the repository is the way to use it.


---

## 8. Web Server

When hosting `geo-web` behind a reverse proxy or on a public domain, two optional environment variables control host validation and redirect origins:

- `ALLOWED_HOSTS` — Comma-separated list of accepted `Host` header values (for example `localhost,127.0.0.1,example.com,*.example.com`). When neither `ALLOWED_HOSTS` nor `GEO_BASE_URL` is set, host filtering is disabled.
- `GEO_BASE_URL` — Canonical external base URL (for example `https://example.com`). When set, its hostname is added to the trusted hosts list and same-origin redirect `Location` headers use this origin.
