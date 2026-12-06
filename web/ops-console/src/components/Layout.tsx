import React, { useState } from "react";
import { useApi } from "../api/context";
import { useTheme } from "../lib/theme";
import { ConnectionBadge } from "./ui/StatusDot";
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
  Laptop,
  LogOut,
  User,
} from "lucide-react";

export type RoleMode = "admin" | "provider";
export type AdminPage = "overview" | "providers" | "playground" | "report" | "settings";
export type ProviderPage = "devices" | "add-device";

interface LayoutProps {
  role: RoleMode;
  page: string;
  onNavigate: (p: string) => void;
  onSwitchRole: (r: RoleMode) => void;
  children: React.ReactNode;
}

export function Layout({ role, page, onNavigate, onSwitchRole, children }: LayoutProps) {
  const { connected, user, client, setUser } = useApi();
  const { theme, toggle } = useTheme();
  const [mobileOpen, setMobileOpen] = useState(false);

  const adminNav = [
    { id: "overview", label: "Overview", Icon: LayoutDashboard },
    { id: "providers", label: "Providers", Icon: Server },
    { id: "playground", label: "Playground", Icon: MessageSquare },
    { id: "report", label: "Report", Icon: FileBarChart },
    { id: "settings", label: "Settings", Icon: Settings },
  ];

  const providerNav = [
    { id: "devices", label: "My Devices", Icon: Laptop },
    { id: "playground", label: "Playground", Icon: MessageSquare },
    { id: "settings", label: "Settings", Icon: Settings },
  ];

  async function handleLogout() {
    try {
      await client.logout();
    } catch {
      // ignore
    }
    setUser(null);
  }

  return (
    <div className="flex h-screen overflow-hidden bg-zinc-50 dark:bg-zinc-950">
      {/* Sidebar — desktop */}
      <nav
        className="hidden md:flex flex-col w-60 flex-shrink-0 border-r border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900"
        aria-label="Main navigation"
      >
        <div className="px-4 py-5 border-b border-zinc-100 dark:border-zinc-800">
          <div className="flex items-center justify-between">
            <p className="font-bold text-sm text-zinc-900 dark:text-zinc-100">P2P Compute</p>
            <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-zinc-100 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-400 uppercase tracking-wider">
              {role === "admin" ? "Operator" : "Provider"}
            </span>
          </div>
          <p className="text-[11px] text-zinc-400 dark:text-zinc-500 mt-0.5">
            {role === "admin" ? "Ops Console · Pilot" : "Hardware Sharing Portal"}
          </p>
          <div className="mt-3">
            <ConnectionBadge connected={connected} />
          </div>
        </div>

        {/* Navigation Items */}
        <div className="flex-1 py-3 overflow-y-auto px-2 space-y-1">
          {role === "admin" ? (
            adminNav.map(({ id, label, Icon }) => (
              <NavItem
                key={id}
                label={label}
                Icon={Icon}
                active={page === id}
                onClick={() => onNavigate(id)}
              />
            ))
          ) : (
            providerNav.map(({ id, label, Icon }) => (
              <NavItem
                key={id}
                label={label}
                Icon={Icon}
                active={page === id || page === "add-device"}
                onClick={() => onNavigate(id)}
              />
            ))
          )}
        </div>

        {/* Role Switcher & User Footer */}
        <div className="p-3 border-t border-zinc-100 dark:border-zinc-800 space-y-2">
          {user && role === "provider" && (
            <div className="px-2 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-800/50 flex items-center justify-between">
              <div className="truncate text-xs text-zinc-600 dark:text-zinc-300 flex items-center gap-1.5">
                <User className="w-3.5 h-3.5 text-zinc-400" />
                <span className="truncate">{user.email}</span>
              </div>
              <button
                onClick={handleLogout}
                title="Log out"
                className="text-zinc-400 hover:text-red-500 p-1"
              >
                <LogOut className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          <div className="flex items-center justify-between gap-1 pt-1">
            {user?.role === "operator" ? (
              <button
                onClick={() => onSwitchRole(role === "admin" ? "provider" : "admin")}
                className="flex-1 text-left px-2.5 py-1.5 rounded-lg text-xs font-medium text-zinc-600 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-800 hover:text-zinc-900 dark:hover:text-zinc-100 transition-colors"
              >
                Switch to {role === "admin" ? "Provider Portal" : "Admin Console"} →
              </button>
            ) : (
              <span className="text-[11px] text-zinc-400 px-2">Provider Portal</span>
            )}

            <button
              onClick={toggle}
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              className="p-1 rounded-md text-zinc-400 hover:text-zinc-600 dark:hover:text-zinc-200"
            >
              {theme === "dark" ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
            </button>
          </div>
        </div>
      </nav>

      {/* Mobile top bar */}
      <div className="md:hidden fixed top-0 inset-x-0 z-40 bg-white dark:bg-zinc-900 border-b border-zinc-200 dark:border-zinc-800 flex items-center justify-between px-4 h-12">
        <div className="flex items-center gap-2">
          <p className="font-bold text-sm">P2P Compute</p>
          <span className="text-[10px] px-1 rounded bg-zinc-100 dark:bg-zinc-800 text-zinc-500 uppercase">
            {role}
          </span>
        </div>
        <div className="flex items-center gap-2">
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

      {/* Mobile navigation overlay */}
      {mobileOpen && (
        <div className="md:hidden fixed inset-0 z-30 bg-black/40 pt-12">
          <div className="bg-white dark:bg-zinc-900 p-4 space-y-2 border-b border-zinc-200 dark:border-zinc-800">
            {(role === "admin" ? adminNav : providerNav).map(({ id, label, Icon }) => (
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
            <div className="pt-3 border-t border-zinc-100 dark:border-zinc-800 flex justify-between items-center text-xs">
              <button
                onClick={() => {
                  onSwitchRole(role === "admin" ? "provider" : "admin");
                  setMobileOpen(false);
                }}
                className="text-accent-600 font-medium"
              >
                Switch to {role === "admin" ? "Provider Portal" : "Admin Console"}
              </button>
              <button onClick={toggle} className="p-1">
                {theme === "dark" ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Main Content Area */}
      <main className="flex-1 overflow-y-auto pt-12 md:pt-0">
        <div className="p-6 md:p-8">{children}</div>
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
  Icon: React.ComponentType<{ className?: string }>;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition ${
        active
          ? "bg-accent-50 dark:bg-accent-950/40 text-accent-700 dark:text-accent-300 font-semibold"
          : "text-zinc-600 dark:text-zinc-400 hover:bg-zinc-100 dark:hover:bg-zinc-800/60 hover:text-zinc-900 dark:hover:text-zinc-100"
      }`}
    >
      <Icon className={`w-4 h-4 ${active ? "text-accent-600" : "text-zinc-400"}`} />
      <span>{label}</span>
    </button>
  );
}
