import React, { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApi } from "../../api/context";
import { Button } from "../ui/Button";
import { Select, Textarea } from "../ui/Input";
import { cn } from "../../lib/utils";
import { AlertTriangle, Send, RotateCcw } from "lucide-react";
import { Model } from "../../api/client";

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

export function PlaygroundPage() {
  const { client } = useApi();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [systemPrompt, setSystemPrompt] = useState("");
  const [maxTokens, setMaxTokens] = useState(256);
  const [temperature, setTemperature] = useState(0.7);
  const [selectedModel, setSelectedModel] = useState("");
  const [streaming, setStreaming] = useState(false);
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

  async function sendMessage() {
    if (!input.trim() || streaming) return;

    const userMsg: Message = { role: "user", content: input.trim() };
    const updatedMessages = [...messages, userMsg];
    setMessages(updatedMessages);
    setInput("");
    setError(null);
    setLastMeta(null);
    setStreaming(true);

    // placeholder assistant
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
                const meta = obj.p2p_meta;
                const usage = obj.usage;
                setLastMeta({
                  job_id: meta.job_id,
                  provider_id: meta.provider_id,
                  provider_name: meta.provider_name,
                  attempts: meta.attempts,
                  retries: meta.retries,
                  ttft_ms: meta.ttft_ms,
                  tokens_per_sec: meta.tokens_per_sec,
                  prompt_tokens: usage?.prompt_tokens ?? 0,
                  completion_tokens: usage?.completion_tokens ?? 0,
                });
              }
              if (obj.usage && !metaCaptured) {
                // set partial meta without p2p_meta
                setLastMeta((m) => m ? { ...m, ...obj.usage! as Partial<Meta> } : null);
              }
            } catch {
              // ignore parse noise
            }
          }
        }
      }
    } catch (e) {
      if (e instanceof Error && e.name !== "AbortError") {
        setError(e.message);
        setMessages((msgs) => msgs.slice(0, -1)); // remove empty assistant
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
      setTimeout(() => bottomRef.current?.scrollIntoView({ behavior: "smooth" }), 50);
    }
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  }

  return (
    <div className="flex flex-col h-full space-y-4">
      <div className="flex items-center justify-between flex-shrink-0">
        <div>
          <h1 className="text-lg font-semibold">Playground</h1>
          <p className="text-sm text-zinc-500 dark:text-zinc-400 mt-0.5">
            Test inference against live Providers
          </p>
        </div>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            setMessages([]);
            setLastMeta(null);
            setError(null);
          }}
          disabled={streaming || messages.length === 0}
        >
          <RotateCcw className="w-3.5 h-3.5" />
          Clear
        </Button>
      </div>

      {/* Controls */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 flex-shrink-0">
        <Select
          id="model"
          label="Model"
          value={activeModel}
          onChange={(e) => setSelectedModel(e.target.value)}
        >
          {models.map((m: Model) => (
            <option key={m.id} value={m.id}>
              {m.display_name}
            </option>
          ))}
        </Select>
        <div className="flex flex-col gap-1">
          <label className="text-xs font-medium text-zinc-700 dark:text-zinc-300">
            Max tokens <span className="text-zinc-400 tabular">({maxTokens})</span>
          </label>
          <input
            type="range"
            min={32}
            max={1024}
            step={32}
            value={maxTokens}
            onChange={(e) => setMaxTokens(Number(e.target.value))}
            className="accent-accent-600 mt-2"
          />
        </div>
        <div className="flex flex-col gap-1">
          <label className="text-xs font-medium text-zinc-700 dark:text-zinc-300">
            Temperature <span className="text-zinc-400 tabular">({temperature.toFixed(1)})</span>
          </label>
          <input
            type="range"
            min={0}
            max={2}
            step={0.1}
            value={temperature}
            onChange={(e) => setTemperature(Number(e.target.value))}
            className="accent-accent-600 mt-2"
          />
        </div>
        <Textarea
          id="system"
          label="System prompt"
          rows={2}
          placeholder="Optional system prompt"
          value={systemPrompt}
          onChange={(e) => setSystemPrompt(e.target.value)}
          className="text-xs"
        />
      </div>

      {/* Sensitive notice */}
      <div className="flex items-center gap-2 text-xs text-amber-600 dark:text-amber-400 bg-amber-50 dark:bg-amber-950/50 rounded-lg px-3 py-2 border border-amber-200 dark:border-amber-800 flex-shrink-0">
        <AlertTriangle className="w-3.5 h-3.5 flex-shrink-0" />
        <span>Not for sensitive data. Prompts are processed by third-party Provider machines.</span>
      </div>

      {/* Messages */}
      <div className="flex-1 min-h-0 overflow-y-auto space-y-4 py-2">
        {messages.length === 0 && (
          <div className="flex items-center justify-center h-full">
            <p className="text-zinc-400 dark:text-zinc-500 text-sm">
              Send a message to test inference
            </p>
          </div>
        )}
        {messages.map((m, i) => (
          <div
            key={i}
            className={cn(
              "flex",
              m.role === "user" ? "justify-end" : "justify-start"
            )}
          >
            <div
              className={cn(
                "max-w-[85%] rounded-2xl px-4 py-3 text-sm",
                m.role === "user"
                  ? "bg-accent-600 text-white rounded-br-sm"
                  : "bg-white dark:bg-zinc-800 border border-zinc-200 dark:border-zinc-700 text-zinc-900 dark:text-zinc-100 rounded-bl-sm"
              )}
            >
              {m.content || (
                <span className="inline-flex gap-1">
                  <span className="animate-bounce delay-0 w-1.5 h-1.5 bg-zinc-400 rounded-full" />
                  <span className="animate-bounce delay-100 w-1.5 h-1.5 bg-zinc-400 rounded-full" />
                  <span className="animate-bounce delay-200 w-1.5 h-1.5 bg-zinc-400 rounded-full" />
                </span>
              )}
            </div>
          </div>
        ))}

        {/* Meta card */}
        {lastMeta && (
          <div className="flex justify-start">
            <div className="text-xs text-zinc-500 dark:text-zinc-400 bg-zinc-50 dark:bg-zinc-800/60 border border-zinc-200 dark:border-zinc-700 rounded-xl px-4 py-3 space-y-1 tabular">
              <div className="flex flex-wrap gap-x-4 gap-y-1">
                <span>
                  <span className="font-medium">Provider:</span>{" "}
                  {lastMeta.provider_name ?? lastMeta.provider_id ?? "unknown"}
                </span>
                <span>
                  <span className="font-medium">TTFT:</span> {lastMeta.ttft_ms.toFixed(0)} ms
                </span>
                <span>
                  <span className="font-medium">Speed:</span>{" "}
                  {lastMeta.tokens_per_sec.toFixed(1)} tok/s
                </span>
                <span>
                  <span className="font-medium">Tokens:</span>{" "}
                  {lastMeta.prompt_tokens}+{lastMeta.completion_tokens}
                </span>
                {lastMeta.retries > 0 && (
                  <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-100 dark:bg-amber-900/50 text-amber-700 dark:text-amber-400 font-medium">
                    <RotateCcw className="w-3 h-3" />
                    Retried {lastMeta.retries}×
                  </span>
                )}
              </div>
            </div>
          </div>
        )}

        {error && (
          <div className="text-xs text-red-500 bg-red-50 dark:bg-red-950/50 rounded-xl px-4 py-3 border border-red-200 dark:border-red-800">
            {error}
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div className="flex gap-2 flex-shrink-0">
        <Textarea
          id="chat-input"
          placeholder="Type a message… (Enter to send, Shift+Enter for newline)"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          rows={2}
          className="flex-1"
          disabled={streaming}
          aria-label="Message input"
        />
        <div className="flex flex-col gap-2 justify-end">
          {streaming ? (
            <Button
              size="md"
              variant="danger"
              onClick={() => abortRef.current?.abort()}
              aria-label="Stop streaming"
            >
              Stop
            </Button>
          ) : (
            <Button
              size="md"
              variant="primary"
              onClick={sendMessage}
              disabled={!input.trim() || !activeModel}
              data-testid="send-btn"
            >
              <Send className="w-3.5 h-3.5" />
              Send
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
