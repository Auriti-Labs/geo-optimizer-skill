# Independent evaluation guide

How an outside reviewer can check, without any GeoReady infrastructure, that GEO Optimizer does what its
agent-facing documents say. It is an index over tests that already exist, plus three new ones
(`tests/test_evaluation_scenarios.py`). It is not a second source of truth: the commands, tools and
variables are defined in `capabilities.json`, `SKILL.md` and the code.

## What this does and does not prove

| Level | What it is | Scenarios here |
|-------|------------|----------------|
| Static analysis | Parsing code or manifests, nothing runs | E15, E16, part of E11 |
| Unit test | One function, mocked inputs | E05, E06, E08, E13 |
| Mocked integration | CLI, MCP tool or web route with the network patched, or a loopback server | E03, E04, E07, E09, E10, E11, E12, E14 |
| Agent interaction | A real agent reads `SKILL.md` and acts | E01, E02 (manual, not automated) |
| Real end-to-end | A live public site, a real install | optional, see E01 and E03 |

A passing mocked suite shows the code paths behave as designed. It is **not** a live assessment of how the tool
performs on real sites, and the GEO score is a technical-readiness score, not a validated predictor of citations.

## Common setup and rules

```bash
git clone https://github.com/Auriti-Labs/geo-optimizer-skill && cd geo-optimizer-skill
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,web,mcp]"
```

- **Network:** none for every automated scenario. Tests patch the transport or use a loopback server on `127.0.0.1`
  inside the test process. SSRF protection is never relaxed for fixtures.
- **Credentials:** none needed. No provider is called; keys are absent or fake.
- **Filesystem:** tests write under pytest's `tmp_path`. The only exception is the local tracking/cache directories
  (`~/.geo-optimizer`, `~/.geo-cache`) that some CLI paths touch; set `HOME` to a temp directory to keep a clean run.
- **Cleanup:** none beyond deleting the temporary `HOME` and the virtual environment.
- **Pass/fail:** the named tests pass (exit code 0). A skipped test counts as not run, not as passed.

Run everything below at once with:

```bash
python -m pytest tests/ -q
```

## Scenarios

### E01 Clean install and executable preflight
- **Objective:** the preflight in `SKILL.md` detects a working install and its version.
- **Setup/command:** fresh venv, `pip install geo-optimizer-skill`, `geo --version`.
- **Expected:** prints a version at least `min_version` in `capabilities.json`.
- **Automated:** `tests/test_capabilities_manifest.py::test_skill_has_preflight_and_safety_rules` only checks that the
  preflight text and `min_version` agree. The install itself is a manual step (network to PyPI).
- **Limitations:** needs PyPI access; not run in CI.

### E02 Missing executable and unsupported version
- **Objective:** an agent stops when `geo` is absent or older than `min_version`.
- **Command:** in a venv without the package, ask an agent to follow the preflight.
- **Expected:** the agent reports the missing or old install and does not continue.
- **Automated:** none. This is agent behaviour, not code. The wording lives in `SKILL.md` "Preflight".
- **Limitations:** results depend on the agent; record transcript and agent version.

### E03 Successful audit of a deterministic fixture
- **Command:** `python -m pytest tests/test_cli.py tests/test_core.py -q`
- **Expected:** exit 0; the audit runs against mocked responses and returns a result.
- **Network:** none (mocked fetch). Optional live check: `geo audit --url https://example.com --no-plugins`
  against a site you own.
- **Limitations:** fixtures are small and synthetic.

### E04 Predictable output and JSON structure
- **Command:** `python -m pytest tests/test_audit_contract.py tests/test_conformance.py -q`
- **Expected:** result dataclasses have the required fields; the shared Python/JS conformance cases agree.
- **Filesystem:** reads `tests/fixtures/` and `conformance/`; writes nothing.

### E05 Score range and breakdown invariants
- **Command:** `python -m pytest tests/test_score_version_surfaces.py tests/test_rubric_calibration.py -q`
- **Expected:** scores stay in 0-100, category maxima follow the rubric of the requested `score_version`.
- **Limitations:** calibration fixtures are recorded data, not a claim that the score predicts citations.

### E06 SSRF rejection of private and internal destinations
- **Command:** `python -m pytest tests/test_ssrf_hardening.py tests/test_fetcher_hostile_local.py -q`
- **Expected:** loopback, private, link-local and IPv6-embedded-IPv4 forms are refused; the connection uses the
  validated address.
- **Network:** loopback only, inside the test. **Limitation:** DNS is mocked.

### E07 Redirect target revalidation
- **Command:** `python -m pytest tests/test_ssrf_hardening.py::TestRedirectSsrfProtection tests/test_fetcher_hostile_local.py -q`
- **Expected:** a redirect to a private address is refused and never requested; a public redirect is accepted.

### E08 Prompt-injection content treated as data
- **Command:** `python -m pytest tests/test_prompt_injection.py -q`
- **Expected:** hidden text, invisible Unicode and instruction-like phrases are flagged; nothing is executed.
- **Limitations:** detection is pattern based. It flags content, it does not remove it (see `SKILL.md` rule 1).

### E09 `geo fix` preview writes nothing
- **Command:** `python -m pytest tests/test_evaluation_scenarios.py::test_e09_fix_preview_writes_nothing -q`
- **Expected:** after `geo fix` without `--apply`, the working directory is empty.

### E10 Authorised writes stay in the requested location
- **Command:** `python -m pytest tests/test_evaluation_scenarios.py::test_e10_fix_apply_writes_only_inside_the_requested_directory -q`
- **Expected:** with `--apply --output-dir X`, every file is under `X`; the working directory is untouched.
- **Limitations:** checks the file names the fixer generates today, not arbitrary future names.

### E11 Plugins off by default on server entry points
- **Command:** `python -m pytest tests/test_server_plugins_opt_in.py tests/test_capabilities_manifest.py -q`
- **Expected:** MCP tools and geo-web pass `load_plugins=False` unless `GEO_ENABLE_PLUGINS=1`; an AST check proves
  every audit call in `mcp/` and `web/` decides it explicitly. CLI and Python API still load plugins by default.

### E12 Explicit opt-in and disable precedence
- **Command:** `python -m pytest tests/test_evaluation_scenarios.py::test_e12_no_plugins_wins_over_the_server_opt_in tests/test_no_plugins.py -q`
- **Expected:** `GEO_ENABLE_PLUGINS=1` enables the server opt-in, `GEO_NO_PLUGINS=1` still prevents loading.
- **Limitations:** uses a fake entry point; no third-party plugin is ever executed.

### E13 Missing provider credentials handled safely
- **Command:** `python -m pytest tests/test_llm_client.py -q`
- **Expected:** with no provider or key the client returns a clean "not configured" result, no exception, no request.

### E14 Provider requests mocked, no paid calls
- **Command:** `python -m pytest tests/test_llm_client.py tests/test_citations.py -q`
- **Expected:** provider SDKs and HTTP are patched; a MiniMax base URL that is not https is refused.
- **Limitations:** real provider behaviour, pricing and rate limits are not exercised.

### E15 Manifest matches the registered entry points
- **Command:** `python -m pytest tests/test_capabilities_manifest.py -q`
- **Expected:** manifest commands equal `cli.commands`, manifest tools equal the `@mcp.tool` functions,
  executables equal `[project.scripts]`.
- **Limitations:** the executables check needs `tomllib` (Python 3.11+) and is skipped on 3.10; a skip is not a pass.

### E16 Reference files available to a distributed skill
- **Command:** `python -m pytest tests/test_capabilities_manifest.py::test_skill_reference_links_point_at_existing_files tests/test_capabilities_manifest.py::test_plugin_copy_of_the_skill_is_identical_to_the_root_skill -q`
- **Expected:** every `references/` link in `SKILL.md` points at a file in the repository; the plugin copy of
  `SKILL.md` equals the root file.
- **Limitations:** the `references/` directory is not packaged in the wheel; the links are GitHub URLs, so a
  reader needs network access to follow them. This is stated, not hidden.
