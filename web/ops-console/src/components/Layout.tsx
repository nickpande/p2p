import React, { useState } from "react";
import { useApi } from "../api/context";
import { useTheme } from "../lib/theme";
import { ConnectionBadge } from "./ui/StatusDot";
import { cn } from "../lib/utils";
import {
  LayoutDashboard,
  Server,
  MessageSquare,
  FileBarChart,
  Settings,
  Menu,
  X,
  Moon,
  Sun,
} from "lucide-react";

type Page = "overview" | "providers" | "playground" | "report" | "settings";

const NAV = [
  { id: "overview" as Page, label: "Overview", Icon: LayoutDashboard },
  { id: "providers" as Page, label: "Providers", Icon: Server },
  { id: "playground" as Page, label: "Playground", Icon: MessageSquare },
  { id: "report" as Page, label: "Report", Icon: FileBarChart },
  { id: "settings" as Page, label: "Settings", Icon: Settings },
];

interface LayoutProps {
  page: Page;
  onNavigate: (p: Page) => void;
  children: React.ReactNode;
}

export function Layout({ page, onNavigate, children }: LayoutProps) {
  const { connected } = useApi();
  const { theme, toggle } = useTheme();
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <div className="flex h-screen overflow-hidden bg-zinc-50 dark:bg-zinc-950">
      {/* Sidebar — desktop */}
      <nav
        className="hidden md:flex flex-col w-56 flex-shrink-0 border-r border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900"
        aria-label="Main navigation"
      >
        <div className="px-4 py-5 border-b border-zinc-100 dark:border-zinc-800">
          <p className="font-bold text-sm text-zinc-900 dark:text-zinc-100">P2P Compute</p>
          <p className="text-[11px] text-zinc-400 dark:text-zinc-500 mt-0.5">Ops Console · Phase 1</p>
          <div className="mt-3">
            <ConnectionBadge connected={connected} />
          </div>
        </div>
        <div className="flex-1 py-3 overflow-y-auto">
          {NAV.map(({ id, label, Icon }) => (
            <NavItem
              key={id}
              label={label}
              Icon={Icon}
              active={page === id}
              onClick={() => onNavigate(id)}
            />
          ))}
        </div>
        <div className="p-4 border-t border-zinc-100 dark:border-zinc-800">
          <button
            onClick={toggle}
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
            className="flex items-center gap-2 text-xs text-zinc-500 dark:text-zinc-400 hover:text-zinc-800 dark:hover:text-zinc-200 transition"
          >
            {theme === "dark" ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
            {theme === "dark" ? "Light mode" : "Dark mode"}
          </button>
        </div>
      </nav>

      {/* Mobile top bar */}
      <div className="md:hidden fixed top-0 inset-x-0 z-40 bg-white dark:bg-zinc-900 border-b border-zinc-200 dark:border-zinc-800 flex items-center justify-between px-4 h-12">
        <p className="font-bold text-sm">P2P Compute</p>
        <div className="flex items-center gap-3">
          <ConnectionBadge connected={connected} />
          <button
            onClick={() => setMobileOpen((o) => !o)}
            aria-label="Toggle menu"
            className="p-1.5 rounded-lg text-zinc-600 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-800"
          >
            {mobileOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>
        </div>
      </div>

      {/* Mobile nav overlay */}
      {mobileOpen && (
        <div className="md:hidden fixed inset-0 z-30 pt-12">
          <div className="absolute inset-0 bg-black/30" onClick={() => setMobileOpen(false)} />
          <nav className="relative bg-white dark:bg-zinc-900 w-56 h-full border-r border-zinc-200 dark:border-zinc-800 py-3">
            {NAV.map(({ id, label, Icon }) => (
              <NavItem
                key={id}
                label={label}
                Icon={Icon}
                active={page === id}
                onClick={() => {
                  onNavigate(id);
                  setMobileOpen(false);
                }}
              />
            ))}
          </nav>
        </div>
      )}

      {/* Main content */}
      <main className="flex-1 overflow-y-auto md:pt-0 pt-12">
        <div className="max-w-6xl mx-auto px-4 md:px-8 py-8">{children}</div>
      </main>
    </div>
  );
}

function NavItem({
  label,
  Icon,
  active,
  onClick,
}: {
  label: string;
  Icon: React.FC<{ className?: string }>;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "w-full flex items-center gap-3 px-4 py-2.5 text-sm font-medium transition-colors rounded-lg mx-1 my-0.5",
        active
          ? "bg-accent-50 dark:bg-accent-950/40 text-accent-700 dark:text-accent-300"
          : "text-zinc-600 dark:text-zinc-400 hover:bg-zinc-100 dark:hover:bg-zinc-800 hover:text-zinc-900 dark:hover:text-zinc-100"
      )}
      aria-current={active ? "page" : undefined}
    >
      <Icon className="w-4 h-4 flex-shrink-0" />
      {label}
    </button>
  );
}
