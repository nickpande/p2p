import { useQuery } from "@tanstack/react-query";
import { useApi } from "../../api/context";
import { Card, CardTitle } from "../ui/Card";
import { SkeletonCard } from "../ui/Skeleton";
import { Button } from "../ui/Button";
import { fmtMs, fmtTps } from "../../lib/utils";
import { CheckCircle, XCircle } from "lucide-react";

export function OverviewPage() {
  const { client } = useApi();

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["phase1-report"],
    queryFn: () => client.phase1Report(),
    refetchInterval: () =>
      typeof document !== "undefined" && document.visibilityState === "visible" ? 5000 : false,
  });

  if (isLoading) {
    return (
      <div className="space-y-6">
        <h1 className="text-lg font-semibold">Overview</h1>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {Array.from({ length: 8 }).map((_, i) => <SkeletonCard key={i} />)}
        </div>
      </div>
    );
  }

  if (isError) {
    return (
      <div className="space-y-4">
        <h1 className="text-lg font-semibold">Overview</h1>
        <div className="rounded-xl border border-red-200 dark:border-red-800 bg-red-50 dark:bg-red-950/50 px-5 py-8 text-center">
          <p className="text-sm text-red-600 dark:text-red-400 mb-3">{(error as Error).message}</p>
          <Button size="sm" variant="outline" onClick={() => refetch()}>Retry</Button>
        </div>
      </div>
    );
  }

  if (!data) return null;

  const savings = data.economics.savings_vs_baseline_pct;
  const gatePass = data.exit_gate.beats_baseline_by_30_pct;

  return (
    <div className="space-y-6">
      <h1 className="text-lg font-semibold">Overview</h1>

      {/* Exit gate banner */}
      <div
        role="status"
        aria-live="polite"
        data-testid="exit-gate-banner"
        className={`rounded-xl px-5 py-4 border flex items-start gap-4 ${
          gatePass
            ? "bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-800"
            : "bg-zinc-50 dark:bg-zinc-800/60 border-zinc-200 dark:border-zinc-700"
        }`}
      >
        <div className="flex-shrink-0 mt-0.5">
          {gatePass ? (
            <CheckCircle className="w-5 h-5 text-emerald-500" aria-hidden="true" />
          ) : (
            <XCircle className="w-5 h-5 text-zinc-400" aria-hidden="true" />
          )}
        </div>
        <div>
          <p className={`font-semibold text-sm ${gatePass ? "text-emerald-700 dark:text-emerald-300" : "text-zinc-700 dark:text-zinc-300"}`}>
            {gatePass
              ? `Phase 1 exit gate: PASSED — ${savings.toFixed(1)}% cheaper than baseline`
              : `Phase 1 exit gate: Not yet — ${savings.toFixed(1)}% savings (target ≥ 30%)`}
          </p>
          <p className="text-xs text-zinc-500 dark:text-zinc-400 mt-0.5">
            Baseline: ${data.economics.commercial_baseline_per_1m_usd.toFixed(4)}/1M tokens · 
            Your price: ${data.economics.effective_price_per_1m_usd.toFixed(4)}/1M tokens
          </p>
        </div>
      </div>

      {/* Stat cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <StatCard title="Online Providers" value={String(data.providers.online)} />
        <StatCard
          title="Paused Providers"
          value={String(data.providers.paused)}
          muted={data.providers.paused === 0}
        />
        <StatCard title="Jobs Completed" value={String(data.jobs.completed)} />
        <StatCard
          title="Jobs Failed"
          value={String(data.jobs.failed)}
          muted={data.jobs.failed === 0}
          alert={data.jobs.failed > 0}
        />
        <StatCard
          title="Failure Rate"
          value={`${data.jobs.failure_rate_pct.toFixed(1)}%`}
          alert={data.jobs.failure_rate_pct > 10}
        />
        <StatCard
          title="Retry Rate"
          value={`${data.jobs.retry_rate_pct.toFixed(1)}%`}
          alert={data.jobs.retry_rate_pct > 20}
        />
        <StatCard
          title="Avg Tokens/sec"
          value={fmtTps(data.performance.avg_tokens_per_sec)}
        />
        <StatCard
          title="Avg TTFT"
          value={fmtMs(data.performance.avg_ttft_ms)}
        />
      </div>
    </div>
  );
}

function StatCard({
  title,
  value,
  muted = false,
  alert = false,
}: {
  title: string;
  value: string;
  muted?: boolean;
  alert?: boolean;
}) {
  return (
    <Card>
      <CardTitle>{title}</CardTitle>
      <p
        className={`text-2xl font-bold tabular mt-1 ${
          alert
            ? "text-red-500"
            : muted
            ? "text-zinc-400 dark:text-zinc-500"
            : "text-zinc-900 dark:text-zinc-100"
        }`}
      >
        {value}
      </p>
    </Card>
  );
}
