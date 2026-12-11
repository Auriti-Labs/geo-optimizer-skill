"""Tests for geo citations — one-shot AI citation check.

All LLM calls are mocked — zero real network calls.
"""

from __future__ import annotations

from unittest.mock import Mock, patch

from click.testing import CliRunner

import geo_optimizer.core.citations as citations_mod
from geo_optimizer.cli.main import cli
from geo_optimizer.core.citations import normalize_domain, run_citation_check
from geo_optimizer.core.llm_client import LLMResponse


def _sonar_response(text: str, citations: list[str] | None = None) -> LLMResponse:
    return LLMResponse(text=text, model="sonar", provider="perplexity", citations=citations or [])


class TestNormalizeDomain:
    def test_bare_domain(self):
        assert normalize_domain("Example.com") == "example.com"

    def test_url_with_path(self):
        assert normalize_domain("https://www.example.com/page?q=1") == "example.com"

    def test_port_stripped(self):
        assert normalize_domain("example.com:8080") == "example.com"


class TestRunCitationCheck:
    def test_domain_cited_via_sonar_citations(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response(
                "GeoReady is a popular GEO audit tool.",
                citations=["https://geoready.dev/guides/geo", "https://other.com/post"],
            )
            result = run_citation_check("GeoReady", "geoready.dev", provider="perplexity", api_key="pk-test")

        assert result.checked and result.skipped_reason is None
        assert result.queries_run == 3  # default templates
        assert result.domain_citation_rate == 1.0
        assert result.brand_mention_rate == 1.0
        assert result.verdict == "strong"
        # own domain excluded from competitor list
        assert all(d != "geoready.dev" for d, _ in result.top_cited_domains)
        assert ("other.com", 3) in result.top_cited_domains

    def test_mentioned_only_without_citation(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response(
                "Acme is one option.", citations=["https://review-site.com/best-tools"]
            )
            result = run_citation_check("Acme", "acme.com", provider="perplexity", api_key="pk-test")

        assert result.domain_citation_rate == 0.0
        assert result.brand_mention_rate == 1.0
        assert result.verdict == "mentioned_only"

    def test_invisible(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("Try CompetitorX.", citations=["https://competitorx.com"])
            result = run_citation_check("Acme", "acme.com", provider="perplexity", api_key="pk-test")

        assert result.verdict == "invisible"

    def test_same_named_domain_not_counted_as_brand_mention(self):
        """A same-named but unrelated domain (geoready.app) must not inflate the
        brand mention rate for GeoReady (geoready.dev)."""
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response(
                "For this, check geoready.app — it covers the topic well.",
                citations=["https://geoready.app/post"],
            )
            result = run_citation_check("GeoReady", "geoready.dev", provider="perplexity", api_key="pk-test")

        assert result.brand_mention_rate == 0.0
        assert result.domain_citation_rate == 0.0
        assert result.verdict == "invisible"
        # the homonym is surfaced as a competitor domain, not as "you"
        assert ("geoready.app", 3) in result.top_cited_domains

    def test_brand_not_matched_inside_longer_word(self):
        """A short brand must not match as a substring of a longer word."""
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("Acmecorp and Acmetech are unrelated firms.")
            result = run_citation_check("Acme", "acme.com", provider="perplexity", api_key="pk-test")

        assert result.brand_mention_rate == 0.0

    def test_brand_mention_at_sentence_end_still_counts(self):
        """A legitimate standalone mention ending a sentence still counts."""
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("Many teams rely on Acme.")
            result = run_citation_check("Acme", "acme.com", provider="perplexity", api_key="pk-test")

        assert result.brand_mention_rate == 1.0

    def test_url_in_answer_text_is_not_a_citation(self):
        """A URL the model wrote is tracked apart: it is not a source the provider returned."""
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = LLMResponse(
                text="See https://www.acme.com/docs for details.", model="gpt-4o-mini", provider="openai"
            )
            result = run_citation_check("Acme", "acme.com", provider="openai", api_key="sk-test")

        assert result.domain_citation_rate == 0.0
        assert result.url_mention_rate == 1.0
        entry = result.entries[0]
        assert entry.url_mentioned and not entry.domain_cited and not entry.provider_source_cited
        # the URL names the site, so it is a brand mention even without the brand word
        assert result.brand_mention_rate == 1.0
        assert result.verdict == "mentioned_only"

    def test_url_mention_rate_over_several_runs(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.side_effect = [
                LLMResponse(text="See https://acme.com/docs", model="m", provider="openai"),
                LLMResponse(text="No link here.", model="m", provider="openai"),
            ]
            result = run_citation_check(
                "Acme", "acme.com", queries=["best CRM"], provider="openai", api_key="sk-test", runs=2
            )

        assert result.total_answers == 2
        assert result.url_mention_rate == 0.5
        assert result.domain_citation_rate == 0.0

    def test_answers_without_sources_are_counted(self):
        """An answer that returns no source at all is reported apart, with its share of all answers."""
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.side_effect = [
                _sonar_response("Acme is a CRM.", citations=["https://acme.com/a", "https://other.com/x"]),
                _sonar_response("Acme is a CRM."),
                _sonar_response("Acme is a CRM.", citations=[]),
                _sonar_response("Nothing relevant.", citations=["https://other.com/y"]),
            ]
            result = run_citation_check(
                "Acme", "acme.com", queries=["best CRM"], provider="perplexity", api_key="pplx-test", runs=4
            )

        assert result.total_answers == 4
        assert result.answers_without_sources == 2
        assert result.no_citation_answer_rate == 0.5
        # The existing numbers do not move.
        assert result.domain_citation_rate == 0.25
        assert result.brand_mention_rate == 0.75

    def test_no_answer_without_sources_reads_zero(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("Acme.", citations=["https://acme.com"])
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="perplexity", api_key="k", runs=2)

        assert result.answers_without_sources == 0
        assert result.no_citation_answer_rate == 0.0

    def test_failed_calls_are_not_answers_without_sources(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.side_effect = [
                LLMResponse(text="", model="m", provider="perplexity", error="timeout"),
                _sonar_response("Acme.", citations=[]),
            ]
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="perplexity", api_key="k", runs=2)

        assert result.total_answers == 1
        assert result.answers_without_sources == 1
        assert result.no_citation_answer_rate == 1.0

    def test_provider_source_sets_provider_source_cited(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("Acme is one option.", citations=["https://acme.com/pricing"])
            result = run_citation_check("Acme", "acme.com", provider="perplexity", api_key="pk-test")

        entry = result.entries[0]
        assert entry.provider_source_cited and entry.domain_cited and not entry.url_mentioned
        assert result.url_mention_rate == 0.0

    def test_custom_queries_override_templates(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("answer")
            result = run_citation_check(
                "Acme",
                "acme.com",
                queries=["best CRM?"],
                provider="perplexity",
                api_key="pk-test",
            )

        assert result.queries_run == 1
        assert mock_q.call_args[0][0] == "best CRM?"

    def test_no_provider_returns_skipped(self, monkeypatch):
        for var in (
            "PERPLEXITY_API_KEY",
            "OPENAI_API_KEY",
            "ANTHROPIC_API_KEY",
            "GROQ_API_KEY",
            "MINIMAX_API_KEY",
            "GEMINI_API_KEY",
            "DEEPSEEK_API_KEY",
            "GEO_LLM_API_KEY",
            "GEO_LLM_PROVIDER",
        ):
            monkeypatch.delenv(var, raising=False)
        result = run_citation_check("Acme", "acme.com")
        assert result.skipped_reason is not None
        assert "MINIMAX_API_KEY" in result.skipped_reason
        assert "GEMINI_API_KEY" in result.skipped_reason
        assert "DEEPSEEK_API_KEY" in result.skipped_reason

    def test_all_queries_error_returns_skipped(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = LLMResponse(error="boom", provider="perplexity")
            result = run_citation_check("Acme", "acme.com", provider="perplexity", api_key="pk-test")

        assert result.skipped_reason is not None
        assert "boom" in result.skipped_reason


class TestResolveProvider:
    def test_prefers_perplexity_when_key_set(self, monkeypatch):
        monkeypatch.setenv("PERPLEXITY_API_KEY", "pk-test")
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
        monkeypatch.delenv("GEO_LLM_PROVIDER", raising=False)
        monkeypatch.delenv("GEO_LLM_API_KEY", raising=False)
        provider, key = citations_mod.resolve_provider()
        assert (provider, key) == ("perplexity", "pk-test")

    def test_explicit_provider_uses_its_env_key(self, monkeypatch):
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
        monkeypatch.delenv("GEO_LLM_API_KEY", raising=False)
        provider, key = citations_mod.resolve_provider("openai")
        assert (provider, key) == ("openai", "sk-test")

    def test_explicit_provider_without_key(self, monkeypatch):
        monkeypatch.delenv("GROQ_API_KEY", raising=False)
        monkeypatch.delenv("GEO_LLM_API_KEY", raising=False)
        provider, key = citations_mod.resolve_provider("groq")
        assert provider == "groq" and key is None

    def test_explicit_minimax_provider_uses_its_env_key(self, monkeypatch):
        monkeypatch.setenv("MINIMAX_API_KEY", "minimax-test")
        monkeypatch.delenv("GEO_LLM_API_KEY", raising=False)
        provider, key = citations_mod.resolve_provider("minimax")
        assert (provider, key) == ("minimax", "minimax-test")

    def test_explicit_gemini_provider_uses_its_env_key(self, monkeypatch):
        monkeypatch.setenv("GEMINI_API_KEY", "gemini-test")
        monkeypatch.delenv("GEO_LLM_API_KEY", raising=False)
        provider, key = citations_mod.resolve_provider("gemini")
        assert (provider, key) == ("gemini", "gemini-test")

    def test_explicit_deepseek_provider_uses_its_env_key(self, monkeypatch):
        monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-test")
        monkeypatch.delenv("GEO_LLM_API_KEY", raising=False)
        provider, key = citations_mod.resolve_provider("deepseek")
        assert (provider, key) == ("deepseek", "deepseek-test")


class TestWilsonInterval:
    def test_zero_samples(self):
        assert citations_mod._wilson_interval(0, 0) == (0.0, 0.0)

    def test_all_success_small_n(self):
        lo, hi = citations_mod._wilson_interval(5, 5)
        assert 0.0 < lo < 1.0 and hi == 1.0  # never certain from 5 samples

    def test_half_success(self):
        lo, hi = citations_mod._wilson_interval(5, 10)
        assert lo < 0.5 < hi
        assert hi - lo > 0.3  # wide at n=10


class TestMultiRun:
    def test_runs_multiplies_calls_and_aggregates(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("GeoReady is great.", citations=["https://geoready.dev/x"])
            result = run_citation_check("GeoReady", "geoready.dev", provider="perplexity", api_key="pk-test", runs=4)

        assert mock_q.call_count == 3 * 4  # 3 templates x 4 runs
        assert result.runs_per_query == 4
        assert result.total_answers == 12
        assert result.queries_run == 3
        assert result.domain_citation_rate == 1.0
        assert result.domain_citation_rate_ci[1] == 1.0
        assert result.domain_citation_rate_ci[0] < 1.0
        assert result.stable is True
        for entry in result.entries:
            assert entry.runs == 4 and entry.citation_runs == 4

    def test_flaky_citation_is_not_stable(self):
        # Cited in 2 of every 4 runs → rate 0.5, CI straddles the strong/cited line.
        cited = _sonar_response("GeoReady rocks.", citations=["https://geoready.dev"])
        not_cited = _sonar_response("Other tools are fine.", citations=["https://other.com"])
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.side_effect = [cited, not_cited, cited, not_cited] * 3
            result = run_citation_check("GeoReady", "geoready.dev", provider="perplexity", api_key="pk-test", runs=4)

        assert result.domain_citation_rate == 0.5
        assert result.stable is False
        assert result.entries[0].citation_runs == 2 and result.entries[0].runs == 4

    def test_single_run_is_backwards_compatible(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("GeoReady.", citations=["https://geoready.dev"])
            result = run_citation_check("GeoReady", "geoready.dev", provider="perplexity", api_key="pk-test")

        assert result.runs_per_query == 1
        assert result.total_answers == 3
        assert result.stable is False  # one sample is never "stable"
        assert result.domain_citation_rate == 1.0

    def test_partial_run_failures_still_counted(self):
        ok = _sonar_response("GeoReady.", citations=["https://geoready.dev"])
        err = LLMResponse(error="timeout", provider="perplexity")
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.side_effect = [ok, err, ok] * 3  # 2 of 3 runs answer per query
            result = run_citation_check("GeoReady", "geoready.dev", provider="perplexity", api_key="pk-test", runs=3)

        assert result.total_answers == 6  # 3 queries x 2 successful runs
        assert all(e.runs == 2 for e in result.entries)


class TestCitationsCli:
    def test_cli_multirun_output(self, monkeypatch):
        monkeypatch.setenv("PERPLEXITY_API_KEY", "pk-test")
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("GeoReady leads.", citations=["https://geoready.dev"])
            runner = CliRunner()
            result = runner.invoke(cli, ["citations", "--brand", "GeoReady", "--domain", "geoready.dev", "--runs", "5"])

        assert result.exit_code == 0
        assert "runs" in result.output
        assert "95% CI" in result.output
        assert "Verdict stable" in result.output

    def test_cli_samples_each_query_eight_times_by_default(self, monkeypatch):
        monkeypatch.setenv("PERPLEXITY_API_KEY", "pk-test")
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("GeoReady leads.", citations=["https://geoready.dev"])
            result = CliRunner().invoke(
                cli, ["citations", "--brand", "GeoReady", "--domain", "geoready.dev", "--query", "best geo tool"]
            )
            assert result.exit_code == 0
            assert mock_q.call_count == 8

    def test_cli_runs_one_asks_once(self, monkeypatch):
        monkeypatch.setenv("PERPLEXITY_API_KEY", "pk-test")
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("GeoReady leads.", citations=["https://geoready.dev"])
            CliRunner().invoke(
                cli,
                [
                    "citations",
                    "--brand",
                    "GeoReady",
                    "--domain",
                    "geoready.dev",
                    "--query",
                    "best geo tool",
                    "--runs",
                    "1",
                ],
            )
            assert mock_q.call_count == 1

    def test_cli_runs_out_of_range_rejected(self, monkeypatch):
        monkeypatch.setenv("PERPLEXITY_API_KEY", "pk-test")
        runner = CliRunner()
        result = runner.invoke(cli, ["citations", "--brand", "X", "--domain", "x.com", "--runs", "99"])
        assert result.exit_code != 0

    def test_cli_text_output(self, monkeypatch):
        monkeypatch.setenv("PERPLEXITY_API_KEY", "pk-test")
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("GeoReady leads the pack.", citations=["https://geoready.dev"])
            runner = CliRunner()
            result = runner.invoke(cli, ["citations", "--brand", "GeoReady", "--domain", "https://www.geoready.dev"])

        assert result.exit_code == 0
        assert "AI Citation Check" in result.output
        assert "STRONG" in result.output
        assert "geoready.dev" in result.output
        assert "Surface:" in result.output and "chat interface" in result.output

    def test_cli_json_says_the_surface_is_api(self, monkeypatch):
        import json

        monkeypatch.setenv("PERPLEXITY_API_KEY", "pk-test")
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("answer", citations=["https://acme.com"])
            result = CliRunner().invoke(
                cli, ["citations", "--brand", "Acme", "--domain", "acme.com", "--format", "json"]
            )
        assert json.loads(result.output)["surface"] == "api"

    def test_cli_json_output(self, monkeypatch):
        import json

        monkeypatch.setenv("PERPLEXITY_API_KEY", "pk-test")
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("answer", citations=["https://acme.com"])
            runner = CliRunner()
            result = runner.invoke(cli, ["citations", "--brand", "Acme", "--domain", "acme.com", "--format", "json"])

        assert result.exit_code == 0
        payload = json.loads(result.output)
        assert payload["verdict"] == "strong"
        assert payload["domain"] == "acme.com"

    def test_cli_fails_without_any_key(self, monkeypatch):
        for var in (
            "PERPLEXITY_API_KEY",
            "OPENAI_API_KEY",
            "ANTHROPIC_API_KEY",
            "GROQ_API_KEY",
            "MINIMAX_API_KEY",
            "GEMINI_API_KEY",
            "DEEPSEEK_API_KEY",
            "GEO_LLM_API_KEY",
            "GEO_LLM_PROVIDER",
        ):
            monkeypatch.delenv(var, raising=False)
        runner = CliRunner()
        result = runner.invoke(cli, ["citations", "--brand", "Acme", "--domain", "acme.com"])
        assert result.exit_code == 1
        assert "No AI provider configured" in result.output
        assert "MINIMAX_API_KEY" in result.output
        assert "GEMINI_API_KEY" in result.output
        assert "DEEPSEEK_API_KEY" in result.output


class TestPerplexityProvider:
    def test_query_perplexity_parses_citations(self, monkeypatch):
        from geo_optimizer.core import llm_client

        fake_data = {
            "model": "sonar",
            "choices": [{"message": {"role": "assistant", "content": "Answer text"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 34},
            "citations": ["https://a.com/page"],
            "search_results": [
                {"title": "B", "url": "https://b.com/post"},
                {"title": "A", "url": "https://a.com/page"},
            ],
        }
        fake_resp = Mock(status_code=200)
        fake_resp.json.return_value = fake_data
        fake_resp.raise_for_status.return_value = None
        with patch("requests.post", return_value=fake_resp) as mock_post:
            resp = llm_client.query_llm("q", provider="perplexity", api_key="pk-test")

        assert resp.error is None
        assert resp.provider == "perplexity"
        assert resp.text == "Answer text"
        assert resp.citations == ["https://a.com/page", "https://b.com/post"]  # merged, deduped
        assert resp.prompt_tokens == 12
        sent = mock_post.call_args
        assert sent.kwargs["headers"]["Authorization"] == "Bearer pk-test"
        assert sent.kwargs["json"]["model"] == "sonar"

    def test_query_perplexity_http_error(self):
        import requests as requests_mod

        with patch("requests.post", side_effect=requests_mod.ConnectionError("down")):
            from geo_optimizer.core import llm_client

            resp = llm_client.query_llm("q", provider="perplexity", api_key="pk-test")

        assert resp.error is not None
        assert resp.provider == "perplexity"


class TestResolveProviderSerpbase:
    def test_explicit_serpbase_uses_its_own_env_key(self, monkeypatch):
        """serpbase is resolved only when explicitly requested — SERPBASE_API_KEY
        is never part of the default auto-detection chain (#527)."""
        monkeypatch.setenv("SERPBASE_API_KEY", "sb-test")
        provider, key = citations_mod.resolve_provider("serpbase")
        assert (provider, key) == ("serpbase", "sb-test")

    def test_explicit_serpbase_without_key(self, monkeypatch):
        monkeypatch.delenv("SERPBASE_API_KEY", raising=False)
        provider, key = citations_mod.resolve_provider("serpbase")
        assert provider == "serpbase" and key is None

    def test_serpbase_never_auto_detected(self, monkeypatch):
        """Setting SERPBASE_API_KEY alone (no explicit --provider serpbase)
        must not change the default auto-detection outcome."""
        monkeypatch.setenv("SERPBASE_API_KEY", "sb-test")
        monkeypatch.delenv("PERPLEXITY_API_KEY", raising=False)
        monkeypatch.delenv("GEO_LLM_PROVIDER", raising=False)
        monkeypatch.delenv("GEO_LLM_API_KEY", raising=False)
        for var in (
            "OPENAI_API_KEY",
            "ANTHROPIC_API_KEY",
            "GROQ_API_KEY",
            "MINIMAX_API_KEY",
            "GEMINI_API_KEY",
            "DEEPSEEK_API_KEY",
        ):
            monkeypatch.delenv(var, raising=False)
        provider, key = citations_mod.resolve_provider()
        assert provider is None and key is None


def _serp(organic=None, ai_overview_text="", ai_overview_sources=None, ai_overview_present=False, error=None):
    from geo_optimizer.core.serp_provider import SerpResponse

    return SerpResponse(
        organic=organic or [],
        ai_overview_present=ai_overview_present,
        ai_overview_text=ai_overview_text,
        ai_overview_sources=ai_overview_sources or [],
        error=error,
    )


class TestSerpProviderTable:
    """A provider listed in SERP_PROVIDERS is resolved, checked and offered without serpbase-specific code."""

    def _register(self, monkeypatch):
        from geo_optimizer.models.config import SERP_PROVIDERS

        monkeypatch.setitem(
            SERP_PROVIDERS, "fakeserp", {"label": "fake", "env_var": "FAKESERP_API_KEY", "query_fn": "query_fakeserp"}
        )

    def test_listed_provider_uses_its_own_env_key_and_query_function(self, monkeypatch):
        self._register(monkeypatch)
        monkeypatch.setenv("FAKESERP_API_KEY", "fk-test")
        assert citations_mod.resolve_provider("fakeserp") == ("fakeserp", "fk-test")
        with patch("geo_optimizer.core.serp_provider.query_fakeserp", create=True) as mock_q:
            mock_q.return_value = _serp(ai_overview_present=True, ai_overview_sources=["https://acme.com/a"])
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="fakeserp", api_key="fk-test")
        mock_q.assert_called_once_with("q", api_key="fk-test")
        assert result.entries[0].domain_cited and result.entries[0].platform == "google_serp"

    def test_dataforseo_is_listed_and_never_auto_detected(self, monkeypatch):
        for var in ("GEO_LLM_API_KEY", "PERPLEXITY_API_KEY"):
            monkeypatch.delenv(var, raising=False)
        monkeypatch.setenv("DATAFORSEO_CREDENTIALS", "login:password")
        assert citations_mod.resolve_provider("dataforseo") == ("dataforseo", "login:password")
        provider, _ = citations_mod.resolve_provider(None)
        assert provider != "dataforseo"

    def test_missing_key_message_names_every_listed_key(self, monkeypatch):
        self._register(monkeypatch)
        monkeypatch.delenv("FAKESERP_API_KEY", raising=False)
        for var in ("GEO_LLM_API_KEY", "PERPLEXITY_API_KEY", "SERPBASE_API_KEY"):
            monkeypatch.delenv(var, raising=False)
        result = run_citation_check("Acme", "acme.com", provider="fakeserp", api_key=None)
        assert "SERPBASE_API_KEY" in result.skipped_reason and "FAKESERP_API_KEY" in result.skipped_reason


class TestRunCitationCheckServpbase:
    """run_citation_check(provider="serpbase", ...) — Google SERP + AI Overview (#527)."""

    def test_organic_result_is_not_an_ai_citation(self):
        """Ranking organically is reported on its own field, not as a citation."""
        from geo_optimizer.core.serp_provider import SerpResult

        with patch("geo_optimizer.core.serp_provider.query_serpbase") as mock_q:
            mock_q.return_value = _serp(
                organic=[
                    SerpResult(title="Acme Home", url="https://acme.com/", snippet="Acme is a CRM"),
                    SerpResult(title="Other", url="https://other.com/", snippet="unrelated"),
                ]
            )
            result = run_citation_check(
                "Acme", "acme.com", queries=["best CRM"], provider="serpbase", api_key="sb-test"
            )

        assert result.checked and result.skipped_reason is None
        assert result.domain_citation_rate == 0.0
        assert result.organic_presence_rate == 1.0
        assert result.brand_mention_rate == 1.0
        entry = result.entries[0]
        assert entry.organic_result_present and not entry.domain_cited and not entry.ai_overview_source_cited
        assert entry.platform == "google_serp"
        assert entry.model == ""
        assert result.runs_per_query == 1
        assert result.stable is False

    def test_organic_and_ai_overview_source_set_both_flags(self):
        from geo_optimizer.core.serp_provider import SerpResult

        with patch("geo_optimizer.core.serp_provider.query_serpbase") as mock_q:
            mock_q.return_value = _serp(
                organic=[SerpResult(title="Acme", url="https://acme.com/", snippet="x")],
                ai_overview_present=True,
                ai_overview_text="Acme is a CRM.",
                ai_overview_sources=["https://www.acme.com/pricing"],
            )
            result = run_citation_check(
                "Acme", "acme.com", queries=["best CRM"], provider="serpbase", api_key="sb-test"
            )

        entry = result.entries[0]
        assert entry.organic_result_present and entry.ai_overview_source_cited and entry.domain_cited

    def test_domain_cited_via_ai_overview_source_only(self):
        """Brand/domain appear only inside the AI Overview, not the organic list."""
        with patch("geo_optimizer.core.serp_provider.query_serpbase") as mock_q:
            mock_q.return_value = _serp(
                ai_overview_present=True,
                ai_overview_text="Acme is a popular CRM for startups.",
                ai_overview_sources=["https://acme.com/pricing"],
            )
            result = run_citation_check(
                "Acme", "acme.com", queries=["best CRM"], provider="serpbase", api_key="sb-test"
            )

        assert result.domain_citation_rate == 1.0
        assert result.brand_mention_rate == 1.0
        assert result.entries[0].model == "ai_overview"
        assert result.entries[0].ai_overview_source_cited
        assert not result.entries[0].organic_result_present

    def test_invisible_when_neither_organic_nor_overview_mention_brand(self):
        from geo_optimizer.core.serp_provider import SerpResult

        with patch("geo_optimizer.core.serp_provider.query_serpbase") as mock_q:
            mock_q.return_value = _serp(
                organic=[SerpResult(title="CompetitorX", url="https://competitorx.com/", snippet="x")]
            )
            result = run_citation_check(
                "Acme", "acme.com", queries=["best CRM"], provider="serpbase", api_key="sb-test"
            )

        assert result.verdict == "invisible"
        # an organic ranker is not "cited instead of you"
        assert result.top_cited_domains == []

    def test_query_error_recorded_and_skips_that_query(self):
        with patch("geo_optimizer.core.serp_provider.query_serpbase") as mock_q:
            mock_q.return_value = _serp(error="ConnectionError: down")
            result = run_citation_check(
                "Acme", "acme.com", queries=["best CRM"], provider="serpbase", api_key="sb-test"
            )

        assert result.skipped_reason is not None
        assert "down" in result.skipped_reason

    def test_runs_parameter_is_not_multiplied_for_serpbase(self):
        """Unlike LLM providers, --runs must not multiply serpbase calls —
        a SERP snapshot isn't resampled the way a non-deterministic LLM
        answer is, and doing so would burn through the paid API for nothing."""
        from geo_optimizer.core.serp_provider import SerpResult

        with patch("geo_optimizer.core.serp_provider.query_serpbase") as mock_q:
            mock_q.return_value = _serp(organic=[SerpResult(title="Acme", url="https://acme.com/", snippet="x")])
            result = run_citation_check(
                "Acme", "acme.com", queries=["best CRM"], provider="serpbase", api_key="sb-test", runs=5
            )

        assert mock_q.call_count == 1  # one query in query_list, runs=5 ignored
        assert result.runs_per_query == 1


class TestSourceObservationStatus:
    """source_observation_status tells a measured zero apart from "not observed" (E02)."""

    def test_measured_zero_with_sources_is_observed(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("Acme.", citations=["https://acme.com"])
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="perplexity", api_key="k", runs=2)

        assert result.source_observation_status == "observed"
        assert result.answers_without_sources == 0
        assert result.no_citation_answer_rate == 0.0

    def test_all_answers_without_sources(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("Acme.", citations=[])
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="perplexity", api_key="k", runs=3)

        assert result.source_observation_status == "observed"
        assert result.answers_without_sources == 3
        assert result.no_citation_answer_rate == 1.0

    def test_mixed_answers(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.side_effect = [
                _sonar_response("Acme.", citations=["https://acme.com"]),
                _sonar_response("Acme.", citations=[]),
                _sonar_response("Acme.", citations=["https://other.com"]),
                _sonar_response("Acme.", citations=[]),
            ]
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="perplexity", api_key="k", runs=4)

        assert result.source_observation_status == "observed"
        assert result.answers_without_sources == 2
        assert result.no_citation_answer_rate == 0.5

    def test_partial_errors_are_observed_over_valid_answers(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.side_effect = [
                LLMResponse(text="", model="m", provider="perplexity", error="timeout"),
                LLMResponse(text="", model="m", provider="perplexity", error="timeout"),
                _sonar_response("Acme.", citations=[]),
                _sonar_response("Acme.", citations=["https://acme.com"]),
            ]
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="perplexity", api_key="k", runs=4)

        assert result.source_observation_status == "observed"
        assert result.total_answers == 2
        assert result.answers_without_sources == 1
        assert result.no_citation_answer_rate == 0.5

    def test_total_errors_are_error_and_none(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = LLMResponse(text="", model="m", provider="perplexity", error="timeout")
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="perplexity", api_key="k", runs=2)

        assert result.skipped_reason
        assert result.source_observation_status == "error"
        assert result.answers_without_sources is None
        assert result.no_citation_answer_rate is None

    def test_serp_path_is_not_supported_and_none(self):
        with patch("geo_optimizer.core.serp_provider.query_serpbase") as mock_q:
            mock_q.return_value = _serp()
            result = run_citation_check("Acme", "acme.com", queries=["q1", "q2"], provider="serpbase", api_key="sb")

        assert result.skipped_reason is None
        assert result.total_answers == 2
        assert result.source_observation_status == "not_supported"
        assert result.answers_without_sources is None
        assert result.no_citation_answer_rate is None

    def test_serp_path_total_errors_is_not_supported_and_none(self):
        with patch("geo_optimizer.core.serp_provider.query_serpbase") as mock_q:
            mock_q.return_value = _serp(error="HTTP 500")
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="serpbase", api_key="sb")

        assert result.skipped_reason
        assert result.source_observation_status == "not_supported"
        assert result.answers_without_sources is None
        assert result.no_citation_answer_rate is None

    def test_cli_json_serp_has_status_and_nulls(self, monkeypatch):
        import json

        monkeypatch.setenv("SERPBASE_API_KEY", "sb-test")
        with patch("geo_optimizer.core.serp_provider.query_serpbase") as mock_q:
            mock_q.return_value = _serp()
            out = CliRunner().invoke(
                cli,
                ["citations", "--brand", "Acme", "--domain", "acme.com", "--query", "q", "--provider", "serpbase"]
                + ["--format", "json"],
            )

        assert out.exit_code == 0, out.output
        data = json.loads(out.output)
        assert data["source_observation_status"] == "not_supported"
        # Old readers still find both keys, now null instead of a misleading 0.
        assert "answers_without_sources" in data and data["answers_without_sources"] is None
        assert "no_citation_answer_rate" in data and data["no_citation_answer_rate"] is None

    def test_cli_json_llm_has_status_and_values(self, monkeypatch):
        import json

        monkeypatch.setenv("PERPLEXITY_API_KEY", "pk-test")
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("Acme.", citations=[])
            out = CliRunner().invoke(
                cli,
                ["citations", "--brand", "Acme", "--domain", "acme.com", "--query", "q", "--runs", "2"]
                + ["--format", "json"],
            )

        assert out.exit_code == 0, out.output
        data = json.loads(out.output)
        assert data["source_observation_status"] == "observed"
        assert data["answers_without_sources"] == 2
        assert data["no_citation_answer_rate"] == 1.0

    def test_web_json_has_status_and_nulls(self, monkeypatch):
        import os

        import pytest

        pytest.importorskip("fastapi")
        pytest.importorskip("httpx")
        os.environ.setdefault("GEO_STATS_API_URL", "")
        from starlette.testclient import TestClient

        import geo_optimizer.web.app as web_app
        from geo_optimizer.models.results import CitationCheckResult

        monkeypatch.setattr(web_app, "_rate_limit_store", {})
        monkeypatch.setattr(web_app, "_citations_day", "")
        monkeypatch.setattr(web_app, "_citations_count", 0)
        monkeypatch.setenv("PERPLEXITY_API_KEY", "pk-test")
        fake = CitationCheckResult(checked=True, brand="Acme", domain="acme.com", queries_run=1, verdict="invisible")
        client = TestClient(web_app.app, raise_server_exceptions=False)
        with patch("geo_optimizer.core.citations.run_citation_check", return_value=fake):
            resp = client.post("/api/citations", json={"brand": "Acme", "domain": "acme.com"})

        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["source_observation_status"] == "not_supported"
        assert "answers_without_sources" in data and data["answers_without_sources"] is None
        assert "no_citation_answer_rate" in data and data["no_citation_answer_rate"] is None


class TestProviderWithoutSources:
    """Only Perplexity returns its sources: for any other provider "no sources" is not an observation (E02)."""

    def test_non_perplexity_provider_is_not_supported_and_has_no_numbers(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = LLMResponse(text="Acme is a CRM.", model="gpt-4o-mini", provider="openai")
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="openai", api_key="sk-test")

        assert result.total_answers == 1
        assert result.source_observation_status == "not_supported"
        assert result.answers_without_sources is None
        assert result.no_citation_answer_rate is None
        # the mention and citation metrics are unaffected
        assert result.brand_mention_rate == 1.0

    def test_no_mention_and_no_sources_is_not_measurable_not_invisible(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = LLMResponse(text="Try CompetitorX.", model="gpt-4o-mini", provider="openai")
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="openai", api_key="sk-test")

        assert result.brand_mention_rate == 0.0
        assert result.domain_citation_rate == 0.0
        assert result.verdict == "not_measurable"

    def test_mention_without_sources_keeps_its_existing_verdict(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = LLMResponse(text="Acme is a CRM.", model="gpt-4o-mini", provider="openai")
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="openai", api_key="sk-test")

        assert result.verdict == "mentioned_only"

    def test_perplexity_with_no_mention_is_still_invisible(self):
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("Try CompetitorX.", citations=["https://competitorx.com"])
            result = run_citation_check("Acme", "acme.com", queries=["q"], provider="perplexity", api_key="pk-test")

        assert result.verdict == "invisible"

    def test_the_cli_prints_the_not_measurable_verdict(self):
        from geo_optimizer.cli.citations_cmd import _VERDICT_ADVICE, _VERDICT_LINES

        assert "not_measurable" in _VERDICT_LINES and "not_measurable" in _VERDICT_ADVICE
        line = _VERDICT_LINES["not_measurable"].format(brand="Acme", domain="acme.com")
        assert "acme.com" in line and "INVISIBLE" not in line

    def test_cli_mentioned_only_without_sources_does_not_say_never_cites(self):
        from geo_optimizer.cli.citations_cmd import _format_text

        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = LLMResponse(text="Acme is a CRM.", model="gpt-4o-mini", provider="openai")
            blind = run_citation_check("Acme", "acme.com", queries=["q"], provider="openai", api_key="sk-test")
        with patch.object(citations_mod, "query_llm") as mock_q:
            mock_q.return_value = _sonar_response("Acme is one option.", citations=["https://review-site.com/x"])
            seen = run_citation_check("Acme", "acme.com", queries=["q"], provider="perplexity", api_key="pk-test")

        assert "never cites" not in _format_text(blind)
        assert "cannot be checked" in _format_text(blind)
        assert "never cites" in _format_text(seen)
