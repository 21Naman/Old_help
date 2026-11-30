"use client";

import { useState } from "react";
import { Check, Cross } from "@/components/ui/Icon";
import { ApiError, api } from "@/lib/api";
import type { SurakshaAlertView } from "@/lib/surakshaTypes";
import { cn } from "@/lib/utils";

const TIERS: Record<string, { label: string; text: string; className: string }> = {
  HARA: { label: "Green", text: "She said she's okay and her body agrees.", className: "bg-ok text-white" },
  PEELA: { label: "Yellow", text: "She says she's fine. Her body doesn't confirm it yet.", className: "bg-warn text-white" },
  LAAL: { label: "Red", text: "She needs someone with her.", className: "bg-alert text-white" },
  GREY: { label: "Can't tell", text: "The watch was dropped or off her wrist.", className: "bg-ink-faint text-white" },
};

const VOTES: [string, string][] = [
  ["words", "Her words"],
  ["height", "Off the floor"],
  ["movement", "Walking"],
  ["voice", "Her voice"],
];

export function TierBadge({ tier }: { tier?: string | null }) {
  const t = tier ? TIERS[tier] : null;
  return t ? <span className={cn("eyebrow-sm rounded-full px-2.5 py-1", t.className)}>{t.label}</span> : null;
}

/** What the get-up vote saw. Hidden votes (neighbour view) simply don't render. */
export function VoteGrid({ alert }: { alert: SurakshaAlertView }) {
  const tier = alert.fall_tier ? TIERS[alert.fall_tier] : null;
  if (!tier) return null;
  return (
    <div className="mt-3">
      <p className="m-0 text-sm text-ink">{tier.text}</p>
      {alert.votes && (
        <ul className="m-0 mt-3 grid list-none grid-cols-2 gap-2 p-0">
          {VOTES.map(([key, label]) => {
            const v = alert.votes?.[key] ?? "abstain";
            return (
              <li key={key} className="rounded-[12px] border border-line bg-card px-3 py-2">
                <span className="eyebrow-sm block text-ink-faint">{label}</span>
                <span className={cn("text-sm font-semibold", v === "up" ? "text-ok" : v === "down" ? "text-alert" : "text-ink-faint")}>
                  {v === "abstain" ? "no reading" : v}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {alert.flags && alert.flags.length > 0 && (
        <p className="m-0 mt-2 text-sm text-alert">Concern: {alert.flags.map((f) => f.replace(/_/g, " ")).join(", ")}</p>
      )}
    </div>
  );
}

/** Yellow tier: the child asked to call says whether they reached her. */
export function PeelaReply({ alert, name, onDone }: { alert: SurakshaAlertView; name: string; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const send = async (answer: "spoke" | "no_answer") => {
    setBusy(true);
    try {
      await api(`/suraksha/alerts/${alert.id}/peela`, { method: "POST", json: { answer } });
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not send.");
    } finally {
      setBusy(false);
      onDone();
    }
  };
  return (
    <section className="panel border-warn/50! bg-warn-wash! p-6">
      <p className="eyebrow m-0 text-warn">Nothing urgent</p>
      <h2 className="display m-0 mt-2 text-[1.5rem] text-ink">Please give {name} a call when you can</h2>
      <VoteGrid alert={alert} />
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void send("spoke")}>
          <Check size={15} />I spoke to her
        </button>
        <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => void send("no_answer")}>
          <Cross size={15} />
          No answer
        </button>
      </div>
      {error && <p className="m-0 mt-2 text-sm text-alert">{error}</p>}
    </section>
  );
}
