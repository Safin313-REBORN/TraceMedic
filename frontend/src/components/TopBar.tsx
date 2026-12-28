"use client";

import { Github, History, Moon, Sun } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ThemeMode } from "@/hooks/useTheme";
import type { GitHubRateLimit, HealthReadyResponse, RunSummaryItem } from "@/lib/types";
import { safeExternalUrl } from "@/lib/url";

export type HealthPhase = "checking" | "waking" | "ready" | "error";

interface TopBarProps {
  health: HealthReadyResponse | null;
  healthPhase: HealthPhase;
  rateLimit: GitHubRateLimit;
  activeModel: string | null;
  fallbackActive: boolean;
  theme: ThemeMode;
  onToggleTheme: () => void;
  recentRuns: RunSummaryItem[];
  onRefreshRuns: () => void;
  onSelectRun: (threadId: string) => void;
}

export function TopBar({
  health,
  healthPhase,
  rateLimit,
  activeModel,
  fallbackActive,
  theme,
  onToggleTheme,
  recentRuns,
  onRefreshRuns,
  onSelectRun,
}: TopBarProps) {
  const [runsOpen, setRunsOpen] = useState(false);
  const runsRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!runsOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setRunsOpen(false);
    };
    const onClick = (e: MouseEvent) => {
      if (runsRef.current && !runsRef.current.contains(e.target as Node)) {
        setRunsOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("mousedown", onClick);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("mousedown", onClick);
    };
  }, [runsOpen]);

  const isReady = health?.status === "ok" && healthPhase === "ready";
  const isWaking = healthPhase === "waking";
  const isError = healthPhase === "error";
  const effectiveLimit = rateLimit.remaining !== null ? rateLimit : health?.github_rate_limit;
  const remaining = effectiveLimit?.remaining ?? null;
  const limit = effectiveLimit?.limit ?? null;
  const quotaLow = remaining !== null && remaining < 200;

  const repoHref = safeExternalUrl(process.env.NEXT_PUBLIC_REPO_URL, [
    "github.com",
    "www.github.com",
  ]);

  const modelLabel =
    activeModel?.split(":").pop() ||
    health?.models.fast.split(":").pop() ||
    "—";

  return (
    <header
      className="flex h-12 shrink-0 items-center justify-between gap-3 border-b px-4"
      style={{
        background: "var(--bg-surface)",
        borderColor: "var(--border-subtle)",
      }}
    >
      {/* Left: minimal monochrome SVG brand mark + wordmark */}
      <div className="flex min-w-0 items-center gap-2.5">
        <svg
          width="20"
          height="20"
          viewBox="0 0 20 20"
          fill="none"
          aria-hidden="true"
          className="shrink-0"
        >
          <rect
            x="1.5"
            y="1.5"
            width="17"
            height="17"
            rx="3.5"
            stroke="var(--text-primary)"
            strokeWidth="1.6"
          />
          <path
            d="M4.2 10.5H7.2L8.9 6.2L11.2 13.8L12.9 9.5H15.8"
            stroke="var(--text-primary)"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        <span
          className="text-[14px] font-semibold tracking-[-0.01em]"
          style={{ color: "var(--text-primary)" }}
        >
          TraceMedic
        </span>
        <span
          className="font-mono-tabular hidden rounded-[6px] border px-1.5 py-0.5 text-[11px] font-medium sm:inline-flex"
          style={{
            background: "var(--status-neutral-bg)",
            borderColor: "var(--status-neutral-border)",
            color: "var(--status-neutral-fg)",
          }}
        >
          MCP · LangGraph
        </span>
      </div>

      {/* Right-center: live runtime telemetry strip */}
      <div className="flex items-center gap-2 overflow-x-auto">
        <div
          className="flex items-center gap-1.5 rounded-[6px] border px-2 py-1 text-[11px] font-medium"
          style={{
            background: isReady
              ? "var(--status-success-bg)"
              : isWaking
                ? "var(--status-warning-bg)"
                : isError
                  ? "var(--status-danger-bg)"
                  : "var(--status-neutral-bg)",
            borderColor: isReady
              ? "var(--status-success-border)"
              : isWaking
                ? "var(--status-warning-border)"
                : isError
                  ? "var(--status-danger-border)"
                  : "var(--status-neutral-border)",
            color: isReady
              ? "var(--status-success-fg)"
              : isWaking
                ? "var(--status-warning-fg)"
                : isError
                  ? "var(--status-danger-fg)"
                  : "var(--status-neutral-fg)",
          }}
          title={
            health && isReady
              ? `Postgres: ${health.postgres} · Checkpointer: ${health.checkpointer} · LLM Key: ${health.llm_configured ? "configured" : "missing"}`
              : isWaking
                ? "Render free-tier backend may take 30–60s to wake from sleep. Retrying /health/ready automatically."
                : isError
                  ? "Backend /health/ready unreachable after multiple retries."
                  : "Checking /health/ready"
          }
        >
          <span
            className={isWaking ? "tm-pulse-dot h-2 w-2 rounded-full" : "h-2 w-2 rounded-full"}
            style={{
              background: isReady
                ? "var(--status-success-fg)"
                : isWaking
                  ? "var(--status-warning-fg)"
                  : isError
                    ? "var(--status-danger-fg)"
                    : "var(--text-muted)",
            }}
          />
          <span className="hidden whitespace-nowrap md:inline">
            {isReady
              ? "API + Postgres"
              : isWaking
                ? "Waking backend…"
                : isError
                  ? "Backend Unreachable"
                  : "Checking…"}
          </span>
        </div>

        <div
          className="font-mono-tabular hidden items-center gap-1.5 rounded-[6px] border px-2 py-1 text-[11px] font-medium sm:flex"
          style={{
            background: quotaLow ? "var(--status-warning-bg)" : "var(--bg-subtle)",
            borderColor: quotaLow ? "var(--status-warning-border)" : "var(--border-subtle)",
            color: quotaLow ? "var(--status-warning-fg)" : "var(--text-secondary)",
          }}
          title="Live GitHub REST API x-ratelimit-remaining counter"
        >
          <span>GitHub:</span>
          <span>
            {remaining !== null && limit !== null
              ? `${remaining.toLocaleString()}/${limit.toLocaleString()}`
              : "—"}
          </span>
        </div>

        <div
          className="font-mono-tabular hidden items-center gap-1.5 rounded-[6px] border px-2 py-1 text-[11px] font-medium lg:flex"
          style={{
            background: fallbackActive ? "var(--status-warning-bg)" : "var(--bg-subtle)",
            borderColor: fallbackActive ? "var(--status-warning-border)" : "var(--border-subtle)",
            color: fallbackActive ? "var(--status-warning-fg)" : "var(--text-secondary)",
          }}
          title={fallbackActive ? "Primary model returned 429; fallback model active" : "Configured primary model"}
        >
          <span>{fallbackActive ? `Fallback Active · ${modelLabel}` : modelLabel}</span>
        </div>

        <div className="mx-0.5 hidden h-5 w-px sm:block" style={{ background: "var(--border-subtle)" }} />

        <div className="relative" ref={runsRef}>
          <button
            type="button"
            onClick={() => {
              const next = !runsOpen;
              setRunsOpen(next);
              if (next) onRefreshRuns();
            }}
            aria-expanded={runsOpen}
            title="Recent persisted PostgreSQL runs"
            className="tm-transition flex h-8 shrink-0 cursor-pointer items-center gap-1.5 rounded-[6px] border px-2.5 text-[11px] font-medium"
            style={{
              background: runsOpen ? "var(--bg-subtle)" : "var(--bg-surface)",
              borderColor: runsOpen ? "var(--border-strong)" : "var(--border-subtle)",
              color: "var(--text-primary)",
            }}
          >
            <History size={13} strokeWidth={1.75} />
            <span className="hidden sm:inline">Recent Runs</span>
          </button>

          {runsOpen && (
            <div
              className="absolute right-0 z-40 mt-1.5 w-80 overflow-hidden rounded-[8px] border"
              style={{
                background: "var(--bg-elevated)",
                borderColor: "var(--border-strong)",
                boxShadow: "var(--shadow-popover)",
              }}
            >
              <div
                className="flex items-center justify-between border-b px-3 py-2 text-[10px] font-semibold tracking-[0.04em] uppercase"
                style={{
                  background: "var(--bg-subtle)",
                  borderColor: "var(--border-subtle)",
                  color: "var(--text-secondary)",
                }}
              >
                <span>Recent Runs (PostgreSQL)</span>
                <span className="font-mono-tabular">{recentRuns.length}</span>
              </div>
              {recentRuns.length === 0 ? (
                <div className="px-3 py-4 text-center text-[12px]" style={{ color: "var(--text-muted)" }}>
                  No runs yet
                </div>
              ) : (
                <ul className="tm-scroll max-h-64 divide-y overflow-y-auto" style={{ borderColor: "var(--border-subtle)" }}>
                  {recentRuns.map((run) => {
                    const shortRepo = run.repo_url.replace(/^https:\/\/github\.com\//, "");
                    const statusColor =
                      run.status === "completed"
                        ? "var(--status-success-fg)"
                        : run.status === "interrupted"
                          ? "var(--status-warning-fg)"
                          : run.status === "failed" || run.status === "blocked"
                            ? "var(--status-danger-fg)"
                            : "var(--text-secondary)";
                    return (
                      <li key={run.thread_id}>
                        <button
                          type="button"
                          onClick={() => {
                            onSelectRun(run.thread_id);
                            setRunsOpen(false);
                          }}
                          className="tm-transition flex w-full cursor-pointer flex-col gap-0.5 px-3 py-2 text-left hover:opacity-90"
                          style={{ background: "transparent" }}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span
                              className="font-mono-tabular truncate text-[11px] font-medium"
                              style={{ color: "var(--text-primary)" }}
                            >
                              {shortRepo}
                            </span>
                            <span
                              className="font-mono-tabular shrink-0 text-[10px] font-semibold uppercase"
                              style={{ color: statusColor }}
                            >
                              {run.status}
                            </span>
                          </div>
                          <span className="font-mono-tabular truncate text-[10px]" style={{ color: "var(--text-muted)" }}>
                            {run.thread_id}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={onToggleTheme}
          title={`Switch to ${theme === "dark" ? "light" : "dark"} theme (T)`}
          aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
          className="tm-transition flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-[6px] border"
          style={{
            background: "var(--bg-surface)",
            borderColor: "var(--border-subtle)",
            color: "var(--text-primary)",
          }}
        >
          {theme === "dark" ? <Sun size={15} strokeWidth={1.75} /> : <Moon size={15} strokeWidth={1.75} />}
        </button>

        {repoHref && (
          <a
            href={repoHref}
            target="_blank"
            rel="noopener noreferrer"
            title="Open GitHub repository"
            aria-label="Open GitHub repository"
            className="tm-transition flex h-8 w-8 shrink-0 items-center justify-center rounded-[6px] border"
            style={{
              background: "var(--bg-surface)",
              borderColor: "var(--border-subtle)",
              color: "var(--text-primary)",
            }}
          >
            <Github size={15} strokeWidth={1.75} />
          </a>
        )}
      </div>
    </header>
  );
}
