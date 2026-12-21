"""Audit WebMCP Readiness — agent-readiness signals for AI and MCP (#233).

Extracted from audit.py — separation of concerns.
Zero HTTP fetches — works only on already-available data.
"""

from __future__ import annotations

import json  # noqa: F401 (available for future extensions)
import re  # noqa: F401 (available for future extensions)
from typing import TYPE_CHECKING

from geo_optimizer.models.config import KNOWN_FORM_EMBED_HOSTS
from geo_optimizer.models.results import AiDiscoveryResult, SchemaResult, WebMcpResult
from geo_optimizer.utils.jsonld import schema_types

if TYPE_CHECKING:
    from bs4 import BeautifulSoup


def _extract_actions(schema_obj, action_types: set) -> None:
    """Extract potentialAction from a JSON-LD schema object (recursive).

    Args:
        schema_obj: Schema object (dict, list or primitive value).
        action_types: Set to add found action types to.
    """
    if isinstance(schema_obj, dict):
        # Support @graph (Yoast SEO, RankMath)
        if "@graph" in schema_obj:
            graph = schema_obj["@graph"]
            for item in graph if isinstance(graph, list) else [graph]:
                _extract_actions(item, action_types)
            return

        potential = schema_obj.get("potentialAction")
        actions = potential if isinstance(potential, list) else [potential]
        for action in actions:
            if isinstance(action, dict):
                # @type puo' essere una lista: aggiungere la lista a un set sollevava TypeError
                action_types.update(schema_types(action.get("@type")))
    elif isinstance(schema_obj, list):
        for item in schema_obj:
            _extract_actions(item, action_types)


def audit_webmcp_readiness(
    soup: BeautifulSoup | None,
    raw_html: str,
    schema_result: SchemaResult,
    ai_discovery: AiDiscoveryResult | None = None,
) -> WebMcpResult:
    """Check WebMCP readiness and agent-readiness signals (#233).

    Analyzes:
    1. WebMCP API: registerTool(), toolname/tooldescription attributes
    2. Schema potentialAction: SearchAction, BuyAction, OrderAction
    3. Accessible forms: form with label + aria-label/placeholder
    4. OpenAPI: link to /api-docs, /swagger, openapi.json
    5. Declared WebMCP tools in /ai/summary.json (#535, see note below)

    Zero HTTP fetches of its own — works only on already-available data.
    ai_discovery, when passed, comes from a fetch the caller already made
    for a different check (audit_ai_discovery.py), not a new request.

    Args:
        soup: BeautifulSoup of the page.
        raw_html: Raw HTML of the page.
        schema_result: SchemaResult with the JSON-LD schemas found.
        ai_discovery: Already-fetched /ai/summary.json check result, if any.

    Returns:
        WebMcpResult with detected readiness signals.
    """
    result = WebMcpResult()
    if soup is None or not raw_html:
        return result

    result.checked = True

    # ── 1. WebMCP Detection ──────────────────────────────────────
    # API imperativa: registerTool(). The spec draft (W3C WebML CG, 2026-12) exposes it on window.toolManager;
    # earlier drafts and the README used (navigator|document).modelContext, so both names are accepted.
    # This only sees
    # the raw HTML response, so a registration performed by an external
    # bundled JS module (Astro, Vite, Next, SvelteKit all emit registerTool()
    # calls into hashed bundles, not inline scripts) is invisible here — #535.
    # The ai_discovery declaration below is the zero-extra-fetch mitigation:
    # crediting it as partial readiness when the static scan finds nothing.
    if "registerTool" in raw_html and ("modelContext" in raw_html or "toolManager" in raw_html):
        result.has_register_tool = True

    # API dichiarativa: attributi toolname/tooldescription sugli elementi HTML
    tool_elements = soup.find_all(attrs={"toolname": True})
    if tool_elements:
        result.has_tool_attributes = True
        result.tool_count = len(tool_elements)

    # ── 2. Schema potentialAction ────────────────────────────────
    action_types: set = set()
    for raw_schema in schema_result.raw_schemas:
        _extract_actions(raw_schema, action_types)

    if action_types:
        result.has_potential_action = True
        result.potential_actions = sorted(action_types)

    # ── 3. Accessible forms (agent-usable) ──────────────────────
    forms = soup.find_all("form")
    labeled_count = 0
    for form in forms:
        # A form is "agent-usable" if it has:
        # - at least 1 input with an associated label OR aria-label OR descriptive placeholder
        # - an action or method defined
        inputs = form.find_all(["input", "select", "textarea"])
        has_labels = False
        for inp in inputs:
            inp_type = (inp.get("type") or "text").lower()
            if inp_type in ("hidden", "submit", "button"):
                continue
            # Label associated via for/id
            inp_id = inp.get("id")
            if inp_id and form.find("label", attrs={"for": inp_id}):
                has_labels = True
                break
            # aria-label or placeholder
            if inp.get("aria-label") or inp.get("placeholder"):
                has_labels = True
                break
        if has_labels and len(inputs) > 0:
            labeled_count += 1

    if labeled_count > 0:
        result.has_labeled_forms = True
        result.labeled_forms_count = labeled_count
    else:
        # No native <form> found accessible — but a form's fields can live
        # inside a cross-origin <iframe> (Tally, Typeform, HubSpot, JotForm,
        # Google Forms, etc.), invisible to this static fetch. A known
        # provider's embed is credited toward agent-usable forms since these
        # providers build accessible markup into their hosted forms by
        # default (same pattern as has_webmcp_declaration above).
        for iframe in soup.find_all("iframe"):
            # Some embed snippets (e.g. Tally's data-tally-src) set the real
            # URL on a data-*-src attribute and leave src empty until a
            # loader script runs client-side — check src and every such
            # data-*-src attribute.
            candidates = [(iframe.get("src") or "").lower()] + [
                v.lower() for k, v in iframe.attrs.items() if k.startswith("data-") and k.endswith("-src")
            ]
            if any(host in candidate for candidate in candidates for host in KNOWN_FORM_EMBED_HOSTS):
                result.has_labeled_forms = True
                result.has_embedded_form_provider = True
                break

    # ── 4. OpenAPI/Swagger detection ─────────────────────────────
    openapi_patterns = ["/api-docs", "/swagger", "openapi.json", "openapi.yaml", "swagger.json"]
    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"].lower()
        if any(pattern in href for pattern in openapi_patterns):
            result.has_openapi = True
            break
    # Also check link tags
    if not result.has_openapi:
        for link in soup.find_all("link", href=True):
            href = link["href"].lower()
            if any(pattern in href for pattern in openapi_patterns):
                result.has_openapi = True
                break

    # ── 5. Declared WebMCP tools (/ai/summary.json) ──────────────
    if ai_discovery is not None and ai_discovery.has_webmcp_declaration:
        result.has_webmcp_declaration = True
        result.declared_tool_count = ai_discovery.webmcp_declared_tool_count

    # ── Readiness level ──────────────────────────────────────────
    webmcp_signals = sum([result.has_register_tool, result.has_tool_attributes, result.has_webmcp_declaration])
    agent_signals = sum([result.has_potential_action, result.has_labeled_forms, result.has_openapi])

    if webmcp_signals > 0 and agent_signals >= 2:
        result.readiness_level = "advanced"
        result.agent_ready = True
    elif webmcp_signals > 0 or agent_signals >= 2:
        result.readiness_level = "ready"
        result.agent_ready = True
    elif agent_signals >= 1:
        result.readiness_level = "basic"
    else:
        result.readiness_level = "none"

    return result
