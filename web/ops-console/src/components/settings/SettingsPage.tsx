import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../../api/context";
import { Card } from "../ui/Card";
import { Input } from "../ui/Input";
import { Button } from "../ui/Button";
import { StatusDot } from "../ui/StatusDot";
import { Check, Copy, Key, Plus, RefreshCw, Trash2 } from "lucide-react";

export function SettingsPage() {
  const { creds, setCreds, connected, refresh, client, user } = useApi();
  const qc = useQueryClient();
  const [baseUrl, setBaseUrl] = useState(creds.baseUrl);
  const [saved, setSaved] = useState(false);

  // API Keys state
  const [newKeyName, setNewKeyName] = useState("");
  const [createdRawKey, setCreatedRawKey] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState(false);
  const [keyError, setKeyError] = useState<string | null>(null);

  const { data: apiKeys, isLoading: keysLoading } = useQuery({
    queryKey: ["api-keys"],
    queryFn: () => client.listApiKeys(),
    enabled: !!user,
  });

  function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setCreds({
      ...creds,
      baseUrl: baseUrl.trim().replace(/\/$/, ""),
    });
    setSaved(true);
    setTimeout(() => setSaved(false), 1800);
  }

  async function handleCreateKey(e: React.FormEvent) {
    e.preventDefault();
    if (!newKeyName.trim()) return;
    setKeyError(null);
    try {
      const res = await client.createApiKey(newKeyName.trim());
      setCreatedRawKey(res.raw_key);
      setNewKeyName("");
      // Automatically use this newly created key for Playground
      setCreds({ ...creds, apiKey: res.raw_key });
      qc.invalidateQueries({ queryKey: ["api-keys"] });
    } catch (err) {
      setKeyError(err instanceof Error ? err.message : "Failed to create key");
    }
  }

  async function handleRevokeKey(id: string) {
    try {
      await client.revokeApiKey(id);
      qc.invalidateQueries({ queryKey: ["api-keys"] });
    } catch (err) {
      setKeyError(err instanceof Error ? err.message : "Failed to revoke key");
    }
  }

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="text-lg font-semibold text-zinc-900 dark:text-zinc-100">
          Settings
        </h1>
        <p className="text-xs text-zinc-500 dark:text-zinc-400">
          Platform connection and personal API keys for Playground testing
        </p>
      </div>

      {/* Backend Connection */}
      <Card>
        <div className="flex items-center justify-between mb-4">
          <p className="text-sm font-medium text-zinc-900 dark:text-zinc-100">
            Backend connection
          </p>
          <div className="flex items-center gap-2">
            <StatusDot
              status={connected === true ? "online" : connected === false ? "offline" : "paused"}
              label={connected === true ? "Online" : connected === false ? "Offline" : "Checking…"}
            />
            <Button variant="ghost" size="sm" onClick={refresh}>
              <RefreshCw className="w-3.5 h-3.5" /> Test
            </Button>
          </div>
        </div>

        <form onSubmit={handleSave} className="space-y-4">
          <div>
            <label htmlFor="settings-base-url" className="block text-xs text-zinc-500 dark:text-zinc-400 mb-1">
              API base URL
            </label>
            <Input
              id="settings-base-url"
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://p2p-compute-platform.onrender.com"
            />
          </div>

          <div className="flex items-center gap-3 pt-1">
            <Button type="submit">
              {saved ? (
                <>
                  <Check className="w-3.5 h-3.5" /> Saved
                </>
              ) : (
                "Save"
              )}
            </Button>
            <p className="text-[11px] text-zinc-400 dark:text-zinc-500">
              Defaults to the current origin.
            </p>
          </div>
        </form>
      </Card>

      {/* Personal API Keys */}
      <Card className="space-y-4">
        <div className="flex items-center gap-2">
          <Key className="w-4 h-4 text-accent-600" />
          <div>
            <p className="text-sm font-medium text-zinc-900 dark:text-zinc-100">
              API Keys
            </p>
            <p className="text-[11px] text-zinc-500 dark:text-zinc-400">
              Personal keys for the Playground and OpenAI-compatible API. Keys are hashed and shown only once.
            </p>
          </div>
        </div>

        {!user ? (
          <p className="text-xs text-zinc-500">Log in to manage personal API keys.</p>
        ) : (
          <>
            <form onSubmit={handleCreateKey} className="flex gap-2">
              <Input
                value={newKeyName}
                onChange={(e) => setNewKeyName(e.target.value)}
                placeholder="Key name (e.g. Playground test)"
                className="flex-1"
              />
              <Button type="submit" size="sm" disabled={!newKeyName.trim()}>
                <Plus className="w-3.5 h-3.5 mr-1" /> Create key
              </Button>
            </form>

            {keyError && <p className="text-xs text-red-500">{keyError}</p>}

            {createdRawKey && (
              <div className="p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-900 space-y-1.5">
                <p className="text-xs font-medium text-emerald-800 dark:text-emerald-300">
                  Copy your new API key now — it won&apos;t be shown again:
                </p>
                <div className="flex items-center gap-2">
                  <code className="flex-1 text-xs font-mono bg-white dark:bg-zinc-900 px-2.5 py-1.5 rounded-lg border border-emerald-200 dark:border-emerald-800 select-all">
                    {createdRawKey}
                  </code>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      navigator.clipboard.writeText(createdRawKey);
                      setCopiedKey(true);
                      setTimeout(() => setCopiedKey(false), 1500);
                    }}
                  >
                    {copiedKey ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                  </Button>
                </div>
              </div>
            )}

            <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {keysLoading ? (
                <p className="text-xs text-zinc-400 py-2">Loading keys…</p>
              ) : !apiKeys || apiKeys.length === 0 ? (
                <p className="text-xs text-zinc-400 py-2">No personal API keys created yet.</p>
              ) : (
                apiKeys.map((k) => (
                  <div key={k.id} className="py-2.5 flex items-center justify-between gap-2 text-xs">
                    <div className="min-w-0">
                      <p className="font-medium text-zinc-900 dark:text-zinc-100 truncate">{k.name}</p>
                      <p className="text-[11px] text-zinc-400 font-mono">
                        {k.key_prefix}… ·{" "}
                        {k.last_used_at
                          ? `Last used ${new Date(k.last_used_at).toLocaleDateString()}`
                          : "Never used"}
                      </p>
                    </div>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => handleRevokeKey(k.id)}
                      aria-label={`Revoke ${k.name}`}
                      className="text-red-500 hover:text-red-600"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                ))
              )}
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
