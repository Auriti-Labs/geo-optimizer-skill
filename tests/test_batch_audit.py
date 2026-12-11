"""Test per l'orchestratore batch dell'audit GEO."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

from geo_optimizer.core.batch_audit import read_urls_file, run_batch_audit_async, run_batch_audit_urls
from geo_optimizer.models.results import AuditResult, SitemapUrl


def _make_audit_result(url: str, score: int, band: str, breakdown: dict[str, int]) -> AuditResult:
    """Crea un AuditResult minimo per i test batch."""
    return AuditResult(
        url=url,
        score=score,
        band=band,
        http_status=200,
        page_size=1000,
        score_breakdown=breakdown,
        recommendations=["fix-a", "fix-b"],
    )


class TestBatchAudit:
    """Test per `run_batch_audit_async` e aggregazione risultati."""

    # _async_runtime_available() probes for httpx. Pinned to True so the test
    # exercises the async branch it mocks: without this, an environment lacking
    # httpx falls through to to_thread(run_full_audit, ...) — unmocked — and the
    # audit hits the network instead of the fixtures.
    @patch("geo_optimizer.core.batch_audit._async_runtime_available", return_value=True)
    @patch("geo_optimizer.core.batch_audit.asyncio.to_thread", new_callable=AsyncMock)
    @patch("geo_optimizer.core.batch_audit.fetch_sitemap")
    @patch("geo_optimizer.core.batch_audit.run_full_audit_async")
    def test_run_batch_audit_async_aggregates_scores(
        self,
        mock_run_full_audit_async,
        mock_fetch_sitemap,
        mock_to_thread,
        mock_async_available,
    ):
        """La sitemap viene auditata e aggregata in un risultato batch coerente."""
        mock_to_thread.side_effect = lambda func, *args, **kwargs: func(*args, **kwargs)
        mock_fetch_sitemap.return_value = [
            SitemapUrl(url="https://example.com/"),
            SitemapUrl(url="https://example.com/blog"),
            SitemapUrl(url="https://example.com/"),
        ]
        mock_run_full_audit_async.side_effect = [
            _make_audit_result(
                "https://example.com/",
                80,
                "good",
                {"robots": 18, "llms": 12, "schema": 10},
            ),
            _make_audit_result(
                "https://example.com/blog",
                60,
                "foundation",
                {"robots": 18, "llms": 8, "schema": 6},
            ),
        ]

        result = asyncio.run(run_batch_audit_async("https://example.com/sitemap.xml", max_urls=10, concurrency=2))

        assert result.sitemap_url == "https://example.com/sitemap.xml"
        assert result.discovered_urls == 3
        assert result.audited_urls == 2
        assert result.successful_urls == 2
        assert result.failed_urls == 0
        assert result.average_score == 70.0
        assert result.average_band == "good"
        assert result.band_counts == {"good": 1, "foundation": 1}
        assert result.average_score_breakdown["robots"] == 18.0
        assert result.average_score_breakdown["llms"] == 10.0
        assert result.top_pages[0].url == "https://example.com/"
        assert result.worst_pages[0].url == "https://example.com/blog"

    @patch("geo_optimizer.core.batch_audit.asyncio.to_thread", new_callable=AsyncMock)
    @patch("geo_optimizer.core.batch_audit.fetch_sitemap", return_value=[])
    def test_run_batch_audit_async_raises_when_sitemap_is_empty(self, mock_fetch_sitemap, mock_to_thread):
        """Una sitemap senza URL produce un errore esplicito."""
        mock_to_thread.side_effect = lambda func, *args, **kwargs: func(*args, **kwargs)
        try:
            asyncio.run(run_batch_audit_async("https://example.com/sitemap.xml"))
        except ValueError as exc:
            assert str(exc) == "No URLs found in sitemap"
        else:  # pragma: no cover - ramo difensivo
            raise AssertionError("Expected ValueError for empty sitemap")

        mock_fetch_sitemap.assert_called_once()

    @patch("geo_optimizer.core.batch_audit.asyncio.to_thread", new_callable=AsyncMock)
    @patch("geo_optimizer.core.batch_audit.fetch_sitemap")
    @patch("geo_optimizer.core.batch_audit.run_full_audit")
    def test_run_batch_audit_async_uses_sync_path_with_cache(
        self,
        mock_run_full_audit,
        mock_fetch_sitemap,
        mock_to_thread,
    ):
        """Con cache attiva il batch usa il path sincrono per rispettare il caching HTTP."""
        mock_to_thread.side_effect = lambda func, *args, **kwargs: func(*args, **kwargs)
        mock_fetch_sitemap.return_value = [SitemapUrl(url="https://example.com/")]
        mock_run_full_audit.return_value = _make_audit_result(
            "https://example.com/",
            77,
            "good",
            {"robots": 18, "llms": 11},
        )

        result = asyncio.run(run_batch_audit_async("https://example.com/sitemap.xml", use_cache=True))

        assert result.average_score == 77.0
        mock_run_full_audit.assert_called_once_with(
            "https://example.com/",
            use_cache=True,
            project_config=None,
        )


def test_batch_url_slower_than_perf_budget_still_succeeds():
    """#556: the 10s perf budget only warns; a slow but healthy page must not time out."""
    from geo_optimizer.core.batch_audit import _audit_urls
    from geo_optimizer.models.config import DEFAULT_SCORE_VERSION
    from geo_optimizer.models.results import BatchAuditPageResult

    async def _slow(url, **kwargs):
        await asyncio.sleep(0.05)
        return BatchAuditPageResult(url=url, score=80, band="good", http_status=200)

    with (
        patch("geo_optimizer.core.batch_audit._audit_single_url", side_effect=_slow),
        # pre-#556 the batch deadline *was* this budget: shrinking it must not fail the URL
        patch("geo_optimizer.core.batch_audit.AUDIT_TIMEOUT_SECONDS", 0.01, create=True),
    ):
        pages = asyncio.run(
            _audit_urls(
                ["https://e.com/a"],
                use_cache=False,
                project_config=None,
                score_version=DEFAULT_SCORE_VERSION,
                concurrency=1,
            )
        )

    assert pages[0].error is None
    assert pages[0].score == 80


def test_batch_url_hung_audit_times_out():
    """A genuinely hung audit is still cut at BATCH_URL_TIMEOUT_SECONDS."""
    from geo_optimizer.core.batch_audit import _audit_urls
    from geo_optimizer.models.config import DEFAULT_SCORE_VERSION

    async def _hang(url, **kwargs):
        await asyncio.sleep(10)

    with (
        patch("geo_optimizer.core.batch_audit._audit_single_url", side_effect=_hang),
        patch("geo_optimizer.core.batch_audit.BATCH_URL_TIMEOUT_SECONDS", 0.05),
    ):
        pages = asyncio.run(
            _audit_urls(
                ["https://e.com/a"],
                use_cache=False,
                project_config=None,
                score_version=DEFAULT_SCORE_VERSION,
                concurrency=1,
            )
        )

    assert pages[0].error == "Timeout (0.05s)"


def _fake_validator(url: str):
    """Refuse the one host the tests use as non-public, without any DNS lookup."""
    return (False, "Host not allowed") if "internal.test" in url else (True, None)


class TestUrlsFile:
    """`read_urls_file` and `run_batch_audit_urls`: batch audit from a list instead of a sitemap."""

    @patch("geo_optimizer.core.batch_audit.validate_public_url", side_effect=_fake_validator)
    def test_read_urls_file_cleans_the_list(self, _validate, tmp_path):
        path = tmp_path / "urls.csv"
        path.write_text(
            "\ufeffURL,notes\n# a comment\n\nhttps://a.example/,first\nb.example\nhttps://a.example/,again\n"
            "https://internal.test/x\n",
            encoding="utf-8",
        )
        urls, refused = read_urls_file(path)
        assert urls == ["https://a.example/", "https://b.example"]
        assert refused == [("https://internal.test/x", "Host not allowed")]

    def test_read_urls_file_rejects_a_large_file(self, tmp_path):
        path = tmp_path / "big.txt"
        path.write_bytes(b"x" * 1_000_001)
        try:
            read_urls_file(path)
        except ValueError as exc:
            assert "larger than" in str(exc)
        else:  # pragma: no cover
            raise AssertionError("expected ValueError")

    @patch("geo_optimizer.core.batch_audit._audit_urls", new_callable=AsyncMock)
    def test_run_batch_audit_urls_dedupes_caps_and_labels(self, mock_audit_urls):
        from geo_optimizer.core.batch_audit import _summarize_audit_result

        mock_audit_urls.return_value = [
            _summarize_audit_result(_make_audit_result("https://a.example/", 80, "good", {"robots": 14}))
        ]
        result = run_batch_audit_urls(
            ["https://a.example/", "https://a.example/", "https://b.example/"], source="file:urls.csv", max_urls=1
        )
        assert mock_audit_urls.call_args[0][0] == ["https://a.example/"]
        assert result.sitemap_url == "file:urls.csv"
        assert result.discovered_urls == 2
        assert result.audited_urls == 1
        assert result.average_score == 80
