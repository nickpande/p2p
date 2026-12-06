import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApi } from "../../api/context";
import { Button } from "../ui/Button";
import { Select, Textarea } from "../ui/Input";
import { cn } from "../../lib/utils";
import {
  AlertTriangle,
  ArrowUp,
  Bot,
  Check,
  Copy,
  RotateCcw,
  SlidersHorizontal,
  Sparkles,
  Square,
  User,
  X,
} from "lucide-react";

interface Message {
  role: "user" | "assistant";
  content: string;
}

interface Meta {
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

const STARTER_PROMPTS = [
  "Explain how peer-to-peer AI inference works in 3 bullet points.",
  "Write a Python function to check if a number is prime.",
  "Summarize the pros and cons of running LLMs locally vs in the cloud.",
  "Give me 5 creative startup ideas using decentralized compute.",
];

export function PlaygroundPage() {
  const { client } = useApi();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [systemPrompt, setSystemPrompt] = useState("");
  const [maxTokens, setMaxTokens] = useState(256);
  const [temperature, setTemperature] = useState(0.7);
  const [selectedModel, setSelectedModel] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lastMeta, setLastMeta] = useState<Meta | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const { data: modelsData } = useQuery({
    queryKey: ["models"],
    queryFn: () => client.listModels(),
  });
  const models = modelsData?.data ?? [];
  const activeModel = selectedModel || models[0]?.id || "";

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streaming]);

  async function sendMessage(overrideText?: string) {
    const text = (overrideText ?? input).trim();
    if (!text || streaming || !activeModel) return;

    const userMsg: Message = { role: "user", content: text };
    const updatedMessages = [...messages, userMsg];
    setMessages(updatedMessages);
    if (!overrideText) setInput("");
    setError(null);
    setLastMeta(null);
    setStreaming(true);

    setMessages((m) => [...m, { role: "assistant", content: "" }]);

    abortRef.current = new AbortController();
    let buffer = "";
    let metaCaptured = false;

    try {
      const res = await client.chatCompletionStream({
        model: activeModel,
        messages: updatedMessages.map((m) => ({ role: m.role, content: m.content })),
        max_tokens: maxTokens,
        temperature,
        system: systemPrompt || undefined,
      });

      if (!res.ok) {
        const j = (await res.json()) as { detail?: string };
        throw new Error(j.detail ?? `HTTP ${res.status}`);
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
              if (obj.error) throw new Error(obj.error.message);
              const delta = obj.choices?.[0]?.delta?.content;
              if (delta) {
                buffer += delta;
                setMessages((msgs) => {
                  const copy = [...msgs];
                  copy[copy.length - 1] = { role: "assistant", content: buffer };
                  return copy;
                });
              }
              if (obj.p2p_meta && !metaCaptured) {
                metaCaptured = true;
                setLastMeta({
                  ...obj.p2p_meta,
                  prompt_tokens: obj.usage?.prompt_tokens ?? 0,
                  completion_tokens: obj.usage?.completion_tokens ?? 0,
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
      const msg = err instanceof Error ? err.message : String(err);
      setError(msg);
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
    }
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

  return (
    <div className="flex flex-col h-[calc(100vh-4rem)] max-w-4xl mx-auto">
      {/* Top Bar */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-zinc-200 dark:border-zinc-800">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-xl bg-accent-600/10 text-accent-600 dark:text-accent-400 flex items-center justify-center">
            <Sparkles className="w-4 h-4" />
          </div>
          <div>
            <h1 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
              AI Playground
            </h1>
            <p className="text-[11px] text-zinc-500 dark:text-zinc-400">
              Decentralized inference routed across peer providers
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <Select
            value={activeModel}
            onChange={(e) => setSelectedModel(e.target.value)}
            className="h-8 text-xs min-w-[200px]"
            aria-label="Select model"
          >
            {models.length === 0 ? (
              <option value="">No models available</option>
            ) : (
              models.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.id}
                </option>
              ))
            )}
          </Select>

          <Button
            variant="ghost"
            size="sm"
            onClick={() => setShowSettings((s) => !s)}
            title="Model parameters"
            className={cn(showSettings && "bg-zinc-100 dark:bg-zinc-800")}
          >
            <SlidersHorizontal className="w-4 h-4" />
          </Button>

          {messages.length > 0 && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setMessages([]);
                setError(null);
                setLastMeta(null);
              }}
              title="New chat"
            >
              <RotateCcw className="w-4 h-4" />
            </Button>
          )}
        </div>
      </div>

      {/* Collapsible Parameters Drawer */}
      {showSettings && (
        <div className="px-4 py-3 bg-zinc-50 dark:bg-zinc-900/70 border-b border-zinc-200 dark:border-zinc-800 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-zinc-700 dark:text-zinc-300">
              Generation Parameters
            </span>
            <button
              onClick={() => setShowSettings(false)}
              className="text-zinc-400 hover:text-zinc-600 dark:hover:text-zinc-200"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="sm:col-span-1">
              <label className="block text-[11px] font-medium text-zinc-500 mb-1">
                Max Tokens: {maxTokens}
              </label>
              <input
                type="range"
                min={32}
                max={2048}
                step={32}
                value={maxTokens}
                onChange={(e) => setMaxTokens(Number(e.target.value))}
                className="w-full accent-accent-600"
              />
            </div>
            <div className="sm:col-span-1">
              <label className="block text-[11px] font-medium text-zinc-500 mb-1">
                Temperature: {temperature.toFixed(1)}
              </label>
              <input
                type="range"
                min={0}
                max={1.5}
                step={0.1}
                value={temperature}
                onChange={(e) => setTemperature(Number(e.target.value))}
                className="w-full accent-accent-600"
              />
            </div>
            <div className="sm:col-span-1">
              <label className="block text-[11px] font-medium text-zinc-500 mb-1">
                System Prompt
              </label>
              <input
                type="text"
                value={systemPrompt}
                onChange={(e) => setSystemPrompt(e.target.value)}
                placeholder="You are a helpful assistant..."
                className="w-full h-7 px-2 text-xs rounded-md border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 text-zinc-900 dark:text-zinc-100"
              />
            </div>
          </div>
        </div>
      )}

      {/* Messages Area */}
      <div className="flex-1 overflow-y-auto px-4 py-6 space-y-6">
        {messages.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center max-w-xl mx-auto space-y-6">
            <div className="w-12 h-12 rounded-2xl bg-accent-600/10 text-accent-600 dark:text-accent-400 flex items-center justify-center">
              <Sparkles className="w-6 h-6" />
            </div>
            <div className="space-y-1.5">
              <h2 className="text-lg font-semibold text-zinc-900 dark:text-zinc-100">
                What can I help you with?
              </h2>
              <p className="text-xs text-zinc-500 dark:text-zinc-400">
                Your prompt is executed inside an isolated container on an online peer provider.
              </p>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 w-full">
              {STARTER_PROMPTS.map((prompt, i) => (
                <button
                  key={i}
                  onClick={() => sendMessage(prompt)}
                  disabled={!activeModel || streaming}
                  className="text-left p-3 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900/60 hover:border-accent-500/50 hover:bg-zinc-50 dark:hover:bg-zinc-800/60 transition text-xs text-zinc-700 dark:text-zinc-300 leading-relaxed disabled:opacity-50"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="max-w-3xl mx-auto space-y-6">
            {messages.map((m, idx) => {
              const isUser = m.role === "user";
              const isEmptyStreaming =
                !isUser && streaming && idx === messages.length - 1 && !m.content;

              return (
                <div
                  key={idx}
                  className={cn(
                    "flex gap-3",
                    isUser ? "justify-end" : "justify-start"
                  )}
                >
                  {!isUser && (
                    <div className="w-7 h-7 rounded-lg bg-accent-600 text-white flex items-center justify-center flex-shrink-0 mt-0.5">
                      <Bot className="w-4 h-4" />
                    </div>
                  )}

                  <div
                    className={cn(
                      "group relative max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed",
                      isUser
                        ? "bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900 rounded-br-sm"
                        : "bg-zinc-100 dark:bg-zinc-800/80 text-zinc-900 dark:text-zinc-100 rounded-bl-sm"
                    )}
                  >
                    {isEmptyStreaming ? (
                      <div className="flex items-center gap-1.5 py-1">
                        <span className="w-1.5 h-1.5 rounded-full bg-zinc-400 animate-bounce [animation-delay:-0.3s]" />
                        <span className="w-1.5 h-1.5 rounded-full bg-zinc-400 animate-bounce [animation-delay:-0.15s]" />
                        <span className="w-1.5 h-1.5 rounded-full bg-zinc-400 animate-bounce" />
                      </div>
                    ) : (
                      <div className="whitespace-pre-wrap break-words">{m.content}</div>
                    )}

                    {!isUser && m.content && !streaming && (
                      <button
                        onClick={() => handleCopy(idx, m.content)}
                        className="opacity-0 group-hover:opacity-100 transition absolute -bottom-6 left-1 flex items-center gap-1 text-[11px] text-zinc-400 hover:text-zinc-600 dark:hover:text-zinc-200"
                      >
                        {copiedIdx === idx ? (
                          <>
                            <Check className="w-3 h-3 text-emerald-500" /> Copied
                          </>
                        ) : (
                          <>
                            <Copy className="w-3 h-3" /> Copy
                          </>
                        )}
                      </button>
                    )}
                  </div>

                  {isUser && (
                    <div className="w-7 h-7 rounded-lg bg-zinc-200 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-300 flex items-center justify-center flex-shrink-0 mt-0.5">
                      <User className="w-4 h-4" />
                    </div>
                  )}
                </div>
              );
            })}

            {lastMeta && !streaming && (
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-zinc-400 pl-10">
                <span className="px-2 py-0.5 rounded-full bg-zinc-100 dark:bg-zinc-800/80">
                  Provider: {lastMeta.provider_name || lastMeta.provider_id}
                </span>
                <span className="px-2 py-0.5 rounded-full bg-zinc-100 dark:bg-zinc-800/80">
                  TTFT: {Math.round(lastMeta.ttft_ms)} ms
                </span>
                <span className="px-2 py-0.5 rounded-full bg-zinc-100 dark:bg-zinc-800/80">
                  {lastMeta.tokens_per_sec.toFixed(1)} tok/s
                </span>
                <span className="px-2 py-0.5 rounded-full bg-zinc-100 dark:bg-zinc-800/80">
                  {lastMeta.prompt_tokens}+{lastMeta.completion_tokens} tokens
                </span>
              </div>
            )}

            {error && (
              <div className="max-w-3xl mx-auto p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 flex items-start gap-2 text-xs text-red-700 dark:text-red-300">
                <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                <span>{error}</span>
              </div>
            )}

            <div ref={bottomRef} />
          </div>
        )}
      </div>

      {/* Composer */}
      <div className="p-4 border-t border-zinc-200 dark:border-zinc-800 bg-white/80 dark:bg-zinc-950/80 backdrop-blur">
        <div className="max-w-3xl mx-auto relative flex items-end gap-2 rounded-2xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-900 p-2 focus-within:ring-2 focus-within:ring-accent-500/30 focus-within:border-accent-500 transition">
          <Textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
              }
            }}
            placeholder={
              activeModel
                ? "Message peer AI… (Enter to send, Shift+Enter for newline)"
                : "No models loaded — check Settings → User API Key"
            }
            rows={1}
            className="flex-1 resize-none border-0 bg-transparent focus:ring-0 text-sm py-2 px-2 max-h-36"
          />

          {streaming ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={handleStop}
              className="rounded-xl h-9 w-9 p-0 flex-shrink-0"
              title="Stop generating"
            >
              <Square className="w-4 h-4 fill-current" />
            </Button>
          ) : (
            <Button
              variant="primary"
              size="sm"
              onClick={() => sendMessage()}
              disabled={!input.trim() || !activeModel}
              className="rounded-xl h-9 w-9 p-0 flex-shrink-0"
              title="Send message"
            >
              <ArrowUp className="w-4 h-4" />
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
