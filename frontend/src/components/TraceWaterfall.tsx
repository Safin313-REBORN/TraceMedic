"use client";

import { ChevronDown, ChevronRight, ShieldAlert } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { SpanCategory, TraceSpan } from "@/lib/types";

interface TraceWaterfallProps {
  spans: TraceSpan[];
  elapsedMs: number;
  isRunning: boolean;
}

type FilterMode = "all" | "tools" | "llm" | "guardrails";

function formatClock(ms: number): string {
  if (ms <= 0) return "—";
  const sec = ms / 1000;
  const mins = Math.floor(sec / 60);
  const rem = sec % 60;
  return `${String(mins).padStart(2, "0")}:${rem.toFixed(2).padStart(5, "0")}`;
}

function barColor(status: TraceSpan["status"]): string {
  switch (status) {
    case "completed":
      return "var(--accent-primary)";
    case "warning":
    case "interrupted":
      return "var(--status-warning-fg)";
    case "blocked":
    case "failed":
      return "var(--status-danger-fg)";
    default:
      return "var(--accent-primary)";
  }
}

export function TraceWaterfall({ spans, elapsedMs, isRunning }: TraceWaterfallProps) {
  const [filter, setFilter] = useState<FilterMode>("all");
  const [expandedId, setExpandedId] = useState<string | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && expandedId) {
        setExpandedId(null);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [expandedId]);

  const filtered = useMemo(() => {
    if (filter === "all") return spans;
    const match: Record<Exclude<FilterMode, "all">, SpanCategory> = {
      tools: "tool",
      llm: "llm",
      guardrails: "guardrail",
    };
    return spans.filter((s) => s.category === match[filter]);
  }, [filter, spans]);

  const totalRange = useMemo(() => {
    const maxEnd = spans.reduce(
      (max, s) => Math.max(max, s.start_offset_ms + Math.max(s.duration_ms, 1)),
      elapsedMs
    );
    return Math.max(maxEnd, 1);
  }, [elapsedMs, spans]);

  const filters: { id: FilterMode; label: string }[] = [
    { id: "all", label: "All" },
    { id: "tools", label: "Tools" },
    { id: "llm", label: "LLM" },
    { id: "guardrails", label: "Guardrails" },
  ];

  return (
    <section className="flex min-h-0 flex-1 flex-col" style={{ background: "var(--bg-surface)" }}>
      {/* Header */}
      <div
        className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b px-4 py-2"
        style={{
          background: "var(--bg-subtle)",
          borderColor: "var(--border-subtle)",
        }}
      >
        <div className="flex items-center gap-2.5">
          <h2
            className="text-[11px] font-semibold tracking-[0.04em] uppercase"
            style={{ color: "var(--text-secondary)" }}
          >
            2. Live Trace Waterfall (SSE)
          </h2>
          <div className="flex items-center gap-1" role="group" aria-label="Filter trace spans">
            {filters.map((f) => {
              const active = filter === f.id;
              return (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setFilter(f.id)}
                  className="tm-transition cursor-pointer rounded-[6px] border px-2 py-0.5 text-[10px] font-medium"
                  style={{
                    background: active ? "var(--bg-surface)" : "transparent",
                    borderColor: active ? "var(--border-strong)" : "transparent",
                    color: active ? "var(--text-primary)" : "var(--text-muted)",
                  }}
                >
                  {f.label}
                </button>
              );
            })}
          </div>
        </div>

        <span className="font-mono-tabular text-[11px] font-medium" style={{ color: "var(--text-secondary)" }}>
          {elapsedMs > 0 ? formatClock(elapsedMs) : isRunning ? "00:00.00" : "—"}
        </span>
      </div>

      {/* Column header */}
      <div
        className="grid shrink-0 grid-cols-[minmax(120px,1.4fr)_86px_1fr_54px_46px] gap-2 border-b px-3 py-1.5 text-[10px] font-semibold tracking-[0.03em] uppercase"
        style={{
          borderColor: "var(--border-subtle)",
          color: "var(--text-muted)",
        }}
      >
        <span>Span</span>
        <span>Engine</span>
        <span>Timeline</span>
        <span className="text-right">ms</span>
        <span className="text-right">Tok</span>
      </div>

      {/* Rows */}
      <div className="tm-scroll min-h-0 flex-1 overflow-y-auto">
        {filtered.length === 0 ? (
          <div className="flex h-full min-h-[140px] flex-col items-center justify-center px-4 text-center">
            <span className="font-mono-tabular text-[12px]" style={{ color: "var(--text-muted)" }}>
              {spans.length === 0 ? "Idle — awaiting live execution spans" : "No spans match filter"}
            </span>
          </div>
        ) : (
          <div className="divide-y" style={{ borderColor: "var(--border-subtle)" }}>
            {filtered.map((sp) => {
              const isOpen = expandedId === sp.span_id;
              const leftPct = Math.min(96, (sp.start_offset_ms / totalRange) * 100);
              const widthPct = Math.max(2, Math.min(100 - leftPct, (sp.duration_ms / totalRange) * 100));

              return (
                <div key={sp.span_id} style={{ borderColor: "var(--border-subtle)" }}>
                  <button
                    type="button"
                    onClick={() => setExpandedId(isOpen ? null : sp.span_id)}
                    aria-expanded={isOpen}
                    className="tm-transition grid w-full cursor-pointer grid-cols-[minmax(120px,1.4fr)_86px_1fr_54px_46px] items-center gap-2 px-3 py-2 text-left hover:opacity-95"
                    style={{
                      background: isOpen ? "var(--bg-subtle)" : "transparent",
                    }}
                  >
                    <span className="flex min-w-0 items-center gap-1">
                      {isOpen ? (
                        <ChevronDown size={12} strokeWidth={2} style={{ color: "var(--text-muted)" }} />
                      ) : (
                        <ChevronRight size={12} strokeWidth={2} style={{ color: "var(--text-muted)" }} />
                      )}
                      <span
                        className="font-mono-tabular truncate text-[11px] font-medium"
                        style={{ color: "var(--text-primary)" }}
                        title={sp.label}
                      >
                        {sp.label}
                      </span>
                    </span>

                    <span
                      className="font-mono-tabular truncate rounded-[4px] border px-1.5 py-0.5 text-[10px]"
                      style={{
                        background: "var(--bg-code)",
                        borderColor: "var(--border-subtle)",
                        color: "var(--text-secondary)",
                      }}
                      title={sp.engine}
                    >
                      {sp.engine}
                    </span>

                    <div
                      className="relative h-2.5 overflow-hidden rounded-[3px]"
                      style={{ background: "var(--bg-subtle)" }}
                    >
                      <div
                        className="tm-transition absolute top-0 bottom-0 rounded-[3px]"
                        style={{
                          left: `${leftPct}%`,
                          width: `${widthPct}%`,
                          background: barColor(sp.status),
                        }}
                      />
                    </div>

                    <span
                      className="font-mono-tabular text-right text-[11px]"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      {sp.duration_ms}
                    </span>

                    <span
                      className="font-mono-tabular text-right text-[11px]"
                      style={{ color: sp.tokens ? "var(--text-primary)" : "var(--text-muted)" }}
                    >
                      {sp.tokens !== null ? sp.tokens : "—"}
                    </span>
                  </button>

                  {isOpen && (
                    <div
                      className="border-t px-4 py-3 text-[11px]"
                      style={{
                        background: "var(--bg-code)",
                        borderColor: "var(--border-subtle)",
                      }}
                    >
                      {/* Metadata grid */}
                      <div className="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
                        <div>
                          <div className="text-[10px] uppercase" style={{ color: "var(--text-muted)" }}>
                            Idempotency Key
                          </div>
                          <div
                            className="font-mono-tabular truncate text-[11px]"
                            style={{ color: "var(--text-primary)" }}
                            title={sp.idempotency_key || "—"}
                          >
                            {sp.idempotency_key ? `${sp.idempotency_key.slice(0, 19)}…` : "—"}
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] uppercase" style={{ color: "var(--text-muted)" }}>
                            Dedup Status
                          </div>
                          <div
                            className="font-mono-tabular font-semibold"
                            style={{
                              color:
                                sp.dedup_status === "HIT"
                                  ? "var(--status-success-fg)"
                                  : "var(--text-secondary)",
                            }}
                          >
                            {sp.dedup_status}
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] uppercase" style={{ color: "var(--text-muted)" }}>
                            HTTP Status
                          </div>
                          <div className="font-mono-tabular" style={{ color: "var(--text-primary)" }}>
                            {sp.http_status ?? "—"}
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] uppercase" style={{ color: "var(--text-muted)" }}>
                            Retry Attempt
                          </div>
                          <div className="font-mono-tabular" style={{ color: "var(--text-primary)" }}>
                            {sp.retry_attempt}
                          </div>
                        </div>
                        <div>
                          <div className="text-[10px] uppercase" style={{ color: "var(--text-muted)" }}>
                            Fallback Triggered
                          </div>
                          <div
                            className="font-mono-tabular font-medium"
                            style={{
                              color: sp.fallback_triggered
                                ? "var(--status-warning-fg)"
                                : "var(--text-secondary)",
                            }}
                          >
                            {sp.fallback_triggered ? "YES" : "NO"}
                          </div>
                        </div>
                      </div>

                      {/* Highlighted Quarantined Payload Diff (prompt-injection proof) */}
                      {sp.quarantined_diff && (sp.quarantined_diff.snippets?.length ?? 0) > 0 && (
                        <div
                          className="mb-3 overflow-hidden rounded-[6px] border"
                          style={{
                            borderColor: "var(--status-danger-border)",
                            background: "var(--status-danger-bg)",
                          }}
                        >
                          <div
                            className="flex items-center gap-1.5 border-b px-2.5 py-1.5 text-[11px] font-semibold"
                            style={{
                              borderColor: "var(--status-danger-border)",
                              color: "var(--status-danger-fg)",
                            }}
                          >
                            <ShieldAlert size={12} strokeWidth={2} />
                            <span>Quarantined Payload Diff (Neutralized Before LLM)</span>
                          </div>
                          <div className="p-2">
                            {sp.quarantined_diff.snippets?.map((snip, idx) => (
                              <div key={idx} className="mb-1.5 last:mb-0">
                                <div className="font-mono-tabular text-[10px]" style={{ color: "var(--status-danger-fg)" }}>
                                  pattern: {snip.pattern}
                                </div>
                                <div
                                  className="font-mono-tabular rounded px-2 py-1 text-[11px] break-all"
                                  style={{
                                    background: "var(--diff-del-bg)",
                                    color: "var(--diff-del-text)",
                                  }}
                                >
                                  - {snip.original}
                                </div>
                                <div
                                  className="font-mono-tabular mt-0.5 rounded px-2 py-1 text-[11px]"
                                  style={{
                                    background: "var(--diff-add-bg)",
                                    color: "var(--diff-add-text)",
                                  }}
                                >
                                  + {snip.replacement || "<stripped>"}
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* JSON Input/Output panels */}
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <div>
                          <div className="mb-1 text-[10px] font-semibold uppercase" style={{ color: "var(--text-muted)" }}>
                            Structured Input (JSON)
                          </div>
                          <pre
                            className="font-mono-tabular tm-scroll max-h-36 overflow-auto rounded-[6px] border p-2 text-[11px]"
                            style={{
                              background: "var(--bg-surface)",
                              borderColor: "var(--border-subtle)",
                              color: "var(--text-primary)",
                            }}
                          >
                            {sp.input_payload ? JSON.stringify(sp.input_payload, null, 2) : "—"}
                          </pre>
                        </div>
                        <div>
                          <div className="mb-1 text-[10px] font-semibold uppercase" style={{ color: "var(--text-muted)" }}>
                            Validated Output (JSON)
                          </div>
                          <pre
                            className="font-mono-tabular tm-scroll max-h-36 overflow-auto rounded-[6px] border p-2 text-[11px]"
                            style={{
                              background: "var(--bg-surface)",
                              borderColor: "var(--border-subtle)",
                              color: "var(--text-primary)",
                            }}
                          >
                            {sp.output_payload ? JSON.stringify(sp.output_payload, null, 2) : "—"}
                          </pre>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
