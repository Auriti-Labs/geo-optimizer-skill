"""Orchestrazione batch per audit GEO su URL estratti da sitemap."""

from __future__ import annotations

import asyncio
import csv
from collections import Counter
from pathlib import Path

from geo_optimizer.core.audit import run_full_audit, run_full_audit_async
from geo_optimizer.core.llms_generator import fetch_sitemap
from geo_optimizer.core.scoring import get_score_band
from geo_optimizer.models.config import BATCH_URL_TIMEOUT_SECONDS, DEFAULT_SCORE_VERSION
from geo_optimizer.models.results import AuditResult, BatchAuditPageResult, BatchAuditResult
from geo_optimizer.utils.validators import normalize_url_scheme, validate_public_url

_DEFAULT_BATCH_MAX_URLS = 50
_DEFAULT_BATCH_CONCURRENCY = 5
_TOP_PAGE_LIMIT = 5
_URLS_FILE_MAX_BYTES = 1_000_000  # a 1 MB list is about 20k rows, far above any --max-urls


def run_batch_audit(
    sitemap_url: str,
    *,
    use_cache: bool = False,
    project_config=None,
    max_urls: int = _DEFAULT_BATCH_MAX_URLS,
    concurrency: int = _DEFAULT_BATCH_CONCURRENCY,
    score_version: int = DEFAULT_SCORE_VERSION,
    load_plugins: bool = True,
) -> BatchAuditResult:
    """Esegue un audit batch sincrono partendo da una sitemap XML."""
    return asyncio.run(
        run_batch_audit_async(
            sitemap_url,
            use_cache=use_cache,
            project_config=project_config,
            max_urls=max_urls,
            concurrency=concurrency,
            score_version=score_version,
            load_plugins=load_plugins,
        )
    )


async def run_batch_audit_async(
    sitemap_url: str,
    *,
    use_cache: bool = False,
    project_config=None,
    max_urls: int = _DEFAULT_BATCH_MAX_URLS,
    concurrency: int = _DEFAULT_BATCH_CONCURRENCY,
    score_version: int = DEFAULT_SCORE_VERSION,
    load_plugins: bool = True,
) -> BatchAuditResult:
    """Esegue audit concorrenti sugli URL contenuti in una sitemap."""
    if max_urls <= 0:
        raise ValueError("max_urls must be greater than 0")
    if concurrency <= 0:
        raise ValueError("concurrency must be greater than 0")

    sitemap_entries = await asyncio.to_thread(fetch_sitemap, sitemap_url)
    if not sitemap_entries:
        raise ValueError("No URLs found in sitemap")

    selected_urls = _select_urls(sitemap_entries, max_urls=max_urls)
    if not selected_urls:
        raise ValueError("No URLs found in sitemap")

    page_results = await _audit_urls(
        selected_urls,
        use_cache=use_cache,
        project_config=project_config,
        concurrency=concurrency,
        score_version=score_version,
        load_plugins=load_plugins,
    )
    return _aggregate_batch_result(
        sitemap_url=sitemap_url,
        discovered_urls=len(sitemap_entries),
        page_results=page_results,
    )


def read_urls_file(path: str | Path) -> tuple[list[str], list[tuple[str, str]]]:
    """Read URLs from a text or CSV file: one URL per row, first column only.

    Blank rows, ``#`` comments and a first row reading ``url``/``urls`` are skipped.
    A bare domain gets ``https://``. Each URL goes through ``validate_public_url``;
    the ones refused are returned apart as ``(value, reason)`` so the caller can say so.
    Duplicates are dropped, order is kept.
    """
    file_path = Path(path)
    if file_path.stat().st_size > _URLS_FILE_MAX_BYTES:
        raise ValueError(f"URL file is larger than {_URLS_FILE_MAX_BYTES} bytes")
    urls: list[str] = []
    refused: list[tuple[str, str]] = []
    seen: set[str] = set()
    with file_path.open(newline="", encoding="utf-8-sig") as handle:
        for index, row in enumerate(csv.reader(handle)):
            value = row[0].strip() if row else ""
            if not value or value.startswith("#"):
                continue
            if index == 0 and value.lower() in {"url", "urls"}:
                continue
            candidate = normalize_url_scheme(value)
            safe, reason = validate_public_url(candidate)
            if not safe:
                refused.append((value, reason or "not allowed"))
            elif candidate not in seen:
                seen.add(candidate)
                urls.append(candidate)
    return urls, refused


def run_batch_audit_urls(
    urls: list[str],
    *,
    source: str = "urls-file",
    use_cache: bool = False,
    project_config=None,
    max_urls: int = _DEFAULT_BATCH_MAX_URLS,
    concurrency: int = _DEFAULT_BATCH_CONCURRENCY,
    score_version: int = DEFAULT_SCORE_VERSION,
    load_plugins: bool = True,
) -> BatchAuditResult:
    """Run a batch audit on a list of URLs that already passed ``validate_public_url``."""
    if max_urls <= 0:
        raise ValueError("max_urls must be greater than 0")
    if concurrency <= 0:
        raise ValueError("concurrency must be greater than 0")
    selected = list(dict.fromkeys(urls))[:max_urls]
    if not selected:
        raise ValueError("No URLs to audit")
    page_results = asyncio.run(
        _audit_urls(
            selected,
            use_cache=use_cache,
            project_config=project_config,
            concurrency=concurrency,
            score_version=score_version,
            load_plugins=load_plugins,
        )
    )
    return _aggregate_batch_result(sitemap_url=source, discovered_urls=len(set(urls)), page_results=page_results)


def _select_urls(sitemap_entries, *, max_urls: int) -> list[str]:
    """Deduplica gli URL della sitemap, ordinando per priority discendente (gap #6)."""
    # Sort by <priority> descending so higher-priority pages are audited first
    sorted_entries = sorted(sitemap_entries, key=lambda e: getattr(e, "priority", 0.5), reverse=True)
    seen: set[str] = set()
    selected: list[str] = []
    for entry in sorted_entries:
        if entry.url in seen:
            continue
        seen.add(entry.url)
        selected.append(entry.url)
        if len(selected) >= max_urls:
            break
    return selected


async def _audit_urls(
    urls: list[str],
    *,
    use_cache: bool,
    project_config,
    concurrency: int,
    score_version: int,
    load_plugins: bool = True,
) -> list[BatchAuditPageResult]:
    """Esegue gli audit delle pagine con un limite di concorrenza."""
    semaphore = asyncio.Semaphore(concurrency)

    async def _worker(url: str) -> BatchAuditPageResult:
        async with semaphore:
            # Fix H-2: per-URL timeout prevents a single hanging URL from blocking the batch
            try:
                return await asyncio.wait_for(
                    _audit_single_url(
                        url,
                        use_cache=use_cache,
                        project_config=project_config,
                        score_version=score_version,
                        load_plugins=load_plugins,
                    ),
                    timeout=BATCH_URL_TIMEOUT_SECONDS,
                )
            except asyncio.TimeoutError:
                result = AuditResult(url=url, error=f"Timeout ({BATCH_URL_TIMEOUT_SECONDS}s)", band="critical")
                return _summarize_audit_result(result)

    return await asyncio.gather(*(_worker(url) for url in urls))


async def _audit_single_url(
    url: str, *, use_cache: bool, project_config, score_version: int, load_plugins: bool = True
) -> BatchAuditPageResult:
    """Esegue un audit singolo e lo converte in un risultato batch sintetico."""
    try:
        if use_cache or not _async_runtime_available():
            audit_kwargs = {"use_cache": use_cache, "project_config": project_config}
            if score_version != DEFAULT_SCORE_VERSION:
                audit_kwargs["score_version"] = score_version
            if not load_plugins:
                audit_kwargs["load_plugins"] = False
            result = await asyncio.to_thread(
                run_full_audit,
                url,
                **audit_kwargs,
            )
        else:
            audit_kwargs = {"project_config": project_config}
            if score_version != DEFAULT_SCORE_VERSION:
                audit_kwargs["score_version"] = score_version
            if not load_plugins:
                audit_kwargs["load_plugins"] = False
            result = await run_full_audit_async(url, **audit_kwargs)
    except Exception as exc:  # pragma: no cover - rete/eccezioni inattese
        result = AuditResult(url=url, error=f"{type(exc).__name__}: {exc}", band="critical")
    return _summarize_audit_result(result)


def _async_runtime_available() -> bool:
    """Verifica se il path async è disponibile per gli audit batch."""
    try:
        import httpx  # noqa: F401

        return True
    except ImportError:
        return False


def _summarize_audit_result(result: AuditResult) -> BatchAuditPageResult:
    """Riduce un AuditResult alla sintesi usata nel report batch."""
    return BatchAuditPageResult(
        url=result.url,
        score=result.score,
        band=result.band,
        http_status=result.http_status,
        error=result.error,
        score_breakdown=dict(result.score_breakdown),
        recommendations_count=len(result.recommendations),
        score_version=result.score_version,
        score_max=dict(result.score_max),
    )


def _aggregate_batch_result(
    *,
    sitemap_url: str,
    discovered_urls: int,
    page_results: list[BatchAuditPageResult],
) -> BatchAuditResult:
    """Calcola medie e classifiche a partire dai risultati pagina."""
    successful_pages = [page for page in page_results if not page.error]
    failed_pages = [page for page in page_results if page.error]

    average_score = 0.0
    average_band = "critical"
    band_counts: dict[str, int] = {}
    average_score_breakdown: dict[str, float] = {}

    if successful_pages:
        average_score = round(sum(page.score for page in successful_pages) / len(successful_pages), 2)
        average_band = get_score_band(int(round(average_score)))
        band_counts = dict(Counter(page.band for page in successful_pages))
        average_score_breakdown = _average_breakdowns(successful_pages)

    ranked_pages = sorted(successful_pages, key=lambda page: page.score, reverse=True)

    # gap #6: warn when sitemap has more URLs than the cap
    truncated_warning = ""
    if discovered_urls > len(page_results):
        truncated_warning = (
            f"Sitemap contains {discovered_urls} URLs but only {len(page_results)} were audited "
            f"(cap: --max-urls). Use --max-urls to increase the limit."
        )

    return BatchAuditResult(
        sitemap_url=sitemap_url,
        discovered_urls=discovered_urls,
        audited_urls=len(page_results),
        successful_urls=len(successful_pages),
        failed_urls=len(failed_pages),
        average_score=average_score,
        average_band=average_band,
        band_counts=band_counts,
        average_score_breakdown=average_score_breakdown,
        pages=page_results,
        top_pages=ranked_pages[:_TOP_PAGE_LIMIT],
        worst_pages=list(reversed(ranked_pages[-_TOP_PAGE_LIMIT:])),
        truncated_warning=truncated_warning,
    )


def _average_breakdowns(page_results: list[BatchAuditPageResult]) -> dict[str, float]:
    """Calcola la media dei punteggi per categoria sulle pagine valide."""
    category_totals: dict[str, float] = {}
    for page in page_results:
        for category, score in page.score_breakdown.items():
            category_totals[category] = category_totals.get(category, 0.0) + score

    total_pages = len(page_results)
    return {category: round(total / total_pages, 2) for category, total in sorted(category_totals.items())}
