"use client";

import {
  CheckCircle2,
  Database,
  FileCode2,
  Lock,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";
import type { DagNodeState, DagNodeStatus } from "@/lib/types";

interface OrchestrationDagProps {
  nodes: Record<string, DagNodeState>;
  retryCount: number;
  maxRetries?: number;
}

function nodeColors(status: DagNodeStatus) {
  switch (status) {
    case "running":
      return {
        bg: "var(--accent-primary-soft)",
        border: "var(--accent-primary)",
        borderStyle: "solid" as const,
        borderWidth: "1.5px",
        fg: "var(--accent-primary)",
      };
    case "retrying":
      return {
        bg: "var(--status-warning-bg)",
        border: "var(--status-warning-border)",
        borderStyle: "solid" as const,
        borderWidth: "1.5px",
        fg: "var(--status-warning-fg)",
      };
    case "interrupted":
      return {
        bg: "var(--status-warning-bg)",
        border: "var(--status-warning-fg)",
        borderStyle: "solid" as const,
        borderWidth: "1.5px",
        fg: "var(--status-warning-fg)",
      };
    case "completed":
      return {
        bg: "var(--status-success-bg)",
        border: "var(--status-success-border)",
        borderStyle: "solid" as const,
        borderWidth: "1px",
        fg: "var(--status-success-fg)",
      };
    case "blocked":
    case "failed":
      return {
        bg: "var(--status-danger-bg)",
        border: "var(--status-danger-border)",
        borderStyle: "solid" as const,
        borderWidth: "1.5px",
        fg: "var(--status-danger-fg)",
      };
    default:
      return {
        bg: "var(--bg-surface)",
        border: "var(--border-strong)",
        borderStyle: "dashed" as const,
        borderWidth: "1px",
        fg: "var(--text-muted)",
      };
  }
}

function StatusIcon({ status }: { status: DagNodeStatus }) {
  switch (status) {
    case "running":
      return (
        <span
          className="tm-pulse-dot h-2 w-2 shrink-0 rounded-full"
          style={{ background: "var(--accent-primary)" }}
        />
      );
    case "completed":
      return <CheckCircle2 size={13} strokeWidth={2} style={{ color: "var(--status-success-fg)" }} />;
    case "retrying":
      return <RefreshCw size={12} strokeWidth={2} style={{ color: "var(--status-warning-fg)" }} />;
    case "interrupted":
      return <Lock size={12} strokeWidth={2} style={{ color: "var(--status-warning-fg)" }} />;
    case "blocked":
    case "failed":
      return <XCircle size={13} strokeWidth={2} style={{ color: "var(--status-danger-fg)" }} />;
    default:
      return (
        <span
          className="h-2 w-2 shrink-0 rounded-full border"
          style={{ borderColor: "var(--border-strong)" }}
        />
      );
  }
}

function NodeCard({
  index,
  title,
  tag,
  state,
  icon,
  compact = false,
}: {
  index?: string;
  title: string;
  tag: string;
  state: DagNodeState;
  icon: React.ReactNode;
  compact?: boolean;
}) {
  const c = nodeColors(state.status);
  return (
    <div
      className="tm-transition flex flex-col justify-between rounded-[6px] px-2.5 py-2"
      style={{
        background: c.bg,
        borderColor: c.border,
        borderStyle: c.borderStyle,
        borderWidth: c.borderWidth,
        minHeight: compact ? 44 : 60,
      }}
    >
      <div className="flex items-center justify-between gap-1.5">
        <div className="flex min-w-0 items-center gap-1.5">
          <StatusIcon status={state.status} />
          <span
            className="truncate text-[11px] font-semibold"
            style={{ color: state.status === "idle" ? "var(--text-secondary)" : "var(--text-primary)" }}
          >
            {index ? `${index} ` : ""}
            {title}
          </span>
        </div>
        <span
          className="font-mono-tabular shrink-0 rounded-[4px] border px-1 py-0.5 text-[9px] font-semibold"
          style={{
            background: "var(--bg-surface)",
            borderColor: "var(--border-subtle)",
            color: "var(--text-secondary)",
          }}
        >
          {tag}
        </span>
      </div>

      <div className="mt-1 flex items-center justify-between gap-2">
        <span className="flex items-center gap-1 truncate text-[10px]" style={{ color: "var(--text-muted)" }}>
          {icon}
          <span className="truncate">{state.detail || (state.status === "idle" ? "Idle" : state.status)}</span>
        </span>
        {state.latency_ms !== null && (
          <span className="font-mono-tabular shrink-0 text-[10px]" style={{ color: "var(--text-secondary)" }}>
            {state.latency_ms}ms
          </span>
        )}
      </div>
    </div>
  );
}

export function OrchestrationDag({ nodes, retryCount, maxRetries = 3 }: OrchestrationDagProps) {
  const intake = nodes.intake ?? { status: "idle", latency_ms: null, detail: null };
  const triage = nodes.triage ?? { status: "idle", latency_ms: null, detail: null };
  const codeReader = nodes.code_reader ?? { status: "idle", latency_ms: null, detail: null };
  const osvAudit = nodes.osv_audit ?? { status: "idle", latency_ms: null, detail: null };
  const patchVerifier = nodes.patch_verifier ?? { status: "idle", latency_ms: null, detail: null };
  const policyGate = nodes.policy_gate ?? { status: "idle", latency_ms: null, detail: null };

  const retryActive = retryCount > 0 || patchVerifier.status === "retrying";

  return (
    <section
      className="shrink-0 border-b px-4 py-3"
      style={{
        background: "var(--bg-canvas)",
        borderColor: "var(--border-subtle)",
      }}
    >
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <h2
          className="text-[11px] font-semibold tracking-[0.04em] uppercase"
          style={{ color: "var(--text-secondary)" }}
        >
          1. Orchestration Graph (5-Node Cyclic)
        </h2>
        <span
          className="font-mono-tabular rounded-[6px] border px-1.5 py-0.5 text-[10px] font-medium"
          style={{
            background: retryActive
              ? "var(--status-warning-bg)"
              : patchVerifier.status === "completed"
                ? "var(--status-success-bg)"
                : "var(--status-neutral-bg)",
            borderColor: retryActive
              ? "var(--status-warning-border)"
              : patchVerifier.status === "completed"
                ? "var(--status-success-border)"
                : "var(--status-neutral-border)",
            color: retryActive
              ? "var(--status-warning-fg)"
              : patchVerifier.status === "completed"
                ? "var(--status-success-fg)"
                : "var(--status-neutral-fg)",
          }}
        >
          Retry {retryCount}/{maxRetries}
        </span>
      </div>

      {/* Top row: 01 Intake -> 02 Triage -> 03 Parallel Fan-out */}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_14px_1fr_14px_1.25fr] sm:items-center">
        <NodeCard
          index="01"
          title="Intake & Sanitizer"
          tag="DET"
          state={intake}
          icon={<ShieldCheck size={11} strokeWidth={1.75} />}
        />

        <div className="hidden items-center justify-center sm:flex" aria-hidden="true">
          <svg width="14" height="12" viewBox="0 0 14 12">
            <path d="M0 6H12M8.5 2.5L12 6L8.5 9.5" stroke="var(--border-strong)" strokeWidth="1.4" fill="none" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>

        <NodeCard
          index="02"
          title="Triage Agent"
          tag="LLM"
          state={triage}
          icon={<Sparkles size={11} strokeWidth={1.75} />}
        />

        <div className="hidden items-center justify-center sm:flex" aria-hidden="true">
          <svg width="14" height="24" viewBox="0 0 14 24">
            <path d="M0 12H5L12 5M5 12L12 19" stroke="var(--border-strong)" strokeWidth="1.4" fill="none" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>

        <div className="flex flex-col gap-1.5">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-medium" style={{ color: "var(--text-muted)" }}>
              03 Parallel Investigators
            </span>
            <span
              className="font-mono-tabular rounded-[4px] border px-1 text-[9px] font-semibold"
              style={{
                background: "var(--bg-surface)",
                borderColor: "var(--border-subtle)",
                color: "var(--text-secondary)",
              }}
            >
              MCP ×2
            </span>
          </div>
          <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-1">
            <NodeCard
              title="Code Reader"
              tag="GH"
              state={codeReader}
              icon={<FileCode2 size={10} strokeWidth={1.75} />}
              compact
            />
            <NodeCard
              title="OSV.dev"
              tag="OSV"
              state={osvAudit}
              icon={<ShieldAlert size={10} strokeWidth={1.75} />}
              compact
            />
          </div>
        </div>
      </div>

      {/* Connector SVG with cyclic feedback loop indicator */}
      <div className="my-1.5 flex items-center justify-between px-2">
        <div className="flex items-center gap-1.5 text-[10px]" style={{ color: retryActive ? "var(--status-warning-fg)" : "var(--text-muted)" }}>
          <RefreshCw size={11} strokeWidth={1.75} />
          <span className="font-mono-tabular">
            cyclic loop: patch_architect ⇄ sandbox_verifier (max {maxRetries})
          </span>
        </div>
        <svg width="24" height="12" viewBox="0 0 24 12" aria-hidden="true" className="hidden sm:block">
          <path d="M22 0V5C22 6.5 20.5 8 19 8H4M7.5 4.5L4 8L7.5 11.5" stroke="var(--border-strong)" strokeWidth="1.3" fill="none" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </div>

      {/* Bottom row: 05 Policy Gate <- 04 Patch <-> Verifier (reads 04 -> 05 when stacked on mobile) */}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_18px_1.25fr] sm:items-center">
        <div className="order-2 sm:order-1">
          <NodeCard
            index="05"
            title="Policy Gate"
            tag={policyGate.status === "interrupted" ? "CHECKPOINT" : "HITL"}
            state={policyGate}
            icon={<Database size={11} strokeWidth={1.75} />}
          />
        </div>

        <div className="hidden items-center justify-center sm:order-2 sm:flex" aria-hidden="true">
          <svg width="18" height="12" viewBox="0 0 18 12">
            <path d="M18 6H3M6.5 2.5L3 6L6.5 9.5" stroke="var(--border-strong)" strokeWidth="1.4" fill="none" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>

        <div className="order-1 sm:order-3">
          <NodeCard
            index="04"
            title="Patch ⇄ Verifier"
            tag="AST+RUFF"
            state={patchVerifier}
            icon={<RefreshCw size={11} strokeWidth={1.75} />}
          />
        </div>
      </div>
    </section>
  );
}
