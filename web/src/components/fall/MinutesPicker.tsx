"use client";

import { cn } from "@/lib/utils";

/** The helper's own estimate. It's what she is told, so there is no default guess by Suraksha. */
export function MinutesPicker({ value, onChange }: { value: number; onChange: (m: number) => void }) {
  return (
    <fieldset className="m-0 border-0 p-0">
      <legend className="eyebrow-sm mb-2 p-0 text-ink-faint">How long will you take?</legend>
      <div className="flex gap-1.5">
        {[5, 10, 15, 30, 60].map((m) => (
          <button
            key={m}
            type="button"
            aria-pressed={m === value}
            onClick={() => onChange(m)}
            className={cn("btn min-w-0 flex-1 justify-center px-0!", m === value ? "btn-primary" : "btn-ghost")}
          >
            {m}m
          </button>
        ))}
      </div>
    </fieldset>
  );
}
