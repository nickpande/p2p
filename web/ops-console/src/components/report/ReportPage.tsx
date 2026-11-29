import { useQuery } from "@tanstack/react-query";
import { useApi } from "../../api/context";
import { Button } from "../ui/Button";
import { SkeletonCard } from "../ui/Skeleton";
import { fmtMs, fmtTps, fmtUsd, downloadText } from "../../lib/utils";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  ReferenceLine,
} from "recharts";
import { Download } from "lucide-react";
import { PerProviderStat } from "../../api/client";

export function ReportPage() {
  const { client } = useApi();

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["phase1-report"],
    queryFn: () => client.phase1Report(),
    refetchInterval: () =>
      typeof document !== "undefined" && document.visibilityState === "visible" ? 5000 : false,
  });

  if (isLoading) {
    return (
      <div className="space-y-4">
        <h1 className="text-lg font-semibold">Phase 1 Report</h1>
        <div className="grid grid-cols-2 gap-4">{Array.from({ length: 4 }).map((_, i) => <SkeletonCard key={i} />)}</div>
      </div>
    );
  }

  if (isError || !data) {
    return (
      <div className="space-y-4">
        <h1 className="text-lg font-semibold">Phase 1 Report</h1>
        <div className="rounded-xl border border-red-200 dark:border-red-800 bg-red-50 dark:bg-red-950/50 px-5 py-8 text-center">
          <p className="text-sm text-red-500 mb-3">{(error as Error)?.message ?? "Failed to load"}</p>
          <Button size="sm" variant="outline" onClick={() => refetch()}>Retry</Button>
        </div>
      </div>
    );
  }

  const pp = data.per_provider;

  function exportCsv() {
    const header = "provider_id,name,region,online,paused,jobs_completed,jobs_failed,total_tokens,avg_tps,avg_ttft_ms";
    const rows = pp.map((p: PerProviderStat) =>
      [p.provider_id, p.name, p.region, p.online, p.paused, p.jobs_completed, p.jobs_failed, p.total_tokens, p.avg_tokens_per_sec, p.avg_ttft_ms].join(",")
    );
    downloadText([header, ...rows].join("\n"), "phase1-report.csv", "text/csv");
  }

  function exportJson() {
    downloadText(JSON.stringify(data, null, 2), "phase1-report.json", "application/json");
  }

  const tpsChartData = pp.map((p: PerProviderStat) => ({
    name: p.name.length > 10 ? p.name.slice(0, 10) + "…" : p.name,
    tps: p.avg_tokens_per_sec,
  }));

  const priceChartData = [
    {
      name: "Baseline",
      price: data.economics.commercial_baseline_per_1m_usd,
    },
    {
      name: "Our price",
      price: data.economics.effective_price_per_1m_usd,
    },
    {
      name: "Est. cost",
      price: data.economics.estimated_provider_cost_per_1m_usd,
    },
  ];

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold">Phase 1 Report</h1>
        <div className="flex gap-2">
          <Button size="sm" variant="outline" onClick={exportCsv}>
            <Download className="w-3.5 h-3.5" /> CSV
          </Button>
          <Button size="sm" variant="outline" onClick={exportJson}>
            <Download className="w-3.5 h-3.5" /> JSON
          </Button>
        </div>
      </div>

      {/* Summary table */}
      <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 overflow-hidden bg-white dark:bg-zinc-900">
        <div className="px-5 py-3 border-b border-zinc-100 dark:border-zinc-800 text-xs font-semibold uppercase tracking-wide text-zinc-500">
          Per-Provider Summary
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-zinc-100 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-900/80">
                {["Provider", "Completed", "Failed", "Tokens", "Avg tok/s", "Avg TTFT"].map((h) => (
                  <th
                    key={h}
                    className="px-4 py-3 text-left text-xs font-semibold text-zinc-500 uppercase tracking-wide whitespace-nowrap"
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {pp.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center text-sm text-zinc-400">
                    No completed jobs yet.
                  </td>
                </tr>
              )}
              {pp.map((p: PerProviderStat) => (
                <tr
                  key={p.provider_id}
                  className="border-b border-zinc-100 dark:border-zinc-800 last:border-0"
                >
                  <td className="px-4 py-3 font-medium">{p.name}</td>
                  <td className="px-4 py-3 tabular text-emerald-600 dark:text-emerald-400">{p.jobs_completed}</td>
                  <td className="px-4 py-3 tabular text-red-500">{p.jobs_failed}</td>
                  <td className="px-4 py-3 tabular">{p.total_tokens.toLocaleString()}</td>
                  <td className="px-4 py-3 tabular">{fmtTps(p.avg_tokens_per_sec)}</td>
                  <td className="px-4 py-3 tabular">{fmtMs(p.avg_ttft_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Tokens/sec per provider */}
        <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5">
          <p className="text-sm font-semibold mb-4">Tokens/sec by Provider</p>
          {tpsChartData.length === 0 ? (
            <p className="text-sm text-zinc-400 py-10 text-center">No data yet</p>
          ) : (
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={tpsChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip
                  contentStyle={{ fontSize: 12, borderRadius: 8 }}
                  formatter={(v: number) => [`${v.toFixed(1)} tok/s`, "Speed"]}
                />
                <Bar dataKey="tps" fill="#6366f1" radius={[4, 4, 0, 0]} name="tok/s" />
              </BarChart>
            </ResponsiveContainer>
          )}
        </div>

        {/* Price vs baseline */}
        <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5">
          <p className="text-sm font-semibold mb-4">Price vs Baseline ($/1M tokens)</p>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={priceChartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" />
              <XAxis dataKey="name" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip
                contentStyle={{ fontSize: 12, borderRadius: 8 }}
                formatter={(v: number) => [`$${v.toFixed(4)}`, "per 1M tokens"]}
              />
              <ReferenceLine
                y={data.economics.commercial_baseline_per_1m_usd}
                stroke="#f59e0b"
                strokeDasharray="4 2"
                label={{ value: "Baseline", fontSize: 10, fill: "#f59e0b" }}
              />
              <Bar
                dataKey="price"
                radius={[4, 4, 0, 0]}
                fill="#6366f1"
                name="$/1M tokens"
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Economics summary */}
      <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5">
        <p className="text-sm font-semibold mb-4">Economics Summary</p>
        <div className="grid grid-cols-2 md:grid-cols-3 gap-y-3 gap-x-6 text-sm">
          <Kv label="Baseline" value={`${fmtUsd(data.economics.commercial_baseline_per_1m_usd)}/1M`} />
          <Kv label="Our price" value={`${fmtUsd(data.economics.effective_price_per_1m_usd)}/1M`} />
          <Kv label="Provider cost" value={`${fmtUsd(data.economics.estimated_provider_cost_per_1m_usd)}/1M`} />
          <Kv label="Savings vs baseline" value={`${data.economics.savings_vs_baseline_pct.toFixed(1)}%`} accent />
          <Kv label="Total billed" value={fmtUsd(data.economics.total_billed_usd)} />
          <Kv label="Total tokens" value={data.tokens.total_tokens.toLocaleString()} />
        </div>
      </div>
    </div>
  );
}

function Kv({ label, value, accent }: { label: string; value: string; accent?: boolean }) {
  return (
    <div>
      <p className="text-xs text-zinc-500 dark:text-zinc-400">{label}</p>
      <p className={`font-semibold tabular mt-0.5 ${accent ? "text-accent-600 dark:text-accent-400" : "text-zinc-900 dark:text-zinc-100"}`}>
        {value}
      </p>
    </div>
  );
}
