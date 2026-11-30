import { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApi } from "../../api/context";
import { Button } from "../ui/Button";
import { Input } from "../ui/Input";
import { Card } from "../ui/Card";
import { SkeletonCard } from "../ui/Skeleton";
import {
  DeviceCreateResponse,
  DeviceDetail,
} from "../../api/client";
import {
  Check,
  Copy,
  ChevronRight,
  ChevronLeft,
  AlertTriangle,
  Clock,
  Laptop,
  CheckCircle2,
  RefreshCw,
  Sliders,
  Shield,
  Activity,
  Terminal,
} from "lucide-react";
import { fmtMb, fmtTps } from "../../lib/utils";

interface AddDeviceWizardProps {
  onDone: (deviceId?: string) => void;
  onCancel: () => void;
}

type Step = 1 | 2 | 3 | 4 | 5;

export function AddDeviceWizard({ onDone, onCancel }: AddDeviceWizardProps) {
  const { client } = useApi();

  // Guess OS from user agent
  const defaultOs = (() => {
    if (typeof navigator === "undefined") return "linux";
    const ua = navigator.userAgent.toLowerCase();
    if (ua.includes("win")) return "windows";
    if (ua.includes("mac")) return "macos";
    return "linux";
  })();

  const [step, setStep] = useState<Step>(1);
  const [selectedOs, setSelectedOs] = useState<string>(defaultOs);
  const [nickname, setNickname] = useState("");

  const [deviceCreated, setDeviceCreated] = useState<DeviceCreateResponse | null>(() => {
    // Resume pending device if stored in sessionStorage
    const saved = sessionStorage.getItem("p2p_pending_device");
    if (saved) {
      try {
        return JSON.parse(saved);
      } catch {
        return null;
      }
    }
    return null;
  });

  const [copiedCmd, setCopiedCmd] = useState(false);
  const [copiedSha, setCopiedSha] = useState(false);
  const [copiedDoc, setCopiedDoc] = useState(false);
  const [timeLeft, setTimeLeft] = useState<number | null>(null);
  const [waitingElapsed, setWaitingElapsed] = useState(0);

  // Editable limits in Step 5
  const [limits, setLimits] = useState({
    cpu_pct: 50,
    gpu_pct: 50,
    ram_mb: 4096,
    vram_mb: 4096,
    bandwidth_mbps: 25,
  });

  // Fetch OS content
  const { data: osContent, isLoading: osLoading } = useQuery({
    queryKey: ["onboarding-os", selectedOs],
    queryFn: () => client.getOnboardingContent(selectedOs),
  });

  // Countdown timer for link code
  useEffect(() => {
    if (deviceCreated) {
      sessionStorage.setItem("p2p_pending_device", JSON.stringify(deviceCreated));
      const expires = new Date(deviceCreated.code_expires_at).getTime();
      const tick = () => {
        const remaining = Math.max(0, Math.round((expires - Date.now()) / 1000));
        setTimeLeft(remaining);
      };
      tick();
      const id = setInterval(tick, 1000);
      return () => clearInterval(id);
    }
  }, [deviceCreated]);

  // Elapsed time tracker for Step 4
  useEffect(() => {
    if (step === 4) {
      const id = setInterval(() => setWaitingElapsed((s) => s + 1), 1000);
      return () => clearInterval(id);
    }
  }, [step]);

  // Poll for device link in Step 4
  const { data: linkedDevice } = useQuery<DeviceDetail>({
    queryKey: ["device-check", deviceCreated?.id],
    queryFn: () => client.getDevice(deviceCreated!.id),
    enabled: step === 4 && !!deviceCreated?.id,
    refetchInterval: (query) => {
      const d = query.state.data as DeviceDetail | undefined;
      return d && d.is_linked ? false : 2000;
    },
  });

  // Advance to Step 5 once device links
  useEffect(() => {
    if (step === 4 && linkedDevice && linkedDevice.is_linked) {
      sessionStorage.removeItem("p2p_pending_device");
      setStep(5);
    }
  }, [step, linkedDevice]);

  async function handleCreateDevice() {
    try {
      const res = await client.createDevice({ os: selectedOs, nickname: nickname || undefined });
      setDeviceCreated(res);
      setStep(3);
    } catch (err: unknown) {
      alert(err instanceof Error ? err.message : "Failed to create device");
    }
  }

  async function handleRegenerateCode() {
    if (!deviceCreated) return;
    try {
      const res = await client.regenerateDeviceCode(deviceCreated.id);
      setDeviceCreated({
        ...deviceCreated,
        one_time_code: res.one_time_code,
        code_expires_at: res.code_expires_at,
        install_command: res.install_command,
        install_script_sha256: res.install_script_sha256,
      });
    } catch (err: unknown) {
      alert(err instanceof Error ? err.message : "Failed to regenerate code");
    }
  }

  async function handleSaveLimits() {
    if (deviceCreated) {
      await client.updateDeviceLimits(deviceCreated.id, limits);
    }
    onDone(deviceCreated?.id);
  }

  return (
    <div className="max-w-2xl mx-auto space-y-6 py-6 px-4">
      {/* Header & Stepper */}
      <div className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-xl font-bold tracking-tight text-zinc-900 dark:text-zinc-100">
              Add Compute Device
            </h1>
            <p className="text-xs text-zinc-500 dark:text-zinc-400 mt-0.5">
              Connect your workstation or server in 5 simple steps.
            </p>
          </div>
          <button
            onClick={onCancel}
            className="text-xs text-zinc-400 hover:text-zinc-600 dark:hover:text-zinc-300"
          >
            Cancel
          </button>
        </div>

        {/* Stepper Progress */}
        <div className="flex items-center justify-between border-y border-zinc-200 dark:border-zinc-800 py-3">
          {[
            { num: 1, title: "Choose OS" },
            { num: 2, title: "Requirements" },
            { num: 3, title: "Install & Link" },
            { num: 4, title: "Waiting" },
            { num: 5, title: "Limits" },
          ].map((s) => (
            <div key={s.num} className="flex items-center gap-2">
              <span
                className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-semibold ${
                  step === s.num
                    ? "bg-accent-600 text-white"
                    : step > s.num
                    ? "bg-emerald-600 text-white"
                    : "bg-zinc-100 dark:bg-zinc-800 text-zinc-400"
                }`}
              >
                {step > s.num ? "✓" : s.num}
              </span>
              <span
                className={`hidden sm:inline text-xs font-medium ${
                  step === s.num ? "text-zinc-900 dark:text-zinc-100" : "text-zinc-400"
                }`}
              >
                {s.title}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* STEP 1: CHOOSE OS */}
      {step === 1 && (
        <div className="space-y-4">
          <p className="text-xs text-zinc-600 dark:text-zinc-400">
            Select the operating system running on the machine you want to add:
          </p>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            {[
              {
                id: "linux",
                label: "Linux",
                desc: "Ubuntu, Debian, Fedora, Arch",
                icon: "🐧",
                badge: "Full GPU & Docker",
              },
              {
                id: "windows",
                label: "Windows",
                desc: "Windows 10 / 11 64-bit",
                icon: "🪟",
                badge: "WSL2 & NVIDIA",
              },
              {
                id: "macos",
                label: "macOS",
                desc: "Apple Silicon & Intel",
                icon: "🍎",
                badge: "Experimental, CPU only",
              },
            ].map((os) => (
              <button
                key={os.id}
                type="button"
                onClick={() => setSelectedOs(os.id)}
                className={`flex flex-col text-left p-4 rounded-xl border transition ${
                  selectedOs === os.id
                    ? "border-accent-600 bg-accent-50/30 dark:bg-accent-950/20 ring-2 ring-accent-500/20"
                    : "border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 hover:border-zinc-300"
                }`}
              >
                <div className="text-3xl mb-2">{os.icon}</div>
                <div className="font-semibold text-sm text-zinc-900 dark:text-zinc-100">
                  {os.label}
                </div>
                <div className="text-xs text-zinc-500 dark:text-zinc-400 mt-0.5">{os.desc}</div>
                <div className="mt-3">
                  <span
                    className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${
                      os.id === "macos"
                        ? "bg-amber-100 text-amber-700 dark:bg-amber-950/60 dark:text-amber-400"
                        : "bg-zinc-100 text-zinc-600 dark:bg-zinc-800 dark:text-zinc-400"
                    }`}
                  >
                    {os.badge}
                  </span>
                </div>
              </button>
            ))}
          </div>

          <div className="pt-2">
            <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1">
              Machine nickname (optional)
            </label>
            <Input
              placeholder="e.g. Home RTX 4090, Office Mac mini"
              value={nickname}
              onChange={(e) => setNickname(e.target.value)}
            />
          </div>

          <div className="flex justify-end gap-2 pt-4">
            <Button variant="primary" onClick={() => setStep(2)}>
              Next: Check Requirements <ChevronRight className="w-4 h-4 ml-1" />
            </Button>
          </div>
        </div>
      )}

      {/* STEP 2: CHECK REQUIREMENTS */}
      {step === 2 && (
        <div className="space-y-5">
          {osLoading || !osContent ? (
            <SkeletonCard />
          ) : (
            <>
              {osContent.status_badge && (
                <div className="p-3 rounded-lg bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-900 flex items-start gap-2 text-xs text-amber-800 dark:text-amber-300">
                  <AlertTriangle className="w-4 h-4 mt-0.5 flex-shrink-0" />
                  <div>
                    <span className="font-semibold">{osContent.status_badge}: </span>
                    On macOS, models run in CPU mode. NVIDIA GPU acceleration is currently available on Linux and Windows.
                  </div>
                </div>
              )}

              {/* Requirements Checklist */}
              <Card className="p-4 space-y-3">
                <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-500">
                  Hardware & Environment Checklist
                </h3>
                <ul className="space-y-2 text-xs text-zinc-700 dark:text-zinc-300">
                  {osContent.requirements_checklist.map((item, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <Check className="w-3.5 h-3.5 text-emerald-600 mt-0.5 flex-shrink-0" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </Card>

              {/* Supported Models from Backend Catalog */}
              <Card className="p-4 space-y-3">
                <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-500">
                  Catalog Models You Can Host
                </h3>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-zinc-100 dark:border-zinc-800 text-zinc-400">
                        <th className="pb-2 font-medium">Model</th>
                        <th className="pb-2 font-medium">Min RAM</th>
                        <th className="pb-2 font-medium">Min VRAM</th>
                        <th className="pb-2 font-medium">Tier</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
                      {osContent.catalog_models.map((m) => (
                        <tr key={m.id}>
                          <td className="py-2 font-medium text-zinc-900 dark:text-zinc-100">
                            {m.display_name}
                          </td>
                          <td className="py-2 text-zinc-500">{fmtMb(m.min_ram_mb)}</td>
                          <td className="py-2 text-zinc-500">
                            {m.min_vram_mb === 0 ? "CPU OK" : fmtMb(m.min_vram_mb)}
                          </td>
                          <td className="py-2">
                            <span className="px-1.5 py-0.5 bg-zinc-100 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-400 rounded text-[10px]">
                              {m.tier}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>

              {/* Self-check doctor command */}
              <div className="p-4 rounded-xl bg-zinc-900 text-zinc-100 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-zinc-400 flex items-center gap-1.5 font-medium">
                    <Terminal className="w-3.5 h-3.5 text-accent-400" /> Verify hardware with Doctor:
                  </span>
                  <button
                    onClick={() => {
                      navigator.clipboard.writeText(osContent.doctor_command);
                      setCopiedDoc(true);
                      setTimeout(() => setCopiedDoc(false), 2000);
                    }}
                    className="text-[11px] text-zinc-400 hover:text-white flex items-center gap-1"
                  >
                    {copiedDoc ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                    {copiedDoc ? "Copied!" : "Copy"}
                  </button>
                </div>
                <code className="block text-xs font-mono text-emerald-400 select-all">
                  {osContent.doctor_command}
                </code>
              </div>

              <div className="flex justify-between items-center pt-2">
                <Button variant="ghost" onClick={() => setStep(1)}>
                  <ChevronLeft className="w-4 h-4 mr-1" /> Back
                </Button>
                <Button variant="primary" onClick={handleCreateDevice}>
                  Generate Link Code & Continue <ChevronRight className="w-4 h-4 ml-1" />
                </Button>
              </div>
            </>
          )}
        </div>
      )}

      {/* STEP 3: INSTALL AND LINK */}
      {step === 3 && deviceCreated && (
        <div className="space-y-5">
          <div className="p-3 rounded-lg bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-900 text-xs text-emerald-800 dark:text-emerald-300 flex items-center justify-between">
            <span className="flex items-center gap-2">
              <Shield className="w-4 h-4 flex-shrink-0" />
              <span>Link code ready for <strong>{deviceCreated.name}</strong></span>
            </span>
            <span className="flex items-center gap-1 font-mono text-xs">
              <Clock className="w-3.5 h-3.5" />
              {timeLeft !== null && timeLeft > 0
                ? `${Math.floor(timeLeft / 60)}m ${timeLeft % 60}s`
                : "Expired"}
            </span>
          </div>

          {timeLeft === 0 && (
            <div className="p-3 rounded-lg bg-red-50 text-red-700 text-xs flex items-center justify-between">
              <span>Code has expired.</span>
              <Button size="sm" variant="secondary" onClick={handleRegenerateCode}>
                <RefreshCw className="w-3 h-3 mr-1" /> Generate New Code
              </Button>
            </div>
          )}

          {/* Large Code Display */}
          <div className="text-center py-4 bg-zinc-100 dark:bg-zinc-900 rounded-xl border border-zinc-200 dark:border-zinc-800">
            <div className="text-xs text-zinc-400 mb-1">Your One-Time Link Code</div>
            <div className="text-3xl font-mono font-bold tracking-widest text-zinc-900 dark:text-zinc-100">
              {deviceCreated.one_time_code}
            </div>
          </div>

          {/* Installation Command */}
          <div className="space-y-2">
            <label className="block text-xs font-medium text-zinc-700 dark:text-zinc-300">
              Run this on your {deviceCreated.os_target} terminal:
            </label>
            <div className="relative rounded-xl bg-zinc-950 p-4 text-zinc-100 font-mono text-xs">
              <pre className="overflow-x-auto whitespace-pre-wrap break-all pr-12 text-emerald-400">
                {deviceCreated.install_command}
              </pre>
              <button
                onClick={() => {
                  navigator.clipboard.writeText(deviceCreated.install_command);
                  setCopiedCmd(true);
                  setTimeout(() => setCopiedCmd(false), 2000);
                }}
                className="absolute top-3 right-3 p-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-300 transition"
                title="Copy command"
              >
                {copiedCmd ? <Check className="w-4 h-4 text-emerald-400" /> : <Copy className="w-4 h-4" />}
              </button>
            </div>
          </div>

          {/* SHA-256 Script Verification */}
          {deviceCreated.install_script_sha256 && (
            <div className="flex items-center justify-between text-[11px] text-zinc-400 px-1">
              <span className="truncate mr-2">
                SHA-256: <code className="font-mono">{deviceCreated.install_script_sha256.slice(0, 16)}...</code>
              </span>
              <button
                onClick={() => {
                  navigator.clipboard.writeText(deviceCreated.install_script_sha256);
                  setCopiedSha(true);
                  setTimeout(() => setCopiedSha(false), 2000);
                }}
                className="text-zinc-500 hover:text-zinc-300 underline"
              >
                {copiedSha ? "Copied" : "Copy full SHA"}
              </button>
            </div>
          )}

          <div className="flex justify-between items-center pt-3">
            <Button variant="ghost" onClick={() => setStep(2)}>
              <ChevronLeft className="w-4 h-4 mr-1" /> Back
            </Button>
            <Button variant="primary" onClick={() => setStep(4)}>
              Waiting for Connection <ChevronRight className="w-4 h-4 ml-1" />
            </Button>
          </div>
        </div>
      )}

      {/* STEP 4: WAITING FOR DEVICE */}
      {step === 4 && (
        <Card className="p-8 text-center space-y-6">
          <div className="relative w-16 h-16 mx-auto flex items-center justify-center">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-accent-400 opacity-20" />
            <div className="relative rounded-full p-4 bg-accent-50 dark:bg-accent-950 text-accent-600">
              <Laptop className="w-8 h-8" />
            </div>
          </div>

          <div className="space-y-1">
            <h3 className="text-base font-semibold text-zinc-900 dark:text-zinc-100">
              Waiting for Agent to Connect...
            </h3>
            <p className="text-xs text-zinc-500 max-w-sm mx-auto">
              Run the install command on your terminal. Once the benchmark completes, this screen will advance automatically.
            </p>
          </div>

          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-zinc-100 dark:bg-zinc-800 text-xs font-mono text-zinc-600 dark:text-zinc-400">
            <Activity className="w-3.5 h-3.5 text-accent-500 animate-spin" />
            Listening... {Math.floor(waitingElapsed / 60)}m {waitingElapsed % 60}s
          </div>

          {/* Troubleshooting if waiting > 2 minutes */}
          {waitingElapsed > 120 && (
            <div className="text-left p-4 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-900 text-xs space-y-2">
              <div className="font-semibold text-amber-900 dark:text-amber-200 flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4" /> Taking longer than usual?
              </div>
              <ul className="list-disc list-inside space-y-1 text-amber-800 dark:text-amber-300">
                <li>Check your terminal for errors or prompts.</li>
                <li>Verify your link code hasn't expired.</li>
                <li>Make sure python3 is version 3.11+.</li>
              </ul>
            </div>
          )}

          <div className="pt-2">
            <Button variant="ghost" size="sm" onClick={() => setStep(3)}>
              View Link Command Again
            </Button>
          </div>
        </Card>
      )}

      {/* STEP 5: SET LIMITS */}
      {step === 5 && (
        <div className="space-y-6">
          <div className="p-4 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-900 flex items-center gap-3">
            <div className="p-2 rounded-lg bg-emerald-600 text-white">
              <CheckCircle2 className="w-5 h-5" />
            </div>
            <div>
              <div className="font-semibold text-xs text-emerald-900 dark:text-emerald-200">
                Device Successfully Linked!
              </div>
              <div className="text-xs text-emerald-700 dark:text-emerald-400">
                Detected: {linkedDevice?.hardware?.cpu_model || "CPU"} ·{" "}
                {linkedDevice?.hardware?.ram_total_mb ? fmtMb(linkedDevice.hardware.ram_total_mb) : ""}{" "}
                · Benchmark: {fmtTps(linkedDevice?.hardware?.benchmark_tps || 0)}
              </div>
            </div>
          </div>

          <Card className="p-5 space-y-4">
            <div className="flex items-center gap-2 font-semibold text-sm">
              <Sliders className="w-4 h-4 text-accent-500" />
              Configure Capacity Limits
            </div>
            <p className="text-xs text-zinc-500">
              Set maximum hardware resources the platform can consume. You can change these anytime or pause sharing instantly.
            </p>

            <div className="space-y-3 pt-2">
              <div>
                <div className="flex justify-between text-xs font-medium mb-1">
                  <span>Max CPU Usage</span>
                  <span>{limits.cpu_pct}%</span>
                </div>
                <input
                  type="range"
                  min={10}
                  max={90}
                  step={5}
                  value={limits.cpu_pct}
                  onChange={(e) => setLimits({ ...limits, cpu_pct: Number(e.target.value) })}
                  className="w-full accent-accent-600"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs font-medium mb-1">
                  <span>Max RAM Allocated</span>
                  <span>{fmtMb(limits.ram_mb)}</span>
                </div>
                <input
                  type="range"
                  min={1024}
                  max={32768}
                  step={1024}
                  value={limits.ram_mb}
                  onChange={(e) => setLimits({ ...limits, ram_mb: Number(e.target.value) })}
                  className="w-full accent-accent-600"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs font-medium mb-1">
                  <span>Max GPU Usage</span>
                  <span>{limits.gpu_pct}%</span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={90}
                  step={5}
                  value={limits.gpu_pct}
                  onChange={(e) => setLimits({ ...limits, gpu_pct: Number(e.target.value) })}
                  className="w-full accent-accent-600"
                />
              </div>
            </div>
          </Card>

          <div className="flex justify-end pt-2">
            <Button variant="primary" onClick={handleSaveLimits}>
              Save Limits & Go to Devices
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
