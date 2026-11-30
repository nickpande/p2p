import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../../api/context";
import { Button } from "../ui/Button";
import { Input } from "../ui/Input";
import { Dialog } from "../ui/Dialog";
import { Provider, CreateProviderResponse } from "../../api/client";
import { cn } from "../../lib/utils";

interface AddProviderDialogProps {
  open: boolean;
  onClose: () => void;
}

export function AddProviderDialog({ open, onClose }: AddProviderDialogProps) {
  const { client, creds } = useApi();
  const qc = useQueryClient();
  const [form, setForm] = useState({ name: "", region: "ap-south", contact: "", notes: "" });
  const [result, setResult] = useState<CreateProviderResponse | null>(null);
  const [copied, setCopied] = useState(false);
  const [timeLeft, setTimeLeft] = useState<number | null>(null);
  const timerRef = React.useRef<ReturnType<typeof setInterval> | null>(null);

  const mutation = useMutation({
    mutationFn: () => client.createProvider(form),
    onSuccess: (data) => {
      setResult(data);
      qc.invalidateQueries({ queryKey: ["providers"] });
      // Countdown
      const expiresAt = new Date(data.code_expires_at).getTime();
      const tick = () => setTimeLeft(Math.max(0, Math.round((expiresAt - Date.now()) / 1000)));
      tick();
      timerRef.current = setInterval(tick, 1000);
    },
  });

  function handleClose() {
    if (timerRef.current) clearInterval(timerRef.current);
    setResult(null);
    setForm({ name: "", region: "ap-south", contact: "", notes: "" });
    setCopied(false);
    setTimeLeft(null);
    onClose();
  }

  function copyCode() {
    if (result) {
      navigator.clipboard.writeText(result.one_time_code).then(() => {
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
      });
    }
  }

  const baseUrl = creds.baseUrl || (typeof window !== "undefined" ? window.location.origin : "https://p2p-compute-platform.onrender.com");

  const linuxCmd = result
    ? `# 1. Install\ncurl -fsSL ${baseUrl}/install/linux.sh | bash\n\n# 2. Link\np2p-agent link --server ${baseUrl} --code ${result.one_time_code}\n\n# 3. Set limits\np2p-agent limits --cpu-pct 50 --ram-mb 4096 --gpu-pct 50 --vram-mb 4096\n\n# 4. Run\np2p-agent run`
    : "";

  const winCmd = result
    ? `# 1. Install (PowerShell)\niwr -useb ${baseUrl}/install/windows.ps1 | iex\n\n# 2. Link\np2p-agent link --server ${baseUrl} --code ${result.one_time_code}\n\n# 3. Set limits\np2p-agent limits --cpu-pct 50 --ram-mb 4096\n\n# 4. Run\np2p-agent run`
    : "";

  return (
    <Dialog open={open} onClose={handleClose} title="Add Provider" data-testid="add-provider-dialog">
      {!result ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            mutation.mutate();
          }}
          className="space-y-4"
        >
          <Input
            id="prov-name"
            label="Machine name *"
            required
            placeholder="e.g. gpu-box-1"
            value={form.name}
            onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            data-testid="provider-name-input"
          />
          <Input
            id="prov-region"
            label="Region"
            placeholder="ap-south"
            value={form.region}
            onChange={(e) => setForm((f) => ({ ...f, region: e.target.value }))}
          />
          <Input
            id="prov-contact"
            label="Contact (optional)"
            placeholder="email or name"
            value={form.contact}
            onChange={(e) => setForm((f) => ({ ...f, contact: e.target.value }))}
          />
          {mutation.isError && (
            <p className="text-xs text-red-500 rounded-lg bg-red-50 dark:bg-red-950 px-3 py-2">
              {(mutation.error as Error).message}
            </p>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" type="button" onClick={handleClose}>
              Cancel
            </Button>
            <Button
              variant="primary"
              type="submit"
              loading={mutation.isPending}
              disabled={!form.name.trim()}
              data-testid="create-provider-btn"
            >
              Create & get link code
            </Button>
          </div>
        </form>
      ) : (
        <div className="space-y-5">
          {/* One-time code */}
          <div className="rounded-xl bg-zinc-50 dark:bg-zinc-800 border border-zinc-200 dark:border-zinc-700 p-4">
            <p className="text-xs text-zinc-500 mb-2 font-medium">One-time linking code</p>
            <div className="flex items-center gap-3">
              <code className="tabular text-2xl font-bold tracking-widest text-accent-600 dark:text-accent-400 flex-1">
                {result.one_time_code}
              </code>
              <Button size="sm" variant="outline" onClick={copyCode} aria-label="Copy code">
                {copied ? "Copied!" : "Copy"}
              </Button>
            </div>
            {timeLeft !== null && (
              <p
                className={cn(
                  "mt-2 text-xs font-medium tabular",
                  timeLeft < 120 ? "text-red-500" : "text-zinc-500"
                )}
                role="timer"
                aria-live="polite"
                data-testid="expiry-countdown"
              >
                Expires in {Math.floor(timeLeft / 60)}:{String(timeLeft % 60).padStart(2, "0")}
              </p>
            )}
          </div>

          {/* Install commands */}
          <div>
            <p className="text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-2">Linux / macOS</p>
            <pre className="text-xs bg-zinc-900 text-zinc-200 rounded-lg p-3 overflow-x-auto whitespace-pre-wrap">
              {linuxCmd}
            </pre>
          </div>
          <div>
            <p className="text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-2">Windows (PowerShell)</p>
            <pre className="text-xs bg-zinc-900 text-zinc-200 rounded-lg p-3 overflow-x-auto whitespace-pre-wrap">
              {winCmd}
            </pre>
          </div>

          <div className="flex justify-end">
            <Button variant="default" onClick={handleClose}>
              Done
            </Button>
          </div>
        </div>
      )}
    </Dialog>
  );
}

// ---- Provider row drawer ------------------------------------------------

interface ProviderDrawerProps {
  provider: Provider | null;
  onClose: () => void;
}

import { Drawer } from "../ui/Dialog";
import { StatusDot } from "../ui/StatusDot";
import { fmtMb, fmtMs, fmtRelTime, fmtTps } from "../../lib/utils";

export function ProviderDrawer({ provider, onClose }: ProviderDrawerProps) {
  const { client } = useApi();
  const qc = useQueryClient();

  const { data: detail, isLoading } = useQuery({
    queryKey: ["provider-detail", provider?.provider_id],
    queryFn: () => client.getProvider(provider!.provider_id),
    enabled: !!provider,
    refetchInterval: 5000,
  });

  const pause = useMutation({
    mutationFn: () => client.pauseProvider(provider!.provider_id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["providers"] }),
  });
  const resume = useMutation({
    mutationFn: () => client.resumeProvider(provider!.provider_id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["providers"] }),
  });

  const p = detail ?? provider;
  const status = !p ? "offline" : p.paused ? "paused" : p.online ? "online" : "offline";
  const hasHardware = Boolean(p?.hardware && Object.keys(p.hardware).length > 0 && p.hardware.cpu_model);
  const hasLimits = Boolean(p?.limits && Object.keys(p.limits).length > 0 && typeof p.limits.cpu_pct === "number");

  return (
    <Drawer open={!!provider} onClose={onClose} title={p?.name ?? "Provider"}>
      {isLoading && !provider && (
        <div className="text-sm text-zinc-400">Loading...</div>
      )}
      {p && (
        <div className="space-y-6 text-sm">
          {/* Status & actions */}
          <div className="flex items-center justify-between">
            <StatusDot status={status} />
            <div className="flex gap-2">
              {p.paused ? (
                <Button
                  size="sm"
                  variant="primary"
                  loading={resume.isPending}
                  onClick={() => resume.mutate()}
                >
                  Resume
                </Button>
              ) : (
                <Button
                  size="sm"
                  variant="outline"
                  loading={pause.isPending}
                  onClick={() => pause.mutate()}
                >
                  Pause
                </Button>
              )}
            </div>
          </div>

          {/* Identity */}
          <Section title="Identity">
            <Row label="ID" value={p.provider_id} mono />
            <Row label="Region" value={p.region} />
            <Row label="Agent version" value={p.agent_version ?? "—"} />
            <Row label="Last heartbeat" value={fmtRelTime(p.last_heartbeat_at)} />
            <Row label="Benchmark" value={fmtTps(p.benchmark_tps)} />
          </Section>

          {/* Hardware */}
          {hasHardware && p.hardware && (
            <Section title="Hardware">
              <Row label="CPU" value={`${p.hardware.cpu_model ?? "—"} (${p.hardware.cpu_cores ?? "—"} cores)`} />
              <Row label="RAM total" value={p.hardware.ram_total_mb ? fmtMb(p.hardware.ram_total_mb) : "—"} />
              <Row label="RAM free" value={p.hardware.ram_free_mb ? fmtMb(p.hardware.ram_free_mb) : "—"} />
              {p.hardware.gpu_name && (
                <>
                  <Row label="GPU" value={p.hardware.gpu_name} />
                  <Row label="VRAM total" value={p.hardware.vram_total_mb ? fmtMb(p.hardware.vram_total_mb) : "—"} />
                  <Row label="VRAM free" value={p.hardware.vram_free_mb ? fmtMb(p.hardware.vram_free_mb) : "—"} />
                </>
              )}
              <Row label="Disk free" value={typeof p.hardware.disk_free_gb === "number" ? `${p.hardware.disk_free_gb.toFixed(1)} GB` : "—"} />
              <Row label="Upload" value={typeof p.hardware.upload_mbps === "number" ? `${p.hardware.upload_mbps.toFixed(1)} Mbps` : "—"} />
              <Row label="Download" value={typeof p.hardware.download_mbps === "number" ? `${p.hardware.download_mbps.toFixed(1)} Mbps` : "—"} />
              <Row label="Latency" value={fmtMs(p.hardware.latency_ms)} />
              <Row label="OS" value={`${p.hardware.os_name ?? "—"} (${p.hardware.arch ?? "—"})`} />
            </Section>
          )}

          {/* Capacity limits */}
          {hasLimits && p.limits && (
            <Section title="Capacity limits">
              <Row label="CPU" value={`${p.limits.cpu_pct}%`} />
              <Row label="RAM" value={fmtMb(p.limits.ram_mb)} />
              <Row label="GPU" value={`${p.limits.gpu_pct}%`} />
              <Row label="VRAM" value={fmtMb(p.limits.vram_mb)} />
              <Row label="Bandwidth" value={`${p.limits.bandwidth_mbps} Mbps`} />
            </Section>
          )}

          {/* Recent jobs */}
          {detail && (
            <Section title="Recent jobs">
              {detail.recent_jobs.length === 0 ? (
                <p className="text-xs text-zinc-400">No jobs yet</p>
              ) : (
                <div className="space-y-2">
                  {detail.recent_jobs.map((j) => (
                    <div
                      key={j.job_id}
                      className="flex justify-between items-center text-xs py-1.5 border-b border-zinc-100 dark:border-zinc-800 last:border-0"
                    >
                      <div>
                        <span className="font-medium">{j.model.split("-")[0]}</span>
                        <span
                          className={cn(
                            "ml-2 px-1.5 py-0.5 rounded text-[10px] font-medium",
                            j.status === "completed"
                              ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-900 dark:text-emerald-300"
                              : j.status === "failed"
                              ? "bg-red-100 text-red-700 dark:bg-red-900 dark:text-red-300"
                              : "bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400"
                          )}
                        >
                          {j.status}
                        </span>
                      </div>
                      <div className="text-zinc-400 tabular">
                        {fmtTps(j.tokens_per_sec)} · {fmtMs(j.ttft_ms)} TTFT
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Section>
          )}
        </div>
      )}
    </Drawer>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="text-xs font-semibold uppercase tracking-wide text-zinc-400 dark:text-zinc-500 mb-2">
        {title}
      </p>
      <div className="space-y-1">{children}</div>
    </div>
  );
}

function Row({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex justify-between gap-4 py-0.5">
      <span className="text-zinc-500 dark:text-zinc-400 shrink-0">{label}</span>
      <span
        className={cn(
          "text-zinc-900 dark:text-zinc-100 text-right tabular",
          mono && "font-mono text-xs"
        )}
      >
        {value}
      </span>
    </div>
  );
}
