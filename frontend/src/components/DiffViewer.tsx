"use client";

import { Check, Copy, Download } from "lucide-react";
import { useMemo, useState } from "react";

interface DiffViewerProps {
  unifiedDiff: string;
  targetFiles: string[];
}

interface ParsedLine {
  kind: "header" | "hunk" | "add" | "del" | "ctx";
  oldLine: number | null;
  newLine: number | null;
  content: string;
}

const HUNK_RE = /^@@\s+-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@/;

function parseDiff(raw: string): { lines: ParsedLine[]; added: number; removed: number } {
  const result: ParsedLine[] = [];
  let oldNum = 0;
  let newNum = 0;
  let added = 0;
  let removed = 0;

  for (const line of raw.split("\n")) {
    if (line.startsWith("---") || line.startsWith("+++") || line.startsWith("diff --git")) {
      result.push({ kind: "header", oldLine: null, newLine: null, content: line });
      continue;
    }
    const hm = HUNK_RE.exec(line);
    if (hm) {
      oldNum = parseInt(hm[1], 10);
      newNum = parseInt(hm[2], 10);
      result.push({ kind: "hunk", oldLine: null, newLine: null, content: line });
      continue;
    }
    if (line.startsWith("+")) {
      added += 1;
      result.push({ kind: "add", oldLine: null, newLine: newNum++, content: line.slice(1) });
    } else if (line.startsWith("-")) {
      removed += 1;
      result.push({ kind: "del", oldLine: oldNum++, newLine: null, content: line.slice(1) });
    } else {
      const body = line.startsWith(" ") ? line.slice(1) : line;
      result.push({ kind: "ctx", oldLine: oldNum > 0 ? oldNum++ : null, newLine: newNum > 0 ? newNum++ : null, content: body });
    }
  }
  return { lines: result, added, removed };
}

export function DiffViewer({ unifiedDiff, targetFiles }: DiffViewerProps) {
  const [copied, setCopied] = useState(false);
  const { lines, added, removed } = useMemo(() => parseDiff(unifiedDiff), [unifiedDiff]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(unifiedDiff);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      // Ignore clipboard failure
    }
  };

  const handleDownload = () => {
    const blob = new Blob([unifiedDiff], { type: "text/x-diff;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "tracemedic-patch.diff";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div
      className="overflow-hidden rounded-[8px] border"
      style={{
        background: "var(--bg-code)",
        borderColor: "var(--border-subtle)",
      }}
    >
      <div
        className="flex flex-wrap items-center justify-between gap-2 border-b px-3 py-2"
        style={{
          background: "var(--bg-subtle)",
          borderColor: "var(--border-subtle)",
        }}
      >
        <div className="flex min-w-0 items-center gap-2.5">
          <span
            className="font-mono-tabular truncate text-[12px] font-medium"
            style={{ color: "var(--text-primary)" }}
          >
            {targetFiles.length > 0 ? targetFiles.join(", ") : "unified.diff"}
          </span>
          <span className="font-mono-tabular text-[11px] font-semibold" style={{ color: "var(--diff-add-text)" }}>
            +{added}
          </span>
          <span className="font-mono-tabular text-[11px] font-semibold" style={{ color: "var(--diff-del-text)" }}>
            -{removed}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={handleCopy}
            className="tm-transition flex cursor-pointer items-center gap-1 rounded-[6px] border px-2 py-1 text-[11px] font-medium"
            style={{
              background: "var(--bg-surface)",
              borderColor: "var(--border-subtle)",
              color: "var(--text-secondary)",
            }}
          >
            {copied ? <Check size={12} strokeWidth={2} /> : <Copy size={12} strokeWidth={1.75} />}
            <span>{copied ? "Copied" : "Copy Diff"}</span>
          </button>
          <button
            type="button"
            onClick={handleDownload}
            className="tm-transition flex cursor-pointer items-center gap-1 rounded-[6px] border px-2 py-1 text-[11px] font-medium"
            style={{
              background: "var(--bg-surface)",
              borderColor: "var(--border-subtle)",
              color: "var(--text-secondary)",
            }}
          >
            <Download size={12} strokeWidth={1.75} />
            <span>Download .diff</span>
          </button>
        </div>
      </div>

      <div className="tm-scroll overflow-x-auto">
        <table className="w-full border-collapse">
          <tbody>
            {lines.map((line, idx) => {
              const rowBg =
                line.kind === "add"
                  ? "var(--diff-add-bg)"
                  : line.kind === "del"
                    ? "var(--diff-del-bg)"
                    : line.kind === "hunk"
                      ? "var(--diff-hunk-bg)"
                      : "transparent";
              const gutterBg =
                line.kind === "add"
                  ? "var(--diff-add-gutter)"
                  : line.kind === "del"
                    ? "var(--diff-del-gutter)"
                    : "transparent";
              const textColor =
                line.kind === "add"
                  ? "var(--diff-add-text)"
                  : line.kind === "del"
                    ? "var(--diff-del-text)"
                    : line.kind === "hunk"
                      ? "var(--diff-hunk-text)"
                      : line.kind === "header"
                        ? "var(--text-secondary)"
                        : "var(--text-primary)";
              const prefix =
                line.kind === "add" ? "+" : line.kind === "del" ? "-" : line.kind === "ctx" ? " " : "";

              return (
                <tr key={idx} style={{ background: rowBg }}>
                  <td
                    className="font-mono-tabular w-10 select-none border-r px-2 text-right align-top text-[11px] leading-[18px]"
                    style={{
                      background: gutterBg,
                      borderColor: "var(--border-subtle)",
                      color: "var(--text-muted)",
                    }}
                  >
                    {line.oldLine ?? ""}
                  </td>
                  <td
                    className="font-mono-tabular w-10 select-none border-r px-2 text-right align-top text-[11px] leading-[18px]"
                    style={{
                      background: gutterBg,
                      borderColor: "var(--border-subtle)",
                      color: "var(--text-muted)",
                    }}
                  >
                    {line.newLine ?? ""}
                  </td>
                  <td
                    className="font-mono-tabular whitespace-pre px-3 text-[12px] leading-[18px]"
                    style={{ color: textColor }}
                  >
                    {prefix}
                    {line.content}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
