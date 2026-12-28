import type {
  ChaosConfig,
  HealthReadyResponse,
  PresetItem,
  RunSnapshot,
  RunSummaryItem,
  StructuredError,
} from "./types";

const rawApiUrl = (process.env.NEXT_PUBLIC_API_URL || "").trim();
const isProd = process.env.NODE_ENV === "production";

export const API_BASE = (rawApiUrl || (isProd ? "" : "http://localhost:8000")).replace(/\/+$/, "");
export const isApiConfigured = Boolean(API_BASE);

function assertApiBase(): string {
  if (!API_BASE) {
    const err: StructuredError = {
      status_code: 503,
      code: "API_NOT_CONFIGURED",
      message:
        "NEXT_PUBLIC_API_URL is not configured for this production build. Set it to your deployed TraceMedic backend URL.",
    };
    throw err;
  }
  return API_BASE;
}

async function parseError(res: Response): Promise<StructuredError> {
  try {
    const body = await res.json();
    const detail = body?.detail;
    if (detail && typeof detail === "object") {
      return {
        status_code: res.status,
        code: String(detail.code || `HTTP_${res.status}`),
        message: String(detail.message || res.statusText || "Request failed"),
      };
    }
    return {
      status_code: res.status,
      code: `HTTP_${res.status}`,
      message: String(detail || body?.message || res.statusText || "Request failed"),
    };
  } catch {
    return {
      status_code: res.status,
      code: `HTTP_${res.status}`,
      message: res.statusText || "Request failed",
    };
  }
}

export async function getHealthReady(): Promise<HealthReadyResponse> {
  const base = assertApiBase();
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 8000);
  try {
    const res = await fetch(`${base}/health/ready`, {
      cache: "no-store",
      signal: controller.signal,
    });
    if (!res.ok) {
      throw await parseError(res);
    }
    return res.json();
  } finally {
    window.clearTimeout(timeout);
  }
}

export async function listRecentRuns(limit = 10): Promise<RunSummaryItem[]> {
  const base = assertApiBase();
  const res = await fetch(`${base}/api/runs?limit=${encodeURIComponent(String(limit))}`, {
    cache: "no-store",
  });
  if (!res.ok) {
    throw await parseError(res);
  }
  return res.json();
}

export async function getPresets(): Promise<PresetItem[]> {
  const base = assertApiBase();
  const res = await fetch(`${base}/api/presets`, { cache: "no-store" });
  if (!res.ok) {
    throw await parseError(res);
  }
  return res.json();
}

export async function createRun(payload: {
  repo_url: string;
  stack_trace?: string;
  chaos_config: ChaosConfig;
}): Promise<{ thread_id: string; status: string }> {
  const base = assertApiBase();
  const res = await fetch(`${base}/api/runs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw await parseError(res);
  }
  return res.json();
}

export async function getRunSnapshot(threadId: string): Promise<RunSnapshot> {
  const base = assertApiBase();
  const res = await fetch(`${base}/api/runs/${encodeURIComponent(threadId)}`, {
    cache: "no-store",
  });
  if (!res.ok) {
    throw await parseError(res);
  }
  return res.json();
}

export async function resumeRun(
  threadId: string,
  payload: { approved: boolean; feedback?: string }
): Promise<{ thread_id: string; status: string }> {
  const base = assertApiBase();
  const res = await fetch(`${base}/api/runs/${encodeURIComponent(threadId)}/resume`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw await parseError(res);
  }
  return res.json();
}

export async function cancelRun(threadId: string): Promise<void> {
  const base = assertApiBase();
  await fetch(`${base}/api/runs/${encodeURIComponent(threadId)}/cancel`, {
    method: "POST",
  });
}

export function getStreamUrl(threadId: string, afterSeq = 0): string {
  const base = assertApiBase();
  const qs = afterSeq > 0 ? `?after_seq=${afterSeq}` : "";
  return `${base}/api/runs/${encodeURIComponent(threadId)}/stream${qs}`;
}
