import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApi } from "../../api/context";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { StatusDot } from "../ui/StatusDot";
import { SkeletonCard } from "../ui/Skeleton";
import { fmtMb, fmtRelTime, fmtTps } from "../../lib/utils";
import {
  Laptop,
  Plus,
  Pause,
  Play,
  Trash2,
  RefreshCw,
  Cpu,
  Activity,
  ArrowLeft,
  Sliders,
} from "lucide-react";
import { DeviceDetail, DeviceListItem } from "../../api/client";

interface DevicesProps {
  onAddDevice: () => void;
}

export function ProviderDevicesPage({ onAddDevice }: DevicesProps) {
  const { client } = useApi();
  const [selectedId, setSelectedId] = useState<string | null>(null);

  // Poll list every 4 seconds
  const {
    data: devices,
    isLoading,
    refetch,
    isFetching,
  } = useQuery({
    queryKey: ["provider-devices"],
    queryFn: () => client.listDevices(),
    refetchInterval: () =>
      typeof document !== "undefined" && document.visibilityState === "visible" ? 4000 : false,
  });

  if (selectedId) {
    return (
      <DeviceDetailPage
        deviceId={selectedId}
        onBack={() => {
          setSelectedId(null);
          refetch();
        }}
      />
    );
  }

  return (
    <div className="max-w-4xl mx-auto py-8 px-4 space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-zinc-900 dark:text-zinc-100">
            My Compute Devices
          </h1>
          <p className="text-xs text-zinc-500 dark:text-zinc-400 mt-0.5">
            Manage your connected machines, view performance, and adjust sharing limits.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="ghost" onClick={() => refetch()} disabled={isFetching}>
            <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? "animate-spin" : ""}`} />
          </Button>
          <Button variant="primary" size="sm" onClick={onAddDevice}>
            <Plus className="w-4 h-4 mr-1" /> Add Device
          </Button>
        </div>
      </div>

      {isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : !devices || devices.length === 0 ? (
        <Card className="p-12 text-center space-y-4">
          <div className="w-12 h-12 rounded-2xl bg-zinc-100 dark:bg-zinc-800 flex items-center justify-center mx-auto text-zinc-400">
            <Laptop className="w-6 h-6" />
          </div>
          <div className="space-y-1">
            <h3 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
              No devices added yet
            </h3>
            <p className="text-xs text-zinc-500 max-w-sm mx-auto">
              Connect your computer to start contributing compute capacity to the peer network.
            </p>
          </div>
          <Button variant="primary" onClick={onAddDevice}>
            <Plus className="w-4 h-4 mr-1" /> Add your first device
          </Button>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {devices.map((d) => (
            <DeviceCard key={d.id} device={d} onSelect={() => setSelectedId(d.id)} />
          ))}
        </div>
      )}
    </div>
  );
}

function DeviceCard({ device, onSelect }: { device: DeviceListItem; onSelect: () => void }) {
  const status = !device.is_linked
    ? "unlinked"
    : device.paused
    ? "paused"
    : device.online
    ? "online"
    : "offline";

  return (
    <Card
      className="p-5 hover:border-zinc-300 dark:hover:border-zinc-700 transition cursor-pointer flex flex-col justify-between"
      onClick={onSelect}
    >
      <div className="space-y-3">
        <div className="flex items-start justify-between">
          <div className="flex items-center gap-2">
            <div className="p-2 rounded-lg bg-zinc-100 dark:bg-zinc-800 text-zinc-700 dark:text-zinc-300">
              <Laptop className="w-4 h-4" />
            </div>
            <div>
              <h3 className="font-semibold text-sm text-zinc-900 dark:text-zinc-100">{device.name}</h3>
              <p className="text-[11px] text-zinc-400 uppercase tracking-wide">
                {device.os_target || "Unknown OS"}
              </p>
            </div>
          </div>
          <StatusDot status={status === "unlinked" ? "offline" : status} label={status} />
        </div>

        <div className="grid grid-cols-2 gap-2 text-xs pt-1 border-t border-zinc-100 dark:border-zinc-800">
          <div>
            <span className="text-zinc-400">Benchmark:</span>{" "}
            <span className="font-medium">{fmtTps(device.benchmark_tps)}</span>
          </div>
          <div>
            <span className="text-zinc-400">Active jobs:</span>{" "}
            <span className="font-medium">{device.active_jobs}</span>
          </div>
          <div className="col-span-2 text-zinc-400 text-[11px]">
            {device.last_heartbeat_at
              ? `Heartbeat ${fmtRelTime(device.last_heartbeat_at)}`
              : "Never connected"}
          </div>
        </div>
      </div>

      <div className="mt-4 pt-3 border-t border-zinc-100 dark:border-zinc-800 flex justify-between items-center text-xs text-accent-600 dark:text-accent-400 font-medium">
        <span>Manage settings →</span>
      </div>
    </Card>
  );
}

function DeviceDetailPage({ deviceId, onBack }: { deviceId: string; onBack: () => void }) {
  const { client } = useApi();
  const [editingLimits, setEditingLimits] = useState(false);
  const [limitForm, setLimitForm] = useState({
    cpu_pct: 50,
    ram_mb: 4096,
    gpu_pct: 50,
  });

  const {
    data: device,
    isLoading,
    refetch,
  } = useQuery<DeviceDetail>({
    queryKey: ["provider-device-detail", deviceId],
    queryFn: async () => {
      const d = await client.getDevice(deviceId);
      setLimitForm({
        cpu_pct: d.limits.cpu_pct,
        ram_mb: d.limits.ram_mb,
        gpu_pct: d.limits.gpu_pct,
      });
      return d;
    },
    refetchInterval: 3000,
  });

  if (isLoading || !device) {
    return (
      <div className="max-w-3xl mx-auto py-8 px-4 space-y-4">
        <SkeletonCard />
      </div>
    );
  }

  async function handleTogglePause() {
    if (!device) return;
    if (device.paused) {
      await client.resumeDevice(device.id);
    } else {
      await client.pauseDevice(device.id);
    }
    refetch();
  }

  async function handleDelete() {
    if (!device) return;
    if (!confirm(`Are you sure you want to remove ${device.name}?`)) return;
    await client.deleteDevice(device.id);
    onBack();
  }

  async function handleSaveLimits() {
    if (!device) return;
    await client.updateDeviceLimits(device.id, limitForm);
    setEditingLimits(false);
    refetch();
  }

  const status = !device.is_linked
    ? "unlinked"
    : device.paused
    ? "paused"
    : device.online
    ? "online"
    : "offline";

  return (
    <div className="max-w-3xl mx-auto py-8 px-4 space-y-6">
      <div className="flex items-center justify-between">
        <button
          onClick={onBack}
          className="flex items-center gap-1.5 text-xs text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200 transition"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> Back to My Devices
        </button>
        <div className="flex items-center gap-2">
          {device.is_linked && (
            <Button
              size="sm"
              variant={device.paused ? "primary" : "secondary"}
              onClick={handleTogglePause}
            >
              {device.paused ? (
                <>
                  <Play className="w-3.5 h-3.5 mr-1" /> Resume
                </>
              ) : (
                <>
                  <Pause className="w-3.5 h-3.5 mr-1" /> Pause
                </>
              )}
            </Button>
          )}
          <Button size="sm" variant="danger" onClick={handleDelete}>
            <Trash2 className="w-3.5 h-3.5 mr-1" /> Remove
          </Button>
        </div>
      </div>

      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-zinc-900 dark:text-zinc-100">{device.name}</h1>
          <p className="text-xs text-zinc-400 mt-0.5 uppercase tracking-wide">
            {device.os_target || "Machine"} · ID: {device.id}
          </p>
        </div>
        <StatusDot status={status === "unlinked" ? "offline" : status} label={status} />
      </div>

      {/* Hardware Spec */}
      <Card className="p-5 space-y-4">
        <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-500 flex items-center gap-2">
          <Cpu className="w-4 h-4 text-accent-500" /> Detected Hardware
        </h3>
        {device.hardware ? (
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
            <div>
              <span className="text-zinc-400 block">CPU:</span>
              <span className="font-medium">{device.hardware.cpu_model}</span> ({device.hardware.cpu_cores} cores)
            </div>
            <div>
              <span className="text-zinc-400 block">Total RAM:</span>
              <span className="font-medium">{fmtMb(device.hardware.ram_total_mb)}</span>
            </div>
            <div>
              <span className="text-zinc-400 block">GPU:</span>
              <span className="font-medium">{device.hardware.gpu_name || "None / Integrated"}</span>
            </div>
            <div>
              <span className="text-zinc-400 block">VRAM:</span>
              <span className="font-medium">{fmtMb(device.hardware.vram_total_mb)}</span>
            </div>
            <div>
              <span className="text-zinc-400 block">Benchmark:</span>
              <span className="font-medium">{fmtTps(device.hardware.benchmark_tps)}</span>
            </div>
            <div>
              <span className="text-zinc-400 block">Agent version:</span>
              <span className="font-medium">{device.agent_version || "—"}</span>
            </div>
          </div>
        ) : (
          <div className="text-xs text-zinc-500">
            Waiting for agent to link and submit hardware specifications.
          </div>
        )}
      </Card>

      {/* Limits & Capacity */}
      <Card className="p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-500 flex items-center gap-2">
            <Sliders className="w-4 h-4 text-accent-500" /> Resource Limits
          </h3>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => setEditingLimits(!editingLimits)}
          >
            {editingLimits ? "Cancel" : "Edit Limits"}
          </Button>
        </div>

        {editingLimits ? (
          <div className="space-y-3 pt-2">
            <div>
              <div className="flex justify-between text-xs font-medium mb-1">
                <span>Max CPU Usage</span>
                <span>{limitForm.cpu_pct}%</span>
              </div>
              <input
                type="range"
                min={10}
                max={90}
                step={5}
                value={limitForm.cpu_pct}
                onChange={(e) => setLimitForm({ ...limitForm, cpu_pct: Number(e.target.value) })}
                className="w-full accent-accent-600"
              />
            </div>
            <div>
              <div className="flex justify-between text-xs font-medium mb-1">
                <span>Max RAM Allocated</span>
                <span>{fmtMb(limitForm.ram_mb)}</span>
              </div>
              <input
                type="range"
                min={1024}
                max={32768}
                step={1024}
                value={limitForm.ram_mb}
                onChange={(e) => setLimitForm({ ...limitForm, ram_mb: Number(e.target.value) })}
                className="w-full accent-accent-600"
              />
            </div>
            <div className="flex justify-end pt-2">
              <Button size="sm" variant="primary" onClick={handleSaveLimits}>
                Save Changes
              </Button>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-3 gap-3 text-xs">
            <div>
              <span className="text-zinc-400 block">CPU limit:</span>
              <span className="font-medium">{device.limits.cpu_pct}%</span>
            </div>
            <div>
              <span className="text-zinc-400 block">RAM cap:</span>
              <span className="font-medium">{fmtMb(device.limits.ram_mb)}</span>
            </div>
            <div>
              <span className="text-zinc-400 block">GPU limit:</span>
              <span className="font-medium">{device.limits.gpu_pct}%</span>
            </div>
          </div>
        )}
      </Card>

      {/* Recent Jobs */}
      <Card className="p-5 space-y-3">
        <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-500 flex items-center gap-2">
          <Activity className="w-4 h-4 text-accent-500" /> Recent Completed Computations
        </h3>
        <p className="text-[11px] text-zinc-400">
          Privacy guarantee: prompts and outputs are executed inside isolated sandboxes and never stored or returned to this view.
        </p>

        {device.recent_jobs.length === 0 ? (
          <div className="text-xs text-zinc-500 py-3">No jobs executed on this device yet.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-zinc-100 dark:border-zinc-800 text-zinc-400">
                  <th className="pb-2 font-medium">Job ID</th>
                  <th className="pb-2 font-medium">Tokens</th>
                  <th className="pb-2 font-medium">Speed</th>
                  <th className="pb-2 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
                {device.recent_jobs.map((j) => (
                  <tr key={j.job_id}>
                    <td className="py-2 font-mono text-[11px] text-zinc-500">{j.job_id}</td>
                    <td className="py-2">{j.tokens.toLocaleString()}</td>
                    <td className="py-2">{j.tokens_per_sec ? `${j.tokens_per_sec.toFixed(1)} tok/s` : "—"}</td>
                    <td className="py-2">
                      <span className="px-1.5 py-0.5 rounded text-[10px] bg-emerald-100 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-400 font-medium">
                        {j.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
