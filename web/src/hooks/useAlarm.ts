"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Makes an emergency hard to miss while the page is open: a repeating tone, vibration, a flashing
 * tab title and (if allowed) a system notification. Browsers need one tap before they play sound.
 */
export function useAlarm(message: string | null) {
  const ctxRef = useRef<AudioContext | null>(null);
  const [ready, setReady] = useState(false);

  const enable = useCallback(async () => {
    const ctx = ctxRef.current ?? new AudioContext();
    ctxRef.current = ctx;
    await ctx.resume().catch(() => undefined);
    setReady(ctx.state === "running");
    if (typeof Notification !== "undefined" && Notification.permission === "default") {
      await Notification.requestPermission().catch(() => undefined);
    }
  }, []);

  useEffect(() => {
    const first = () => void enable();
    window.addEventListener("pointerdown", first, { once: true });
    return () => window.removeEventListener("pointerdown", first);
  }, [enable]);

  useEffect(() => {
    if (!message) return;
    const title = document.title;
    let flip = false;
    const ring = () => {
      flip = !flip;
      document.title = flip ? `⚠️ ${message}` : title;
      navigator.vibrate?.([300, 150, 300]);
      const ctx = ctxRef.current;
      if (!ctx || ctx.state !== "running") return;
      [880, 660, 880].forEach((freq, i) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        const at = ctx.currentTime + i * 0.25;
        osc.frequency.value = freq;
        gain.gain.setValueAtTime(0.25, at);
        gain.gain.exponentialRampToValueAtTime(0.001, at + 0.22);
        osc.connect(gain).connect(ctx.destination);
        osc.start(at);
        osc.stop(at + 0.23);
      });
    };
    ring();
    if (typeof Notification !== "undefined" && Notification.permission === "granted") {
      try {
        new Notification(message);
      } catch {
        /* some phones only allow notifications from a service worker */
      }
    }
    const timer = window.setInterval(ring, 4000);
    return () => {
      window.clearInterval(timer);
      document.title = title;
    };
  }, [message]);

  return { ready, enable };
}
