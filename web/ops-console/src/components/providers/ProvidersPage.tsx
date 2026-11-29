import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApi } from "../../api/context";
import { Provider } from "../../api/client";
import { StatusDot } from "../ui/StatusDot";
import { Button } from "../ui/Button";
import { SkeletonRow } from "../ui/Skeleton";
import { fmtMb, fmtRelTime, fmtTps } from "../../lib/utils";
import { AddProviderDialog, ProviderDrawer } from "./ProviderDialogs";
import { Plus, RefreshCw } from "lucide-react";

export function ProvidersPage() {
  const { client } = useApi();
  const [showAdd, setShowAdd] = useState(false);
  const [selected, setSelected] = useState<Provider | null>(null);

  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ["providers"],
    queryFn: () => client.listProviders(),
    refetchInterval: () =>
      typeof document !== "undefined" && document.visibilityState === "visible" ? 5000 : false,
  });

  const providers = data?.providers ?? [];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-lg font-semibold">Providers</h1>
          <p className="text-sm text-zinc-500 dark:text-zinc-400 mt-0.5">
            {providers.length} machine{providers.length !== 1 ? "s" : ""} registered
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="ghost"
            onClick={() => refetch()}
            aria-label="Refresh"
            disabled={isFetching}
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? "animate-spin" : ""}`} />
          </Button>
          <Button size="sm" variant="primary" onClick={() => setShowAdd(true)}>
            <Plus className="w-3.5 h-3.5" />
            Add Provider
          </Button>
        </div>
      </div>

      {/* Table */}
      <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 overflow-hidden bg-white dark:bg-zinc-900">
        <div className="overflow-x-auto">
          <table className="w-full text-sm" role="grid">
            <thead>
              <tr className="border-b border-zinc-100 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-900/80">
                {["Name", "Status", "Hardware", "Benchmark", "Active job", "Heartbeat", "Agent"].map(
                  (h) => (
                    <th
                      key={h}
                      className="px-4 py-3 text-left text-xs font-semibold text-zinc-500 dark:text-zinc-400 uppercase tracking-wide whitespace-nowrap"
                    >
                      {h}
                    </th>
                  )
                )}
              </tr>
            </thead>
            <tbody>
              {isLoading &&
                Array.from({ length: 3 }).map((_, i) => <SkeletonRow key={i} />)}

              {isError && (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center">
                    <p className="text-sm text-red-500 mb-3">
                      {(error as Error).message}
                    </p>
                    <Button size="sm" variant="outline" onClick={() => refetch()}>
                      Retry
                    </Button>
                  </td>
                </tr>
              )}

              {!isLoading && !isError && providers.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-14 text-center">
                    <p className="text-zinc-400 dark:text-zinc-500 text-sm">
                      No Providers yet. Add your first machine.
                    </p>
                    <Button
                      size="sm"
                      variant="primary"
                      className="mt-4"
                      onClick={() => setShowAdd(true)}
                    >
                      <Plus className="w-3.5 h-3.5" />
                      Add Provider
                    </Button>
                  </td>
                </tr>
              )}

              {providers.map((p) => (
                <ProviderRow
                  key={p.provider_id}
                  provider={p}
                  onClick={() => setSelected(p)}
                />
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <AddProviderDialog open={showAdd} onClose={() => setShowAdd(false)} />
      <ProviderDrawer provider={selected} onClose={() => setSelected(null)} />
    </div>
  );
}

function ProviderRow({ provider: p, onClick }: { provider: Provider; onClick: () => void }) {
  const status = p.paused ? "paused" : p.online ? "online" : "offline";

  return (
    <tr
      className="border-b border-zinc-100 dark:border-zinc-800 last:border-0 hover:bg-zinc-50 dark:hover:bg-zinc-800/50 cursor-pointer transition-colors"
      onClick={onClick}
      onKeyDown={(e) => e.key === "Enter" && onClick()}
      tabIndex={0}
      role="row"
    >
      <td className="px-4 py-3 font-medium text-zinc-900 dark:text-zinc-100 whitespace-nowrap">
        {p.name}
        {!p.linked && (
          <span className="ml-2 text-[10px] text-zinc-400 bg-zinc-100 dark:bg-zinc-800 rounded px-1.5 py-0.5">
            not linked
          </span>
        )}
      </td>
      <td className="px-4 py-3">
        <StatusDot status={status} />
      </td>
      <td className="px-4 py-3 text-zinc-500 dark:text-zinc-400 text-xs whitespace-nowrap">
        {p.hardware ? (
          <>
            {p.hardware.cpu_cores}c · {fmtMb(p.hardware.ram_total_mb)}
            {p.hardware.gpu_name ? ` · ${fmtMb(p.hardware.vram_total_mb)} VRAM` : ""}
          </>
        ) : (
          "—"
        )}
      </td>
      <td className="px-4 py-3 tabular text-zinc-700 dark:text-zinc-300 whitespace-nowrap">
        {fmtTps(p.benchmark_tps)}
      </td>
      <td className="px-4 py-3 text-zinc-500 dark:text-zinc-400 text-xs font-mono truncate max-w-[120px]">
        {p.active_job_id ? (
          <span className="text-accent-600 dark:text-accent-400">{p.active_job_id}</span>
        ) : (
          "—"
        )}
      </td>
      <td className="px-4 py-3 text-zinc-500 dark:text-zinc-400 text-xs tabular whitespace-nowrap">
        {fmtRelTime(p.last_heartbeat_at)}
      </td>
      <td className="px-4 py-3 text-zinc-400 text-xs">{p.agent_version ?? "—"}</td>
    </tr>
  );
}
