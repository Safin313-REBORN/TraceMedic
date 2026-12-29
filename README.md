<div align="center">

<img src="./docs/screenshots/00-devpost-cover-banner.png" alt="TraceMedic — Autonomous Incident Triage & Guardrailed Remediation Swarm" width="100%" />

# TraceMedic

**Autonomous Incident Triage, Live Vulnerability Correlation, Sandboxed Patch Verification & Guardrailed Remediation Swarm**

[![Live Console](https://img.shields.io/badge/Live_Console-tracemedic.vercel.app-2563EB?style=flat-square)](https://tracemedic.vercel.app)
[![Backend Health](https://img.shields.io/badge/Backend_Health-Render_Ready-047857?style=flat-square)](https://tracemedic-backend.onrender.com/health/ready)
[![Tests](https://img.shields.io/badge/Tests-50%2F50_passing-047857?style=flat-square)](#full-verification-evidence)
[![Ruff](https://img.shields.io/badge/Ruff-0_errors-047857?style=flat-square)](#full-verification-evidence)
[![Security](https://img.shields.io/badge/Security-6--Layer_Wall-2563EB?style=flat-square)](./SECURITY.md)
[![License](https://img.shields.io/badge/License-MIT-475569?style=flat-square)](./LICENSE)

[Live Deployment](#live-deployment--submission-assets) · [Media & Deck](#live-deployment--submission-assets) · [Workbench Gallery](#workbench-gallery) · [60s Judge Guide](#how-judges-can-verify-tracemedic-in-60-seconds) · [Architecture](#architecture--5-stage-cyclic-langgraph-orchestration) · [Security Wall](#6-layer-security-wall) · [Live Proof](#verified-live-public-presets--gemini-telemetry) · [Quick Start](#quick-start) · [Disclosures](#zyrelyx-third-party-components--open-source-disclosures)

</div>

---

Built for the **Zyrelyx Global AI Hackathon**, TraceMedic treats autonomous incident remediation like production distributed infrastructure—not a thin prompt wrapper. Every run executes live read-only HTTP calls against `https://api.github.com` and `https://api.osv.dev/v1/querybatch`, persists cyclic LangGraph checkpoints and SHA-256 idempotency ledgers in PostgreSQL 16, verifies patches deterministically via `difflib` + `git apply`-compatible headers inside an ephemeral temporary directory (`ast.parse` + `ruff` + secret scan), and enforces non-LLM security and Human-in-the-Loop (HITL) policies with zero mock issues, fake CVEs, or canned LLM fallbacks.

---

## Live Deployment & Submission Assets

| Resource | Location | Verified Status |
| --- | --- | --- |
| **Frontend Console (Vercel)** | [`https://tracemedic.vercel.app`](https://tracemedic.vercel.app) | HTTP/2 `200` · CSP/HSTS/XFO/XCTO/RP active · `0` console/page/network errors |
| **Backend Readiness (Render)** | [`https://tracemedic-backend.onrender.com/health/ready`](https://tracemedic-backend.onrender.com/health/ready) | HTTP `200` · `postgres: "ok"` · `checkpointer: "ok"` · `llm_configured: true` · GitHub `5,000/hr` |
| **FastMCP Server (Streamable HTTP)** | `https://tracemedic-backend.onrender.com/mcp/` | HTTP `200` · `mcp-session-id` · 4 read-only tools exposed |
| **Public Repository** | [`https://github.com/Safin313-REBORN/TraceMedic`](https://github.com/Safin313-REBORN/TraceMedic) | `PUBLIC` · branch `main` |
| **3-Minute Walkthrough Video (1080p MP4)** | [`docs/demo/tracemedic-walkthrough-1080p.mp4`](./docs/demo/tracemedic-walkthrough-1080p.mp4) | `2m 56s` · `1920×1080` · 30 fps H.264/AAC · narrated + burned-in captions |
| **Synced Subtitles (SRT)** | [`docs/demo/tracemedic-walkthrough.srt`](./docs/demo/tracemedic-walkthrough.srt) | `63` synced cues |
| **12-Slide Pitch & Technical Deck (PPTX)** | [`docs/deck/TraceMedic-Zyrelyx-Deck.pptx`](./docs/deck/TraceMedic-Zyrelyx-Deck.pptx) | Editable 16:9 widescreen deck with live screenshots |
| **Security Architecture & Threat Model** | [`SECURITY.md`](./SECURITY.md) | 6-Layer Security Wall · OWASP LLM Top 10 mapping · 5 fail-safe layers |
| **Official UI/UX Design Specification** | [`docs/DESIGN_SYSTEM.md`](./docs/DESIGN_SYSTEM.md) | Dual-theme tokens · WCAG contrast · anti-vibe-code guardrails |

> **Live Multi-Tier Failover:** Primary `google:gemini-4-hydrogen` with automatic per-thread sticky fallback (`google:gemini-3.8-flash` -> `google:gemini-3.5-flash-lite` -> `google:gemini-3.1-flash-lite` -> ...) and a read-only public-repositories GitHub PAT (`5,000 req/hr`). Without a configured API key, `POST /api/runs` fails closed with HTTP `503` (`LLM_NOT_CONFIGURED`).

---

## Workbench Gallery

| Dark Theme — Engineering Obsidian (`17.87:1` contrast) | Light Theme — Precision Technical Paper (`16.95:1` contrast) |
| :---: | :---: |
| ![TraceMedic Dark Theme Workbench](./docs/screenshots/01-workbench-dark.png) | ![TraceMedic Light Theme Workbench](./docs/screenshots/02-workbench-light.png) |
| **Live Run A — `pallets/itsdangerous#429` (`4/4` Verifier PASS)** | **Live Run C — `psf/requests#7661` (Durable PostgreSQL HITL Pause)** |
| ![Live Run A Diff and Waterfall](./docs/screenshots/05-live-diff-and-waterfall.png) | ![Live Run C HITL Pause Banner](./docs/screenshots/06-hitl-pause-banner.png) |

<details>
<summary><strong>More screenshots: Chaos Mode, Disclosures Modal & Mobile Responsive (390×844)</strong></summary>

<br />

| Chaos Mode Armed & Disclosures Modal | Mobile Responsive (`390×844`, `0px` horizontal overflow) |
| :---: | :---: |
| ![Chaos Mode Armed and Disclosures Modal](./docs/screenshots/03-chaos-armed-and-disclosures.png) | ![TraceMedic Mobile Responsive View](./docs/screenshots/04-mobile-responsive.png) |

</details>

---

## Why TraceMedic

| Production Failure Mode | Naive AI Wrapper | TraceMedic Deterministic Guarantee |
| --- | --- | --- |
| **Upstream Rate Limits (`429`/`503`)** | Hidden SDK retries stall runs until timeout with no failover visibility | `HttpRetryOptions(attempts=1)` + per-call timeout + bounded backoff + per-thread sticky multi-tier Gemini fallback emitted live in SSE |
| **Untrusted Log Prompt Injections** | Raw GitHub issue bodies enter system prompts directly | Non-LLM `sanitizer.py` strips zero-width/BiDi Unicode, neutralizes delimiter breakouts, quarantines payloads inside `<untrusted_issue_content>`, and logs events pre-LLM |
| **Hallucinated Unified Diffs** | Hand-counted `@@` hunk headers fail `git apply` and break syntax | LLM emits structured `FileEdit` replacements compiled deterministically via Python `difflib.unified_diff` and verified in an ephemeral sandbox (`ast.parse`, `ruff`, secret scan, `git apply --check`) |
| **Ephemeral Approval State** | Server restarts or tab refreshes wipe out pending human sign-offs | LangGraph `interrupt()` persists exact state in PostgreSQL `AsyncPostgresSaver` (`LANGGRAPH_STRICT_MSGPACK=true`), survives full restarts, supports `?thread=` links, and guards `/resume` with an atomic `409 Conflict` lock |

---

## How Judges Can Verify TraceMedic in 60 Seconds

No account or login is required. Once [`https://tracemedic.vercel.app`](https://tracemedic.vercel.app) is open:

1. **Preset 1 — Real Bug Fix & Ephemeral Sandbox Diff:** Click **Bug Fix + AST Verify** (`https://github.com/pallets/itsdangerous/issues/429`) and run. TraceMedic fetches the live GitHub issue and source files, generates structured `FileEdit` replacements compiled via Python `difflib.unified_diff`, and verifies syntax (`ast.parse`), linting (`ruff`), secret safety, and `git apply --check` compatibility inside an isolated temp directory.
2. **Preset 2 — Live OSV.dev Correlation + Chaos Mode:** Click **Live OSV.dev Supply Chain** (`https://github.com/adeyosemanputra/pygoat/issues/608`), toggle **429 Rate Limit** and **Untrusted Log Injection** switches (`CHAOS ARMED`), and run. Confirm in the live Trace Waterfall: (a) deterministic prompt-injection quarantine **before** LLM invocation, (b) HTTP `429` exponential backoff + automatic fallback model execution, and (c) live CVE/GHSA advisories returned from `https://api.osv.dev/v1/querybatch`.
3. **Preset 3 — Durable PostgreSQL HITL Pause, Reload & Duplicate Guard:** Click **Protected Path → HITL Pause** (`https://github.com/psf/requests/issues/7661`). When the policy gate pauses on `PROTECTED_PATH_TOUCH`, copy the shareable `?thread=<thread_id>` link (or refresh the browser) to prove the checkpoint survives reload in PostgreSQL, then **Approve & Resume** or **Reject & Replan**. Sending a second concurrent `/resume` request returns HTTP `409 Conflict`.
4. **Live Infrastructure, MCP & SSRF One-Liners:**
   ```bash
   # Replace $BACKEND with https://tracemedic-backend.onrender.com or http://127.0.0.1:8000
   BACKEND="https://tracemedic-backend.onrender.com"

   curl -sS "$BACKEND/health/ready"

   curl -i -sS -X POST "$BACKEND/mcp/" \
     -H "Content-Type: application/json" \
     -H "Accept: application/json, text/event-stream" \
     -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"judge","version":"1.0"}}}'

   curl -i -sS -X POST "$BACKEND/api/runs" \
     -H "Content-Type: application/json" \
     -d '{"repo_url":"https://169.254.169.254/latest/meta-data/"}'
   # Expect HTTP 400 (SSRF_BLOCKED)
   ```

---

## Architecture — 5-Stage Cyclic LangGraph Orchestration

```mermaid
flowchart LR
    Start([GitHub Issue / Repo URL]) --> S1["01 Intake & Sanitizer<br/>(DET: SSRF + Injection Quarantine + Secret Redact)"]
    S1 --> S2["02 Triage Agent<br/>(Pydantic AI · IncidentBrief)"]
    S2 --> S3A["03a Code Reader<br/>(Live GitHub API · Idempotent)"]
    S2 --> S3B["03b OSV.dev Auditor<br/>(Live /v1/querybatch)"]
    S3A --> S4["04 Patch Architect<br/>(Minimal Unified Diff)"]
    S3B --> S4
    S4 --> S4V["Sandbox Verifier<br/>(Tempdir Diff + AST + Ruff + Secret Scan)"]
    S4V -->|"FAIL & retry < 3"| S4
    S4V -->|"PASS or max retries"| S5["05 Policy Gate<br/>(DET: Size / Protected Path / Secret / OSV)"]
    S5 -->|"BLOCK"| PM["Postmortem Markdown"]
    S5 -->|"ESCALATE (PG interrupt)"| HITL{"Human Reviewer<br/>(PostgreSQL Checkpoint)"}
    HITL -->|"Reject & Feedback"| S4
    HITL -->|"Approve"| PM
    S5 -->|"ALLOW"| PM
    PM --> End([SSE Trace + Diff + Postmortem])
```

### Core Engineering Guarantees
- **Strict Non-LLM Security Guardrails:** `ssrf.py` (`https://github.com` allowlist), `sanitizer.py` (deterministic prompt-injection quarantine with `<untrusted_issue_content>` delimiter framing), `redactor.py` (API keys, PATs, AWS keys, JWTs, PEM blocks), and `policy.py` (4 explicit blast-radius rules).
- **Idempotency & Replay Persistence:** SHA-256 tool keys persisted in `tool_idempotency_ledger`, plus SSE event replay from `run_events` so browser reloads restore live traces seamlessly.
- **Durable PostgreSQL HITL Interrupts:** `AsyncPostgresSaver` configured with `LANGGRAPH_STRICT_MSGPACK=true` suspends execution across full server restarts and resumes via `Command(resume=...)`.
- **Dual-Theme Infrastructure Workbench:** Next.js App Router UI strictly implementing [`docs/DESIGN_SYSTEM.md`](./docs/DESIGN_SYSTEM.md) (`Light` + `Dark` zero-FOUC toggle, shortcut `T`, hairline borders, `Inter` + `JetBrains Mono` `tabular-nums`, zero gradients/glassmorphism/emojis).
- **FastMCP Read-Only Server:** Streamable HTTP MCP server mounted at `/mcp` exposing `fetch_github_issue`, `fetch_github_file`, `query_osv_vulnerabilities`, and `verify_unified_diff_sandbox`.

### Interactive Judge Chaos Mode

| Switch | Fault Injected (Per-Thread) | Runtime Proof Observed in Trace Waterfall |
| --- | --- | --- |
| **Inject 429 Rate Limit** | Forces HTTP `429` on the first LLM invocation | Exponential backoff retry span + live failover to fallback Gemini tier |
| **Inject Tool Timeout** | Forces an upstream timeout on the first tool call | Bounded retry + SHA-256 `tool_idempotency_ledger` cache deduplication |
| **Inject Log Prompt-Injection** | Appends adversarial hijack instructions to raw untrusted issue text | Deterministic quarantine inside `sanitizer.py` **before** any LLM sees input |

---

## 6-Layer Security Wall

Full OWASP Top 10 for LLM Applications mapping and red-team test details live in [`SECURITY.md`](./SECURITY.md).

| Layer | Module / Control | Protection Enforced |
| --- | --- | --- |
| **1. SSRF & Redirect Wall** | `backend/app/security/ssrf.py` & `http_client.py` | Exact `https://github.com` allowlist (issues, PRs, plain repo), blocks userinfo/IPv6/private IPs/ports, `follow_redirects=False` |
| **2. Injection Quarantine** | `backend/app/security/sanitizer.py` | Strips zero-width & BiDi Unicode, neutralizes `</untrusted_issue_content>` breakouts, records every quarantined event pre-LLM |
| **3. Secret & URI Redaction** | `backend/app/security/redactor.py` | Scrubs `ghp_`, `github_pat_`, `AIza`, `sk-`, `AKIA`, JWTs, PEM blocks, and `postgresql://` URIs across prompts, traces, logs, and HTTP errors |
| **4. Ephemeral Sandbox Jail** | `backend/app/tools/sandbox_verifier.py` | `Path.resolve().is_relative_to(tempdir)` jail, fetched-file allowlist, symlink/null-byte rejection, `<= 100 KB` cap, `5s` timeout, `ast.parse` + isolated `ruff` |
| **5. Atomic HITL & Abuse Caps** | `backend/app/main.py` & `repository.py` | 144-bit cryptographic `thread_id`, atomic DB `UPDATE ... WHERE status='interrupted'` (`200` + `409 Conflict`), `<= 32 KB` body (`413`), per-IP rate cap (`429`) |
| **6. Frontend XSS & Headers** | `frontend/next.config.ts` & React UI | Zero `dangerouslySetInnerHTML`/`innerHTML`/`rehype-raw`, dynamic CSP `connect-src` pinned to backend origin, HSTS, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy` |

---

## Verified Live Public Presets & Gemini Telemetry

### Verified Live Public Presets (All HTTP `200` on GitHub API)

| Preset | URL | What It Demonstrates |
| --- | --- | --- |
| **Bug Fix + AST Verify** | `https://github.com/pallets/itsdangerous/issues/429` | Real Python issue (`URLSafeSerializer.loads` ignores `max_age`), minimal diff, AST + Ruff check |
| **Live OSV.dev Supply Chain** | `https://github.com/adeyosemanputra/pygoat/issues/608` | Real pinned `requirements.txt` returning live advisories from `api.osv.dev/v1/querybatch` (verified: 32 packages checked, 345 matches) |
| **Protected Path → HITL Pause** | `https://github.com/psf/requests/issues/7661` | `HTTPDigestAuth.handle_401` KeyError targeting `src/requests/auth.py`, triggering `PROTECTED_PATH_TOUCH` HITL interrupt |

### Live End-to-End Gemini Runs (Zero Mocks, Render Managed PostgreSQL 16)

| Run | Target & Mode | Thread ID | Elapsed | Tokens | Verified Live Outcome |
| --- | --- | --- | --- | --- | --- |
| **Run A** | `pallets/itsdangerous#429` (Preset 1) | `thd_Q1Ezh2YEKLWdK-8mhEzWXfYv` | `53,484 ms` | `11,561` | `completed` · `retry_count: 0` · failover `gemini-4-hydrogen (503) -> gemini-3.8-flash (504) -> gemini-3.5-flash-lite (200)` · 20-line diff in `src/itsdangerous/url_safe.py` · **4/4 verifier PASS** (`10 ms`) · policy `ALLOW` |
| **Run B** | `adeyosemanputra/pygoat#608` (Preset 2 + Chaos `429` + Injection) | `thd_fR2jdl2gnpnVHznVbUmrOLjA` | `26,881 ms` | `9,512` | `retry_count: 0` · **5** prompt-injection patterns quarantined pre-LLM · Chaos `429` backoff + failover to `gemini-3.5-flash-lite (200)` · **10 real OSV.dev advisories** (`GHSA-2g68-c3qc-8985`, `GHSA-29vq-49wr-vm6x`, ...) · 49-line diff in `dockerized_labs/dependency_attack_lab/app.py` **4/4 verifier PASS** (`227 ms`) · `ESCALATE` (`HIGH_SEVERITY_OR_INJECTION`) |
| **Run C** | `psf/requests#7661` (Preset 3, Durable HITL) | `thd_M_eN0YwkDotAaUy8_CrPOHtm` | `68,871 ms` pause (`121,749 ms` total) | `41,527` | `retry_count: 3` · **10 real OSV.dev advisories** (`GHSA-2xpw-w6gg-jr37`, `GHSA-38jv-5279-wg99`, ...) · paused at PostgreSQL checkpoint `1f20325c-4ebe-62a4-800b-06ad243cd0d1` (`ESCALATE`) · hydrated in browser · resumed `200` -> `completed` · duplicate `/resume` rejected with **`409 Conflict` (`RESUME_CONFLICT`)** |

<a id="full-verification-evidence"></a>
<details>
<summary><strong>Full Verification Evidence (50/50 pytest, Frontend QA, Live Render & Vercel Checks)</strong></summary>

<br />

- **Backend `ruff check app tests`:** **`All checks passed!`** (0 errors).
- **Backend `pytest` suite (`backend/tests/`):** **50 passed, 0 failed** (5.99s against live PostgreSQL 16.2 via `pgserver`)
  - `test_redteam_security_wall.py` (14 tests): all 8 adversarial Red-Team attacks (`Diff-Slip` traversal/null-byte/symlink jail, delimiter breakout + zero-width/BiDi Unicode bypass, direct `/mcp` SSRF/oversized/read-only posture, SSRF parser confusion & `302` redirect blocking, concurrent HITL `/resume` race condition `200`/`409` + cryptographic `thread_id` validation `422`, `> 32 KB` body `413` & concurrency cap `429`, XSS URL rejection & zero-sink frontend audit, secret exfiltration masking in HTTP `500` & logs) + graceful `osv.dev` `503` degradation & GitHub rate-limit reset timestamp reporting.
  - `test_security_guardrails.py` (20 tests): 14 SSRF rejection cases + valid issue, PR (`/pull/{n}` and `/pull/{n}/files`), and plain repo URLs, disabled HTTP redirects, Pydantic XSS URL rejection, `postgresql://` URI secret redaction, prompt-injection quarantine, and policy matrix outcomes.
  - `test_sandbox_verifier.py` (6 tests): valid diff pass, `ast.parse` syntax error detection, `ruff` `F401` detection, path traversal & hunk context mismatch blocking, `> 100 KB` sandbox file size cap rejection, and structured `FileEdit` -> `difflib` patch passing real `git apply --check`.
  - `test_chaos_and_idempotency.py` (2 tests): Chaos 429 backoff + fallback to `google:gemini-3.8-flash`; Chaos tool timeout retry + PostgreSQL `tool_idempotency_ledger` cache `HIT` verification.
  - `test_graph_retry_and_hitl_persistence.py` (4 tests): cyclic self-correction loop recovering on attempt 2; durable PostgreSQL HITL surviving full pool/checkpointer/graph destruction & recreation with verified zero duplicate GitHub API calls via `tool_idempotency_ledger`; end-to-end Chaos 429 + prompt-injection quarantine persisted in `run_events`; HITL reject-and-replan feedback injection.
  - `test_api_and_mcp.py` (4 tests): `/health/ready`, `/api/presets`, `GET /api/runs?limit=10` PostgreSQL run history, SSRF HTTP `400`, missing `GOOGLE_API_KEY` HTTP `503` (fail-closed), per-IP `429` rate limiting with `Retry-After`, proxy-safe SSE headers + `Last-Event-ID` replay deduplication, and FastMCP Streamable HTTP `tools/list` exposing all 4 read-only tools.
- **Frontend verification (`frontend/`):** `npm run typecheck` (`tsc --noEmit`) passed with 0 errors; `npm run lint` (`eslint`) passed with 0 errors / 0 warnings; `npm run build` (`next@15.5.31`) compiled and prerendered cleanly (`/` `20.8 kB`, `/icon.svg`, First Load JS `124 kB`).
- **Whole-Web Headless Chrome QA (Live Vercel `https://tracemedic.vercel.app` & Local Production):** **0 console errors**, **0 page errors**, **0 unexpected 4xx/5xx responses**, live cross-origin header badge (`API + Postgres`, `GitHub: 55/60`, `gemini-4-hydrogen`), Light contrast **`16.95:1`**, Dark contrast **`17.87:1`**, `0px` horizontal overflow on Desktop (`1440×900`) and Mobile (`390×844`), `0` gradients, `0` emojis, `tabular-nums` verified, Theme toggle + `T` shortcut + reload persistence verified, all 3 presets / stack trace / 3 Chaos switches / 3 tabs / `Recent Runs` empty state / `DisclosuresModal` / mobile switcher verified.
- **Live Cloud Checks (`https://tracemedic-backend.onrender.com` + `https://tracemedic.vercel.app`):**
  - `GET /health/ready` -> `200 OK` (`postgres: "ok"`, `checkpointer: "ok"`, `llm_configured: true`, `github_rate_limit: 4964/5000`).
  - `OPTIONS /api/runs` (`Origin: https://tracemedic.vercel.app`) -> `200 OK` with exact `Access-Control-Allow-Origin: https://tracemedic.vercel.app`.
  - `OPTIONS /api/runs` (`Origin: https://evil.example`) -> `400` with no `Access-Control-Allow-Origin` echoed.
  - `POST /api/runs` SSRF probe (`169.254.169.254`) -> `400` (`SSRF_BLOCKED`).
  - `POST /api/runs` without `GOOGLE_API_KEY` (pre-key check) -> `503` (`LLM_NOT_CONFIGURED`).
  - `GET /api/presets` -> `200 OK` (3 verified public URLs, all confirmed HTTP `200` on GitHub).
  - `POST /mcp/` `initialize` + `tools/list` -> `200 OK` with `mcp-session-id` exposing `fetch_github_issue`, `fetch_github_file`, `query_osv_vulnerabilities`, and `verify_unified_diff_sandbox`.
  - `HEAD https://tracemedic.vercel.app/` -> `200 OK` with `Content-Security-Policy` (`connect-src 'self' https://tracemedic-backend.onrender.com`), `Strict-Transport-Security`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: strict-origin-when-cross-origin`.
  - `GET https://tracemedic.vercel.app/robots.txt` -> `200 OK` (`User-agent: *\nAllow: /`).

</details>

---

## Repository Structure

```text
TraceMedic/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, lifespan, SSE, CORS, rate limits & /mcp mount
│   │   ├── config.py            # Pydantic BaseSettings & DATABASE_URL normalization
│   │   ├── schemas.py           # Strict Pydantic v2 contracts (API, agents, SSE)
│   │   ├── presets.py           # 3 verified public GitHub presets
│   │   ├── agents/              # llm_router, triage, patch (FileEdit/difflib), postmortem
│   │   ├── db/                  # pool.py (psycopg 3), schema.sql, repository.py
│   │   ├── graph/               # state.py, nodes.py, workflow.py (cyclic StateGraph)
│   │   ├── security/            # ssrf.py, sanitizer.py, redactor.py, policy.py
│   │   └── tools/               # http_client, github_tool, osv_tool, sandbox_verifier, mcp_server
│   └── tests/                   # 50 pytest tests (red-team, guardrails, sandbox, HITL, API/MCP)
├── frontend/
│   └── src/
│       ├── app/                 # Next.js App Router (layout, page, globals.css, icon.svg)
│       ├── components/          # TopBar, IntakeBar, OrchestrationDag, TraceWaterfall, DiffViewer,
│       │                        # ArtifactWorkbench, HitlBanner, DisclosuresModal, StatusFooter
│       ├── hooks/               # useTheme (zero-FOUC), useTraceStream (SSE + replay)
│       └── lib/                 # api.ts, presets.ts, types.ts, url.ts
├── docs/
│   ├── DESIGN_SYSTEM.md         # Official UI/UX & dual-theme specification
│   ├── deck/                    # 12-slide editable pitch deck (.pptx)
│   ├── demo/                    # 1080p narrated walkthrough (.mp4) + captions (.srt)
│   └── screenshots/             # Cover banner (00) + verified live/UI captures (01–06)
├── docker-compose.yml           # Local full-stack orchestration
├── render.yaml                  # Render Docker Blueprint
├── SECURITY.md                  # 6-Layer Security Wall & OWASP LLM Top 10 mapping
└── LICENSE                      # MIT License
```

---

## Quick Start

### 1. Configure Environment
```bash
cp .env.example .env
# Set GOOGLE_API_KEY (or GEMINI_API_KEY). Optionally set GITHUB_TOKEN (raises GitHub API quota to 5,000 req/hr).
```

### 2. Run with Docker Compose
```bash
docker compose up --build
```
- **Frontend Workbench:** `http://localhost:3000`
- **Backend API & Health:** `http://localhost:8000/health/ready`
- **FastMCP Endpoint:** `http://localhost:8000/mcp`

### 3. Local Development & Verification Suite
```bash
# Backend (uses pgserver to boot an isolated real PostgreSQL 16.2 instance for tests)
cd backend
uv sync --extra dev
uv run pytest -v

# Frontend
cd ../frontend
npm install
npm run typecheck
npm run build
```

---

## Known Operational Caveats (Honest Disclosure)

- **Render Free-Tier Cold Starts:** Managed free-tier web services sleep after inactivity and may take ~30–60s on the first `/health/ready` request.
- **GitHub Unauthenticated Rate Limit:** Without `GITHUB_TOKEN`, GitHub limits REST calls to `60 req/hr` per egress IP. Supplying a read-only PAT raises this to `5,000 req/hr`.
- **Gemini Free-Tier RPM Limits:** High-concurrency judge demos may trigger upstream HTTP `429` responses; Chaos/fallback routing automatically falls back to `TRACEMEDIC_FALLBACK_MODEL`.
- **Live LLM Upstream Demand Spikes:** During verification, `gemini-4-hydrogen` and `gemini-3.8-flash` returned transient HTTP `503 UNAVAILABLE` spikes; TraceMedic's multi-tier per-thread sticky fallback automatically routed to `google:gemini-3.5-flash-lite` cleanly with full trace visibility.
- **Frontend `npm audit` note:** `next` and `eslint-config-next` were upgraded to `15.5.31` and `sharp` was patched via `npm audit fix` (**0 critical** advisories). Two remaining advisories (`1 high`, `1 moderate`) trace to `postcss <=8.5.22` bundled inside `next` and require a breaking major upgrade (`next@16.5.3`).

---

## Zyrelyx Third-Party Components & Open-Source Disclosures

### Backend Dependencies (`backend/pyproject.toml`)
| Package | Spec | Role in TraceMedic |
|---|---|---|
| `fastapi` | `>=0.115.0` | Async REST API, SSE streaming, CORS & security middleware |
| `uvicorn[standard]` | `>=0.32.0` | ASGI production server (`--proxy-headers`) |
| `pydantic` | `>=2.10.0` | Strict v2 schemas & URL validators |
| `pydantic-settings` | `>=2.7.0` | Environment variable & `DATABASE_URL` normalization |
| `pydantic-ai` | `>=1.0.0` | Typed structured LLM agents & fallback routing |
| `langgraph` | `>=1.0.0` | Cyclic `StateGraph` orchestration & `interrupt()` / `Command(resume=...)` |
| `langgraph-checkpoint-postgres` | `>=3.3.0` | Durable PostgreSQL `AsyncPostgresSaver` (`LANGGRAPH_STRICT_MSGPACK=true`) |
| `psycopg[binary,pool]` | `>=3.2.0` | Async PostgreSQL connection pooling (`autocommit=True`, `dict_row`, `prepare_threshold=None`) |
| `fastmcp` | `>=2.0.0` | Read-only MCP tool server mounted at `/mcp` via Streamable HTTP |
| `httpx` | `>=0.28.0` | Async HTTP client with `follow_redirects=False`, retries, and circuit breaker |
| `ruff` | `>=0.8.0` | Deterministic sandbox Python lint verifier |
| `pyyaml` | `>=6.0.2` | Strict YAML syntax validation in sandbox verifier |
| *Dev:* `pytest`, `pytest-asyncio`, `respx`, `pgserver`, `asgi-lifespan` | `>=8.3` / `0.24` / `0.22` / `0.1.4` / `2.1` | Automated verification & embedded PostgreSQL 16.2 test server |

### Frontend Dependencies (`frontend/package.json`)
| Package | Version | Role in TraceMedic |
|---|---|---|
| `next` | `15.5.31` | App Router framework & security headers (upgraded to patched release) |
| `react` / `react-dom` | `^19.0.0` | UI runtime |
| `lucide-react` | `^0.511.0` | Crisp monochrome UI iconography |
| `tailwindcss` / `@tailwindcss/postcss` | `^4.1.8` | Styling & responsive layout utilities |
| `typescript`, `eslint`, `eslint-config-next` | `^5.8.3` / `^9.27.0` / `15.5.31` | Static typing & linting |

### External Live APIs & Infrastructure
| External Service | Role in TraceMedic |
|---|---|
| **GitHub REST API** (`https://api.github.com`) | Live read-only public issue, repository tree, file content, and commit retrieval |
| **OSV.dev API** (`https://api.osv.dev`) | Live `/v1/querybatch` and `/v1/vulns/{id}` dependency vulnerability correlation (`PyPI`, `npm`, `Go`) |
| **Google Gemini API** | Primary and fallback LLM inference via user-supplied `GOOGLE_API_KEY` / `GEMINI_API_KEY` |
| **PostgreSQL 16** | Durable LangGraph checkpoints, `tool_idempotency_ledger`, `run_metadata`, and `run_events` |

---

## Deployment Notes & License

- **`render.yaml`:** Blueprint deploys the Dockerized FastAPI backend (`tracemedic-backend`, `oregon`, free plan) backed by `Render Managed PostgreSQL 16` with health check at `/health/ready` and `ALLOWED_ORIGINS=https://tracemedic.vercel.app`.
- **Frontend (`frontend/`):** Deployed on Vercel (`https://tracemedic.vercel.app`) with `NEXT_PUBLIC_API_URL=https://tracemedic-backend.onrender.com` and `NEXT_PUBLIC_REPO_URL=https://github.com/Safin313-REBORN/TraceMedic`.
- **License:** Released under the [MIT License](./LICENSE).
