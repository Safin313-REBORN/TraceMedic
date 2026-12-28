# TraceMedic Security Architecture & Threat Model (`SECURITY.md`)

TraceMedic is designed to safely process untrusted public GitHub issues, stack traces, dependency manifests, and LLM-generated candidate patches. All security boundaries below are implemented as **deterministic, non-LLM controls** verified by automated adversarial tests in [`backend/tests/test_redteam_security_wall.py`](./backend/tests/test_redteam_security_wall.py).

---

## 1. Six-Layer Security Wall

| Layer | Implementation | Controls Enforced |
|---|---|---|
| **1. Strict SSRF Allowlist & Redirect Guard** | `backend/app/security/ssrf.py`, `backend/app/tools/http_client.py` | Accepts only `https://github.com/{owner}/{repo}` (optional `/issues/{n}` or `/blob/{ref}/{path}`). Blocks HTTP, userinfo (`github.com@evil.com`), IPv4/IPv6 literals, non-443 ports, query smuggling, arbitrary fragments, and `..` / `%2e` traversal. `httpx.AsyncClient` enforces `follow_redirects=False` and validates redirect `Location` hosts against `{"api.github.com", "raw.githubusercontent.com", "api.osv.dev"}`. |
| **2. Delimiter & Invisible Unicode Sanitizer** | `backend/app/security/sanitizer.py` | Strips zero-width and Unicode BiDi override characters (`\u061c`, `\u200b-\u200f`, `\u202a-\u202e`, `\u2060-\u2069`, `\ufeff`), applies `NFKC` normalization, quarantines prompt-injection directives, role-header breakouts (`SYSTEM:`, `ASSISTANT:`), and literal `<untrusted_issue_content>` / `</untrusted_issue_content>` tags before framing untrusted data for LLM prompts. Also sanitizes HITL feedback. |
| **3. Secret Redactor & Log Scrubbing Filter** | `backend/app/security/redactor.py` | Detects and masks `ghp_`, `github_pat_`, `AIza`, `sk-`, `AKIA`, JWTs, PEM private keys, and `postgres(ql)://` URIs across inputs, candidate diffs, postmortems, error events, and Python log records via `SecretRedactingLogFilter`. |
| **4. Sandboxed Diff Path-Jail & Verifier** | `backend/app/tools/sandbox_verifier.py` | Pure-Python unified diff applier executing strictly inside an ephemeral `tempfile.TemporaryDirectory()`. Rejects null bytes, backslashes, absolute paths, `..`, cross-file renames, symlinks, files outside the fetched allowlist, and files over `100 KB`. Asserts `dest.resolve().is_relative_to(tmp_root.resolve())`. Runs `ast.parse()` and `ruff check` (`5s` timeout) — never `eval()`, `exec()`, or `shell=True`. |
| **5. Deterministic Policy Gate & Durable HITL** | `backend/app/security/policy.py`, `backend/app/graph/nodes.py`, `backend/app/main.py` | Evaluates 4 non-LLM rules (`DIFF_LINE_LIMIT`, `PROTECTED_PATH_TOUCH`, `SECRET_LEAK_BLOCK`, `HIGH_SEVERITY_OR_INJECTION`). Escalations suspend on PostgreSQL `AsyncPostgresSaver` (`LANGGRAPH_STRICT_MSGPACK=true`) using 144-bit cryptographic `thread_id`s and atomic `interrupted -> resuming` claim transitions (`409 Conflict` on double-submit). |
| **6. Least-Privilege, Read-Only & DoS Caps** | `backend/app/tools/mcp_server.py`, `backend/app/main.py`, `backend/app/config.py` | FastMCP (`/mcp`) exposes only 4 read-only tools reusing the exact SSRF and size-limit checks. Enforces `<= 32 KB` POST bodies (`413`), per-IP rate limiting on `/api/runs` and `/mcp` (`429`), global concurrency cap (`MAX_CONCURRENT_RUNS=4`), per-run wall-clock timeout (`MAX_RUN_SECONDS=120`), token cap (`MAX_RUN_TOKENS=60000`), and retry cap (`MAX_PATCH_RETRIES=3`). |

---

## 2. OWASP Top 10 for LLM Applications Mapping

| OWASP ID | Threat | TraceMedic Mitigation |
|---|---|---|
| **LLM01** | Prompt Injection | `sanitizer.py` (BiDi/zero-width strip + NFKC + delimiter breakout quarantine + `<untrusted_issue_content>` framing) + policy escalation when injection detected. |
| **LLM02** | Sensitive Information Disclosure | `redactor.py` + `SecretRedactingLogFilter` + safe global exception handler + `SECRET_LEAK_BLOCK` hard stop. |
| **LLM03** | Supply Chain | Live `osv.dev/v1/querybatch` correlation; pinned patched `next@15.3.9`; explicit disclosure table in `README.md`. |
| **LLM05** | Improper Output Handling | Strict Pydantic v2 `output_type` schemas, `sandbox_verifier.py` diff jail + AST/Ruff checks, zero `dangerouslySetInnerHTML`, `safeExternalUrl()` link validation, strict CSP (`object-src 'none'`, no prod `unsafe-eval`). |
| **LLM06** | Excessive Agency | Read-only GitHub posture (zero write/PR/shell tools in MCP or graph) + deterministic HITL policy gate for auth/CI/manifest paths. |
| **LLM07** | System Prompt Leakage | Delimiter framing + `system_prompt_probe` pattern quarantine + untrusted data isolation. |
| **LLM08** | Vector / State Poisoning | `LANGGRAPH_STRICT_MSGPACK=true`, JSON-safe `TypedDict` state, atomic `claim_resume_slot` against race conditions, `run_events` payload size bounding (`16 KB`). |
| **LLM10** | Unbounded Consumption | `MAX_RUN_TOKENS=60000`, `MAX_PATCH_RETRIES=3`, `MAX_RUN_SECONDS=120`, `MAX_CONCURRENT_RUNS=4`, per-IP rate limits on `/api/runs` and `/mcp`, `MAX_REQUEST_BYTES=32768`. |

---

## 3. Five Fail-Safe Backup & Disaster Recovery Mechanisms

1. **Zero-Destructive Blast Radius:** Strictly read-only GitHub API access and ephemeral tempdir sandboxing guarantee zero host or remote repository mutation.
2. **Durable PostgreSQL Checkpoints & Event Replay:** `AsyncPostgresSaver`, `tool_idempotency_ledger`, and ordered `run_events` survive backend crashes/restarts; browser reloads on `?thread=<id>` restore full state and replay traces without duplicate tool calls.
3. **Multi-Layer Upstream Degradation:**
   - **LLM Backup:** Exponential backoff + automatic fallback from primary Gemini model to `TRACEMEDIC_FALLBACK_MODEL`.
   - **OSV.dev Outage Backup:** Upstream `5xx`/timeouts degrade gracefully (`osv_degraded=true`) with an explicit warning in the trace and Postmortem instead of failing the run.
   - **GitHub Rate-Limit Backup:** Exhausted quota (`x-ratelimit-remaining: 0`) surfaces HTTP `429` with the exact `x-ratelimit-reset` UTC timestamp and remediation hint.
4. **Tamper-Evident Local Artifact Export:** One-click downloads for `.diff` unified patch, `.md` incident postmortem (with rollback steps and policy matrix), and `.json` full execution trace.
5. **Fail-Closed Without Secrets:** Missing `GOOGLE_API_KEY`/`GEMINI_API_KEY` returns HTTP `503` (`LLM_NOT_CONFIGURED`) — TraceMedic never fabricates fake agent outputs.
