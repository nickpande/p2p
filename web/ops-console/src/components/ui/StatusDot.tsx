interface StatusDotProps {
  status: "online" | "offline" | "paused" | "checking";
  label?: boolean | string;
}

const config = {
  online: { dot: "bg-emerald-500", text: "Online" },
  offline: { dot: "bg-zinc-400", text: "Offline" },
  paused: { dot: "bg-amber-500", text: "Paused" },
  checking: { dot: "bg-zinc-300 animate-pulse", text: "Checking" },
};

export function StatusDot({ status, label = true }: StatusDotProps) {
  const c = config[status];
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`inline-block w-2 h-2 rounded-full flex-shrink-0 ${c.dot}`} aria-hidden="true" />
      {label && (
        <span className="text-xs font-medium text-zinc-600 dark:text-zinc-400">
          {typeof label === "string" ? label : c.text}
        </span>
      )}
      <span className="sr-only">{c.text}</span>
    </span>
  );
}

export function ConnectionBadge({ connected }: { connected: boolean | null }) {
  if (connected === null)
    return <StatusDot status="checking" />;
  return <StatusDot status={connected ? "online" : "offline"} />;
}
