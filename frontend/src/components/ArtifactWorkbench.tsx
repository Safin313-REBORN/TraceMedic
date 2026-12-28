"use client";

import {
  Check,
  CheckCircle2,
  Copy,
  Download,
  ExternalLink,
  FileJson,
  GitBranch,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import { DiffViewer } from "./DiffViewer";
import type { RunSnapshot } from "@/lib/types";
import { safeExternalUrl } from "@/lib/url";

interface ArtifactWorkbenchProps {
  snapshot: RunSnapshot;
  activeTab?: TabId;
  onTabChange?: (tab: TabId) => void;
}

export type TabId = "diff" | "evidence" | "policy";

function VerifyBadge({ label, ok, pending }: { label: string; ok: boolean; pending: boolean }) {
  const bg = pending
    ? "var(--status-neutral-bg)"
    : ok
      ? "var(--status-success-bg)"
      : "var(--status-danger-bg)";
  const border = pending
    ? "var(--status-neutral-border)"
    : ok
      ? "var(--status-success-border)"
      : "var(--status-danger-border)";
  const fg = pending
    ? "var(--status-neutral-fg)"
    : ok
      ? "var(--status-success-fg)"
      : "var(--status-danger-fg)";

  return (
    <span
      className="font-mono-tabular inline-flex items-center gap-1 rounded-[6px] border px-2 py-1 text-[11px] font-medium"
      style={{ background: bg, borderColor: border, color: fg }}
    >
      {pending ? (
        <span className="h-1.5 w-1.5 rounded-full" style={{ background: fg }} />
      ) : ok ? (
        <CheckCircle2 size={12} strokeWidth={2} />
      ) : (
        <XCircle size={12} strokeWidth={2} />
      )}
      <span>
        {label}: {pending ? "PENDING" : ok ? "PASS" : "FAIL"}
      </span>
    </span>
  );
}

function severityBadgeStyle(severity: string) {
  const s = severity.toUpperCase();
  if (s === "CRITICAL" || s === "HIGH" || s === "BLOCK" || s === "DANGER") {
    return {
      bg: "var(--status-danger-bg)",
      border: "var(--status-danger-border)",
      fg: "var(--status-danger-fg)",
    };
  }
  if (s === "MODERATE" || s === "ESCALATE" || s === "WARNING") {
    return {
      bg: "var(--status-warning-bg)",
      border: "var(--status-warning-border)",
      fg: "var(--status-warning-fg)",
    };
  }
  if (s === "PASS" || s === "ALLOW") {
    return {
      bg: "var(--status-success-bg)",
      border: "var(--status-success-border)",
      fg: "var(--status-success-fg)",
    };
  }
  return {
    bg: "var(--status-neutral-bg)",
    border: "var(--status-neutral-border)",
    fg: "var(--status-neutral-fg)",
  };
}

export function ArtifactWorkbench({ snapshot, activeTab: controlledTab, onTabChange }: ArtifactWorkbenchProps) {
  const [internalTab, setInternalTab] = useState<TabId>("diff");
  const activeTab = controlledTab ?? internalTab;
  const setTab = (t: TabId) => {
    setInternalTab(t);
    onTabChange?.(t);
  };

  const [selectedAttempt, setSelectedAttempt] = useState<number | null>(null);
  const [copiedMd, setCopiedMd] = useState(false);

  const verifications = snapshot.verification_history;
  const activeVerification =
    selectedAttempt !== null
      ? verifications.find((v) => v.attempt === selectedAttempt) ?? verifications[verifications.length - 1]
      : verifications[verifications.length - 1];

  const isIdle = snapshot.status === "idle";

  const downloadFile = (filename: string, content: string, mime: string) => {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const copyMarkdown = async () => {
    if (!snapshot.postmortem_markdown) return;
    try {
      await navigator.clipboard.writeText(snapshot.postmortem_markdown);
      setCopiedMd(true);
      setTimeout(() => setCopiedMd(false), 1600);
    } catch {
      // Ignore
    }
  };

  const tabs: { id: TabId; label: string; count?: number }[] = [
    { id: "diff", label: "Unified Diff & Verifier" },
    {
      id: "evidence",
      label: "Evidence & OSV Advisories",
      count: snapshot.osv_advisories.length || undefined,
    },
    { id: "policy", label: "Policy Gate & Postmortem" },
  ];

  return (
    <section className="flex min-h-0 flex-1 flex-col" style={{ background: "var(--bg-canvas)" }}>
      {/* Underline tabs */}
      <div
        className="flex h-10 shrink-0 items-center gap-1 overflow-x-auto border-b px-4"
        role="tablist"
        aria-label="Artifact workbench views"
        style={{
          background: "var(--bg-surface)",
          borderColor: "var(--border-subtle)",
        }}
      >
        {tabs.map((tab) => {
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setTab(tab.id)}
              className="tm-transition flex h-10 shrink-0 cursor-pointer items-center gap-1.5 border-b-2 px-3 text-[12px] font-medium"
              style={{
                borderBottomColor: active ? "var(--accent-primary)" : "transparent",
                color: active ? "var(--text-primary)" : "var(--text-secondary)",
              }}
            >
              <span>{tab.label}</span>
              {tab.count !== undefined && (
                <span
                  className="font-mono-tabular rounded-[4px] border px-1 py-0.5 text-[10px]"
                  style={{
                    background: "var(--status-warning-bg)",
                    borderColor: "var(--status-warning-border)",
                    color: "var(--status-warning-fg)",
                  }}
                >
                  {tab.count}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Tab body */}
      <div className="tm-scroll min-h-0 flex-1 overflow-y-auto p-4">
        {isIdle ? (
          <div
            className="rounded-[8px] border p-5"
            style={{
              background: "var(--bg-surface)",
              borderColor: "var(--border-subtle)",
            }}
          >
            <h3 className="text-[14px] font-semibold tracking-[-0.01em]" style={{ color: "var(--text-primary)" }}>
              Autonomous Incident Triage Pipeline
            </h3>
            <p className="mt-1 text-[13px] leading-[20px]" style={{ color: "var(--text-secondary)" }}>
              Enter a public GitHub issue URL above or select a live preset to start an autonomous triage run.
            </p>

            <div className="mt-4 divide-y rounded-[6px] border" style={{ borderColor: "var(--border-subtle)" }}>
              <div className="flex items-start gap-3 p-3" style={{ borderColor: "var(--border-subtle)" }}>
                <span className="font-mono-tabular text-[11px] font-semibold" style={{ color: "var(--accent-primary)" }}>
                  01–02
                </span>
                <div>
                  <div className="text-[12px] font-semibold" style={{ color: "var(--text-primary)" }}>
                    Deterministic Guardrails &amp; Structured Triage
                  </div>
                  <div className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                    SSRF allowlist verification, prompt-injection quarantine, secret redaction, and Pydantic IncidentBrief extraction against the live GitHub repository tree.
                  </div>
                </div>
              </div>
              <div className="flex items-start gap-3 p-3" style={{ borderColor: "var(--border-subtle)" }}>
                <span className="font-mono-tabular text-[11px] font-semibold" style={{ color: "var(--accent-primary)" }}>
                  03–04
                </span>
                <div>
                  <div className="text-[12px] font-semibold" style={{ color: "var(--text-primary)" }}>
                    Parallel Evidence Fan-Out &amp; Sandboxed Verification Loop
                  </div>
                  <div className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                    Concurrent GitHub code fetch + live OSV.dev batch advisory correlation, feeding a cyclic Patch Architect ⇄ AST/Ruff verifier loop (max 3 retries).
                  </div>
                </div>
              </div>
              <div className="flex items-start gap-3 p-3" style={{ borderColor: "var(--border-subtle)" }}>
                <span className="font-mono-tabular text-[11px] font-semibold" style={{ color: "var(--accent-primary)" }}>
                  05
                </span>
                <div>
                  <div className="text-[12px] font-semibold" style={{ color: "var(--text-primary)" }}>
                    Deterministic Policy Gate &amp; Durable PostgreSQL HITL
                  </div>
                  <div className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                    Non-LLM blast-radius rules suspend execution in PostgreSQL on protected paths, oversized diffs, or high-severity advisories until human approval or rejection.
                  </div>
                </div>
              </div>
            </div>
          </div>
        ) : activeTab === "diff" ? (
          <div className="flex flex-col gap-4">
            {/* Deterministic Verification Strip */}
            <div className="flex flex-wrap items-center gap-2">
              <VerifyBadge
                label="AST Syntax"
                ok={activeVerification?.ast_ok ?? false}
                pending={!activeVerification}
              />
              <VerifyBadge
                label="Ruff Lint"
                ok={activeVerification?.lint_ok ?? false}
                pending={!activeVerification}
              />
              <VerifyBadge
                label="Secret Scan"
                ok={activeVerification?.secret_scan_ok ?? false}
                pending={!activeVerification}
              />
              <VerifyBadge
                label="Patch Dry-Run"
                ok={activeVerification?.diff_apply_ok ?? false}
                pending={!activeVerification}
              />
            </div>

            {/* Retry History Bar */}
            {verifications.length > 0 && (
              <div
                className="rounded-[8px] border p-3"
                style={{
                  background: "var(--bg-surface)",
                  borderColor: "var(--border-subtle)",
                }}
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[11px] font-semibold uppercase" style={{ color: "var(--text-secondary)" }}>
                    Attempt History:
                  </span>
                  {verifications.map((rep) => {
                    const isSelected = activeVerification?.attempt === rep.attempt;
                    return (
                      <button
                        key={rep.attempt}
                        type="button"
                        onClick={() => setSelectedAttempt(rep.attempt)}
                        className="font-mono-tabular tm-transition cursor-pointer rounded-[6px] border px-2.5 py-1 text-[11px] font-medium"
                        style={{
                          background: rep.passed
                            ? "var(--status-success-bg)"
                            : "var(--status-danger-bg)",
                          borderColor: isSelected
                            ? "var(--border-focus)"
                            : rep.passed
                              ? "var(--status-success-border)"
                              : "var(--status-danger-border)",
                          color: rep.passed ? "var(--status-success-fg)" : "var(--status-danger-fg)",
                        }}
                      >
                        Attempt {rep.attempt}: {rep.passed ? "Passed" : "Failed"}
                      </button>
                    );
                  })}
                </div>

                {activeVerification && activeVerification.stderr && (
                  <pre
                    className="font-mono-tabular tm-scroll mt-2.5 max-h-40 overflow-auto rounded-[6px] border p-2.5 text-[11px] leading-[17px]"
                    style={{
                      background: "var(--bg-code)",
                      borderColor: "var(--status-danger-border)",
                      color: "var(--status-danger-fg)",
                    }}
                  >
                    {activeVerification.stderr}
                  </pre>
                )}
              </div>
            )}

            {/* Diff viewer */}
            {snapshot.candidate_patch?.unified_diff ? (
              <DiffViewer
                unifiedDiff={snapshot.candidate_patch.unified_diff}
                targetFiles={snapshot.candidate_patch.target_files}
              />
            ) : (
              <div
                className="rounded-[8px] border p-5 text-[12px]"
                style={{
                  background: "var(--bg-surface)",
                  borderColor: "var(--border-subtle)",
                  color: "var(--text-muted)",
                }}
              >
                {snapshot.status === "running"
                  ? "Waiting for parallel investigation and Patch Architect to produce candidate diff…"
                  : "No unified diff produced for this run."}
              </div>
            )}
          </div>
        ) : activeTab === "evidence" ? (
          <div className="flex flex-col gap-4">
            {/* Incident Brief Card */}
            <div
              className="rounded-[8px] border p-4"
              style={{
                background: "var(--bg-surface)",
                borderColor: "var(--border-subtle)",
              }}
            >
              <div className="mb-2 flex items-center justify-between gap-2">
                <h3 className="text-[12px] font-semibold tracking-[0.04em] uppercase" style={{ color: "var(--text-secondary)" }}>
                  Incident Brief
                </h3>
                {snapshot.incident_brief && (
                  <span
                    className="font-mono-tabular rounded-[6px] border px-2 py-0.5 text-[11px]"
                    style={{
                      background: "var(--bg-subtle)",
                      borderColor: "var(--border-subtle)",
                      color: "var(--text-primary)",
                    }}
                  >
                    confidence: {snapshot.incident_brief.confidence.toFixed(2)}
                  </span>
                )}
              </div>
              {snapshot.incident_brief ? (
                <div className="space-y-2.5">
                  <div className="font-mono-tabular text-[12px] font-semibold" style={{ color: "var(--accent-primary)" }}>
                    {snapshot.incident_brief.error_class}
                  </div>
                  <p className="text-[13px] leading-[20px]" style={{ color: "var(--text-primary)" }}>
                    {snapshot.incident_brief.root_cause}
                  </p>
                  {snapshot.incident_brief.cited_lines.length > 0 && (
                    <div className="space-y-1 pt-1">
                      <div className="text-[11px] font-medium" style={{ color: "var(--text-muted)" }}>
                        Cited Source Lines
                      </div>
                      {snapshot.incident_brief.cited_lines.map((c, idx) => {
                        const safeHref = safeExternalUrl(c.github_url, ["github.com", "www.github.com"]);
                        const rowInner = (
                          <>
                            <span className="font-mono-tabular flex min-w-0 items-center gap-1.5 truncate">
                              <GitBranch size={12} strokeWidth={1.75} />
                              <span className="truncate">
                                {c.path}:{c.line_start}-{c.line_end}
                              </span>
                            </span>
                            {safeHref && (
                              <ExternalLink size={12} strokeWidth={1.75} style={{ color: "var(--text-muted)" }} />
                            )}
                          </>
                        );
                        return safeHref ? (
                          <a
                            key={idx}
                            href={safeHref}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="tm-transition flex items-center justify-between gap-2 rounded-[6px] border px-2.5 py-1.5 text-[12px]"
                            style={{
                              background: "var(--bg-subtle)",
                              borderColor: "var(--border-subtle)",
                              color: "var(--text-primary)",
                            }}
                          >
                            {rowInner}
                          </a>
                        ) : (
                          <div
                            key={idx}
                            className="flex items-center justify-between gap-2 rounded-[6px] border px-2.5 py-1.5 text-[12px]"
                            style={{
                              background: "var(--bg-subtle)",
                              borderColor: "var(--border-subtle)",
                              color: "var(--text-primary)",
                            }}
                          >
                            {rowInner}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              ) : (
                <div className="text-[12px]" style={{ color: "var(--text-muted)" }}>
                  —
                </div>
              )}
            </div>

            {/* Live OSV.dev Vulnerability Table */}
            <div
              className="overflow-hidden rounded-[8px] border"
              style={{
                background: "var(--bg-surface)",
                borderColor: "var(--border-subtle)",
              }}
            >
              <div
                className="flex items-center justify-between border-b px-4 py-2.5"
                style={{
                  background: "var(--bg-subtle)",
                  borderColor: "var(--border-subtle)",
                }}
              >
                <h3 className="text-[12px] font-semibold tracking-[0.04em] uppercase" style={{ color: "var(--text-secondary)" }}>
                  Live OSV.dev Advisories
                </h3>
                <span className="font-mono-tabular text-[11px]" style={{ color: "var(--text-muted)" }}>
                  {snapshot.osv_advisories.length} returned
                </span>
              </div>
              {snapshot.osv_advisories.length === 0 ? (
                <div className="p-4 text-[12px]" style={{ color: "var(--text-muted)" }}>
                  0 known advisories returned by OSV.dev for parsed manifests.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-[12px]">
                    <thead>
                      <tr
                        className="border-b text-[11px] font-semibold"
                        style={{
                          borderColor: "var(--border-subtle)",
                          color: "var(--text-secondary)",
                        }}
                      >
                        <th className="px-3 py-2">Advisory ID</th>
                        <th className="px-3 py-2">Package</th>
                        <th className="px-3 py-2">Ecosystem</th>
                        <th className="px-3 py-2">Installed</th>
                        <th className="px-3 py-2">Fixed In</th>
                        <th className="px-3 py-2">Severity</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y" style={{ borderColor: "var(--border-subtle)" }}>
                      {snapshot.osv_advisories.map((adv) => {
                        const sc = severityBadgeStyle(adv.severity);
                        const safeOsvHref = safeExternalUrl(adv.osv_url, ["osv.dev"]);
                        return (
                          <tr key={adv.id}>
                            <td className="font-mono-tabular px-3 py-2">
                              {safeOsvHref ? (
                                <a
                                  href={safeOsvHref}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center gap-1 underline-offset-2 hover:underline"
                                  style={{ color: "var(--accent-primary)" }}
                                >
                                  {adv.id}
                                  <ExternalLink size={11} strokeWidth={1.75} />
                                </a>
                              ) : (
                                <span style={{ color: "var(--text-primary)" }}>{adv.id}</span>
                              )}
                            </td>
                            <td className="font-mono-tabular px-3 py-2" style={{ color: "var(--text-primary)" }}>
                              {adv.package}
                            </td>
                            <td className="font-mono-tabular px-3 py-2" style={{ color: "var(--text-secondary)" }}>
                              {adv.ecosystem}
                            </td>
                            <td className="font-mono-tabular px-3 py-2" style={{ color: "var(--text-secondary)" }}>
                              {adv.installed_version}
                            </td>
                            <td className="font-mono-tabular px-3 py-2" style={{ color: "var(--status-success-fg)" }}>
                              {adv.fixed_version || "—"}
                            </td>
                            <td className="px-3 py-2">
                              <span
                                className="font-mono-tabular rounded-[4px] border px-1.5 py-0.5 text-[10px] font-semibold"
                                style={{
                                  background: sc.bg,
                                  borderColor: sc.border,
                                  color: sc.fg,
                                }}
                              >
                                {adv.severity}
                              </span>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Guardrail Audit Log */}
            <div
              className="overflow-hidden rounded-[8px] border"
              style={{
                background: "var(--bg-surface)",
                borderColor: "var(--border-subtle)",
              }}
            >
              <div
                className="border-b px-4 py-2.5"
                style={{
                  background: "var(--bg-subtle)",
                  borderColor: "var(--border-subtle)",
                }}
              >
                <h3 className="text-[12px] font-semibold tracking-[0.04em] uppercase" style={{ color: "var(--text-secondary)" }}>
                  Guardrail Audit Log
                </h3>
              </div>
              {snapshot.guardrail_events.length === 0 ? (
                <div className="p-4 text-[12px]" style={{ color: "var(--text-muted)" }}>
                  —
                </div>
              ) : (
                <ul className="divide-y" style={{ borderColor: "var(--border-subtle)" }}>
                  {snapshot.guardrail_events.map((ev, idx) => {
                    const sc = severityBadgeStyle(ev.severity);
                    return (
                      <li key={idx} className="flex items-start gap-2.5 px-4 py-2.5 text-[12px]">
                        {ev.severity === "danger" ? (
                          <ShieldAlert size={14} strokeWidth={2} className="mt-0.5 shrink-0" style={{ color: sc.fg }} />
                        ) : (
                          <ShieldCheck size={14} strokeWidth={2} className="mt-0.5 shrink-0" style={{ color: sc.fg }} />
                        )}
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono-tabular text-[11px] font-semibold uppercase" style={{ color: sc.fg }}>
                              {ev.kind}
                            </span>
                            <span className="font-mono-tabular text-[10px]" style={{ color: "var(--text-muted)" }}>
                              {ev.stage}
                            </span>
                          </div>
                          <div className="mt-0.5" style={{ color: "var(--text-primary)" }}>
                            {ev.message}
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>
        ) : (
          <div className="flex flex-col gap-4">
            {/* Deterministic Policy Matrix */}
            <div
              className="overflow-hidden rounded-[8px] border"
              style={{
                background: "var(--bg-surface)",
                borderColor: "var(--border-subtle)",
              }}
            >
              <div
                className="flex items-center justify-between border-b px-4 py-2.5"
                style={{
                  background: "var(--bg-subtle)",
                  borderColor: "var(--border-subtle)",
                }}
              >
                <h3 className="text-[12px] font-semibold tracking-[0.04em] uppercase" style={{ color: "var(--text-secondary)" }}>
                  Deterministic Policy Matrix
                </h3>
                {snapshot.policy_decision && (
                  <span
                    className="font-mono-tabular rounded-[4px] border px-2 py-0.5 text-[10px] font-semibold"
                    style={{
                      background: severityBadgeStyle(snapshot.policy_decision.action).bg,
                      borderColor: severityBadgeStyle(snapshot.policy_decision.action).border,
                      color: severityBadgeStyle(snapshot.policy_decision.action).fg,
                    }}
                  >
                    {snapshot.policy_decision.action}
                  </span>
                )}
              </div>

              {snapshot.policy_decision ? (
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left text-[12px]">
                    <thead>
                      <tr
                        className="border-b text-[11px] font-semibold"
                        style={{
                          borderColor: "var(--border-subtle)",
                          color: "var(--text-secondary)",
                        }}
                      >
                        <th className="px-3 py-2">Rule</th>
                        <th className="px-3 py-2">Outcome</th>
                        <th className="px-3 py-2">Measured</th>
                        <th className="px-3 py-2">Threshold</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y" style={{ borderColor: "var(--border-subtle)" }}>
                      {snapshot.policy_decision.rules.map((r) => {
                        const sc = severityBadgeStyle(r.status);
                        return (
                          <tr key={r.rule_id}>
                            <td className="px-3 py-2 font-medium" style={{ color: "var(--text-primary)" }}>
                              {r.label}
                            </td>
                            <td className="px-3 py-2">
                              <span
                                className="font-mono-tabular rounded-[4px] border px-1.5 py-0.5 text-[10px] font-semibold"
                                style={{
                                  background: sc.bg,
                                  borderColor: sc.border,
                                  color: sc.fg,
                                }}
                              >
                                {r.status}
                              </span>
                            </td>
                            <td className="font-mono-tabular px-3 py-2" style={{ color: "var(--text-secondary)" }}>
                              {r.measured_value}
                            </td>
                            <td className="font-mono-tabular px-3 py-2" style={{ color: "var(--text-muted)" }}>
                              {r.threshold}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="p-4 text-[12px]" style={{ color: "var(--text-muted)" }}>
                  Pending sandbox verification before deterministic policy evaluation.
                </div>
              )}
            </div>

            {/* Postmortem Markdown Viewer */}
            <div
              className="overflow-hidden rounded-[8px] border"
              style={{
                background: "var(--bg-surface)",
                borderColor: "var(--border-subtle)",
              }}
            >
              <div
                className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2"
                style={{
                  background: "var(--bg-subtle)",
                  borderColor: "var(--border-subtle)",
                }}
              >
                <h3 className="text-[12px] font-semibold tracking-[0.04em] uppercase" style={{ color: "var(--text-secondary)" }}>
                  Incident Postmortem
                </h3>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    disabled={!snapshot.postmortem_markdown}
                    onClick={copyMarkdown}
                    className="tm-transition flex cursor-pointer items-center gap-1 rounded-[6px] border px-2 py-1 text-[11px] font-medium disabled:opacity-40"
                    style={{
                      background: "var(--bg-surface)",
                      borderColor: "var(--border-subtle)",
                      color: "var(--text-secondary)",
                    }}
                  >
                    {copiedMd ? <Check size={12} strokeWidth={2} /> : <Copy size={12} strokeWidth={1.75} />}
                    <span>{copiedMd ? "Copied" : "Copy Markdown"}</span>
                  </button>
                  <button
                    type="button"
                    disabled={!snapshot.postmortem_markdown}
                    onClick={() =>
                      snapshot.postmortem_markdown &&
                      downloadFile(
                        `tracemedic-${snapshot.thread_id || "postmortem"}.md`,
                        snapshot.postmortem_markdown,
                        "text/markdown;charset=utf-8"
                      )
                    }
                    className="tm-transition flex cursor-pointer items-center gap-1 rounded-[6px] border px-2 py-1 text-[11px] font-medium disabled:opacity-40"
                    style={{
                      background: "var(--bg-surface)",
                      borderColor: "var(--border-subtle)",
                      color: "var(--text-secondary)",
                    }}
                  >
                    <Download size={12} strokeWidth={1.75} />
                    <span>Download .md</span>
                  </button>
                  <button
                    type="button"
                    disabled={snapshot.spans.length === 0}
                    onClick={() =>
                      downloadFile(
                        `tracemedic-trace-${snapshot.thread_id || "export"}.json`,
                        JSON.stringify(snapshot, null, 2),
                        "application/json;charset=utf-8"
                      )
                    }
                    className="tm-transition flex cursor-pointer items-center gap-1 rounded-[6px] border px-2 py-1 text-[11px] font-medium disabled:opacity-40"
                    style={{
                      background: "var(--bg-surface)",
                      borderColor: "var(--border-subtle)",
                      color: "var(--text-secondary)",
                    }}
                  >
                    <FileJson size={12} strokeWidth={1.75} />
                    <span>Export Trace JSON</span>
                  </button>
                </div>
              </div>

              {snapshot.postmortem_markdown ? (
                <pre
                  className="font-mono-tabular tm-scroll overflow-x-auto whitespace-pre-wrap p-4 text-[12px] leading-[19px]"
                  style={{
                    background: "var(--bg-code)",
                    color: "var(--text-primary)",
                  }}
                >
                  {snapshot.postmortem_markdown}
                </pre>
              ) : (
                <div className="p-4 text-[12px]" style={{ color: "var(--text-muted)" }}>
                  Postmortem Markdown is assembled after verification and policy gate completion.
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
