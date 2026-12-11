"""CLI command: geo citations — one-shot AI citation check (BYO API key)."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict

import click

from geo_optimizer.core.citations import normalize_domain, resolve_provider, run_citation_check
from geo_optimizer.models.config import SERP_PROVIDERS

_VERDICT_LINES = {
    "strong": "🏆 STRONG — AI engines cite {domain} as a source in most answers.",
    "cited": "✅ CITED — {domain} appears among AI answer sources, but not consistently.",
    "mentioned_only": "🟡 MENTIONED ONLY — AI knows the brand but never cites {domain} as a source.",
    "invisible": "❌ INVISIBLE — AI answers neither mention {brand} nor cite {domain}.",
    # mentioned_only from a provider that returns no sources: "never cites" would claim more than was observed.
    "mentioned_only_unobserved": (
        "🟡 MENTIONED ONLY — AI answers name {brand}. This provider returns no sources, "
        "so citations of {domain} cannot be checked."
    ),
    "not_measurable": "⚪ NOT MEASURABLE — this provider returns no sources, so citations of {domain} cannot be checked.",
}

_VERDICT_ADVICE = {
    "strong": "Keep your content fresh and monitor for regressions.",
    "cited": "Strengthen citability: statistics, quotable passages, llms.txt depth (run: geo audit).",
    "mentioned_only": "AI learned about you from third parties. Make your own pages the citable source (run: geo audit).",
    "invisible": "Start with the basics: geo audit --url https://{domain} and fix the HIGH recommendations first.",
    "mentioned_only_unobserved": "Re-run with Perplexity (PERPLEXITY_API_KEY) to see which sources the answers cite.",
    "not_measurable": "Re-run with Perplexity (PERPLEXITY_API_KEY) to see which sources the answers cite.",
}


# Providers whose answers come with the sources they used (or a SERP that lists them).
_SOURCE_OBSERVING_PLATFORMS = frozenset({"perplexity", *SERP_PROVIDERS})


def _verdict_key(result) -> str:
    """The text key for the verdict: a mention seen through a provider without sources gets its own wording."""
    if result.verdict != "mentioned_only":
        return str(result.verdict)
    platform = next((e.platform for e in result.entries if e.platform), "")
    return "mentioned_only" if platform in _SOURCE_OBSERVING_PLATFORMS else "mentioned_only_unobserved"


def _format_text(result) -> str:
    lines: list[str] = []
    lines.append("")
    lines.append(f"🔎 AI Citation Check — {result.brand} ({result.domain})")
    lines.append("=" * 60)

    if result.skipped_reason:
        lines.append(f"⚠️  Skipped: {result.skipped_reason}")
        return "\n".join(lines)

    multi = result.runs_per_query > 1

    for entry in result.entries:
        lines.append("")
        lines.append(f'Q: "{entry.query}"  [{entry.platform}]')
        if entry.error:
            lines.append(f"   ⚠️ error: {entry.error}")
            continue
        if multi:
            lines.append(f"   Brand mentioned: {entry.mention_runs}/{entry.runs} runs")
            lines.append(f"   Domain cited as source: {entry.citation_runs}/{entry.runs} runs")
        else:
            lines.append(f"   Brand mentioned: {'✅' if entry.brand_mentioned else '❌'}")
            lines.append(f"   Domain cited as source: {'✅' if entry.domain_cited else '❌'}")
        # Signals that are not a verified citation, shown only when present.
        if entry.url_mentioned:
            lines.append("   URL written in the answer text (not a source)")
        if entry.organic_result_present:
            lines.append("   Domain in the organic results")
        if entry.cited_sources:
            shown = ", ".join(entry.cited_sources[:3])
            extra = len(entry.cited_sources) - 3
            lines.append(f"   Sources: {shown}{f' (+{extra} more)' if extra > 0 else ''}")

    lines.append("")
    lines.append("-" * 60)
    lines.append("Surface:              API (answers can differ from the chat interface people use)")
    if multi:
        lines.append(
            f"Answers analyzed:     {result.total_answers} ({result.queries_run} queries x {result.runs_per_query} runs)"
        )
        clo, chi = result.domain_citation_rate_ci
        lines.append(
            f"Domain citation rate: {int(result.domain_citation_rate * 100)}% "
            f"(95% CI {int(clo * 100)}–{int(chi * 100)}%)"
        )
        lines.append(f"Brand mention rate:   {int(result.brand_mention_rate * 100)}%")
        lines.append(
            f"Verdict stable:       {'✅ yes' if result.stable else '⚠️  no — re-run with more --runs or read as directional'}"
        )
    else:
        lines.append(f"Answers analyzed:     {result.queries_run}")
        lines.append(f"Brand mention rate:   {int(result.brand_mention_rate * 100)}%")
        lines.append(f"Domain citation rate: {int(result.domain_citation_rate * 100)}%")
    if result.url_mention_rate:
        lines.append(f"URL in answer text:   {int(result.url_mention_rate * 100)}% (not counted as citation)")
    if result.organic_presence_rate:
        lines.append(f"Organic presence:     {int(result.organic_presence_rate * 100)}% (not counted as citation)")
    if result.top_cited_domains:
        competitors = ", ".join(f"{d} ({n})" for d, n in result.top_cited_domains)
        lines.append(f"Cited instead of you: {competitors}")
    lines.append("")
    key = _verdict_key(result)
    lines.append(_VERDICT_LINES[key].format(brand=result.brand, domain=result.domain))
    lines.append(f"→ {_VERDICT_ADVICE[key].format(domain=result.domain)}")
    lines.append("")
    if multi:
        lines.append("AI answers are non-deterministic. Track citations over time with alerts → https://geoready.dev")
    else:
        lines.append(
            "One-shot check — a single sample. Re-run with --runs 8 for a confidence interval, or track over time → https://geoready.dev"
        )
    return "\n".join(lines)


@click.command(name="citations")
@click.option("--brand", required=True, help="Brand name to look for in AI answers")
@click.option(
    "--domain",
    required=True,
    help="Your domain (e.g. example.com) to look for among the sources the engine returns (Perplexity citations, AI Overview sources)",
)
@click.option("--topic", default="", help="Topic for the default queries (defaults to brand)")
@click.option("--query", "queries", multiple=True, help="Custom query to ask (repeatable, overrides defaults)")
@click.option(
    "--runs",
    type=click.IntRange(1, 20),
    default=8,
    show_default=True,
    help="Ask each query this many times. AI answers vary run to run; >1 gives a confidence interval. Costs runs x queries API calls (use --runs 1 for a single, cheap sample). Ignored with the SERP providers (e.g. --provider serpbase).",
)
@click.option(
    "--provider",
    type=click.Choice(["perplexity", "openai", "anthropic", "groq", "minimax", "gemini", "deepseek", *SERP_PROVIDERS]),
    default=None,
    help=(
        "AI provider (default: perplexity if PERPLEXITY_API_KEY is set, else auto-detect). "
        f"{', '.join(repr(n) for n in SERP_PROVIDERS)} observe the real Google SERP + AI Overview instead of "
        f"asking an LLM (key from {', '.join(v['env_var'] for v in SERP_PROVIDERS.values())}; "
        "never auto-detected, must be passed explicitly)."
    ),
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["text", "json"]),
    default="text",
    show_default=True,
    help="Output format",
)
@click.option("--output", "output_file", default=None, help="Output file path (optional)")
def citations(brand, domain, topic, queries, runs, provider, output_format, output_file):
    """Check if AI answer engines mention your brand and cite your domain.

    Bring your own API key: PERPLEXITY_API_KEY is recommended because
    Perplexity grounds answers in live web search and returns real source
    URLs. Parametric providers (OpenAI/Anthropic/Groq) only reveal whether
    the model knows your brand.

    AI answers are non-deterministic — the same question returns different
    sources run to run. Each query is sampled 8 times by default (--runs 1 for one cheap sample), which
    gives a 95% confidence interval on the citation rate instead of one coin flip.

    \b
    Examples:
      geo citations --brand "GeoReady" --domain geoready.dev --topic "GEO audit tools"
      geo citations --brand "Acme" --domain acme.com --query "best CRM for startups" --runs 3
      geo citations --brand "Acme" --domain acme.com --provider serpbase  # Google SERP + AI Overview
    """
    resolved_provider, resolved_key = resolve_provider(provider)
    if not resolved_provider or not resolved_key:
        click.echo(
            "\n❌ No AI provider configured.\n"
            "   Set PERPLEXITY_API_KEY (recommended: real web citations from Sonar)\n"
            "   or OPENAI_API_KEY / ANTHROPIC_API_KEY / GROQ_API_KEY / MINIMAX_API_KEY /\n"
            "   GEMINI_API_KEY / DEEPSEEK_API_KEY.\n"
            "   Or set a SERP provider key ("
            + ", ".join(v["env_var"] for v in SERP_PROVIDERS.values())
            + ") and pass\n"
            "   --provider with its name to observe the real Google SERP + AI Overview instead of asking an LLM.",
            err=True,
        )
        sys.exit(1)

    result = run_citation_check(
        brand,
        normalize_domain(domain),
        topic=topic,
        queries=list(queries) if queries else None,
        provider=resolved_provider,
        api_key=resolved_key,
        runs=runs,
    )

    if output_format == "json":
        rendered = json.dumps(asdict(result), indent=2, ensure_ascii=False)
    else:
        rendered = _format_text(result)

    if output_file:
        with open(output_file, "w", encoding="utf-8") as fh:
            fh.write(rendered + "\n")
        click.echo(f"Report written to {output_file}")
    else:
        click.echo(rendered)

    if result.skipped_reason:
        sys.exit(1)
