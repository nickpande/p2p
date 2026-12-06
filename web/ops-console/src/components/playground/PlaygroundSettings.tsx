import { Button } from "../ui/Button";
import { Textarea } from "../ui/Input";
import { RotateCcw, X } from "lucide-react";

interface PlaygroundSettingsProps {
  open: boolean;
  onClose: () => void;
  maxTokens: number;
  onMaxTokensChange: (val: number) => void;
  temperature: number;
  onTemperatureChange: (val: number) => void;
  systemPrompt: string;
  onSystemPromptChange: (val: string) => void;
  onReset: () => void;
  estimatedTokens: number;
  maxContextTokens: number;
}

export function PlaygroundSettings({
  open,
  onClose,
  maxTokens,
  onMaxTokensChange,
  temperature,
  onTemperatureChange,
  systemPrompt,
  onSystemPromptChange,
  onReset,
  estimatedTokens,
  maxContextTokens,
}: PlaygroundSettingsProps) {
  if (!open) return null;

  const pct = Math.min(100, Math.round((estimatedTokens / Math.max(1, maxContextTokens)) * 100));

  return (
    <>
      {/* Backdrop */}
      <div
        className="fixed inset-0 z-40 bg-black/25 dark:bg-black/50 md:bg-transparent md:dark:bg-transparent"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Popover on desktop, Bottom sheet on mobile */}
      <div
        role="dialog"
        aria-label="Generation settings"
        className="fixed inset-x-0 bottom-0 z-50 rounded-t-2xl md:rounded-xl md:absolute md:inset-x-auto md:bottom-auto md:right-4 md:top-14 md:w-80 bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 shadow-xl p-4 space-y-4 transition-all duration-150"
      >
        <div className="flex items-center justify-between">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
            Parameters
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close settings"
            className="p-1 rounded-lg text-zinc-400 hover:text-zinc-700 dark:hover:text-zinc-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Max Tokens */}
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor="pg-max-tokens-num" className="text-xs font-medium text-zinc-700 dark:text-zinc-300">
              Max tokens
            </label>
            <input
              id="pg-max-tokens-num"
              type="number"
              min={32}
              max={2048}
              step={32}
              value={maxTokens}
              onChange={(e) => {
                const v = Math.max(32, Math.min(2048, Number(e.target.value) || 32));
                onMaxTokensChange(v);
              }}
              className="w-20 h-7 px-2 text-xs text-right rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 text-zinc-900 dark:text-zinc-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500"
            />
          </div>
          <input
            aria-label="Max tokens slider"
            type="range"
            min={32}
            max={2048}
            step={32}
            value={maxTokens}
            onChange={(e) => onMaxTokensChange(Number(e.target.value))}
            className="w-full accent-accent-600 cursor-pointer"
          />
        </div>

        {/* Temperature */}
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor="pg-temp-num" className="text-xs font-medium text-zinc-700 dark:text-zinc-300">
              Temperature
            </label>
            <input
              id="pg-temp-num"
              type="number"
              min={0}
              max={1.5}
              step={0.1}
              value={temperature}
              onChange={(e) => {
                const v = Math.max(0, Math.min(1.5, Number(e.target.value) || 0));
                onTemperatureChange(Number(v.toFixed(1)));
              }}
              className="w-20 h-7 px-2 text-xs text-right rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 text-zinc-900 dark:text-zinc-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-500"
            />
          </div>
          <input
            aria-label="Temperature slider"
            type="range"
            min={0}
            max={1.5}
            step={0.1}
            value={temperature}
            onChange={(e) => onTemperatureChange(Number(e.target.value))}
            className="w-full accent-accent-600 cursor-pointer"
          />
        </div>

        {/* System Prompt */}
        <div className="space-y-1.5">
          <label htmlFor="pg-system-prompt" className="block text-xs font-medium text-zinc-700 dark:text-zinc-300">
            System prompt
          </label>
          <Textarea
            id="pg-system-prompt"
            rows={3}
            value={systemPrompt}
            onChange={(e) => onSystemPromptChange(e.target.value)}
            placeholder="Optional instructions for the model..."
            className="text-xs"
          />
        </div>

        {/* Context Meter */}
        <div className="space-y-1 pt-1 border-t border-zinc-100 dark:border-zinc-800">
          <div className="flex items-center justify-between text-[11px] text-zinc-500 dark:text-zinc-400">
            <span>Context usage</span>
            <span>
              ~{estimatedTokens} / {maxContextTokens} tokens ({pct}%)
            </span>
          </div>
          <div className="h-1.5 w-full rounded-full bg-zinc-100 dark:bg-zinc-800 overflow-hidden">
            <div
              className="h-full bg-accent-600 transition-all duration-150"
              style={{ width: `${pct}%` }}
            />
          </div>
        </div>

        <div className="flex justify-end pt-1">
          <Button variant="ghost" size="sm" onClick={onReset} className="text-xs">
            <RotateCcw className="w-3.5 h-3.5 mr-1.5" />
            Reset to defaults
          </Button>
        </div>
      </div>
    </>
  );
}
