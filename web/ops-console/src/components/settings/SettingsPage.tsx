import { useState } from "react";
import { useApi } from "../../api/context";
import { Credentials } from "../../api/client";
import { Input } from "../ui/Input";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { ConnectionBadge } from "../ui/StatusDot";

export function SettingsPage() {
  const { creds, setCreds, connected, refresh } = useApi();
  const [form, setForm] = useState<Credentials>(creds);
  const [saved, setSaved] = useState(false);

  function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setCreds(form);
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  }

  return (
    <div className="max-w-lg space-y-6">
      <div>
        <h1 className="text-lg font-semibold">Settings</h1>
        <p className="text-sm text-zinc-500 dark:text-zinc-400 mt-0.5">
          Connection credentials for the Phase 1 platform backend.
        </p>
      </div>

      <Card>
        <div className="flex items-center justify-between mb-5">
          <p className="text-sm font-medium">Backend connection</p>
          <div className="flex items-center gap-2">
            <ConnectionBadge connected={connected} />
            <Button size="sm" variant="ghost" onClick={refresh}>
              Test
            </Button>
          </div>
        </div>
        <form onSubmit={handleSave} className="space-y-4">
          <Input
            id="base-url"
            label="API base URL"
            type="url"
            required
            placeholder="http://127.0.0.1:8000"
            value={form.baseUrl}
            onChange={(e) => setForm((f) => ({ ...f, baseUrl: e.target.value }))}
          />
          <Input
            id="admin-secret"
            label="Admin secret (X-Admin-Secret)"
            type="password"
            placeholder="••••••••"
            value={form.adminSecret}
            onChange={(e) => setForm((f) => ({ ...f, adminSecret: e.target.value }))}
            autoComplete="current-password"
          />
          <Input
            id="api-key"
            label="User API key (Bearer)"
            type="password"
            placeholder="••••••••"
            value={form.apiKey}
            onChange={(e) => setForm((f) => ({ ...f, apiKey: e.target.value }))}
            autoComplete="current-password"
          />
          <p className="text-xs text-zinc-400 dark:text-zinc-500">
            Admin secret is stored in sessionStorage only. URL and API key are stored in localStorage.
            Secrets are never logged or sent in URLs.
          </p>
          <div className="flex justify-end">
            <Button type="submit" variant="primary">
              {saved ? "Saved!" : "Save & connect"}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
