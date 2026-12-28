"use client";

import { X } from "lucide-react";
import { useEffect } from "react";

interface DisclosuresModalProps {
  open: boolean;
  onClose: () => void;
}

const THIRD_PARTY_ITEMS = [
  { name: "LangGraph & langgraph-checkpoint-postgres", role: "Cyclic stateful agent orchestration & durable PostgreSQL HITL checkpointing (AsyncPostgresSaver)" },
  { name: "Pydantic AI, Pydantic v2 & pydantic-settings", role: "Typed structured LLM agent outputs, schema validation, settings, and model routing" },
  { name: "FastMCP (Streamable HTTP)", role: "Read-only Model Context Protocol tool server mounted at /mcp" },
  { name: "FastAPI, Uvicorn, HTTPX & Psycopg 3", role: "Async REST API, SSE trace streaming, retry/redirect-guarded HTTP client, and PostgreSQL pooling" },
  { name: "Ruff & PyYAML", role: "Deterministic sandbox Python lint verification and strict YAML manifest parsing" },
  { name: "Next.js 15, React 19, Tailwind CSS v4 & lucide-react", role: "Dual-theme operational workbench UI and monochrome iconography" },
  { name: "GitHub REST API", role: "Live read-only public issue, repository tree, file content, and commit retrieval" },
  { name: "OSV.dev API", role: "Live /v1/querybatch dependency vulnerability correlation (PyPI, npm, Go)" },
  { name: "Google Gemini API", role: "Primary and fallback LLM reasoning engines via configured API key" },
];

export function DisclosuresModal({ open, onClose }: DisclosuresModalProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ background: "rgba(10, 12, 16, 0.55)", backdropFilter: "blur(2px)" }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="disclosures-title"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl overflow-hidden rounded-[8px] border"
        style={{
          background: "var(--bg-elevated)",
          borderColor: "var(--border-strong)",
          boxShadow: "var(--shadow-popover)",
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className="flex items-center justify-between border-b px-4 py-3"
          style={{
            background: "var(--bg-subtle)",
            borderColor: "var(--border-subtle)",
          }}
        >
          <h2 id="disclosures-title" className="text-[14px] font-semibold" style={{ color: "var(--text-primary)" }}>
            Architecture &amp; Third-Party Disclosures
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close disclosures modal"
            className="flex h-7 w-7 cursor-pointer items-center justify-center rounded-[6px] border"
            style={{
              background: "var(--bg-surface)",
              borderColor: "var(--border-subtle)",
              color: "var(--text-secondary)",
            }}
          >
            <X size={14} strokeWidth={1.75} />
          </button>
        </div>

        <div className="tm-scroll max-h-[70vh] space-y-4 overflow-y-auto p-4 text-[12px]">
          <p style={{ color: "var(--text-secondary)" }}>
            TraceMedic executes a 5-stage cyclic LangGraph workflow backed by PostgreSQL durable
            checkpointing (<code className="font-mono-tabular">LANGGRAPH_STRICT_MSGPACK=true</code>), deterministic non-LLM security
            guardrails (SSRF allowlist, prompt-injection quarantine, secret regex redaction,
            blast-radius policy matrix), ephemeral tempdir AST/Ruff verification, and live read-only
            calls to GitHub and OSV.dev. Zero mock diffs or fabricated telemetry are shipped.
          </p>

          <div className="overflow-hidden rounded-[6px] border" style={{ borderColor: "var(--border-subtle)" }}>
            <table className="w-full border-collapse text-left">
              <thead>
                <tr
                  className="border-b text-[11px] font-semibold"
                  style={{
                    background: "var(--bg-subtle)",
                    borderColor: "var(--border-subtle)",
                    color: "var(--text-secondary)",
                  }}
                >
                  <th className="px-3 py-2">Component / API</th>
                  <th className="px-3 py-2">Role in TraceMedic</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: "var(--border-subtle)" }}>
                {THIRD_PARTY_ITEMS.map((item) => (
                  <tr key={item.name}>
                    <td className="font-mono-tabular px-3 py-2 font-medium" style={{ color: "var(--text-primary)" }}>
                      {item.name}
                    </td>
                    <td className="px-3 py-2" style={{ color: "var(--text-secondary)" }}>
                      {item.role}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="text-[11px]" style={{ color: "var(--text-muted)" }}>
            Prepared for the Zyrelyx Global AI Hackathon third-party disclosure requirements.
          </div>
        </div>
      </div>
    </div>
  );
}
