"use client";

import type { TabletHomeData } from "@/components/parent/useTabletHome";
import { Check, Note, Pill, Speaker } from "@/components/ui/Icon";
import type { SurakshaLanguage } from "@/lib/surakshaTypes";
import { t } from "@/lib/i18n";
import { cn } from "@/lib/utils";

const WORDS = {
  medicines: { "hi-IN": "आज की याद", "en-IN": "Today's reminders" },
  noReminders: { "hi-IN": "अभी कोई याद नहीं। बोलकर लगवा सकती हैं।", "en-IN": "Nothing yet. Ask me to remind you." },
  messages: { "hi-IN": "घर से संदेश", "en-IN": "Messages from family" },
  noMessages: { "hi-IN": "अभी कोई संदेश नहीं।", "en-IN": "No messages yet." },
  listen: { "hi-IN": "सुनिए", "en-IN": "Listen" },
};

export function TabletHome({
  data,
  lang,
  onDone,
  onSpeak,
}: {
  data: TabletHomeData;
  lang: SurakshaLanguage;
  onDone: (msgId: string) => void;
  onSpeak: (text: string) => void;
}) {
  return (
    <div className="flex flex-col gap-4">
      <section className="panel p-5">
        <p className="eyebrow m-0 flex items-center gap-2 text-ink-faint">
          <Pill size={15} />
          {WORDS.medicines[lang]}
        </p>
        {data.reminders.length === 0 && <p className="m-0 mt-3 text-[1.15rem] text-ink-soft">{WORDS.noReminders[lang]}</p>}
        <ul className="m-0 mt-2 list-none p-0">
          {data.reminders.map((r) => (
            <li key={r.id} className="flex items-center gap-3 border-b border-line py-3 last:border-b-0">
              <div className="min-w-0 flex-1">
                <p className={cn("m-0 text-[1.35rem] leading-snug", r.state === "done" ? "text-ink-faint line-through" : "text-ink")}>{r.text}</p>
                <p className="m-0 text-[1rem] text-ink-faint">{r.when}</p>
              </div>
              {r.state === "due" && r.msg_id && (
                <button type="button" className="btn btn-primary" onClick={() => onDone(r.msg_id!)}>
                  <Check size={20} />
                  {t("done", lang)}
                </button>
              )}
              {r.state === "done" && <Check size={22} />}
            </li>
          ))}
        </ul>
      </section>

      <section className="panel p-5">
        <p className="eyebrow m-0 flex items-center gap-2 text-ink-faint">
          <Note size={15} />
          {WORDS.messages[lang]}
        </p>
        {data.notes.length === 0 && <p className="m-0 mt-3 text-[1.15rem] text-ink-soft">{WORDS.noMessages[lang]}</p>}
        <ul className="m-0 mt-2 list-none p-0">
          {data.notes.map((n) => (
            <li key={n.id} className="flex items-center gap-3 border-b border-line py-3 last:border-b-0">
              <div className="min-w-0 flex-1">
                <p className="m-0 text-[1.35rem] leading-snug text-ink">{n.body}</p>
                <p className="m-0 text-[1rem] text-ink-faint">
                  {n.from} · {new Date(n.at).toLocaleTimeString(lang, { hour: "numeric", minute: "2-digit" })}
                </p>
              </div>
              <button type="button" className="btn btn-ghost" onClick={() => onSpeak(n.body)}>
                <Speaker size={18} />
                {WORDS.listen[lang]}
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
