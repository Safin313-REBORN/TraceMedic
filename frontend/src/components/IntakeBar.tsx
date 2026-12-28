"use client";

import { AlertTriangle, ChevronDown, ChevronUp, Play, Square } from "lucide-react";
import { useState, type FormEvent, type KeyboardEvent } from "react";
import type { ChaosConfig, PresetItem } from "@/lib/types";

interface IntakeBarProps {
  repoUrl: string;
  onRepoUrlChange: (value: string) => void;
  stackTrace: string;
  onStackTraceChange: (value: string) => void;
  presets: PresetItem[];
  chaosConfig: ChaosConfig;
  onChaosChange: (next: ChaosConfig) => void;
  isRunning: boolean;
  isSubmitting: boolean;
  backendWaking?: boolean;
  onRun: () => void;
  onCancel: () => void;
}

export function IntakeBar({
  repoUrl,
  onRepoUrlChange,
  stackTrace,
  onStackTraceChange,
  presets,
  chaosConfig,
  onChaosChange,
  isRunning,
  isSubmitting,
  backendWaking = false,
  onRun,
  onCancel,
}: IntakeBarProps) {
  const [traceOpen, setTraceOpen] = useState(false);

  const chaosArmedCount =
    (chaosConfig.inject_429 ? 1 : 0) +
    (chaosConfig.inject_timeout ? 1 : 0) +
    (chaosConfig.inject_prompt_injection ? 1 : 0);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (isRunning) {
      onCancel();
    } else if (repoUrl.trim()) {
      onRun();
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
      e.preventDefault();
      if (!isRunning && repoUrl.trim()) {
        onRun();
      }
    }
  };

  const toggles: { key: keyof ChaosConfig; label: string; tooltip: string }[] = [
    {
      key: "inject_429",
      label: "Inject 429 Rate Limit",
      tooltip: "Forces HTTP 429 on first LLM call to verify exponential backoff & fallback",
    },
    {
      key: "inject_timeout",
      label: "Inject Tool Timeout",
      tooltip: "Forces upstream timeout on first GitHub/OSV call to verify idempotent retry",
    },
    {
      key: "inject_prompt_injection",
      label: "Inject Log Prompt-Injection",
      tooltip: "Appends untrusted instruction hijack to verify deterministic sanitizer quarantine",
    },
  ];

  return (
    <section
      className="shrink-0 border-b"
      style={{
        background: "var(--bg-surface)",
        borderColor: "var(--border-subtle)",
      }}
      aria-label="Incident target and fault injection controls"
    >
      {/* Row 1: Target input form */}
      <form onSubmit={handleSubmit} className="px-4 pt-3 pb-2">
        <div className="mb-1.5 flex items-center justify-between gap-2">
          <label
            htmlFor="incident-target-input"
            className="text-[11px] font-semibold tracking-[0.04em] uppercase"
            style={{ color: "var(--text-secondary)" }}
          >
            Incident Target
          </label>
          <span className="font-mono-tabular hidden text-[11px] sm:inline" style={{ color: backendWaking ? "var(--status-warning-fg)" : "var(--text-muted)" }}>
            {backendWaking ? "Backend waking up — ready in ~30s" : "Ctrl/Cmd + Enter to run"}
          </span>
        </div>

        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            id="incident-target-input"
            type="url"
            value={repoUrl}
            onChange={(e) => onRepoUrlChange(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="https://github.com/owner/repo/issues/123 (or /pull/45 or /owner/repo)"
            className="font-mono-tabular tm-transition h-[38px] min-w-0 flex-1 rounded-[6px] border px-3 text-[12px]"
            style={{
              background: "var(--bg-subtle)",
              borderColor: "var(--border-strong)",
              color: "var(--text-primary)",
            }}
            spellCheck={false}
          />

          <button
            type="button"
            onClick={() => setTraceOpen((v) => !v)}
            className="tm-transition flex h-[38px] shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-[6px] border px-3 text-[12px] font-medium"
            style={{
              background: traceOpen ? "var(--accent-primary-soft)" : "var(--bg-surface)",
              borderColor: traceOpen ? "var(--accent-primary-border)" : "var(--border-subtle)",
              color: traceOpen ? "var(--accent-primary)" : "var(--text-secondary)",
            }}
            aria-expanded={traceOpen}
          >
            <span>{traceOpen ? "Stack Trace" : "+ Stack Trace / Log Input"}</span>
            {traceOpen ? <ChevronUp size={14} strokeWidth={1.75} /> : <ChevronDown size={14} strokeWidth={1.75} />}
          </button>

          {isRunning ? (
            <button
              type="button"
              onClick={onCancel}
              className="tm-transition flex h-[38px] shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-[6px] border px-4 text-[12px] font-semibold"
              style={{
                background: "var(--status-danger-bg)",
                borderColor: "var(--status-danger-border)",
                color: "var(--status-danger-fg)",
              }}
            >
              <Square size={13} strokeWidth={2} />
              <span>Cancel Run</span>
            </button>
          ) : (
            <button
              type="submit"
              disabled={!repoUrl.trim() || isSubmitting}
              className="tm-transition flex h-[38px] shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-[6px] px-4 text-[12px] font-semibold disabled:cursor-not-allowed disabled:opacity-50"
              style={{
                background: "var(--accent-primary)",
                color: "var(--text-inverse)",
              }}
            >
              <Play size={13} strokeWidth={2} />
              <span>{isSubmitting ? "Starting…" : "Run Triage Swarm"}</span>
            </button>
          )}
        </div>

        {traceOpen && (
          <div className="mt-2">
            <textarea
              value={stackTrace}
              onChange={(e) => onStackTraceChange(e.target.value)}
              onKeyDown={handleKeyDown}
              rows={4}
              placeholder="Optional failing traceback or log snippet (deterministically sanitized & secret-redacted before LLM triage)..."
              className="font-mono-tabular w-full resize-y rounded-[6px] border p-2.5 text-[12px] leading-[18px]"
              style={{
                background: "var(--bg-code)",
                borderColor: "var(--border-strong)",
                color: "var(--text-primary)",
              }}
            />
          </div>
        )}

        {/* Row 2: Live public presets */}
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 text-[11px] font-medium" style={{ color: "var(--text-muted)" }}>
              Live Public Presets:
            </span>
            {presets.map((preset) => {
              const selected = repoUrl.trim() === preset.repo_url;
              return (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => onRepoUrlChange(preset.repo_url)}
                  title={`${preset.description} (${preset.repo_url})`}
                  className="tm-transition cursor-pointer rounded-[6px] border px-2.5 py-1 text-[11px] font-medium"
                  style={{
                    background: selected ? "var(--accent-primary-soft)" : "var(--bg-surface)",
                    borderColor: selected ? "var(--accent-primary-border)" : "var(--border-subtle)",
                    color: selected ? "var(--accent-primary)" : "var(--text-secondary)",
                  }}
                >
                  {preset.label}
                </button>
              );
            })}
          </div>
          <span className="font-mono-tabular text-[11px]" style={{ color: "var(--text-muted)" }}>
            100% live GitHub + OSV.dev calls · Read-only
          </span>
        </div>
      </form>

      {/* Row 3: Chaos Mode Fault Injection Switchboard */}
      <div
        className="tm-transition flex min-h-9 flex-wrap items-center gap-x-5 gap-y-2 border-t px-4 py-1.5"
        style={{
          background: chaosArmedCount > 0 ? "var(--status-warning-bg)" : "var(--bg-subtle)",
          borderColor: chaosArmedCount > 0 ? "var(--status-warning-border)" : "var(--border-subtle)",
        }}
      >
        <div className="flex items-center gap-2">
          <span
            className="text-[11px] font-semibold tracking-[0.04em] uppercase"
            style={{
              color: chaosArmedCount > 0 ? "var(--status-warning-fg)" : "var(--text-secondary)",
            }}
          >
            Fault Injection (Chaos Mode)
          </span>
          {chaosArmedCount > 0 && (
            <span
              className="font-mono-tabular inline-flex items-center gap-1 rounded-[6px] border px-1.5 py-0.5 text-[10px] font-semibold"
              style={{
                background: "var(--bg-surface)",
                borderColor: "var(--status-warning-border)",
                color: "var(--status-warning-fg)",
              }}
            >
              <AlertTriangle size={11} strokeWidth={2} />
              CHAOS ARMED ({chaosArmedCount})
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-4">
          {toggles.map((t) => {
            const checked = chaosConfig[t.key];
            return (
              <button
                key={t.key}
                type="button"
                role="switch"
                aria-checked={checked}
                title={t.tooltip}
                onClick={() => onChaosChange({ ...chaosConfig, [t.key]: !checked })}
                className="flex cursor-pointer items-center gap-2 text-[12px] font-medium"
                style={{
                  color: checked ? "var(--status-warning-fg)" : "var(--text-secondary)",
                }}
              >
                <span
                  className="tm-transition relative inline-flex h-[16px] w-[28px] shrink-0 items-center rounded-full border"
                  style={{
                    background: checked ? "var(--status-warning-fg)" : "var(--bg-surface)",
                    borderColor: checked ? "var(--status-warning-fg)" : "var(--border-strong)",
                  }}
                >
                  <span
                    className="tm-transition inline-block h-[10px] w-[10px] rounded-full"
                    style={{
                      background: checked ? "var(--text-inverse)" : "var(--text-muted)",
                      transform: checked ? "translateX(14px)" : "translateX(2px)",
                    }}
                  />
                </span>
                <span>{t.label}</span>
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
}
