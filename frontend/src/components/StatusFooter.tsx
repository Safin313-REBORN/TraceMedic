"use client";

import { Check, Copy, Info } from "lucide-react";
import { useState } from "react";
import type { StreamConnectionState } from "@/lib/types";

interface StatusFooterProps {
  threadId: string;
  streamState: StreamConnectionState;
  elapsedMs: number;
  retryCount: number;
  totalTokens: number;
  onOpenDisclosures: () => void;
}

export function StatusFooter({
  threadId,
  streamState,
  elapsedMs,
  retryCount,
  totalTokens,
  onOpenDisclosures,
}: StatusFooterProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    if (!threadId) return;
    try {
      await navigator.clipboard.writeText(threadId);
      setCopied(true);
      setTimeout(() => setCopied(false), 1400);
    } catch {
      // Ignore
    }
  };

  const dotColor =
    streamState === "connected"
      ? "var(--status-success-fg)"
      : streamState === "reconnecting"
        ? "var(--status-warning-fg)"
        : "var(--text-muted)";

  const streamLabel =
    streamState === "connected"
      ? "Connected (SSE)"
      : streamState === "reconnecting"
        ? "Reconnecting"
        : "Idle";

  return (
    <footer
      className="flex h-8 shrink-0 items-center justify-between gap-3 border-t px-4 text-[11px]"
      style={{
        background: "var(--bg-surface)",
        borderColor: "var(--border-subtle)",
        color: "var(--text-secondary)",
      }}
    >
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={handleCopy}
          disabled={!threadId}
          className="font-mono-tabular flex cursor-pointer items-center gap-1 disabled:cursor-default"
          style={{ color: threadId ? "var(--text-primary)" : "var(--text-muted)" }}
          title={threadId ? "Copy thread_id" : "No active thread"}
        >
          <span>Thread: {threadId || "—"}</span>
          {threadId && (copied ? <Check size={11} strokeWidth={2} /> : <Copy size={11} strokeWidth={1.75} />)}
        </button>

        <span className="hidden items-center gap-1.5 sm:flex">
          <span className="h-2 w-2 rounded-full" style={{ background: dotColor }} />
          <span>Stream: {streamLabel}</span>
        </span>
      </div>

      <div className="font-mono-tabular hidden items-center gap-2 md:flex" style={{ color: "var(--text-muted)" }}>
        <span>Elapsed: {elapsedMs > 0 ? `${(elapsedMs / 1000).toFixed(2)}s` : "—"}</span>
        <span>·</span>
        <span>Retries: {retryCount}</span>
        <span>·</span>
        <span>Tokens: {totalTokens > 0 ? totalTokens.toLocaleString() : "—"}</span>
      </div>

      <button
        type="button"
        onClick={onOpenDisclosures}
        className="tm-transition flex shrink-0 cursor-pointer items-center gap-1 font-medium hover:underline"
        style={{ color: "var(--text-secondary)" }}
      >
        <Info size={12} strokeWidth={1.75} />
        <span className="hidden sm:inline">Architecture &amp; Third-Party Disclosures</span>
        <span className="sm:hidden">Disclosures</span>
      </button>
    </footer>
  );
}
