"use client";

import { motion } from "framer-motion";
import { useEffect, useState } from "react";
import { ShieldGlyph } from "@/components/landing/BrandMark";
import { Check, Mic } from "@/components/ui/Icon";
import { api } from "@/lib/api";
import type { SurakshaLanguage } from "@/lib/surakshaTypes";
import { t } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export interface FallCardState {
  active: boolean;
  stage?: "asking" | "believed" | "getting_help" | "coming" | "arrived" | "no_answer";
  line?: string;
  who?: string | null;
  minutes?: number | null;
  alert_id?: string;
}

/** Polls the record for the latest fall. The tablet only mirrors it; the watch does the talking. */
export function useFallStatus(enabled: boolean): FallCardState {
  const [card, setCard] = useState<FallCardState>({ active: false });
  useEffect(() => {
    if (!enabled) return;
    const load = () =>
      api<FallCardState>("/suraksha/parent/fall")
        .then(setCard)
        .catch(() => undefined); // keep the last card; never invent a new one
    void load();
    const timer = window.setInterval(load, 3000);
    return () => window.clearInterval(timer);
  }, [enabled]);
  return card;
}

const EYEBROW: Record<string, { "hi-IN": string; "en-IN": string }> = {
  asking: { "hi-IN": "Suraksha पूछ रही है", "en-IN": "Suraksha is checking in" },
  believed: { "hi-IN": "ठीक है", "en-IN": "All right" },
  getting_help: { "hi-IN": "मदद बुलाई जा रही है", "en-IN": "Getting help" },
  coming: { "hi-IN": "मदद आ रही है", "en-IN": "Help is coming" },
  arrived: { "hi-IN": "पहुँच गए", "en-IN": "Arrived" },
  no_answer: { "hi-IN": "अभी कोई जवाब नहीं", "en-IN": "No answer yet" },
};

/** Large, calm card: readable from across the living room. */
export function FallStatusCard({ card, lang, listening, onOkay }: { card: FallCardState; lang: SurakshaLanguage; listening?: boolean; onOkay: () => void }) {
  const stage = card.stage ?? "asking";
  const tone =
    stage === "coming" || stage === "arrived" || stage === "believed"
      ? "bg-ok-wash!"
      : stage === "no_answer"
        ? "bg-alert-wash!"
        : "bg-warn-wash!";
  return (
    <motion.section initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} className={cn("panel p-7", tone)} aria-live="assertive">
      <p className="eyebrow m-0 flex items-center gap-2 text-ink-soft">
        <ShieldGlyph size={16} />
        {EYEBROW[stage][lang]}
      </p>
      <p className="m-0 mt-4 text-[clamp(1.9rem,6vw,2.6rem)] font-semibold leading-snug text-ink">{card.line}</p>
      {stage === "coming" && card.minutes ? (
        <p className="display tnum m-0 mt-5 text-[clamp(3.4rem,14vw,5rem)] text-ok">
          {card.minutes}
          <span className="ml-3 text-[1.4rem] text-ink-soft">{lang === "hi-IN" ? "मिनट" : "min"}</span>
        </p>
      ) : null}
      {listening && (
        <p className="m-0 mt-4 flex animate-pulse items-center gap-2 text-[1.4rem] font-semibold text-alert">
          <Mic size={24} />
          {t("listening", lang)}
        </p>
      )}
      {stage === "getting_help" && (
        <button type="button" className="btn btn-ghost btn-lg btn-block mt-6" onClick={onOkay}>
          {lang === "hi-IN" ? "मैं ठीक हूँ, रहने दो" : "I'm okay, cancel"}
        </button>
      )}
      {stage === "asking" && (
        <button type="button" className="btn btn-primary btn-lg btn-block mt-6" onClick={onOkay}>
          <Check size={22} />
          {t("imOkay", lang)}
        </button>
      )}
    </motion.section>
  );
}
