"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { AuthGate } from "@/components/AuthGate";
import { FallStatusCard, useFallStatus } from "@/components/fall/FallStatusCard";
import { TabletHome } from "@/components/parent/TabletHome";
import { StepsBar } from "@/components/StepsBar";
import { TabletSetup } from "@/components/parent/TabletSetup";
import { useTabletHome } from "@/components/parent/useTabletHome";
import { Mic } from "@/components/ui/Icon";
import { useProactive } from "@/hooks/useProactive";
import { useSurakshaState } from "@/hooks/useSurakshaState";
import { api } from "@/lib/api";
import { t } from "@/lib/i18n";
import { startWavRecorder, type WavRecorder } from "@/lib/recordWav";
import type { ProactiveMessage, SurakshaLanguage } from "@/lib/surakshaTypes";
import { cn } from "@/lib/utils";

const MAX_CLIP_MS = 11_000;

export default function ParentPage() {
  return <AuthGate>{(viewer) => (viewer.isParent ? <HerScreen /> : <ToFamilyApp />)}</AuthGate>;
}

/** This page is hers. Anyone else belongs on the family screens. */
function ToFamilyApp() {
  const router = useRouter();
  useEffect(() => router.replace("/home"), [router]);
  return null;
}

/**
 * One screen: one thing asking for her attention at a time, one big mic, one Help button.
 * Everything else is behind "और".
 */
function HerScreen() {
  const { state, lastError, lastSay, lastTts, setLastTts, lastSttEmpty, busy, send, refresh } = useSurakshaState({ speak: true });
  const lang: SurakshaLanguage = state.language ?? "hi-IN";
  const hi = lang === "hi-IN";
  const fall = useFallStatus(true);
  const { data: home, reload } = useTabletHome(true);
  const [more, setMore] = useState(false);
  const [recording, setRecording] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [blockedAudio, setBlockedAudio] = useState<string | null>(null);
  const [micError, setMicError] = useState<string | null>(null);
  const [text, setText] = useState("");
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const recRef = useRef<WavRecorder | null>(null);
  const starting = useRef(false);
  const stopTimer = useRef<number | undefined>(undefined);

  const play = useCallback((src: string) => {
    const el = audioRef.current ?? new Audio();
    audioRef.current = el;
    el.onplay = () => setSpeaking(true);
    el.onended = el.onpause = () => setSpeaking(false);
    el.src = src;
    el.play().then(
      () => setBlockedAudio(null),
      () => setBlockedAudio(src), // the browser wants one touch before it will speak
    );
  }, []);

  // The same sentence is not read out again within two minutes unless she asks.
  const lastSpoken = useRef({ text: "", at: 0 });
  const fresh = useCallback((body: string) => {
    const now = Date.now();
    if (body === lastSpoken.current.text && now - lastSpoken.current.at < 120_000) return false;
    lastSpoken.current = { text: body, at: now };
    return true;
  }, []);
  const speak = useCallback(
    (body: string) =>
      void api<{ audio_base64: string; mime_type: string }>("/suraksha/tts", { method: "POST", json: { text: body, language: lang } })
        .then((tts) => play(`data:${tts.mime_type};base64,${tts.audio_base64}`))
        .catch(() => undefined),
    [lang, play],
  );

  const { messages, dismiss } = useProactive(
    useCallback(
      (msg: ProactiveMessage) => {
        void refresh();
        void reload();
        if (fresh(msg.body)) speak(msg.body);
      },
      [fresh, refresh, reload, speak],
    ),
  );

  useEffect(() => {
    if (!lastTts?.audio_base64) return;
    play(`data:${lastTts.mime_type};base64,${lastTts.audio_base64}`);
    setLastTts(null);
  }, [lastTts, play, setLastTts]);

  useEffect(() => {
    if (lastSttEmpty) setMicError(t("notHeard", lang));
  }, [lastSttEmpty, lang]);

  const stopRecording = useCallback(async () => {
    window.clearTimeout(stopTimer.current);
    const rec = recRef.current;
    recRef.current = null;
    setRecording(false);
    if (!rec) return;
    try {
      const clip = await rec.stop();
      await send({ type: "parent_audio", audio_base64: clip.audio_base64, mime_type: clip.mime_type });
      void reload();
    } catch {
      setMicError(t("notHeard", lang));
    }
  }, [lang, reload, send]);

  const toggleMic = async () => {
    setMicError(null);
    if (recording) return stopRecording();
    if (starting.current || busy) return;
    starting.current = true;
    audioRef.current?.pause(); // never record our own voice
    try {
      recRef.current = await startWavRecorder(() => void stopRecording());
      setRecording(true);
      stopTimer.current = window.setTimeout(() => void stopRecording(), MAX_CLIP_MS);
    } catch {
      setMicError(t("micBlocked", lang));
    } finally {
      starting.current = false;
    }
  };

  // After a fall the mic opens by itself: she may not be able to reach the screen.
  const listenRef = useRef(toggleMic);
  listenRef.current = toggleMic;
  const heardFall = useRef<string | null>(null);
  const askedAlert = fall.active && fall.stage === "asking" ? (fall.alert_id ?? null) : null;
  useEffect(() => {
    if (!askedAlert || heardFall.current === askedAlert) return;
    const started = Date.now();
    const timer = window.setInterval(() => {
      const talking = audioRef.current && !audioRef.current.paused && !audioRef.current.ended;
      if (Date.now() - started < 5000 || (talking && Date.now() - started < 15000)) return;
      window.clearInterval(timer);
      heardFall.current = askedAlert;
      if (!recRef.current) void listenRef.current();
    }, 500);
    return () => window.clearInterval(timer);
  }, [askedAlert]);

  const done = async (msgId: string) => {
    await dismiss(msgId);
    await reload();
  };
  const callHelp = async () => {
    await api("/suraksha/parent/help", { method: "POST" }).catch(() => setMicError(hi ? "मदद नहीं भेज पाई। 112 पर कॉल करें।" : "Could not send. Call 112."));
    void refresh();
  };
  const imOkay = async () => {
    await send({ type: "im_okay" });
    void reload();
  };
  const pending = state.pending_rule;
  const answerRule = async (yes: boolean) => {
    if (!pending) return;
    await api(`/suraksha/parent/consent/${pending.id}/confirm`, { method: "POST", json: { yes } }).catch(() => undefined);
    await refresh();
  };
  const answerNeighbour = async (msg: ProactiveMessage, confirm: boolean) => {
    await api(`/suraksha/escalations/${msg.data?.esc_id}/neighbour`, { method: "POST", json: { decision: confirm ? "confirm" : "deny" } }).catch(() => undefined);
    await dismiss(msg.id);
  };

  // Only one thing at a time, most urgent first.
  const dueReminder = home?.reminders.find((r) => r.state === "due" && r.msg_id);
  const question = messages.find((m) => m.kind === "neighbour_question" || m.kind === "investigation");
  const note = messages.find((m) => !["reminder", "neighbour_question", "investigation", "stay", "peela_said", "escalation_update"].includes(m.kind));
  const card = fall.active ? null : pending ? (
    <Ask title={hi ? pending.description_hi : pending.description}>
      <Big onClick={() => void answerRule(true)}>{t("yes", lang)}</Big>
      <Big quiet onClick={() => void answerRule(false)}>{t("no", lang)}</Big>
    </Ask>
  ) : question?.kind === "neighbour_question" ? (
    <Ask title={question.body}>
      <Big onClick={() => void answerNeighbour(question, true)}>{t("yes", lang)}</Big>
      <Big quiet onClick={() => void answerNeighbour(question, false)}>{t("no", lang)}</Big>
    </Ask>
  ) : question ? (
    <Ask title={question.body}>
      <Big
        onClick={async () => {
          await imOkay();
          await dismiss(question.id);
        }}
      >
        {t("imOkay", lang)}
      </Big>
    </Ask>
  ) : dueReminder ? (
    <Ask title={dueReminder.text}>
      <Big onClick={() => void done(dueReminder.msg_id!)}>{t("done", lang)}</Big>
    </Ask>
  ) : note ? (
    <Ask title={note.body} from={note.kind === "family_note" ? String(note.data?.from_name ?? "") : undefined}>
      <Big quiet onClick={() => speak(note.body)}>{hi ? "फिर सुनाओ" : "Say again"}</Big>
      <Big onClick={() => void done(note.id)}>{t("okay", lang)}</Big>
    </Ask>
  ) : null;

  const said = lastSay ?? [...state.transcript].reverse().find((turn) => turn.speaker === "ally")?.text;
  const next = home?.reminders.find((r) => r.state === "upcoming");
  const micLabel = recording ? t("listening", lang) : busy ? t("thinking", lang) : speaking ? (hi ? "बोल रही हूँ…" : "Speaking…") : hi ? "दबाकर बोलिए" : "Tap and speak";

  return (
    <main className="mx-auto flex min-h-[calc(100dvh-3.25rem)] max-w-xl flex-col gap-3 px-4 pb-4 pt-4">
      <header className="flex items-center justify-between gap-3">
        <h1 className="m-0 text-[2rem] font-semibold text-ink">{hi ? `नमस्ते ${home?.name ?? "आंटी"}` : `Hello ${state.parent_name}`}</h1>
        <button type="button" className="btn btn-ghost btn-lg" onClick={() => setMore(!more)}>
          {more ? (hi ? "← वापस" : "← Back") : hi ? "और" : "More"}
        </button>
      </header>

      {(lastError || micError) && <p className="panel m-0 bg-alert-wash! p-4 text-[1.3rem] text-alert">{micError || lastError}</p>}
      {blockedAudio && (
        <button type="button" className="btn btn-primary btn-lg btn-block" onClick={() => play(blockedAudio)}>
          {t("tapToHear", lang)}
        </button>
      )}
      {fall.active && <FallStatusCard card={fall} lang={lang} listening={recording} onOkay={() => void imOkay()} />}
      {card}

      {more ? (
        <div className="flex flex-col gap-4">
          {home && <TabletHome data={home} lang={lang} onDone={(id) => void done(id)} onSpeak={speak} />}
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (!text.trim()) return;
              void send({ type: "parent_text", text: text.trim() }).then(reload);
              setText("");
              setMore(false);
            }}
          >
            <input className="field field-lg flex-1" placeholder={t("typeHere", lang)} value={text} onChange={(e) => setText(e.target.value)} />
            <button type="submit" className="btn btn-ghost">{t("send", lang)}</button>
          </form>
          <a className="btn btn-ghost btn-lg btn-block no-underline" href="/parent/privacy">
            {hi ? "मेरी प्राइवेसी" : "My privacy"}
          </a>
          {home && (
            <TabletSetup
              setup={home.setup}
              lang={lang}
              onNeighbour={(id) => void api("/suraksha/parent/setup", { method: "POST", json: { fall_neighbour: id } }).then(reload)}
            />
          )}
        </div>
      ) : (
        <>
          <div className="flex flex-1 flex-col items-center justify-center gap-4 py-2">
            <button
              type="button"
              aria-label={micLabel}
              onClick={() => void toggleMic()}
              className={cn(
                "mic flex h-48 w-48 cursor-pointer items-center justify-center rounded-full text-white",
                recording ? "animate-pulse bg-alert" : "bg-ink",
                busy && !recording && "opacity-60",
              )}
            >
              <Mic size={96} />
            </button>
            <p className="m-0 text-[1.8rem] font-semibold text-ink" aria-live="polite">{micLabel}</p>
            {said && !fall.active && !card && <p className="m-0 text-center text-[1.5rem] leading-snug text-ink-soft">{said}</p>}
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-lg btn-block"
            onClick={() => void api("/suraksha/parent/sleep", { method: "POST" }).then(() => speak(hi ? "शुभ रात्रि आंटी।" : "Good night, Aunty."))}
          >
            {hi ? "सोने जा रही हूँ" : "Good night"}
          </button>
          {home?.steps && (
            <section className="panel p-4 text-center text-[1.15rem]">
              <StepsBar {...home.steps} who="You" hi={hi} />
            </section>
          )}
          {next && (
            <p className="panel m-0 p-4 text-center text-[1.3rem] text-ink">
              {hi ? "अगली याद: " : "Next: "}
              {next.text} · {next.when}
            </p>
          )}
        </>
      )}

      <button type="button" className="btn btn-alert btn-lg btn-block min-h-20 text-[1.8rem]!" onClick={() => void callHelp()}>
        {hi ? "मदद चाहिए" : "I need help"}
      </button>
    </main>
  );
}

function Ask({ title, from, children }: { title: string; from?: string; children: React.ReactNode }) {
  return (
    <section className="panel bg-warn-wash! p-5" aria-live="polite">
      {from && <p className="m-0 text-[1.2rem] text-ink-soft">{from}</p>}
      <p className="m-0 mt-1 text-[1.9rem] font-semibold leading-snug text-ink">{title}</p>
      <div className="mt-4 flex gap-3">{children}</div>
    </section>
  );
}

function Big({ children, onClick, quiet }: { children: React.ReactNode; onClick: () => void; quiet?: boolean }) {
  return (
    <button type="button" onClick={onClick} className={cn("btn btn-lg min-h-16 flex-1 text-[1.5rem]!", quiet ? "btn-ghost" : "btn-primary")}>
      {children}
    </button>
  );
}
