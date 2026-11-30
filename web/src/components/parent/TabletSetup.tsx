"use client";

import type { TabletHomeData } from "@/components/parent/useTabletHome";
import type { SurakshaLanguage } from "@/lib/surakshaTypes";
import { cn } from "@/lib/utils";

const WORDS = {
  family: { "hi-IN": "आपके लोग", "en-IN": "Your people" },
  neighbour: { "hi-IN": "गिरने पर पड़ोसी को भी बुलाएँ?", "en-IN": "Call a neighbour too if you fall?" },
  nobody: { "hi-IN": "नहीं, सिर्फ़ परिवार", "en-IN": "No, family only" },
  day: { "hi-IN": "आपका दिन", "en-IN": "Your day" },
  wake: { "hi-IN": "आप आमतौर पर उठती हैं", "en-IN": "You usually wake between" },
  language: { "hi-IN": "भाषा: हिंदी", "en-IN": "Language: English" },
};

const RELATIONS: Record<string, string> = { son: "बेटा", daughter: "बेटी", neighbour: "पड़ोसी" };

/** Set up once, with a family member. Only the neighbour permission can be changed here. */
export function TabletSetup({
  setup,
  lang,
  onNeighbour,
}: {
  setup: TabletHomeData["setup"];
  lang: SurakshaLanguage;
  onNeighbour: (id: string | null) => void;
}) {
  const neighbours = setup.contacts.filter((c) => c.role === "neighbour");
  const choices: { id: string | null; label: string }[] = [
    ...neighbours.map((n) => ({ id: n.id, label: n.name })),
    { id: null, label: WORDS.nobody[lang] },
  ];
  return (
    <div className="flex flex-col gap-4">
      <section className="panel p-5">
        <p className="eyebrow m-0 text-ink-faint">{WORDS.family[lang]}</p>
        <ul className="m-0 mt-2 list-none p-0">
          {setup.contacts.map((c) => (
            <li key={c.id} className="flex items-baseline justify-between gap-3 border-b border-line py-3 last:border-b-0">
              <span className="text-[1.35rem] text-ink">{c.name}</span>
              <span className="text-[1rem] text-ink-faint">
                {lang === "hi-IN" ? (RELATIONS[c.relation] ?? c.relation) : c.relation}
                {c.city ? ` · ${c.city}` : ""}
              </span>
            </li>
          ))}
        </ul>
      </section>
      <section className="panel p-5">
        <p className="m-0 text-[1.35rem] leading-snug text-ink">{WORDS.neighbour[lang]}</p>
        <div className="mt-4 flex flex-wrap gap-3">
          {choices.map((c) => (
            <button
              key={c.id ?? "none"}
              type="button"
              aria-pressed={setup.fall_neighbour === c.id}
              className={cn("btn flex-1", setup.fall_neighbour === c.id ? "btn-primary" : "btn-ghost")}
              onClick={() => onNeighbour(c.id)}
            >
              {c.label}
            </button>
          ))}
        </div>
      </section>
      <section className="panel p-5">
        <p className="eyebrow m-0 text-ink-faint">{WORDS.day[lang]}</p>
        {setup.wake_window && (
          <p className="m-0 mt-3 text-[1.2rem] text-ink">
            {WORDS.wake[lang]} {setup.wake_window[0]}–{setup.wake_window[1]}
          </p>
        )}
        <p className="m-0 mt-1 text-[1.2rem] text-ink-soft">{WORDS.language[lang]}</p>
      </section>
    </div>
  );
}
