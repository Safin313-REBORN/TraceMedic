"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  cancelRun as apiCancelRun,
  createRun,
  getRunSnapshot,
  getStreamUrl,
  resumeRun as apiResumeRun,
} from "@/lib/api";
import {
  EMPTY_DAG_NODES,
  type CandidatePatch,
  type ChaosConfig,
  type GitHubRateLimit,
  type GuardrailEvent,
  type IncidentBrief,
  type InterruptPayload,
  type OsvAdvisory,
  type PolicyDecision,
  type RunSnapshot,
  type StreamConnectionState,
  type StructuredError,
  type TraceSpan,
  type VerificationReport,
} from "@/lib/types";

const TERMINAL_STATUSES = new Set(["completed", "interrupted", "blocked", "failed", "cancelled"]);

function makeEmptySnapshot(): RunSnapshot {
  return {
    thread_id: "",
    repo_url: "",
    status: "idle",
    chaos_config: {
      inject_429: false,
      inject_timeout: false,
      inject_prompt_injection: false,
    },
    dag_nodes: { ...EMPTY_DAG_NODES },
    retry_count: 0,
    hitl_replan_count: 0,
    active_model: null,
    fallback_active: false,
    total_tokens: 0,
    elapsed_ms: 0,
    github_rate_limit: { remaining: null, limit: null, reset_at: null },
    spans: [],
    incident_brief: null,
    osv_advisories: [],
    candidate_patch: null,
    verification_history: [],
    policy_decision: null,
    postmortem_markdown: null,
    guardrail_events: [],
    interrupt_payload: null,
    error: null,
    last_seq: 0,
  };
}

interface StreamEnvelope {
  seq: number;
  thread_id: string;
  event_type: string;
  payload: Record<string, unknown>;
}

export function useTraceStream(onRateLimitUpdate?: (rl: GitHubRateLimit) => void) {
  const [snapshot, setSnapshot] = useState<RunSnapshot>(makeEmptySnapshot);
  const [streamState, setStreamState] = useState<StreamConnectionState>("idle");
  const [error, setError] = useState<StructuredError | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const sourceRef = useRef<EventSource | null>(null);
  const lastSeqRef = useRef<number>(0);

  const closeStream = useCallback(() => {
    if (sourceRef.current) {
      sourceRef.current.close();
      sourceRef.current = null;
    }
  }, []);

  const applyEnvelope = useCallback(
    (env: StreamEnvelope) => {
      if (env.seq > lastSeqRef.current) {
        lastSeqRef.current = env.seq;
      }
      const p = env.payload || {};
      const type = env.event_type;

      setSnapshot((prev) => {
        const next: RunSnapshot = {
          ...prev,
          last_seq: Math.max(prev.last_seq, env.seq),
          dag_nodes: { ...prev.dag_nodes },
          spans: prev.spans,
          guardrail_events: prev.guardrail_events,
          verification_history: prev.verification_history,
        };

        switch (type) {
          case "span": {
            const sp = p as unknown as TraceSpan;
            if (!prev.spans.some((existing) => existing.span_id === sp.span_id)) {
              const spans = [...prev.spans, sp];
              next.spans = spans;
              next.total_tokens = spans.reduce((acc, s) => acc + (s.tokens ?? 0), 0);
              next.elapsed_ms = spans.reduce(
                (max, s) => Math.max(max, s.start_offset_ms + s.duration_ms),
                prev.elapsed_ms
              );
              if (sp.fallback_triggered) {
                next.fallback_active = true;
              }
            }
            break;
          }
          case "dag_node": {
            const node = String(p.node || "");
            if (node && node in next.dag_nodes) {
              next.dag_nodes[node] = {
                status: (p.status as RunSnapshot["dag_nodes"][string]["status"]) || "idle",
                latency_ms: typeof p.latency_ms === "number" ? p.latency_ms : null,
                detail: typeof p.detail === "string" ? p.detail : null,
              };
            }
            break;
          }
          case "guardrail": {
            const ev = p as unknown as GuardrailEvent;
            next.guardrail_events = [...prev.guardrail_events, ev];
            break;
          }
          case "incident_brief":
            next.incident_brief = p as unknown as IncidentBrief;
            break;
          case "osv_advisories":
            next.osv_advisories = (p.advisories as OsvAdvisory[]) || [];
            break;
          case "candidate_patch":
            next.candidate_patch = p as unknown as CandidatePatch;
            break;
          case "verification_report": {
            const rep = p as unknown as VerificationReport;
            if (!prev.verification_history.some((v) => v.attempt === rep.attempt)) {
              const list = [...prev.verification_history, rep];
              next.verification_history = list;
              next.retry_count = Math.max(0, list.length - 1);
            }
            break;
          }
          case "policy_decision":
            next.policy_decision = p as unknown as PolicyDecision;
            break;
          case "postmortem":
            next.postmortem_markdown = typeof p.markdown === "string" ? p.markdown : prev.postmortem_markdown;
            break;
          case "model_status":
            next.active_model = typeof p.active_model === "string" ? p.active_model : prev.active_model;
            next.fallback_active = Boolean(p.fallback_active) || prev.fallback_active;
            break;
          case "rate_limit": {
            const rl = p as unknown as GitHubRateLimit;
            next.github_rate_limit = rl;
            if (onRateLimitUpdate) onRateLimitUpdate(rl);
            break;
          }
          case "interrupted":
            next.status = "interrupted";
            next.interrupt_payload = p as unknown as InterruptPayload;
            break;
          case "hitl_resumed":
            next.status = "running";
            next.interrupt_payload = null;
            break;
          case "blocked":
            next.status = "blocked";
            next.interrupt_payload = null;
            break;
          case "completed":
            next.status = "completed";
            next.interrupt_payload = null;
            break;
          case "cancelled":
            next.status = "cancelled";
            next.interrupt_payload = null;
            break;
          case "failed": {
            const err: StructuredError = {
              status_code: Number(p.status_code || 500),
              code: String(p.code || "RUN_FAILED"),
              message: String(p.message || "Execution failed"),
              detail: typeof p.detail === "string" ? p.detail : null,
            };
            next.status = "failed";
            next.error = err;
            setError(err);
            break;
          }
        }
        return next;
      });

      if (TERMINAL_STATUSES.has(type)) {
        closeStream();
        setStreamState("idle");
      }
    },
    [closeStream, onRateLimitUpdate]
  );

  const openStream = useCallback(
    (threadId: string, afterSeq = 0) => {
      closeStream();
      setStreamState("connected");
      const es = new EventSource(getStreamUrl(threadId, afterSeq));
      sourceRef.current = es;

      const eventTypes = [
        "span",
        "dag_node",
        "guardrail",
        "incident_brief",
        "osv_advisories",
        "candidate_patch",
        "verification_report",
        "policy_decision",
        "postmortem",
        "model_status",
        "rate_limit",
        "interrupted",
        "hitl_resumed",
        "blocked",
        "completed",
        "cancelled",
        "failed",
      ];

      for (const et of eventTypes) {
        es.addEventListener(et, (raw) => {
          try {
            const parsed = JSON.parse((raw as MessageEvent).data) as StreamEnvelope;
            applyEnvelope(parsed);
          } catch {
            // Ignore malformed keepalive frames
          }
        });
      }

      es.onerror = () => {
        if (es.readyState === EventSource.CLOSED) {
          setStreamState("idle");
        } else {
          setStreamState("reconnecting");
        }
      };
      es.onopen = () => {
        setStreamState("connected");
      };
    },
    [applyEnvelope, closeStream]
  );

  // Hydrate persisted PostgreSQL thread on reload via ?thread=<id>
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const savedThread = params.get("thread");
    if (!savedThread) return;

    let cancelled = false;
    (async () => {
      try {
        const snap = await getRunSnapshot(savedThread);
        if (cancelled) return;
        lastSeqRef.current = snap.last_seq;
        setSnapshot(snap);
        if (onRateLimitUpdate && snap.github_rate_limit.remaining !== null) {
          onRateLimitUpdate(snap.github_rate_limit);
        }
        if (snap.error) {
          setError(snap.error);
        }
        if (!TERMINAL_STATUSES.has(snap.status) && snap.status !== "idle") {
          openStream(savedThread, snap.last_seq);
        }
      } catch {
        // Stale query param; ignore gracefully
      }
    })();

    return () => {
      cancelled = true;
      closeStream();
    };
  }, [closeStream, onRateLimitUpdate, openStream]);

  const startRun = useCallback(
    async (repoUrl: string, stackTrace: string, chaosConfig: ChaosConfig) => {
      setError(null);
      setIsSubmitting(true);
      closeStream();
      lastSeqRef.current = 0;

      try {
        const res = await createRun({
          repo_url: repoUrl.trim(),
          stack_trace: stackTrace.trim() || undefined,
          chaos_config: chaosConfig,
        });

        const url = new URL(window.location.href);
        url.searchParams.set("thread", res.thread_id);
        window.history.replaceState({}, "", url.toString());

        setSnapshot({
          ...makeEmptySnapshot(),
          thread_id: res.thread_id,
          repo_url: repoUrl.trim(),
          status: "running",
          chaos_config: chaosConfig,
        });
        openStream(res.thread_id, 0);
      } catch (err) {
        const se = err as StructuredError;
        setError({
          status_code: se?.status_code || 500,
          code: se?.code || "REQUEST_FAILED",
          message: se?.message || "Failed to start triage run. Check that the backend API is running.",
        });
      } finally {
        setIsSubmitting(false);
      }
    },
    [closeStream, openStream]
  );

  const resumeRun = useCallback(
    async (approved: boolean, feedback: string) => {
      if (!snapshot.thread_id) return;
      setError(null);
      setIsSubmitting(true);
      try {
        await apiResumeRun(snapshot.thread_id, {
          approved,
          feedback: feedback.trim() || undefined,
        });
        setSnapshot((prev) => ({
          ...prev,
          status: "running",
          interrupt_payload: null,
        }));
        openStream(snapshot.thread_id, lastSeqRef.current);
      } catch (err) {
        const se = err as StructuredError;
        setError({
          status_code: se?.status_code || 500,
          code: se?.code || "RESUME_FAILED",
          message: se?.message || "Failed to resume checkpoint.",
        });
      } finally {
        setIsSubmitting(false);
      }
    },
    [openStream, snapshot.thread_id]
  );

  const cancelRun = useCallback(async () => {
    if (!snapshot.thread_id) return;
    closeStream();
    setStreamState("idle");
    try {
      await apiCancelRun(snapshot.thread_id);
      setSnapshot((prev) => ({ ...prev, status: "cancelled" }));
    } catch {
      // Ignore cancel error
    }
  }, [closeStream, snapshot.thread_id]);

  const loadThread = useCallback(
    async (threadId: string) => {
      if (!threadId) return;
      setError(null);
      setIsSubmitting(true);
      closeStream();
      try {
        const snap = await getRunSnapshot(threadId);
        lastSeqRef.current = snap.last_seq;
        setSnapshot(snap);
        if (onRateLimitUpdate && snap.github_rate_limit.remaining !== null) {
          onRateLimitUpdate(snap.github_rate_limit);
        }
        const url = new URL(window.location.href);
        url.searchParams.set("thread", threadId);
        window.history.replaceState({}, "", url.toString());
        if (snap.error) {
          setError(snap.error);
        }
        if (!TERMINAL_STATUSES.has(snap.status) && snap.status !== "idle") {
          openStream(threadId, snap.last_seq);
        } else {
          setStreamState("idle");
        }
      } catch (err) {
        const se = err as StructuredError;
        setError({
          status_code: se?.status_code || 404,
          code: se?.code || "RUN_LOAD_FAILED",
          message: se?.message || "Failed to load persisted run.",
        });
      } finally {
        setIsSubmitting(false);
      }
    },
    [closeStream, onRateLimitUpdate, openStream]
  );

  const dismissError = useCallback(() => setError(null), []);

  useEffect(() => closeStream, [closeStream]);

  return {
    snapshot,
    streamState,
    error,
    isSubmitting,
    startRun,
    resumeRun,
    cancelRun,
    loadThread,
    dismissError,
  };
}
