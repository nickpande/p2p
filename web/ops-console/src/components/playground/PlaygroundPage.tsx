import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApi } from "../../api/context";
import { Button } from "../ui/Button";
import { cn } from "../../lib/utils";
import { MarkdownMessage } from "./MarkdownMessage";
import { PlaygroundSettings } from "./PlaygroundSettings";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Bot,
  Check,
  ChevronDown,
  Copy,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
  Square,
  User,
} from "lucide-react";
import { Model } from "../../api/client";

interface MessageMeta {
  job_id: string | null;
  provider_id: string | null;
  provider_name: string | null;
  attempts: number;
  retries: number;
  ttft_ms: number;
  tokens_per_sec: number;
  prompt_tokens: number;
  completion_tokens: number;
}

interface Message {
  role: "user" | "assistant";
  content: string;
  meta?: MessageMeta;
}

interface PlaygroundError {
  kind: "no_provider" | "context_too_long" | "network";
  message: string;
}

const SUGGESTIONS = [
  "Summarize this paragraph",
  "Translate to Hindi",
  "Explain recursion simply",
  "Write a SQL query to find duplicates",
];

const SETTINGS_KEY = "p2p_playground_settings_v1";

interface SavedSettings {
  model?: string;
  maxTokens?: number;
  temperature?: number;
  systemPrompt?: string;
}

function loadSettings(): SavedSettings {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    return raw ? (JSON.parse(raw) as SavedSettings) : {};
  } catch {
    return {};
  }
}

function saveSettings(s: SavedSettings) {
  try {
    const toSave: SavedSettings = {
      model: s.model,
      maxTokens: s.maxTokens,
      temperature: s.temperature,
    };
    if (s.systemPrompt && s.systemPrompt.trim()) {
      toSave.systemPrompt = s.systemPrompt;
    }
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(toSave));
  } catch {
    // ignore storage errors
  }
}

export function PlaygroundPage() {
  const { client } = useApi();
  const initial = useMemo(() => loadSettings(), []);

  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [systemPrompt, setSystemPrompt] = useState(initial.systemPrompt ?? "");
  const [maxTokens, setMaxTokens] = useState(initial.maxTokens ?? 256);
  const [temperature, setTemperature] = useState(initial.temperature ?? 0.7);
  const [selectedModel, setSelectedModel] = useState(initial.model ?? "");
  const [streaming, setStreaming] = useState(false);
  const [waitingSeconds, setWaitingSeconds] = useState(0);
  const [hasFirstToken, setHasFirstToken] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [modelMenuOpen, setModelMenuOpen] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [error, setError] = useState<PlaygroundError | null>(null);
  const [showJumpLatest, setShowJumpLatest] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const userScrolledUpRef = useRef(false);

  const { data: modelsData } = useQuery({
    queryKey: ["models"],
    queryFn: () => client.listModels(),
  });
  const models: Model[] = modelsData?.data ?? [];
  const activeModelObj = models.find((m) => m.id === selectedModel) ?? models[0];
  const activeModel = activeModelObj?.id ?? "";

  // Poll provider availability every 5s, pause when tab hidden
  const { data: providersData } = useQuery({
    queryKey: ["playground-providers"],
    queryFn: () => client.listProviders(),
    refetchInterval: () =>
      typeof document !== "undefined" && document.visibilityState === "visible" ? 5000 : false,
    retry: false,
  });

  const onlineProvidersCount = useMemo(() => {
    const list = providersData?.providers ?? [];
    return list.filter((p) => p.online && !p.paused).length;
  }, [providersData]);

  // Persist settings
  useEffect(() => {
    saveSettings({
      model: selectedModel || undefined,
      maxTokens,
      temperature,
      systemPrompt,
    });
  }, [selectedModel, maxTokens, temperature, systemPrompt]);

  // Elapsed timer while waiting for first token
  useEffect(() => {
    if (!streaming || hasFirstToken) {
      setWaitingSeconds(0);
      return;
    }
    const id = setInterval(() => setWaitingSeconds((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [streaming, hasFirstToken]);

  // Auto-grow textarea (1 to 6 lines)
  useEffect(() => {
    const el = composerRef.current;
    if (!el) return;
    el.style.height = "auto";
    const maxH = 6 * 24 + 16;
    el.style.height = `${Math.min(el.scrollHeight, maxH)}px`;
  }, [input]);

  // Auto-scroll while streaming unless user scrolled up
  useEffect(() => {
    const el = scrollRef.current;
    if (!el || userScrolledUpRef.current) return;
    el.scrollTop = el.scrollHeight;
  }, [messages, streaming]);

  function handleScroll() {
    const el = scrollRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    const isUp = distanceFromBottom > 60;
    userScrolledUpRef.current = isUp;
    setShowJumpLatest(isUp && streaming);
  }

  function jumpToLatest() {
    const el = scrollRef.current;
    if (!el) return;
    userScrolledUpRef.current = false;
    setShowJumpLatest(false);
    el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }

  const estimatedTokens = useMemo(() => {
    const chars =
      systemPrompt.length +
      input.length +
      messages.reduce((sum, m) => sum + m.content.length + 12, 0);
    return Math.max(0, Math.ceil(chars / 4));
  }, [systemPrompt, input, messages]);

  async function runCompletion(conversation: Message[]) {
    if (!activeModel || streaming) return;

    setError(null);
    setStreaming(true);
    setHasFirstToken(false);
    userScrolledUpRef.current = false;
    setShowJumpLatest(false);

    setMessages([...conversation, { role: "assistant", content: "" }]);
    abortRef.current = new AbortController();

    let buffer = "";
    let capturedMeta: MessageMeta | undefined;

    try {
      const res = await client.chatCompletionStream({
        model: activeModel,
        messages: conversation.map((m) => ({ role: m.role, content: m.content })),
        max_tokens: maxTokens,
        temperature,
        system: systemPrompt.trim() || undefined,
      });

      if (!res.ok) {
        const j = (await res.json().catch(() => ({}))) as { detail?: string };
        const detail = j.detail ?? `HTTP ${res.status}`;
        if (res.status === 400 && /context|token/i.test(detail)) {
          setError({ kind: "context_too_long", message: detail });
        } else {
          setError({ kind: "network", message: detail });
        }
        setMessages(conversation);
        return;
      }

      if (!res.body) throw new Error("No response body");

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let done = false;

      while (!done) {
        const { value, done: d } = await reader.read();
        done = d;
        if (value) {
          const chunk = decoder.decode(value, { stream: true });
          const lines = chunk.split("\n");
          for (const line of lines) {
            if (!line.startsWith("data: ")) continue;
            const raw = line.slice(6).trim();
            if (raw === "[DONE]") break;
            try {
              const obj = JSON.parse(raw) as {
                choices?: { delta?: { content?: string }; finish_reason?: string }[];
                usage?: { prompt_tokens: number; completion_tokens: number };
                p2p_meta?: {
                  job_id: string;
                  provider_id: string;
                  provider_name: string;
                  attempts: number;
                  retries: number;
                  ttft_ms: number;
                  tokens_per_sec: number;
                };
                error?: { message: string };
              };
              if (obj.error) {
                throw new Error(obj.error.message);
              }
              const delta = obj.choices?.[0]?.delta?.content;
              if (delta) {
                setHasFirstToken(true);
                buffer += delta;
                setMessages((msgs) => {
                  const copy = [...msgs];
                  copy[copy.length - 1] = { role: "assistant", content: buffer, meta: capturedMeta };
                  return copy;
                });
              }
              if (obj.p2p_meta) {
                capturedMeta = {
                  ...obj.p2p_meta,
                  prompt_tokens: obj.usage?.prompt_tokens ?? 0,
                  completion_tokens: obj.usage?.completion_tokens ?? 0,
                };
                setMessages((msgs) => {
                  const copy = [...msgs];
                  copy[copy.length - 1] = { role: "assistant", content: buffer, meta: capturedMeta };
                  return copy;
                });
              }
            } catch (e) {
              if (e instanceof Error && e.message !== "Unexpected end of JSON input") {
                if (!raw.startsWith("{")) continue;
                throw e;
              }
            }
          }
        }
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Request failed";
      if (/no_eligible_provider|no provider/i.test(msg)) {
        setError({
          kind: "no_provider",
          message: "No online machine can run this model right now.",
        });
      } else if (/context|token/i.test(msg)) {
        setError({ kind: "context_too_long", message: msg });
      } else {
        setError({ kind: "network", message: msg });
      }
      setMessages((msgs) => {
        const last = msgs[msgs.length - 1];
        if (last?.role === "assistant" && !last.content) {
          return msgs.slice(0, -1);
        }
        return msgs;
      });
    } finally {
      setStreaming(false);
      abortRef.current = null;
      composerRef.current?.focus();
    }
  }

  function handleSend() {
    const text = input.trim();
    if (!text || streaming || !activeModel) return;
    const next = [...messages, { role: "user" as const, content: text }];
    setInput("");
    runCompletion(next);
  }

  function handleRegenerate(assistantIdx: number) {
    if (streaming) return;
    const prior = messages.slice(0, assistantIdx);
    runCompletion(prior);
  }

  function handleRetry() {
    if (streaming || messages.length === 0) return;
    const last = messages[messages.length - 1];
    const conv = last.role === "assistant" ? messages.slice(0, -1) : messages;
    runCompletion(conv);
  }

  function handleStop() {
    abortRef.current?.abort();
    setStreaming(false);
  }

  function handleCopy(idx: number, content: string) {
    navigator.clipboard.writeText(content);
    setCopiedIdx(idx);
    setTimeout(() => setCopiedIdx(null), 1500);
  }

  function handleResetSettings() {
    setMaxTokens(256);
    setTemperature(0.7);
    setSystemPrompt("");
  }

  return (
    <div className="relative flex flex-col h-[calc(100vh-3rem)] md:h-screen bg-white dark:bg-zinc-950">
      {/* 1. Slim Header Bar */}
      <header className="flex items-center justify-between gap-2 px-4 py-2.5 border-b border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-950 z-20">
        <div className="flex items-center gap-2.5 min-w-0">
          {/* Styled Model Picker Dropdown Pill */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setModelMenuOpen((o) => !o)}
              aria-label="Select model"
              aria-expanded={modelMenuOpen}
              className="flex items-center gap-2 px-3 py-1.5 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-900 hover:bg-zinc-100 dark:hover:bg-zinc-800/80 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500"
            >
              <div className="text-left min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="text-xs font-semibold text-zinc-900 dark:text-zinc-100 truncate max-w-[160px] sm:max-w-[220px]">
                    {activeModelObj?.display_name || activeModel || "Select model"}
                  </span>
                  {activeModelObj && (
                    <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-accent-600/10 text-accent-600 dark:text-accent-400">
                      {activeModelObj.min_vram_mb > 0 ? "GPU" : "CPU"}
                    </span>
                  )}
                </div>
                {activeModelObj && (
                  <div className="text-[10px] text-zinc-500 dark:text-zinc-400 truncate">
                    {activeModelObj.quantization} · {activeModelObj.max_context_tokens} ctx
                  </div>
                )}
              </div>
              <ChevronDown className="w-3.5 h-3.5 text-zinc-400 flex-shrink-0" />
            </button>

            {modelMenuOpen && (
              <>
                <div
                  className="fixed inset-0 z-30"
                  onClick={() => setModelMenuOpen(false)}
                  aria-hidden="true"
                />
                <div className="absolute left-0 mt-1.5 w-72 z-40 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 shadow-xl p-1.5 space-y-0.5">
                  {models.length === 0 ? (
                    <div className="px-3 py-2 text-xs text-zinc-500">
                      No models available. Check Settings → User API key.
                    </div>
                  ) : (
                    models.map((m) => (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => {
                          setSelectedModel(m.id);
                          setModelMenuOpen(false);
                        }}
                        className={cn(
                          "w-full text-left px-3 py-2 rounded-lg flex items-center justify-between gap-2 transition-colors duration-150",
                          m.id === activeModel
                            ? "bg-accent-600/10 text-accent-600 dark:text-accent-400"
                            : "hover:bg-zinc-100 dark:hover:bg-zinc-800 text-zinc-900 dark:text-zinc-100"
                        )}
                      >
                        <div className="min-w-0">
                          <div className="text-xs font-medium truncate">{m.display_name || m.id}</div>
                          <div className="text-[10px] text-zinc-500 dark:text-zinc-400">
                            {m.quantization} · {m.max_context_tokens} ctx
                          </div>
                        </div>
                        <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-zinc-100 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-400">
                          {m.min_vram_mb > 0 ? "GPU" : "CPU"}
                        </span>
                      </button>
                    ))
                  )}
                </div>
              </>
            )}
          </div>

          {/* Live Availability Chip */}
          <div className="hidden sm:flex items-center gap-1.5 px-2.5 py-1 rounded-full border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-900 text-[11px] font-medium">
            <span
              className={cn(
                "w-2 h-2 rounded-full",
                onlineProvidersCount > 0 ? "bg-emerald-500" : "bg-amber-500"
              )}
            />
            <span className="text-zinc-700 dark:text-zinc-300">
              {onlineProvidersCount > 0
                ? `${onlineProvidersCount} Provider${onlineProvidersCount === 1 ? "" : "s"} online`
                : "No Provider online"}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setMessages([]);
              setError(null);
              composerRef.current?.focus();
            }}
            aria-label="New chat"
            className="text-xs"
          >
            <RotateCcw className="w-3.5 h-3.5 sm:mr-1.5" />
            <span className="hidden sm:inline">New chat</span>
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setSettingsOpen((o) => !o)}
            aria-label="Generation settings"
            className={cn(settingsOpen && "bg-zinc-100 dark:bg-zinc-800")}
          >
            <SlidersHorizontal className="w-4 h-4" />
          </Button>
        </div>
      </header>

      {/* 2. Settings Panel */}
      <PlaygroundSettings
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        maxTokens={maxTokens}
        onMaxTokensChange={setMaxTokens}
        temperature={temperature}
        onTemperatureChange={setTemperature}
        systemPrompt={systemPrompt}
        onSystemPromptChange={setSystemPrompt}
        onReset={handleResetSettings}
        estimatedTokens={estimatedTokens}
        maxContextTokens={activeModelObj?.max_context_tokens ?? 8192}
      />

      {/* 3. Conversation Area */}
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto px-4 py-6"
      >
        <div className="max-w-[768px] mx-auto space-y-6">
          {messages.length === 0 ? (
            <div className="py-12 sm:py-20 text-center space-y-6">
              <div className="space-y-2">
                <h1 className="text-xl font-semibold text-zinc-900 dark:text-zinc-100">
                  Test your network
                </h1>
                <p className="text-sm text-zinc-500 dark:text-zinc-400 max-w-md mx-auto">
                  Send a prompt to stream real inference from an online peer Provider.
                </p>
              </div>
              <div className="flex flex-wrap items-center justify-center gap-2 max-w-xl mx-auto">
                {SUGGESTIONS.map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    onClick={() => {
                      setInput(chip);
                      composerRef.current?.focus();
                    }}
                    className="px-3.5 py-2 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-900 hover:bg-zinc-100 dark:hover:bg-zinc-800 text-xs font-medium text-zinc-700 dark:text-zinc-300 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500"
                  >
                    {chip}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m, idx) => {
              const isUser = m.role === "user";
              const isLastAssistant = !isUser && idx === messages.length - 1;
              const isWaiting = isLastAssistant && streaming && !m.content;

              if (isUser) {
                return (
                  <div key={idx} className="flex justify-end gap-2.5">
                    <div className="max-w-[85%] rounded-2xl rounded-br-sm px-4 py-2.5 bg-zinc-100 dark:bg-zinc-800 text-sm text-zinc-900 dark:text-zinc-100 whitespace-pre-wrap break-words">
                      {m.content}
                    </div>
                    <div className="w-7 h-7 rounded-lg bg-zinc-200 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-300 flex items-center justify-center flex-shrink-0 mt-0.5">
                      <User className="w-4 h-4" />
                    </div>
                  </div>
                );
              }

              return (
                <div
                  key={idx}
                  className="group flex gap-3 items-start"
                  aria-live={isLastAssistant && streaming ? "polite" : undefined}
                >
                  <div className="w-7 h-7 rounded-lg bg-accent-600 text-white flex items-center justify-center flex-shrink-0 mt-0.5">
                    <Bot className="w-4 h-4" />
                  </div>
                  <div className="flex-1 min-w-0 space-y-2">
                    {isWaiting ? (
                      <div className="text-xs text-zinc-500 dark:text-zinc-400 py-1.5 flex items-center gap-2">
                        <span className="w-2 h-2 rounded-full bg-accent-500 animate-pulse" />
                        <span>Waiting for a Provider... ({waitingSeconds}s)</span>
                      </div>
                    ) : (
                      <div>
                        <MarkdownMessage content={m.content} />
                        {isLastAssistant && streaming && (
                          <span
                            className="inline-block w-1.5 h-4 ml-0.5 align-middle bg-accent-600 animate-pulse"
                            aria-hidden="true"
                          />
                        )}
                      </div>
                    )}

                    {/* Stats & Hover Actions */}
                    {!isWaiting && (!streaming || !isLastAssistant) && (
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-zinc-400 dark:text-zinc-500">
                        <div className="flex flex-wrap items-center gap-2">
                          {m.meta && (
                            <>
                              <span>{m.meta.prompt_tokens + m.meta.completion_tokens} tok</span>
                              <span>·</span>
                              <span>{m.meta.tokens_per_sec.toFixed(1)} tok/s</span>
                              <span>·</span>
                              <span>{Math.round(m.meta.ttft_ms)} ms TTFT</span>
                              <span>·</span>
                              <span>{m.meta.provider_name || m.meta.provider_id}</span>
                              {m.meta.retries > 0 && (
                                <span className="px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-600 dark:text-amber-400">
                                  Switched Provider {m.meta.retries} time{m.meta.retries === 1 ? "" : "s"}
                                </span>
                              )}
                            </>
                          )}
                        </div>
                        <div className="flex items-center gap-2 opacity-100 sm:opacity-0 sm:group-hover:opacity-100 transition-opacity duration-150">
                          <button
                            type="button"
                            onClick={() => handleCopy(idx, m.content)}
                            aria-label="Copy reply"
                            className="flex items-center gap-1 hover:text-zinc-700 dark:hover:text-zinc-200"
                          >
                            {copiedIdx === idx ? (
                              <>
                                <Check className="w-3 h-3 text-emerald-500" />
                                <span>Copied</span>
                              </>
                            ) : (
                              <>
                                <Copy className="w-3 h-3" />
                                <span>Copy</span>
                              </>
                            )}
                          </button>
                          <button
                            type="button"
                            onClick={() => handleRegenerate(idx)}
                            aria-label="Regenerate reply"
                            className="flex items-center gap-1 hover:text-zinc-700 dark:hover:text-zinc-200"
                          >
                            <RefreshCw className="w-3 h-3" />
                            <span>Regenerate</span>
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              );
            })
          )}

          {/* 5. Inline Error Cards */}
          {error && (
            <div className="p-3.5 rounded-xl border border-red-200 dark:border-red-900/60 bg-red-50/70 dark:bg-red-950/30 flex items-center justify-between gap-3 text-xs text-red-700 dark:text-red-300">
              <div className="flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                <div>
                  <p className="font-medium">
                    {error.kind === "no_provider"
                      ? "No Provider available"
                      : error.kind === "context_too_long"
                      ? "Context too long"
                      : "Request failed"}
                  </p>
                  <p className="text-red-600/90 dark:text-red-300/80 mt-0.5">{error.message}</p>
                </div>
              </div>
              {error.kind === "network" && (
                <Button variant="secondary" size="sm" onClick={handleRetry} className="flex-shrink-0">
                  Retry
                </Button>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Jump to latest button */}
      {showJumpLatest && (
        <div className="flex justify-center -mt-10 mb-2 z-10">
          <button
            type="button"
            onClick={jumpToLatest}
            className="flex items-center gap-1 px-3 py-1 rounded-full bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900 text-xs font-medium shadow-md"
          >
            <ArrowDown className="w-3.5 h-3.5" />
            Jump to latest
          </button>
        </div>
      )}

      {/* 4. Composer Pinned to Bottom */}
      <div className="px-4 pb-3 pt-2 bg-white dark:bg-zinc-950">
        <div className="max-w-[768px] mx-auto space-y-1.5">
          <div className="relative flex items-end gap-2 rounded-2xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-900 p-2 focus-within:ring-2 focus-within:ring-accent-500/30 focus-within:border-accent-500 transition-colors duration-150">
            <textarea
              ref={composerRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleSend();
                }
              }}
              placeholder="Message the network..."
              rows={1}
              className="flex-1 resize-none border-0 bg-transparent focus:outline-none text-sm text-zinc-900 dark:text-zinc-100 placeholder:text-zinc-400 py-1.5 px-2 max-h-40"
            />
            {streaming ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={handleStop}
                aria-label="Stop generating"
                className="rounded-xl h-8 w-8 p-0 flex-shrink-0"
              >
                <Square className="w-3.5 h-3.5 fill-current" />
              </Button>
            ) : (
              <Button
                variant="primary"
                size="sm"
                onClick={handleSend}
                disabled={!input.trim() || !activeModel}
                aria-label="Send message"
                className="rounded-xl h-8 w-8 p-0 flex-shrink-0"
              >
                <ArrowUp className="w-4 h-4" />
              </Button>
            )}
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1 px-1 text-[11px] text-zinc-400 dark:text-zinc-500">
            <span className="flex items-center gap-1">
              <AlertTriangle className="w-3 h-3 flex-shrink-0" />
              Not for sensitive data. Prompts run on Provider machines.
            </span>
            <span className="hidden sm:inline">Enter to send · Shift+Enter for newline</span>
          </div>
        </div>
      </div>
    </div>
  );
}
