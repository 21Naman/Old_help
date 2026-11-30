"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";

export interface TabletReminder {
  id: string;
  msg_id: string | null;
  text: string;
  when: string;
  state: "due" | "upcoming" | "done";
}

export interface TabletHomeData {
  name: string;
  date: string;
  status: { tone: "ok" | "warn" | "alert"; line: string };
  woke_at: string | null;
  steps?: { count: number | null; goal: number };
  reminders: TabletReminder[];
  notes: { id: string; from: string; body: string; at: string }[];
  setup: {
    language: string;
    city: string | null;
    wake_window: [string, string] | null;
    fall_neighbour: string | null;
    contacts: { id: string; name: string; relation: string; role: string; city?: string | null }[];
  };
}

/** Her home screen, re-read every few seconds. On an error the last real data stays up. */
export function useTabletHome(enabled: boolean) {
  const [data, setData] = useState<TabletHomeData | null>(null);
  const reload = useCallback(
    () =>
      api<TabletHomeData>("/suraksha/parent/home")
        .then(setData)
        .catch(() => undefined),
    [],
  );
  useEffect(() => {
    if (!enabled) return;
    void reload();
    const timer = window.setInterval(() => void reload(), 4000);
    return () => window.clearInterval(timer);
  }, [enabled, reload]);
  return { data, reload };
}
