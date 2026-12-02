# SECURITY.md

Scope: a single-user, local, loopback-only demo application. Threat model = (1) a malicious/buggy upstream feed, (2) a malicious web page open in the same browser trying to reach the local API, (3) untrusted uploads, (4) mistakes that could harm other apps on this Mac. Not in scope: multi-user auth, internet exposure (explicitly **not** configured).

## Controls and where they are tested

| Risk | Control | Test |
|---|---|---|
| Public exposure | API `127.0.0.1:8850`, UI `127.0.0.1:8851`; scripts fail fast if the port is taken; no Tailscale/Serve/proxy changes were made; verified with `lsof` | `tests/test_api.py::test_non_loopback_host_refused`, `scripts/start.sh` |
| DNS-rebinding | `Host` header must be a loopback name, else 403 | same |
| Cross-site request forgery | state-changing requests with a foreign or other-local-app `Origin` are refused (403); no CORS headers are ever sent | `test_cross_origin_state_changing_requests_refused` |
| SSRF / uncontrolled egress | adapters only call a **fixed host allow-list** (`http.ALLOWED_HOSTS`), HTTPS only (plus Ollama on `127.0.0.1:11434`); no user-supplied URL ever reaches the HTTP client; redirects limited to allowed behaviour by host check at request time | `test_ssrf_guard_blocks_unlisted_hosts_and_schemes` (metadata IP, localhost other ports, `file://`, `ftp://`, look-alike host) |
| Runaway providers | per-host minimum interval + concurrency 2, bounded retries with exponential backoff + jitter, honour `Retry-After`, 25 s timeout, 80 MB response cap | `test_retry_with_backoff_then_success`, `test_rate_limited_adsb_reports_429`, `test_oversize_response_rejected` |
| Prompt injection via feed text | model sees sanitized/escaped, length-capped evidence only; **never executes** model output; planner output is schema-validated; narrative output validated (numbers, citations, no URL/HTML) and withheld on failure; unknown template/keys rejected | `test_prompt_injection_in_feed_text_cannot_change_output`, `test_planner_ignores_injected_tool_requests`, `test_planner_rejects_unknown_template`, `test_narrative_validator_*` |
| Arbitrary code / SQL / shell | closed tool allow-list (11 tools) with Pydantic `extra=forbid` models and caps (extent, rows, steps, seconds); all SQL parameterised; column names for updates are whitelisted; DuckDB only reads a fixed Parquet path | `test_tool_allowlist_enforced`, `test_budget_limits_steps` |
| Upload abuse | JPEG/PNG magic bytes, ≤12 MB, ≤60 MP (decompression-bomb limit), full decode, filename never used for paths, random export ids | `test_cv_upload_validation` |
| Path traversal | exports/pack endpoints use `Path(name).name`, allow-listed pack ids and extensions | `test_export_path_traversal_blocked` |
| XSS | React escapes all text; reports escape every value (`html.escape`) and are served with a strict CSP (no external loads); AI text is escaped | `test_report_has_required_sections…`, `test_prompt_injection…` |
| Secrets | none required; optional keys only via environment or `data/runtime/secrets.json` (git-ignored); never returned by any endpoint or written to logs; `.env.example` has no values | `test_secrets_never_in_responses_or_repo`, `git grep` scan clean |
| Disk exhaustion | HTTP cache quota 1 GiB (oldest-first pruning), exports quota 400 MB, execution history pruned to 60 unpinned runs and stored compressed, retained ADS-B capped at 200 k rows | `test_cache_quota_prunes_oldest`, `test_exports_disk_quota_prunes_oldest`, `test_execution_history_is_pruned…` |
| Harm to other apps | dedicated ports 8850/8851; isolated Python venv and `node_modules`; no global installs, no launch agents, no changes to Ollama, Postgres, Tailscale, other repos or the Hub (read-only design inspection); `stop.sh` only stops PIDs it recorded **and** whose cwd is this project | `scripts/stop.sh` |
| Vulnerable dependencies | `npm audit --omit=dev`: 0 vulnerabilities (Next 16.4, MapLibre 6.15, ECharts 6.1 after upgrading from vulnerable versions); `pip-audit` on the exported lock: no known vulnerabilities (2026-10-20) | see `TEST_RESULTS.md` |
| Privacy | no voter-level data, no facial recognition, no image geolocation by guessing, no personal data collection, no telemetry, no analytics | design; `MODEL_INVENTORY.md` |

## Operational notes
* Logs: `logs/*.log` (no secrets, no request bodies). Health: `GET /api/health`, `GET /api/system`, UI → Sources / Health.
* Back up cases/queries: Settings → *Create local backup* (JSON in `data/runtime/backups/`).
* If you ever want remote access, do **not** just expose these ports: the API has no authentication. Ask for a proper design first (explicit authorisation is required by the project rules).
* Responsible-use note: no reconnaissance, scanning, anti-bot evasion or surveillance features were taken from the reference apps (see `REFERENCE_AUDIT.md`).

## Known gaps
* No authentication/authorisation (single user, loopback). Anything running as your macOS user can call the API.
* The Origin check does not protect against non-browser local processes (by design).
* Playwright e2e runs create rows in the real database (cleaned where possible).

## Live Aviation additions
* Provider requests are made only by the backend hub; the browser never contacts adsb.lol/OpenSky and no credentials are involved. New allow-listed host: `raw.githubusercontent.com` (reference CSVs); redirects are still re-checked hop by hop.
* Inputs: ICAO24 must be 6 hex digits; `bbox` range-checked; `client` ids are stripped to `[A-Za-z0-9_-]{1,40}`; analysis windows are 15/30/60; overlay names are `[a-z_]{2,20}`; search text is length-bounded and only used as URL path segments after alphanumeric validation.
* Resource bounds: ≤ 6 active regions, 45 s interest leases, 1.5 M retained observations (time-pruned to the retention setting), responses ≤ ~1 MB; OpenSky anonymous calls are rate-limited; adsb.lol 429 pauses all regions; back-off on failures.
* Runtime-only datasets (`flight_track`, `nws_alerts_live`) are hidden from the plan API and cannot be loaded from a pack.

