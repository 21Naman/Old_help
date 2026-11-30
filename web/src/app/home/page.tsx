"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { AuthGate } from "@/components/AuthGate";
import { NeighbourScreen } from "@/components/family/NeighbourScreen";
import { WhereToGo } from "@/components/family/WhereToGo";
import { StepsBar } from "@/components/StepsBar";
import { MinutesPicker } from "@/components/fall/MinutesPicker";
import { useAlarm } from "@/hooks/useAlarm";
import { useSurakshaState } from "@/hooks/useSurakshaState";
import { ApiError, api } from "@/lib/api";
import type { Viewer } from "@/lib/session";
import type { Escalation, SurakshaAlertView, SurakshaState } from "@/lib/surakshaTypes";
import { cn } from "@/lib/utils";

interface Dashboard {
  days: { date: string; wake_at?: string | null; mood?: string | null }[];
  alerts: SurakshaAlertView[];
  escalations: Escalation[];
  shared: { health: boolean; mood: boolean };
  today: {
    address: string | null;
    phone: { last_heard: string | null; silent: boolean };
    steps: { count: number | null; goal: number } | null;
    woke_at: string | null;
    slept_at: string | null;
    slept_last_night: string | null;
    reminders: { text: string; when: string; state: "due" | "upcoming" | "done" }[] | null;
    medicines: { name: string; when: string }[] | null;
    taken: number;
    total: number;
  };
  phone_calls: { event: string; member?: string }[];
  calls: { id: string; status: "requested" | "scheduled"; when: string | null; scheduled_for?: string; by?: string; day?: string; slot?: string; in_slot?: boolean; event_id?: string }[];
}

const ACTIVE = ["running", "starting", "asking", "asking_parent", "asking_neighbour", "accepted"];

const ALERT_TITLES: Record<string, string> = {
  no_wake: "Was not up at her usual time",
  no_response: "Did not answer",
  parent_words: "Said she was not feeling well",
};

const alertTitle = (a: SurakshaAlertView) => {
  if (a.kind === "fall") return a.help_pressed ? "Pressed Help" : "Possible fall";
  return ALERT_TITLES[a.kind] ?? a.kind.replace(/_/g, " ");
};

export default function HomePage() {
  return <AuthGate>{(viewer, signOut) => <Home viewer={viewer} signOut={signOut} />}</AuthGate>;
}

function Home({ viewer, signOut }: { viewer: Viewer; signOut?: () => void }) {
  const { state, lastError } = useSurakshaState();
  if (viewer.isParent) {
    return (
      <main className="mx-auto flex min-h-[90dvh] max-w-md flex-col items-center justify-center gap-4">
        <Link href="/parent" className="btn btn-primary btn-lg no-underline">
          Open Aunty&apos;s screen
        </Link>
      </main>
    );
  }
  // Until we know who is looking, load nothing: a neighbour must not ask for the family's view.
  if (!state.family_roster.length) return lastError ? <p className="m-0 p-4 text-alert">{lastError}</p> : null;
  const role = state.family_roster.find((m) => m.id === viewer.memberId)?.role;
  if (role === "neighbour") return <NeighbourScreen />;
  return <FamilyHome viewer={viewer} state={state} error={lastError} signOut={signOut} />;
}

/** One shared screen for her children: what needs you, how today went, and a way to check up. */
function FamilyHome({ viewer, state, error, signOut }: { viewer: Viewer; state: SurakshaState; error: string | null; signOut?: () => void }) {
  const [dash, setDash] = useState<Dashboard | null>(null);
  const [mins, setMins] = useState(15);
  const [problem, setProblem] = useState<string | null>(null);
  // A failed refresh clears itself on the next good one; a failed button press stays until the next press.
  const [loadProblem, setLoadProblem] = useState<string | null>(null);
  const load = useCallback(
    () =>
      api<Dashboard>("/suraksha/dashboard").then(
        (data) => {
          setDash(data);
          setLoadProblem(null);
        },
        (err) => setLoadProblem(err instanceof ApiError ? err.message : "Could not load."),
      ),
    [],
  );
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 4000);
    return () => window.clearInterval(timer);
  }, [load]);

  // The shared sign-in answers for whichever child Suraksha asked.
  const mine = viewer.memberId === "family" ? ["priya", "rahul"] : [viewer.memberId];
  const name = state.parent_name;
  const names = Object.fromEntries(state.family_roster.map((m) => [m.id, m.name]));
  const esc = dash?.escalations.find((e) => ACTIVE.includes(e.status));
  const asked = !esc
    ? undefined
    : esc.status === "accepted"
      ? mine.find((m) => esc.backup?.includes(m))
      : mine.find((m) => esc.current_contact === m || esc.parallel?.includes(m));
  const going = esc?.status === "accepted" ? mine.find((m) => m === esc.responder) : undefined;
  const call = dash?.alerts.find((a) => a.status === "peela" && mine.includes(a.peela_member ?? ""));
  const latest = dash?.alerts.find((a) => a.status !== "resolved" && a.escalation_id === esc?.id);

  const fallNow = dash?.alerts.find((a) => a.kind === "fall" && a.status === "investigating");
  const alarm = useAlarm(asked ? `${name} needs you` : fallNow ? `${name} may have fallen` : null);

  const post = async (path: string, json: object, as: string) => {
    setProblem(null);
    try {
      await api(path, { method: "POST", json, headers: { "x-dev-member": as } });
    } catch (err) {
      setProblem(err instanceof ApiError ? err.message : "Could not send.");
    }
    await load();
  };
  const reply = (decision: "accept" | "decline" | "arrived", as: string) =>
    post(`/suraksha/escalations/${esc!.id}/reply`, decision === "accept" ? { decision, eta_min: mins } : { decision }, as);

  let status: ReactNode;
  if (asked) {
    status = (
      <Status tone="alert" title={`${name} needs someone with her`} note={latest ? alertTitle(latest) : undefined}>
        <MinutesPicker value={mins} onChange={setMins} />
        <button type="button" className="btn btn-alert btn-lg btn-block mt-3" onClick={() => void reply("accept", asked)}>
          I&apos;m going
        </button>
        <button type="button" className="btn btn-ghost btn-block mt-2" onClick={() => void reply("decline", asked)}>
          I can&apos;t
        </button>
      </Status>
    );
  } else if (going) {
    status = (
      <Status tone="warn" title={`You're going to ${name}`} note={esc!.still_on_floor ? "Her watch says she is still on the floor." : undefined}>
        <button type="button" className="btn btn-primary btn-lg btn-block" onClick={() => void reply("arrived", going)}>
          I&apos;ve reached
        </button>
      </Status>
    );
  } else if (call) {
    status = (
      <Status tone="warn" title={`Please give ${name} a call`} note="She says she is okay. Nothing urgent.">
        <div className="flex gap-2">
          <button type="button" className="btn btn-primary flex-1" onClick={() => void post(`/suraksha/alerts/${call.id}/peela`, { answer: "spoke" }, call.peela_member!)}>
            I spoke to her
          </button>
          <button type="button" className="btn btn-ghost flex-1" onClick={() => void post(`/suraksha/alerts/${call.id}/peela`, { answer: "no_answer" }, call.peela_member!)}>
            She didn&apos;t pick up
          </button>
        </div>
      </Status>
    );
  } else if (esc) {
    status = <Status tone="warn" title={esc.responder ? `${names[esc.responder] ?? esc.responder} is going to ${name}` : `Getting someone to ${name}`} />;
  } else if (fallNow) {
    status = (
      <Status tone="alert" title={`${name} may have fallen`} note="Please call her now. Suraksha is asking her too; if she does not answer, you will be asked to go." />
    );
  } else if (state.escalation_state === "investigating") {
    status = <Status tone="warn" title={`Checking on ${name}`} note="Suraksha is asking her first." />;
  } else if (dash?.today.phone.silent) {
    status = null; // no card, but never "is okay" when her phone has gone quiet
  } else {
    status = <Status tone="ok" title={`${name} is okay`} note="Nothing needs you." />;
  }

  const mood = dash?.shared.mood ? [...(dash?.days ?? [])].reverse().find((d) => d.mood)?.mood : null;
  const week = [...(dash?.days ?? [])].slice(-7).reverse();

  return (
    <main className="mx-auto flex max-w-md flex-col gap-4 px-4 pb-10 pt-4">
      {(problem || loadProblem || error) && <p className="m-0 text-alert">{problem || loadProblem || error}</p>}
      {!alarm.ready && (
        <button type="button" className="btn btn-primary btn-block" onClick={() => void alarm.enable()}>
          Turn on alert sound
        </button>
      )}
      {status}
      {(asked || going || fallNow) && (
        <section className="panel p-4">
          <WhereToGo address={dash?.today.address} />
        </section>
      )}
      {dash?.phone_calls.map((c, i) => (
        <p key={i} className="panel m-0 p-3 text-sm text-ink">
          Phone call to {names[c.member ?? ""] ?? c.member}: {c.event === "phone_answered" ? "answered" : c.event === "phone_failed" ? "could not be placed" : "not picked up"}
        </p>
      ))}
      {dash?.calls.map((c) => (
        <CallRequest
          key={c.id}
          call={c}
          name={name}
          who={c.by ? names[c.by] : undefined}
          mine={!c.by || mine.includes(c.by)}
          onSend={(json) => post(`/suraksha/family/calls/${c.id}`, json, c.by && mine.includes(c.by) ? c.by : mine[0])}
        />
      ))}

      <section className="panel p-4">
        <h2 className="card-title">Reminders today</h2>
        {dash?.today.reminders === null && <p className="m-0 mt-2 text-sm text-ink-faint">She keeps her health private.</p>}
        {dash?.today.reminders?.length === 0 && <p className="m-0 mt-2 text-sm text-ink-faint">None set today.</p>}
        <ul className="m-0 mt-2 list-none p-0">
          {dash?.today.reminders?.map((r, i) => (
            <li key={i} className="flex items-center justify-between gap-3 border-b border-line py-3 last:border-b-0">
              <span className="min-w-0">
                <span className="block text-ink first-letter:uppercase">{r.text}</span>
                <span className="block text-xs text-ink-faint">
                  {r.state === "upcoming" ? `Set for ${clock12(r.when)}` : `Reminded at ${clock12(r.when)}`}
                </span>
              </span>
              <Chip tone={r.state === "done" ? "ok" : r.state === "due" ? "warn" : "quiet"}>
                {r.state === "done" ? "Done" : r.state === "due" ? "Reminded, not done yet" : "Waiting"}
              </Chip>
            </li>
          ))}
        </ul>
      </section>

      <section className="panel p-4">
        <h2 className="card-title">Her medicines</h2>
        {dash?.today.medicines === null && <p className="m-0 mt-2 text-sm text-ink-faint">She keeps her health private.</p>}
        <ul className="m-0 mt-2 list-none p-0">
          {dash?.today.medicines?.map((m) => (
            <li key={m.name} className="flex items-center justify-between gap-3 border-b border-line py-3 last:border-b-0">
              <span className="text-ink">{m.name}</span>
              <Chip tone="quiet">{m.when}</Chip>
            </li>
          ))}
        </ul>
      </section>

      <section className="panel p-4">
        <h2 className="card-title">Steps today</h2>
        {dash?.today.steps === null && <p className="m-0 mt-2 text-sm text-ink-faint">She keeps her health private.</p>}
        {dash?.today.steps && <StepsBar {...dash.today.steps} who="She" />}
      </section>

      <section className="grid grid-cols-3 gap-3 text-center">
        <Fact label="Woke up" value={dash?.today.woke_at ? clock12(dash.today.woke_at) : "Not yet"} />
        <Fact
          label={dash?.today.slept_at ? "Went to sleep" : "Slept last night"}
          value={clock12(dash?.today.slept_at ?? dash?.today.slept_last_night ?? "Not told")}
        />
        <Fact label="Reminders done" value={dash ? `${dash.today.taken} of ${dash.today.total}` : "…"} />
      </section>

      <AskBox name={name} />

      <details className="panel p-4">
        <summary className="cursor-pointer font-semibold text-ink">Past alerts</summary>
        <ul className="m-0 mt-2 list-none p-0">
          {(dash?.alerts ?? []).length === 0 && <li className="py-2 text-ink-faint">None.</li>}
          {(dash?.alerts ?? []).slice(0, 8).map((a) => (
            <li key={a.id} className="flex justify-between gap-3 border-b border-line py-2 text-sm last:border-b-0">
              <span className="text-ink">{alertTitle(a)}</span>
              <span className="text-ink-faint">{new Date(a.created_at).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" })}</span>
            </li>
          ))}
        </ul>
      </details>

      <details className="panel p-4">
        <summary className="cursor-pointer font-semibold text-ink">Her week</summary>
        {mood && <p className="m-0 mt-2 text-sm text-ink">Lately she seems {mood}.</p>}
        <ul className="m-0 mt-2 list-none p-0">
          {week.map((d) => (
            <li key={d.date} className="flex justify-between border-b border-line py-2 text-sm last:border-b-0">
              <span className="text-ink">{new Date(`${d.date}T00:00:00`).toLocaleDateString([], { weekday: "short", day: "numeric" })}</span>
              <span className="text-ink-faint">{d.wake_at ? `woke ${new Date(d.wake_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}` : "no wake recorded"}</span>
            </li>
          ))}
        </ul>
        <p className="m-0 mt-2 text-xs text-ink-faint">Days before today are sample history.</p>
      </details>

      <p className="m-0 text-center text-xs text-ink-faint">
        Her conversations stay private. Emergency: <a href="tel:112">112</a>
      </p>
      {signOut && (
        <button type="button" className="btn btn-ghost" onClick={signOut}>
          Sign out
        </button>
      )}
    </main>
  );
}

function CallRequest({
  call,
  name,
  who,
  mine,
  onSend,
}: {
  call: Dashboard["calls"][number];
  name: string;
  who?: string;
  mine: boolean;
  onSend: (json: { at?: string; done?: boolean }) => void;
}) {
  const [at, setAt] = useState(call.scheduled_for ?? "19:00");
  const booked = call.status === "scheduled";
  const asked = call.slot ? (call.slot === "night" ? "tonight" : `in the ${call.slot}`) : null;
  const time = (
    <input type="time" className="field min-w-0 flex-1" value={at} onChange={(e) => setAt(e.target.value)} aria-label="Call time" />
  );
  return (
    <section className="panel bg-warn-wash! p-4">
      <p className="m-0 font-semibold text-ink">
        {booked ? `Call ${name} ${dayWords(call.day)} at ${clock12(call.scheduled_for ?? "")}` : `${name} wants to talk${call.when ? `: ${call.when}` : ""}`}
      </p>
      {booked && (
        <p className="m-0 mt-1 text-sm text-ink-soft">
          {asked && `She asked for a call ${asked}. `}
          {call.in_slot === false && "No one was free then, so this is the nearest time. "}
          {who && (call.event_id ? `In ${who}'s Google Calendar.` : `For ${who}.`)}
        </p>
      )}
      {!booked && (
        <div className="mt-3 flex flex-wrap gap-2">
          {time}
          <button type="button" className="btn btn-primary" onClick={() => onSend({ at })}>
            Schedule
          </button>
        </div>
      )}
      {mine && (
        <div className="mt-3 flex flex-wrap gap-2">
          {booked && !call.event_id && (
            <a className="btn btn-primary no-underline" href={calendarLink(name, call)} target="_blank" rel="noreferrer">
              Add to Google Calendar
            </a>
          )}
          <button type="button" className="btn btn-ghost" onClick={() => onSend({ done: true })}>
            We spoke
          </button>
        </div>
      )}
      {booked && mine && (
        <details className="mt-3">
          <summary className="cursor-pointer text-sm text-ink">Change time</summary>
          <div className="mt-2 flex gap-2">
            {time}
            <button type="button" className="btn btn-ghost" onClick={() => onSend({ at })}>
              Save
            </button>
          </div>
        </details>
      )}
    </section>
  );
}

function dayWords(day?: string): string {
  if (!day) return "today";
  const date = new Date(`${day}T00:00:00`);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const away = Math.round((date.getTime() - today.getTime()) / 86_400_000);
  return away === 0 ? "today" : away === 1 ? "tomorrow" : `on ${date.toLocaleDateString([], { weekday: "long" })}`;
}

/** Opens a filled-in event in their own Google Calendar; nothing is added until they save it. */
function calendarLink(name: string, call: Dashboard["calls"][number]): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  const start = new Date(`${call.day}T${call.scheduled_for}:00`);
  const stamp = (d: Date) => `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}T${pad(d.getHours())}${pad(d.getMinutes())}00`;
  const query = new URLSearchParams({
    action: "TEMPLATE",
    text: `Call ${name}`,
    dates: `${stamp(start)}/${stamp(new Date(start.getTime() + 15 * 60_000))}`,
    ctz: "Asia/Kolkata",
  });
  return `https://calendar.google.com/calendar/render?${query}`;
}

/** "18:43" -> "6:43 PM"; anything that is not a clock time is shown as it is. */
function clock12(value: string): string {
  const m = /^(\d{2}):(\d{2})$/.exec(value);
  if (!m) return value;
  const h = Number(m[1]);
  return `${h % 12 || 12}:${m[2]} ${h < 12 ? "AM" : "PM"}`;
}

function Chip({ tone, children }: { tone: "ok" | "warn" | "quiet"; children: ReactNode }) {
  const color = { ok: "bg-ok-wash text-ok", warn: "bg-warn-wash text-warn", quiet: "bg-paper-sunk text-ink-soft" }[tone];
  return <span className={cn("tag shrink-0 px-2.5 py-1 text-xs font-bold", color)}>{children}</span>;
}

function Status({ tone, title, note, children }: { tone: "ok" | "warn" | "alert"; title: string; note?: string; children?: ReactNode }) {
  const color = { ok: "bg-ok-wash!", warn: "bg-warn-wash!", alert: "bg-alert-wash!" }[tone];
  return (
    <section className={cn("panel p-5", color)} aria-live="polite">
      <h1 className="m-0 text-[1.7rem] font-semibold leading-snug text-ink">{title}</h1>
      {note && <p className="m-0 mt-1 text-ink-soft">{note}</p>}
      {children && <div className="mt-4">{children}</div>}
    </section>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="panel px-1 py-3">
      <p className="label m-0">{label}</p>
      <p className="m-0 mt-1 text-[1.15rem] font-bold text-ink">{value}</p>
    </div>
  );
}

function AskBox({ name }: { name: string }) {
  const [q, setQ] = useState("");
  const [answer, setAnswer] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <section className="panel p-4">
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!q.trim()) return;
          setBusy(true);
          api<{ answer: string }>("/suraksha/family/ask", { method: "POST", json: { question: q } })
            .then(
              (r) => setAnswer(r.answer),
              (err) => setAnswer(err instanceof ApiError ? err.message : "Could not ask."),
            )
            .finally(() => setBusy(false));
        }}
      >
        <input className="field min-w-0 flex-1" placeholder={`Ask about ${name}'s day`} value={q} onChange={(e) => setQ(e.target.value)} />
        <button type="submit" className="btn btn-ghost" disabled={busy}>
          {busy ? "…" : "Ask"}
        </button>
      </form>
      {answer && <p className="m-0 mt-3 text-ink">{answer}</p>}
    </section>
  );
}
