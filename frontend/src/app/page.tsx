"use client";

import { AlertCircle, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ArtifactWorkbench, type TabId } from "@/components/ArtifactWorkbench";
import { DisclosuresModal } from "@/components/DisclosuresModal";
import { HitlBanner } from "@/components/HitlBanner";
import { IntakeBar } from "@/components/IntakeBar";
import { OrchestrationDag } from "@/components/OrchestrationDag";
import { StatusFooter } from "@/components/StatusFooter";
import { TopBar, type HealthPhase } from "@/components/TopBar";
import { TraceWaterfall } from "@/components/TraceWaterfall";
import { useTheme } from "@/hooks/useTheme";
import { useTraceStream } from "@/hooks/useTraceStream";
import { getHealthReady, getPresets, isApiConfigured, listRecentRuns } from "@/lib/api";
import { INITIAL_LIVE_PRESETS } from "@/lib/presets";
import type {
  ChaosConfig,
  GitHubRateLimit,
  HealthReadyResponse,
  PresetItem,
  RunSummaryItem,
} from "@/lib/types";

export default function TraceMedicWorkbenchPage() {
  const { theme, toggleTheme } = useTheme();
  const [health, setHealth] = useState<HealthReadyResponse | null>(null);
  const [healthPhase, setHealthPhase] = useState<HealthPhase>(
    isApiConfigured ? "checking" : "error"
  );
  const [liveRateLimit, setLiveRateLimit] = useState<GitHubRateLimit>({
    remaining: null,
    limit: null,
    reset_at: null,
  });

  const [presets, setPresets] = useState<PresetItem[]>(INITIAL_LIVE_PRESETS);
  const [recentRuns, setRecentRuns] = useState<RunSummaryItem[]>([]);
  const [repoUrl, setRepoUrl] = useState("");
  const [stackTrace, setStackTrace] = useState("");
  const [chaosConfig, setChaosConfig] = useState<ChaosConfig>({
    inject_429: false,
    inject_timeout: false,
    inject_prompt_injection: false,
  });
  const [disclosuresOpen, setDisclosuresOpen] = useState(false);
  const [mobileView, setMobileView] = useState<"waterfall" | TabId>("waterfall");

  const handleRateLimit = useCallback((rl: GitHubRateLimit) => {
    setLiveRateLimit(rl);
  }, []);

  const {
    snapshot,
    streamState,
    error,
    isSubmitting,
    startRun,
    resumeRun,
    cancelRun,
    loadThread,
    dismissError,
  } = useTraceStream(handleRateLimit);

  const refreshRecentRuns = useCallback(() => {
    if (!isApiConfigured) return;
    listRecentRuns(10)
      .then((list) => {
        if (Array.isArray(list)) setRecentRuns(list);
      })
      .catch(() => {
        // Ignore transient cold-start failure
      });
  }, []);

  useEffect(() => {
    if (!isApiConfigured) {
      setHealthPhase("error");
      return;
    }

    let active = true;
    let consecutiveFailures = 0;
    let presetsHydrated = false;
    let timerId: number | undefined;

    const hydratePresets = () => {
      if (presetsHydrated) return;
      getPresets()
        .then((list) => {
          if (active && Array.isArray(list) && list.length > 0) {
            presetsHydrated = true;
            setPresets(list);
          }
        })
        .catch(() => {
          // Keep initial verified preset URLs until backend wakes
        });
    };

    const scheduleNext = (delayMs: number) => {
      if (!active) return;
      timerId = window.setTimeout(pollHealth, delayMs);
    };

    const pollHealth = async () => {
      try {
        const res = await getHealthReady();
        if (!active) return;
        consecutiveFailures = 0;
        setHealth(res);
        setHealthPhase("ready");
        if (res.github_rate_limit?.remaining !== null) {
          setLiveRateLimit(res.github_rate_limit);
        }
        hydratePresets();
        refreshRecentRuns();
        scheduleNext(30000);
      } catch {
        if (!active) return;
        consecutiveFailures += 1;
        if (consecutiveFailures <= 15) {
          // Cold-start window (60s): show calm waking state and retry every 4s.
          setHealthPhase("waking");
          scheduleNext(4000);
        } else {
          setHealthPhase("error");
          scheduleNext(15000);
        }
      }
    };

    pollHealth();

    return () => {
      active = false;
      if (timerId !== undefined) {
        window.clearTimeout(timerId);
      }
    };
  }, [refreshRecentRuns]);

  const isRunning = snapshot.status === "running" || snapshot.status === "queued";

  const handleRun = () => {
    if (!repoUrl.trim()) return;
    startRun(repoUrl, stackTrace, chaosConfig);
  };

  return (
    <div
      className="flex min-h-screen flex-col xl:h-screen xl:overflow-hidden"
      style={{ background: "var(--bg-canvas)" }}
    >
      <TopBar
        health={health}
        healthPhase={healthPhase}
        rateLimit={liveRateLimit}
        activeModel={snapshot.active_model}
        fallbackActive={snapshot.fallback_active}
        theme={theme}
        onToggleTheme={toggleTheme}
        recentRuns={recentRuns}
        onRefreshRuns={refreshRecentRuns}
        onSelectRun={loadThread}
      />

      <IntakeBar
        repoUrl={repoUrl}
        onRepoUrlChange={setRepoUrl}
        stackTrace={stackTrace}
        onStackTraceChange={setStackTrace}
        presets={presets}
        chaosConfig={chaosConfig}
        onChaosChange={setChaosConfig}
        isRunning={isRunning}
        isSubmitting={isSubmitting}
        backendWaking={healthPhase === "waking"}
        onRun={handleRun}
        onCancel={cancelRun}
      />

      {!isApiConfigured && (
        <div
          className="flex shrink-0 items-center gap-2 border-b px-4 py-2 text-[12px]"
          role="alert"
          style={{
            background: "var(--status-warning-bg)",
            borderColor: "var(--status-warning-border)",
            color: "var(--status-warning-fg)",
          }}
        >
          <AlertCircle size={14} strokeWidth={2} className="shrink-0" />
          <span className="font-mono-tabular font-semibold">CONFIG_REQUIRED</span>
          <span>
            NEXT_PUBLIC_API_URL is not set for this production build. Configure it in Vercel
            Project Settings to connect to your TraceMedic backend.
          </span>
        </div>
      )}

      {error && (
        <div
          className="flex shrink-0 items-center justify-between gap-3 border-b px-4 py-2 text-[12px]"
          role="alert"
          style={{
            background: "var(--status-danger-bg)",
            borderColor: "var(--status-danger-border)",
            color: "var(--status-danger-fg)",
          }}
        >
          <div className="flex min-w-0 items-center gap-2">
            <AlertCircle size={14} strokeWidth={2} className="shrink-0" />
            <span className="font-mono-tabular shrink-0 font-semibold">
              HTTP {error.status_code} · {error.code}
            </span>
            <span className="truncate">{error.message}</span>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            {repoUrl.trim() && (
              <button
                type="button"
                onClick={handleRun}
                className="cursor-pointer rounded-[6px] border px-2 py-0.5 text-[11px] font-medium"
                style={{
                  background: "var(--bg-surface)",
                  borderColor: "var(--status-danger-border)",
                  color: "var(--status-danger-fg)",
                }}
              >
                Retry
              </button>
            )}
            <button
              type="button"
              onClick={dismissError}
              aria-label="Dismiss error"
              className="flex h-6 w-6 cursor-pointer items-center justify-center rounded-[4px]"
            >
              <X size={13} strokeWidth={2} />
            </button>
          </div>
        </div>
      )}

      {/* Mobile View Switcher (< 768px) */}
      <div
        className="flex shrink-0 items-center gap-1 overflow-x-auto border-b px-3 py-1.5 md:hidden"
        style={{
          background: "var(--bg-surface)",
          borderColor: "var(--border-subtle)",
        }}
      >
        {(
          [
            { id: "waterfall", label: "Waterfall" },
            { id: "diff", label: "Diff" },
            { id: "evidence", label: "Evidence" },
            { id: "policy", label: "Postmortem" },
          ] as const
        ).map((m) => (
          <button
            key={m.id}
            type="button"
            onClick={() => setMobileView(m.id)}
            className="shrink-0 cursor-pointer rounded-[6px] border px-2.5 py-1 text-[11px] font-medium"
            style={{
              background: mobileView === m.id ? "var(--accent-primary-soft)" : "transparent",
              borderColor: mobileView === m.id ? "var(--accent-primary-border)" : "var(--border-subtle)",
              color: mobileView === m.id ? "var(--accent-primary)" : "var(--text-secondary)",
            }}
          >
            {m.label}
          </button>
        ))}
      </div>

      {/* Main Split Workbench (Desktop 44% / 56%, Tablet 40% / 60%, Mobile stacked) */}
      <main className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[40%_60%] xl:grid-cols-[44%_56%]">
        {/* Left Pane: DAG + Live Trace Waterfall */}
        <div
          className="flex min-h-0 flex-col border-b md:border-r md:border-b-0"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <OrchestrationDag nodes={snapshot.dag_nodes} retryCount={snapshot.retry_count} />
          <div className={mobileView === "waterfall" ? "flex min-h-0 flex-1 flex-col" : "hidden md:flex md:min-h-0 md:flex-1 md:flex-col"}>
            <TraceWaterfall
              spans={snapshot.spans}
              elapsedMs={snapshot.elapsed_ms}
              isRunning={isRunning}
            />
          </div>
        </div>

        {/* Right Pane: Conditional Durable HITL Banner + Tabbed Artifact Workbench */}
        <div
          className={
            mobileView !== "waterfall"
              ? "flex min-h-0 flex-col"
              : "hidden md:flex md:min-h-0 md:flex-col"
          }
        >
          {snapshot.status === "interrupted" && snapshot.interrupt_payload && (
            <HitlBanner
              payload={snapshot.interrupt_payload}
              isSubmitting={isSubmitting}
              onApprove={(fb) => resumeRun(true, fb)}
              onReject={(fb) => resumeRun(false, fb)}
            />
          )}
          <ArtifactWorkbench
            snapshot={snapshot}
            activeTab={mobileView !== "waterfall" ? mobileView : undefined}
            onTabChange={(t) => setMobileView(t)}
          />
        </div>
      </main>

      <StatusFooter
        threadId={snapshot.thread_id}
        streamState={streamState}
        elapsedMs={snapshot.elapsed_ms}
        retryCount={snapshot.retry_count}
        totalTokens={snapshot.total_tokens}
        onOpenDisclosures={() => setDisclosuresOpen(true)}
      />

      <DisclosuresModal open={disclosuresOpen} onClose={() => setDisclosuresOpen(false)} />
    </div>
  );
}
