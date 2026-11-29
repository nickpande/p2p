import React from "react";
import { cn } from "../../lib/utils";

interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  error?: string;
}

export function Input({ label, error, className, id, ...props }: InputProps) {
  return (
    <div className="flex flex-col gap-1">
      {label && (
        <label htmlFor={id} className="text-xs font-medium text-zinc-700 dark:text-zinc-300">
          {label}
        </label>
      )}
      <input
        id={id}
        className={cn(
          "h-9 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-900",
          "px-3 text-sm text-zinc-900 dark:text-zinc-100 placeholder:text-zinc-400",
          "focus:outline-none focus:ring-2 focus:ring-accent-500 focus:border-transparent transition",
          error && "border-red-400 focus:ring-red-400",
          className
        )}
        {...props}
      />
      {error && <p className="text-xs text-red-500">{error}</p>}
    </div>
  );
}

interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
}

export function Select({ label, className, id, children, ...props }: SelectProps) {
  return (
    <div className="flex flex-col gap-1">
      {label && (
        <label htmlFor={id} className="text-xs font-medium text-zinc-700 dark:text-zinc-300">
          {label}
        </label>
      )}
      <select
        id={id}
        className={cn(
          "h-9 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-900",
          "px-3 text-sm text-zinc-900 dark:text-zinc-100",
          "focus:outline-none focus:ring-2 focus:ring-accent-500 focus:border-transparent transition",
          className
        )}
        {...props}
      >
        {children}
      </select>
    </div>
  );
}

interface TextareaProps extends React.TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
}

export function Textarea({ label, className, id, ...props }: TextareaProps) {
  return (
    <div className="flex flex-col gap-1">
      {label && (
        <label htmlFor={id} className="text-xs font-medium text-zinc-700 dark:text-zinc-300">
          {label}
        </label>
      )}
      <textarea
        id={id}
        className={cn(
          "rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-900",
          "px-3 py-2 text-sm text-zinc-900 dark:text-zinc-100 placeholder:text-zinc-400",
          "focus:outline-none focus:ring-2 focus:ring-accent-500 focus:border-transparent transition resize-none",
          className
        )}
        {...props}
      />
    </div>
  );
}
