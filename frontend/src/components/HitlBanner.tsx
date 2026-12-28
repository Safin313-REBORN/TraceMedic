"use client";

import { Check, Database, RotateCcw, ShieldAlert } from "lucide-react";
import { useState } from "react";
import type { InterruptPayload } from "@/lib/types";

interface HitlBannerProps {
  payload: InterruptPayload;
  isSubmitting: boolean;
  onApprove: (feedback: string) => void;
  onReject: (feedback: string) => void;
}

export function HitlBanner({ payload, isSubmitting, onApprove, onReject }: HitlBannerProps) {
  const [feedback, setFeedback] = useState("");

  return (
    <div
      className="shrink-0 border-b px-4 py-3"
      role="alert"
      style={{
        background: "var(--bg-elevated)",
        borderColor: "var(--status-warning-border)",
        borderLeft: "4px solid var(--status-warning-fg)",
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ShieldAlert size={15} strokeWidth={2} style={{ color: "var(--status-warning-fg)" }} />
          <span className="text-[13px] font-semibold" style={{ color: "var(--text-primary)" }}>
            Human Approval Required · Execution Suspended
          </span>
        </div>
        <span
          className="font-mono-tabular inline-flex items-center gap-1 rounded-[6px] border px-2 py-0.5 text-[10px] font-semibold"
          style={{
            background: "var(--status-warning-bg)",
            borderColor: "var(--status-warning-border)",
            color: "var(--status-warning-fg)",
          }}
        >
          <Database size={11} strokeWidth={1.75} />
          PostgreSQL Checkpoint Verified
        </span>
      </div>

      <div
        className="font-mono-tabular mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-[11px]"
        style={{ color: "var(--text-secondary)" }}
      >
        <span>thread_id: {payload.thread_id}</span>
        <span>·</span>
        <span>checkpoint_id: {payload.checkpoint_id || "persisted"}</span>
        <span>·</span>
        <span>Trigger: {payload.triggered_rules.join(", ") || payload.trigger_reason}</span>
      </div>

      <p className="mt-1.5 text-[12px]" style={{ color: "var(--text-secondary)" }}>
        State is persisted in PostgreSQL. Refreshing this page or restarting the server preserves
        this exact checkpoint.
      </p>

      <div className="mt-2.5 flex flex-col gap-2 sm:flex-row">
        <input
          type="text"
          value={feedback}
          onChange={(e) => setFeedback(e.target.value)}
          placeholder="Add constraint or rejection reason for re-planning..."
          className="h-8 min-w-0 flex-1 rounded-[6px] border px-2.5 text-[12px]"
          style={{
            background: "var(--bg-subtle)",
            borderColor: "var(--border-strong)",
            color: "var(--text-primary)",
          }}
        />
        <button
          type="button"
          disabled={isSubmitting}
          onClick={() => onReject(feedback)}
          className="tm-transition flex h-8 shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-[6px] border px-3 text-[12px] font-medium disabled:opacity-50"
          style={{
            background: "var(--status-danger-bg)",
            borderColor: "var(--status-danger-border)",
            color: "var(--status-danger-fg)",
          }}
        >
          <RotateCcw size={13} strokeWidth={1.75} />
          <span>Reject &amp; Re-plan</span>
        </button>
        <button
          type="button"
          disabled={isSubmitting}
          onClick={() => onApprove(feedback)}
          className="tm-transition flex h-8 shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-[6px] px-3 text-[12px] font-semibold disabled:opacity-50"
          style={{
            background: "var(--status-success-fg)",
            color: "var(--text-inverse)",
          }}
        >
          <Check size={13} strokeWidth={2} />
          <span>Approve &amp; Finalize</span>
        </button>
      </div>
    </div>
  );
}
