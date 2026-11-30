"use client";

import { useCallback, useEffect, useState } from "react";
import { WhereToGo } from "@/components/family/WhereToGo";
import { useAlarm } from "@/hooks/useAlarm";
import { api } from "@/lib/api";

interface NeighbourAsk {
  state: "none" | "asked" | "going";
  name: string;
  city: string | null;
  esc_id: string | null;
  address?: string | null;
}

/** A neighbour is needed only in an emergency, so that is all this screen is about. */
export function NeighbourScreen() {
  const [ask, setAsk] = useState<NeighbourAsk | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(
    () =>
      api<NeighbourAsk>("/suraksha/neighbour/ask").then(
        (a) => {
          setAsk(a);
          setError(null);
        },
        () => setError("Can't reach Suraksha right now."),
      ),
    [],
  );
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 3000);
    return () => window.clearInterval(timer);
  }, [load]);

  const reply = async (decision: "accept" | "decline" | "arrived") => {
    await api(`/suraksha/escalations/${ask!.esc_id}/reply`, {
      method: "POST",
      json: decision === "accept" ? { decision, eta_min: 5 } : { decision },
    }).catch(() => setError("That did not go through. Please try again."));
    await load();
  };

  const state = ask?.state ?? "none";
  const alarm = useAlarm(state === "asked" ? `${ask!.name} needs help` : null);
  return (
    <main className="mx-auto flex min-h-[calc(100dvh-3.25rem)] max-w-md flex-col justify-center gap-5 px-5 text-center">
      {error && <p className="m-0 text-alert">{error}</p>}
      {!alarm.ready && (
        <button type="button" className="btn btn-primary btn-block" onClick={() => void alarm.enable()}>
          Turn on alert sound
        </button>
      )}
      <section className="panel flex flex-col gap-4 p-6">
      {state === "none" && (
        <>
          <h1 className="m-0 text-[1.8rem] font-semibold text-ink">Nothing needed right now</h1>
          <p className="m-0 text-ink-soft">You will see something here only if {ask?.name ?? "Aunty"} needs you.</p>
        </>
      )}
      {state === "asked" && (
        <>
          <h1 className="m-0 text-[2.2rem] font-semibold text-alert">{ask!.name} needs help</h1>
          <p className="m-0 text-[1.2rem] text-ink">Can you go over now?</p>
          <button type="button" className="btn btn-alert btn-lg btn-block min-h-20 text-[1.4rem]!" onClick={() => void reply("accept")}>
            Yes, I&apos;m going
          </button>
          <button type="button" className="btn btn-ghost btn-lg btn-block" onClick={() => void reply("decline")}>
            I can&apos;t
          </button>
        </>
      )}
      {state === "going" && (
        <>
          <h1 className="m-0 text-[1.8rem] font-semibold text-ink">Thank you. {ask!.name} knows you are coming.</h1>
          <button type="button" className="btn btn-primary btn-lg btn-block min-h-20 text-[1.4rem]!" onClick={() => void reply("arrived")}>
            I&apos;ve reached
          </button>
        </>
      )}
      {state === "none" ? (
        <a href="tel:112" className="text-ink-faint">
          Emergency: call 112
        </a>
      ) : (
        <WhereToGo address={ask!.address} />
      )}
      </section>
    </main>
  );
}
