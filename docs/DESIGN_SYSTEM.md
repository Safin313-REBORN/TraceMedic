# TraceMedic — Official UI/UX Design System & Frontend Specification

**Product:** TraceMedic (Autonomous Incident Triage, Live Vulnerability Correlation & Guardrailed Remediation Console)  
**Design Archetype:** Precision Developer Infrastructure & Observability Workbench  
**Visual References:** Linear · Datadog APM · GitHub Actions · Vercel Observability · Stripe Workbench  
**Theme Support:** Dual-Theme (`Light` + `Dark`, instant toggle, zero FOUC, WCAG AA/AAA contrast)  
**Target Audience:** Senior Software Engineers, SREs, AI Researchers, and Asynchronous Technical Judges  

---

## 1. Visual Philosophy & Strict "Anti-Vibe-Code" Guardrails

TraceMedic must look like an enterprise incident-response tool shipped by a core infrastructure team—not a hackathon landing page or AI wrapper.

### Mandatory Aesthetic Rules
1. **Zero Marketing Hero Fluff:** Open directly into the live operational workbench. No full-screen marketing banner, no stock illustrations, no animated 3D blobs, no "Trusted by" logos, and no fake metric cards ("99.9% accuracy", "10x faster").
2. **Hairline Borders Over Shadows:** Establish visual hierarchy using crisp `1px solid` borders and subtle surface stepping—never heavy drop shadows, neon glows, or frosted glassmorphism (`backdrop-filter: blur` is banned except for subtle modal backdrops).
3. **Zero AI Gradients:** Banned everywhere—no purple-to-cyan gradients, no glowing gradient borders, no dark-blue SaaS backgrounds. Color is strictly functional and semantic.
4. **Zero Emojis in UI Chrome:** Use crisp `lucide-react` icons only (`14px`–`16px`, `strokeWidth={1.75}`). Never use emojis for status indicators, tabs, or headings.
5. **Monospace Precision for All Telemetry:** Every millisecond latency, token count, HTTP status code, commit SHA, CVE/GHSA ID, file path, line number, `thread_id`, and JSON payload MUST render in `JetBrains Mono` with `font-variant-numeric: tabular-nums` so streaming numbers never jitter horizontally.
6. **Zero Fake Data in Empty States:** Before a run starts, telemetry readouts display `—` (em-dash) or `Idle`. Never render hardcoded sample diffs, fabricated latencies, or mock vulnerabilities.

---

## 2. Dual-Theme Color Architecture (CSS Custom Properties)

Implement theme switching via `data-theme="light"` and `data-theme="dark"` on `<html>` (defaulting to system `prefers-color-scheme`, persisted in `localStorage` via a tiny blocking script in `<head>` to prevent flash of unstyled content).

```css
/* ==========================================================================
   LIGHT THEME — Precision Technical Paper (Default for Bright Environments)
   ========================================================================== */
:root,
[data-theme="light"] {
  /* Surfaces */
  --bg-canvas:        #F8F9FB; /* App background */
  --bg-surface:       #FFFFFF; /* Primary cards, panes, editors */
  --bg-subtle:        #F1F3F7; /* Secondary headers, table headers, hover fills */
  --bg-elevated:      #FFFFFF; /* Modals, popovers, HITL banner */
  --bg-code:          #F6F8FA; /* Diff & JSON viewer background */

  /* Borders */
  --border-subtle:    #E5E7EB; /* Default structural 1px hairline */
  --border-strong:    #CBD5E1; /* Focused inputs, active dividers */
  --border-focus:     #2563EB; /* Keyboard focus ring */

  /* Typography */
  --text-primary:     #0F172A; /* Headings, primary values (Contrast > 17:1) */
  --text-secondary:   #475569; /* Labels, metadata, descriptions (Contrast > 7:1) */
  --text-muted:       #64748B; /* Placeholders, timestamps, disabled labels */
  --text-inverse:     #FFFFFF; /* Text on solid primary/status buttons */

  /* Brand Accent (Single Disciplined Signal Blue) */
  --accent-primary:       #2563EB;
  --accent-primary-hover: #1D4ED8;
  --accent-primary-soft:  #EFF6FF;
  --accent-primary-border:#BFDBFE;

  /* Semantic Status Tokens */
  --status-success-fg:     #047857;
  --status-success-bg:     #ECFDF5;
  --status-success-border: #A7F3D0;

  --status-warning-fg:     #B45309; /* Retries, Chaos Mode Armed, HITL Pause */
  --status-warning-bg:     #FFFBEB;
  --status-warning-border: #FDE68A;

  --status-danger-fg:      #B91C1C; /* Blocked Injection, Failed Verification */
  --status-danger-bg:      #FEF2F2;
  --status-danger-border:  #FECACA;

  --status-neutral-fg:     #475569;
  --status-neutral-bg:     #F1F5F9;
  --status-neutral-border: #CBD5E1;

  /* Diff Viewer Tokens */
  --diff-add-bg:      #E6FFEC;
  --diff-add-gutter:  #CCFFD8;
  --diff-add-text:    #116329;
  --diff-del-bg:      #FFEBE9;
  --diff-del-gutter:  #FFD7D5;
  --diff-del-text:    #82071E;
  --diff-hunk-bg:     #EFF6FF;
  --diff-hunk-text:   #1E40AF;

  /* Shadows (Minimal — Modals/Popovers Only) */
  --shadow-popover:   0 4px 16px rgba(15, 23, 42, 0.08);
}

/* ==========================================================================
   DARK THEME — True Engineering Obsidian (Zero Muddy Purple/Blue Cast)
   ========================================================================== */
[data-theme="dark"] {
  /* Surfaces */
  --bg-canvas:        #0A0C10; /* Deep neutral charcoal canvas */
  --bg-surface:       #11141B; /* Primary panes & panels */
  --bg-subtle:        #161B24; /* Table headers, hover rows, input fills */
  --bg-elevated:      #1A202C; /* Modals, popovers, HITL banner */
  --bg-code:          #0D1017; /* Diff & JSON viewer background */

  /* Borders */
  --border-subtle:    #222733; /* Crisp hairline dividers */
  --border-strong:    #333B4D; /* Interactive outlines, hover borders */
  --border-focus:     #3B82F6; /* Focus ring */

  /* Typography */
  --text-primary:     #F1F5F9; /* Primary text (Contrast > 17:1) */
  --text-secondary:   #94A3B8; /* Secondary labels (Contrast > 7:1) */
  --text-muted:       #64748B; /* Timestamps, muted captions */
  --text-inverse:     #FFFFFF;

  /* Brand Accent */
  --accent-primary:       #3B82F6;
  --accent-primary-hover: #2563EB;
  --accent-primary-soft:  rgba(59, 130, 246, 0.12);
  --accent-primary-border:rgba(59, 130, 246, 0.35);

  /* Semantic Status Tokens */
  --status-success-fg:     #34D399;
  --status-success-bg:     rgba(16, 185, 129, 0.12);
  --status-success-border: rgba(16, 185, 129, 0.30);

  --status-warning-fg:     #FBBF24;
  --status-warning-bg:     rgba(245, 158, 11, 0.12);
  --status-warning-border: rgba(245, 158, 11, 0.32);

  --status-danger-fg:      #F87171;
  --status-danger-bg:      rgba(239, 68, 68, 0.12);
  --status-danger-border:  rgba(239, 68, 68, 0.32);

  --status-neutral-fg:     #94A3B8;
  --status-neutral-bg:     rgba(148, 163, 184, 0.10);
  --status-neutral-border: #2D3546;

  /* Diff Viewer Tokens */
  --diff-add-bg:      rgba(46, 160, 67, 0.15);
  --diff-add-gutter:  rgba(46, 160, 67, 0.25);
  --diff-add-text:    #7EE787;
  --diff-del-bg:      rgba(248, 81, 73, 0.15);
  --diff-del-gutter:  rgba(248, 81, 73, 0.25);
  --diff-del-text:    #FFA198;
  --diff-hunk-bg:     rgba(56, 139, 253, 0.12);
  --diff-hunk-text:   #79C0FF;

  /* Shadows */
  --shadow-popover:   0 8px 24px rgba(0, 0, 0, 0.45);
}
```

---

## 3. Typography, Spacing & Radius System

### Font Families
* **UI Sans:** `'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif`
* **Telemetry / Code Mono:** `'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace`

### Type Scale (Compact Infrastructure Density)
| Role | Font | Size / Line-Height | Weight | Tracking |
|---|---|---|---|---|
| App Wordmark | Inter | `14px / 20px` | `600` | `-0.01em` |
| Panel Section Header | Inter | `12px / 16px` | `600` | `+0.04em` (Uppercase, `--text-secondary`) |
| Card / Artifact Title | Inter | `14px / 20px` | `600` | `-0.01em` |
| Body / Description | Inter | `13px / 20px` | `400` | `0` |
| Dense Table Cell | Inter | `12px / 18px` | `400`–`500` | `0` |
| Telemetry / Badge / Diff | JetBrains Mono | `12px / 18px` | `400`–`500` | `0` (`tabular-nums`) |
| Micro Metadata / Keys | JetBrains Mono | `11px / 16px` | `500` | `+0.01em` |

### Border Radius & Spacing Grid
* **Base Grid:** `4px` increments (`4, 8, 12, 16, 20, 24`).
* **Radii (Crisp, Not Bubbly):**
  * Buttons, Inputs, Badges: `6px`
  * Panels, Cards, Modals: `8px`
  * Status Pills / Toggles: `9999px` (only for tiny status dots and hardware switches; never `rounded-2xl` cards).

---

## 4. Application Shell & Layout Wireframe (Desktop-First Responsive)

The layout fits cleanly inside a `1440×900` desktop viewport with independent scrollable panes—eliminating awkward whole-page scrolling during a live incident trace.

```text
+---------------------------------------------------------------------------------------------------+
| [Mark] TraceMedic   v1.0  |  [●] Backend Ready   PG Checkpointer: OK   GitHub: 4,982/5,000  | [☀/☾] [GH] |
+---------------------------------------------------------------------------------------------------+
| INCIDENT TARGET                                                                                   |
| [ https://github.com/owner/repo/issues/123                                ] [ Optional Stack Trace v ] [ ▶ Run ] |
| Presets: [ Real Public Bug ]  [ Live OSV Dependency Audit ]  [ High-Risk HITL Policy Trigger ]    |
| Fault Injection (Chaos Mode): [○] 429 Rate Limit   [○] Tool Timeout   [○] Untrusted Log Injection |
+---------------------------------------------------------------------------------------------------+
| LEFT PANE (44% width)                       | RIGHT PANE (56% width)                              |
|                                             |                                                     |
| +-----------------------------------------+ | [!] DURABLE HITL PAUSE BANNER (Shown ONLY on pause) |
| | 1. ORCHESTRATION GRAPH (5-Node Cyclic)  | |  Thread persisted in PostgreSQL · Protected Path    |
| |                                         | |  [ Feedback input... ] [ Reject ] [ Approve & Resume]|
| |  [Sanitizer] -> [Triage] -> [Code + OSV]| +-----------------------------------------------------+
| |                      +--- retry(1/3) ---+| | [ Unified Diff & Verifier ] [ Evidence & OSV ] [ Policy & Postmortem ] |
| |                      v                  | |                                                     |
| |  [Policy Gate] <- [Patch <-> Verifier]  | |  Verifier: [PASS AST] [PASS Ruff] [PASS Secret Scan]|
| +-----------------------------------------+ |  Attempt:  [Attempt 1: Failed] [Attempt 2: Passed]  |
|                                             |  +------------------------------------------------+ |
| +-----------------------------------------+ |  | path/to/target_file.py          +12 -4  [Copy] | |
| | 2. LIVE TRACE WATERFALL (SSE Stream)    | |  | 41   def parse_header(raw: str):               | |
| | Span         Tool/Model   Bar    ms Tok | |  | 42 -     return raw.split(":")[1]              | |
| | ▸ sanitize   policy-det  [■]    4ms   0 | |  | 42 +     parts = raw.split(":", 1)             | |
| | ▾ triage     helium      [■■■] 620ms 412| |  | 43 +     if len(parts) != 2:                   | |
| |   ├─ key: sha256:9f3a... (dedup: miss)  | |  | 44 +         raise ValueError("Malformed")     | |
| |   └─ JSON input/output inspector        | |  | 45 +     return parts[1].strip()               | |
| | ▸ osv_batch  osv.dev     [■■]  195ms   0| |  +------------------------------------------------+ |
| +-----------------------------------------+ |                                                     |
+---------------------------------------------------------------------------------------------------+
| Thread: thd_8a2f... [Copy]  |  Stream: Connected (SSE)  |  Total: 3.42s · 2,140 tok | Disclosures |
+---------------------------------------------------------------------------------------------------+
```

### Responsive Breakpoints
* **`>= 1200px` (Desktop):** Fixed `100vh` shell (`overflow: hidden` on body), `44% / 56%` split panes with independent internal scrollbars.
* **`768px – 1199px` (Laptop / Tablet):** `40% / 60%` split panes; presets wrap cleanly; header telemetry collapses to compact icon+number pills.
* **`< 768px` (Mobile):** Single-column stacked scroll layout: Intake/Chaos → DAG Summary → Tabbed Switcher (`Waterfall` | `Diff` | `Evidence` | `Postmortem`).

---

## 5. Component-by-Component Specification

### Component 1: Top Utility Header (`height: 48px`)
* **Left:** Custom minimal SVG brand mark (a `20×20` geometric cross-section / trace pulse glyph in monochrome `--text-primary`, zero gradients) + `TraceMedic` + neutral monospace pill `MCP · LangGraph`.
* **Right-Center (Live Telemetry Strip — strictly real runtime data):**
  * **Health Indicator:** 8px solid dot (`--status-success-fg` when `/health/ready` returns 200, `--status-danger-fg` on failure) + label `API + Postgres`.
  * **GitHub Quota Pill:** Monospace pill showing `GitHub: 4,982/5,000` (updates live from backend `x-ratelimit-remaining` header; turns amber below 200).
  * **Model Routing Badge:** `gemini-helium` / `gemini-4-neon` (switches to amber `Fallback Active` badge during a live 429 recovery).
* **Far Right:**
  * **Theme Toggle Button:** Crisp `32×32` bordered icon button (`Sun` / `Moon`, shortcut `T`, tooltip `Switch theme`).
  * **GitHub Source Link:** `32×32` bordered icon button opening the public repository in a new tab.

### Component 2: Incident Intake & Judge Chaos Control Strip
* **Row 1 — Target Input Form:**
  * Single unified input bar (`height: 38px`) accepting a real public GitHub issue URL (`https://github.com/owner/repo/issues/123`) or repo URL.
  * Secondary collapsible button: `+ Stack Trace / Log Input` (opens a compact 4-line monospace textarea for pasting real failing logs).
  * Primary CTA Button (`Run Triage Swarm`, `Ctrl/Cmd + Enter`): solid `--accent-primary`, switches to `Cancel Run` (outline danger) while streaming.
* **Row 2 — Curated Live Presets (Zero-Friction Judge Testing):**
  * Three quiet bordered chips labeled `Live Public Presets:` — clicking fills the real public GitHub URL and highlights which scenario it demonstrates:
    1. `Bug Fix + AST Verify` (real public Python repo + real issue)
    2. `Live OSV.dev Supply Chain` (real public repo with verifiable manifest advisories)
    3. `Protected Path → HITL Pause` (real repo path touching CI/auth policy gate)
  * Micro-caption right-aligned: `100% live GitHub + OSV.dev calls · Read-only`
* **Row 3 — Fault Injection ("Chaos Mode") Switchboard:**
  * Compact `36px` bar separated by a `1px` top border. When all toggles are off, background is `--bg-subtle`. When 1+ toggle is armed, background shifts subtly to `--status-warning-bg` with `--status-warning-border` and a crisp tag `CHAOS ARMED (N)`.
  * Three accessible hardware-style toggle switches (`role="switch"`):
    1. `Inject 429 Rate Limit` — tooltip: *"Forces HTTP 429 on first LLM call to verify exponential backoff & fallback"*
    2. `Inject Tool Timeout` — tooltip: *"Forces upstream timeout on first GitHub/OSV call to verify idempotent retry"*
    3. `Inject Log Prompt-Injection` — tooltip: *"Appends untrusted instruction hijack to verify deterministic sanitizer quarantine"*

### Component 3: 5-Node Cyclic Orchestration DAG (Left Top)
* Built as a crisp custom SVG/HTML hybrid component (no heavy unstable graph libraries) so alignment and Light/Dark theming remain pixel-perfect.
* **Nodes:**
  1. `01 Intake & Sanitizer` (tag: `DET`)
  2. `02 Triage Agent` (tag: `LLM`)
  3. `03 Parallel Investigators` — visually bifurcated into two side-by-side mini-nodes: `Code Reader` + `OSV.dev` (tag: `MCP ×2`)
  4. `04 Patch ⇄ Verifier` — explicit cyclic return loop arc with live badge `Retry 0/3` (turns amber on `1/3` or `2/3`, emerald on pass)
  5. `05 Policy Gate` — displays a PostgreSQL database icon + `HITL` badge when suspended
* **Strict Node Visual States:**
  * `idle`: dashed `--border-strong`, muted icon
  * `running`: solid `1.5px` `--accent-primary` border, subtle pulsing 6px indicator dot (no spinning rainbow borders)
  * `retrying`: solid `--status-warning-border`, amber `Retry N/3` pill
  * `interrupted`: solid `--status-warning-fg` border, lock icon, `CHECKPOINT SAVED`
  * `completed`: solid `--status-success-border`, emerald check icon, latency caption (`410ms`)
  * `blocked` / `failed`: solid `--status-danger-border`, crimson shield/x icon

### Component 4: Live SSE Trace Waterfall (Left Bottom)
* Modeled directly after Datadog APM / Jaeger / Chrome DevTools Network waterfall.
* **Header Bar:** Title `LIVE EXECUTION TRACE`, live filter pills (`All`, `Tools`, `LLM`, `Guardrails`), and total elapsed timer (`00:03.42`).
* **Table Columns:**
  1. `Span` (indented tree chevron + node/tool name)
  2. `Engine / Tool` (compact monospace pill: `gemini-helium`, `github_api`, `osv_batch`, `ast_verifier`, `sanitizer`)
  3. `Timeline` (proportional horizontal bar positioned by `start_offset_ms` and width `duration_ms`, color-coded by status; shows split amber segment if a retry or fallback occurred)
  4. `Latency` (`tabular-nums`, e.g., `184ms`)
  5. `Tokens` (`tabular-nums`, e.g., `512` or `—` for deterministic tools)
* **Expandable Span Inspector (Click any row):**
  * Displays structured metadata grid: `Idempotency Key (SHA-256)`, `Dedup Status (MISS / HIT)`, `HTTP Status`, `Retry Attempt`, `Fallback Triggered`.
  * Two collapsible monospace code panels: `Structured Input (JSON)` and `Validated Output (JSON)`.
  * If the Sanitizer quarantined a prompt-injection payload, renders a highlighted **Quarantined Payload Diff** proving the attack string was neutralized before LLM invocation.

### Component 5: Durable HITL Interrupt Banner (Docked Above Right Pane)
* Appears ONLY when the LangGraph thread enters `interrupted` state (never visible during normal idle state).
* Styled with `--bg-elevated`, `1.5px` `--status-warning-border`, and a `4px` solid left accent stripe in `--status-warning-fg`.
* **Content:**
  * Header: `Human Approval Required · Execution Suspended` + badge `PostgreSQL Checkpoint Verified`
  * Metadata line (mono): `thread_id: thd_...` · `checkpoint_id: ckpt_...` · `Trigger: Protected Path (.github/workflows)`
  * Reassurance note: `State is persisted in PostgreSQL. Refreshing this page or restarting the server preserves this exact checkpoint.`
  * Interactive Controls:
    * Optional single-line feedback input (`Add constraint or rejection reason for re-planning...`)
    * Button 1: `Approve & Finalize` (solid `--status-success-fg` / emerald)
    * Button 2: `Reject & Re-plan` (bordered amber/danger outline — resumes graph via `Command(resume=...)` with feedback)

### Component 6: Tabbed Artifact Workbench (Right Pane)
Three crisp underline tabs (`height: 40px`, `2px` bottom active indicator in `--accent-primary`):

1. **Tab 1: `Unified Diff & Verifier`**
   * **Deterministic Verification Strip:** Four compact status badges: `AST Syntax`, `Ruff Lint`, `Secret Scan`, `Patch Dry-Run` (`PASS` / `FAIL` / `PENDING`).
   * **Retry History Bar (shown if retries occurred):** Pill selector (`Attempt 1 · Failed` → `Attempt 2 · Passed`) with an expandable `Verifier stderr` box showing the exact deterministic error fed back to the Patch Architect.
   * **Unified Diff Viewer:** File header (`path/to/file.py`, `+12` green, `-4` red, `Copy Diff`, `Download .diff`), dual line-number gutter, syntax-clear monospace lines using `--diff-add-*` and `--diff-del-*` tokens.
2. **Tab 2: `Evidence & OSV Advisories`**
   * **Incident Brief Card:** Structured fields from Pydantic `IncidentBrief` (`Error Class`, `Root Cause`, `Confidence`, clickable `Cited Source Lines` linking straight to GitHub).
   * **Live OSV.dev Vulnerability Table:** Columns: `Advisory ID` (clickable link to `osv.dev/vulnerability/{id}`), `Package`, `Ecosystem`, `Installed`, `Fixed In`, `Severity`. Clean empty state when 0 vulnerabilities exist (`0 known advisories returned by OSV.dev for parsed manifests`).
   * **Guardrail Audit Log:** Chronological list of SSRF checks, secret redactions, and prompt-injection detections for the current run.
3. **Tab 3: `Policy Gate & Postmortem`**
   * **Deterministic Policy Matrix:** Clean table of evaluated non-LLM rules (`Diff Size <= 40 lines`, `No Auth/CI/Infra Mutation`, `Zero Regex Secrets`, `OSV Critical Threshold`) with exact `PASS` / `ESCALATE` / `BLOCK` outcome and measured value.
   * **Incident Postmortem Viewer:** Cleanly rendered Markdown report (Summary, Root Cause, Evidence Citations, Verification Results, Rollback Steps) with `Copy Markdown`, `Download .md`, and `Export Trace JSON` actions.

### Component 7: Bottom Status & Disclosure Bar (`height: 32px`)
* Left: Active `thread_id` (click-to-copy with brief `Copied` confirmation) + SSE Connection status dot (`Connected` / `Reconnecting` / `Idle`).
* Center: Run totals (`Elapsed: —` · `Retries: 0` · `Tokens: —`).
* Right: `Architecture & Third-Party Disclosures` button (opens a clean modal displaying the system architecture summary and crediting LangGraph, Pydantic AI, FastMCP, FastAPI, Next.js, GitHub REST API, OSV.dev API, and Google Gemini API—directly satisfying Zyrelyx disclosure requirements).

---

## 6. Interactive States, Motion & Accessibility

### Motion Rules (Restrained & Functional)
* All transitions strictly `150ms cubic-bezier(0.16, 1, 0.3, 1)`.
* Zero bouncy springs, zero page-load stagger choreography, zero floating animations.
* Only two subtle motion cues exist: (1) a gentle `1.8s` opacity pulse on the currently active DAG node indicator dot, and (2) smooth width growth on active SSE waterfall bars. Respect `prefers-reduced-motion: reduce`.

### Empty, Loading & Error States
* **Initial Empty State (Right Pane):** Clean bordered technical card explaining the 5-stage pipeline in 3 concise rows + a single prompt: *"Enter a public GitHub issue URL above or select a live preset to start an autonomous triage run."*
* **Error State (e.g., Private Repo / Invalid URL / Rate Limited):** Inline structured alert banner inside the workbench showing the exact HTTP code, deterministic reason (e.g., `SSRF Guardrail: Only public https://github.com repositories are permitted`), and a single `Dismiss` or `Retry` action. Never crash the React tree or show raw `Uncaught Error`.

### Keyboard & Accessibility Contract
* `Cmd/Ctrl + Enter` — Trigger triage run from intake input.
* `T` (when not typing in an input) — Toggle Light / Dark theme.
* `Esc` — Close open JSON span inspector or Disclosures modal.
* Every interactive button, switch (`role="switch"` + `aria-checked`), and tab (`role="tablist"` / `role="tab"`) supports full keyboard navigation and visible `2px solid var(--border-focus)` focus rings.
