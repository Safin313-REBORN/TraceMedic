# TraceMedic

**Autonomous Incident Triage, Live Vulnerability Correlation, Sandboxed Patch Verification & Guardrailed Remediation Swarm**

Built for the **Zyrelyx Global AI Hackathon**. Public repository: [`https://github.com/Safin313-REBORN/TraceMedic`](https://github.com/Safin313-REBORN/TraceMedic). Every incident run executes live read-only HTTP calls against `https://api.github.com` and `https://api.osv.dev/v1/querybatch`, persists workflow checkpoints and idempotency ledgers in PostgreSQL, verifies diffs deterministically via `difflib` + `git apply`-compatible headers inside an ephemeral temporary directory (`ast.parse` + `ruff` + secret scan), and enforces deterministic non-LLM security and Human-in-the-Loop (HITL) policies. Zero mock issues, fake CVEs, or canned LLM fallbacks exist.

See [**`SECURITY.md`**](./SECURITY.md) for the full 6-Layer Security Wall, OWASP Top 10 for LLM Applications mapping, and 5 fail-safe recovery mechanisms.

---

## Live Deployment

| Service | Live URL | Verified Status |
|---|---|---|
| **Frontend Console (Vercel)** | [`https://tracemedic.vercel.app`](https://tracemedic.vercel.app) | HTTP/2 `200` · CSP/HSTS/XFO/XCTO/RP active · `0` console/page/network errors |
| **Backend Readiness (Render)** | [`https://tracemedic-backend.onrender.com/health/ready`](https://tracemedic-backend.onrender.com/health/ready) | HTTP `200` · `postgres: "ok"` · `checkpointer: "ok"` · `llm_configured: true` · GitHub `5,000/hr` |
| **FastMCP Server (Streamable HTTP)** | `https://tracemedic-backend.onrender.com/mcp/` | HTTP `200` · `mcp-session-id` · 4 read-only tools exposed |
| **Public Repository** | [`https://github.com/Safin313-REBORN/TraceMedic`](https://github.com/Safin313-REBORN/TraceMedic) | `PUBLIC` · branch `main` |

> **Live Multi-Tier Failover:** Primary `google:gemini-4-hydrogen` with automatic per-thread sticky fallback (`google:gemini-3.8-flash` → `google:gemini-3.5-flash-lite` → `google:gemini-3.1-flash-lite` → …) and a read-only public-repositories GitHub PAT (`5,000 req/hr`). Without a configured API key, `POST /api/runs` fails closed with HTTP `503` (`LLM_NOT_CONFIGURED`).

---

## How Judges Can Verify TraceMedic in 60 Seconds

No account or login is required. Once the workbench is open:

1. **Preset 1 — Real Bug Fix & Ephemeral Sandbox Diff:** Click **Bug Fix + AST Verify** (`https://github.com/pallets/itsdangerous/issues/429`) and run. TraceMedic fetches the live GitHub issue and source files, generates structured `FileEdit` replacements compiled via Python `difflib.unified_diff`, and verifies syntax (`ast.parse`), linting (`ruff`), secret safety, and `git apply --check` compatibility inside an isolated temp directory.
2. **Preset 2 — Live OSV.dev Correlation + Chaos Mode:** Click **Live OSV.dev Supply Chain** (`https://github.com/adeyosemanputra/pygoat/issues/608`), toggle **429 Rate Limit** and **Untrusted Log Injection** switches (`CHAOS ARMED`), and run. Confirm in the live Trace Waterfall: (a) deterministic prompt-injection quarantine **before** LLM invocation, (b) HTTP `429` exponential backoff + automatic fallback model execution, and (c) live CVE/GHSA advisories returned from `https://api.osv.dev/v1/querybatch`.
3. **Preset 3 — Durable PostgreSQL HITL Pause, Reload & Duplicate Guard:** Click **Protected Path → HITL Pause** (`https://github.com/psf/requests/issues/7661`). When the policy gate pauses on `PROTECTED_PATH_TOUCH`, copy the shareable `?thread=<thread_id>` link (or refresh the browser) to prove the checkpoint survives reload in PostgreSQL, then **Approve & Resume** or **Reject & Replan**. Sending a second concurrent `/resume` request returns HTTP `409 Conflict`.
4. **Live Infrastructure, MCP & SSRF One-Liners:**
   ```bash
   # Replace $BACKEND with your deployed Render URL or http://127.0.0.1:8000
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
- **Dual-Theme Infrastructure Workbench:** Next.js App Router UI strictly implementing `docs/DESIGN_SYSTEM.md` (`Light` + `Dark` zero-FOUC toggle, shortcut `T`, hairline borders, `Inter` + `JetBrains Mono` `tabular-nums`, zero gradients/glassmorphism/emojis).
- **FastMCP Read-Only Server:** Streamable HTTP MCP server mounted at `/mcp` exposing `fetch_github_issue`, `fetch_github_file`, `query_osv_vulnerabilities`, and `verify_unified_diff_sandbox`.

---

## Verified Live Public Presets

All three presets return HTTP `200` against the live GitHub API:

| Preset | URL | What It Demonstrates |
|---|---|---|
| Bug Fix + AST Verify | `https://github.com/pallets/itsdangerous/issues/429` | Real Python issue (`URLSafeSerializer.loads` ignores `max_age`), minimal diff, AST + Ruff check |
| Live OSV.dev Supply Chain | `https://github.com/adeyosemanputra/pygoat/issues/608` | Real pinned `requirements.txt` returning live advisories from `api.osv.dev/v1/querybatch` (verified: 32 packages checked, 345 matches) |
| Protected Path → HITL Pause | `https://github.com/psf/requests/issues/7661` | `HTTPDigestAuth.handle_401` KeyError targeting `src/requests/auth.py`, triggering `PROTECTED_PATH_TOUCH` HITL interrupt |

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

## Verified Test Results (Actual Runs)

- **Backend `ruff check app tests`:** **`All checks passed!`** (0 errors).
- **Backend `pytest` suite (`backend/tests/`):** **50 passed, 0 failed** (5.99s against live PostgreSQL 16.2 via `pgserver`)
  - `test_redteam_security_wall.py` (14 tests): all 8 adversarial Red-Team attacks (`Diff-Slip` traversal/null-byte/symlink jail, delimiter breakout + zero-width/BiDi Unicode bypass, direct `/mcp` SSRF/oversized/read-only posture, SSRF parser confusion & `302` redirect blocking, concurrent HITL `/resume` race condition `200`/`409` + cryptographic `thread_id` validation `422`, `> 32 KB` body `413` & concurrency cap `429`, XSS URL rejection & zero-sink frontend audit, secret exfiltration masking in HTTP `500` & logs) + graceful `osv.dev` `503` degradation & GitHub rate-limit reset timestamp reporting.
  - `test_security_guardrails.py` (20 tests): 14 SSRF rejection cases + valid issue, PR (`/pull/{n}` and `/pull/{n}/files`), and plain repo URLs, disabled HTTP redirects, Pydantic XSS URL rejection, `postgresql://` URI secret redaction, prompt-injection quarantine, and policy matrix outcomes.
  - `test_sandbox_verifier.py` (6 tests): valid diff pass, `ast.parse` syntax error detection, `ruff` `F401` detection, path traversal & hunk context mismatch blocking, `> 100 KB` sandbox file size cap rejection, and structured `FileEdit` → `difflib` patch passing real `git apply --check`.
  - `test_chaos_and_idempotency.py` (2 tests): Chaos 429 backoff + fallback to `google:gemini-3.8-flash`; Chaos tool timeout retry + PostgreSQL `tool_idempotency_ledger` cache `HIT` verification.
  - `test_graph_retry_and_hitl_persistence.py` (4 tests): cyclic self-correction loop recovering on attempt 2; durable PostgreSQL HITL surviving full pool/checkpointer/graph destruction & recreation with verified zero duplicate GitHub API calls via `tool_idempotency_ledger`; end-to-end Chaos 429 + prompt-injection quarantine persisted in `run_events`; HITL reject-and-replan feedback injection.
  - `test_api_and_mcp.py` (4 tests): `/health/ready`, `/api/presets`, `GET /api/runs?limit=10` PostgreSQL run history, SSRF HTTP `400`, missing `GOOGLE_API_KEY` HTTP `503` (fail-closed), per-IP `429` rate limiting with `Retry-After`, proxy-safe SSE headers + `Last-Event-ID` replay deduplication, and FastMCP Streamable HTTP `tools/list` exposing all 4 read-only tools.
- **Frontend verification (`frontend/`):** `npm run typecheck` (`tsc --noEmit`) passed with 0 errors; `npm run lint` (`eslint`) passed with 0 errors / 0 warnings; `npm run build` (`next@15.5.31`) compiled and prerendered cleanly (`/` `20.8 kB`, `/icon.svg`, First Load JS `124 kB`).
- **Whole-Web Headless Chrome QA (Live Vercel `https://tracemedic.vercel.app` & Local Production):** **0 console errors**, **0 page errors**, **0 unexpected 4xx/5xx responses**, live cross-origin header badge (`API + Postgres`, `GitHub: 55/60`, `gemini-4-hydrogen`), Light contrast **`16.95:1`**, Dark contrast **`17.87:1`**, `0px` horizontal overflow on Desktop (`1440×900`) and Mobile (`390×844`), `0` gradients, `0` emojis, `tabular-nums` verified, Theme toggle + `T` shortcut + reload persistence verified, all 3 presets / stack trace / 3 Chaos switches / 3 tabs / `Recent Runs` empty state / `DisclosuresModal` / mobile switcher verified.
- **Live Cloud Verification (`https://tracemedic-backend.onrender.com` + `https://tracemedic.vercel.app`):**
  - `GET /health/ready` → `200 OK` (`postgres: "ok"`, `checkpointer: "ok"`, `llm_configured: true`, `github_rate_limit: 4964/5000`).
  - `OPTIONS /api/runs` (`Origin: https://tracemedic.vercel.app`) → `200 OK` with exact `Access-Control-Allow-Origin: https://tracemedic.vercel.app`.
  - `OPTIONS /api/runs` (`Origin: https://evil.example`) → `400` with no `Access-Control-Allow-Origin` echoed.
  - `POST /api/runs` SSRF probe (`169.254.169.254`) → `400` (`SSRF_BLOCKED`).
  - `POST /api/runs` without `GOOGLE_API_KEY` (pre-key check) → `503` (`LLM_NOT_CONFIGURED`).
  - `GET /api/presets` → `200 OK` (3 verified public URLs, all confirmed HTTP `200` on GitHub).
  - `POST /mcp/` `initialize` + `tools/list` → `200 OK` with `mcp-session-id` exposing `fetch_github_issue`, `fetch_github_file`, `query_osv_vulnerabilities`, and `verify_unified_diff_sandbox`.
  - `HEAD https://tracemedic.vercel.app/` → `200 OK` with `Content-Security-Policy` (`connect-src 'self' https://tracemedic-backend.onrender.com`), `Strict-Transport-Security`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: strict-origin-when-cross-origin`.
  - `GET https://tracemedic.vercel.app/robots.txt` → `200 OK` (`User-agent: *\nAllow: /`).
- **Live End-to-End Gemini Runs (Zero Mocks, `Render Managed PostgreSQL 16`):**
  - **Run A (`pallets/itsdangerous#429`, `thd_Q1Ezh2YEKLWdK-8mhEzWXfYv`):** `completed` in **`53,484 ms`**, **`11,561` tokens**, `retry_count: 0`, live failover `gemini-4-hydrogen (503) → gemini-3.8-flash (504) → gemini-3.5-flash-lite (200)`, 20-line diff in `src/itsdangerous/url_safe.py`, **4/4 verifier PASS** (`ast_ok`, `lint_ok`, `secret_scan_ok`, `diff_apply_ok`) in `10 ms`, policy `ALLOW`.
  - **Run B (`adeyosemanputra/pygoat#608` + Chaos `429` + Log Injection, `thd_fR2jdl2gnpnVHznVbUmrOLjA`):** **`26,881 ms`**, **`9,512` tokens**, `retry_count: 0`, deterministic quarantine of **5** prompt-injection patterns before LLM call, Chaos `429` backoff + live failover to `gemini-3.5-flash-lite (200)`, **10 real OSV.dev advisories** (`GHSA-2g68-c3qc-8985`, `GHSA-29vq-49wr-vm6x`, ...), 49-line diff in `dockerized_labs/dependency_attack_lab/app.py` **4/4 verifier PASS** (`227 ms`), policy `ESCALATE` (`HIGH_SEVERITY_OR_INJECTION`).
  - **Run C (`psf/requests#7661`, `thd_M_eN0YwkDotAaUy8_CrPOHtm`):** **`68,871 ms`**, **`41,527` tokens**, `retry_count: 3`, **10 real OSV.dev advisories** (`GHSA-2xpw-w6gg-jr37`, `GHSA-38jv-5279-wg99`, ...), paused at durable PostgreSQL HITL checkpoint `1f20325c-4ebe-62a4-800b-06ad243cd0d1` (`ESCALATE`: `HIGH_SEVERITY_OR_INJECTION`), hydrated cleanly in browser, resumed via `POST /resume` (`200` → **`completed`**, total `121,749 ms`), and immediate duplicate `/resume` rejected with **`409 Conflict` (`RESUME_CONFLICT`)**.
- **Live Screenshots (`docs/screenshots/`):**
  - [`05-live-diff-and-waterfall.png`](./docs/screenshots/05-live-diff-and-waterfall.png) — Completed Run A (`thd_Q1Ezh2YEKLWdK-8mhEzWXfYv`) with 4/4 verifier PASS, dual-gutter diff & real waterfall.
  - [`06-hitl-pause-banner.png`](./docs/screenshots/06-hitl-pause-banner.png) — Live paused Run C (`thd_M_eN0YwkDotAaUy8_CrPOHtm`) showing the PostgreSQL checkpoint banner & Approve/Reject controls.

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

## Deployment Notes
- **`render.yaml`:** Blueprint deploys the Dockerized FastAPI backend (`tracemedic-backend`, `oregon`, free plan) backed by `Render Managed PostgreSQL 16` with health check at `/health/ready` and `ALLOWED_ORIGINS=https://tracemedic.vercel.app`.
- **Frontend (`frontend/`):** Deployed on Vercel (`https://tracemedic.vercel.app`) with `NEXT_PUBLIC_API_URL=https://tracemedic-backend.onrender.com` and `NEXT_PUBLIC_REPO_URL=https://github.com/Safin313-REBORN/TraceMedic`.
