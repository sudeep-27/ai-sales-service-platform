"use client";

import { useMemo, useSyncExternalStore } from "react";

/**
 * A shared clock that ticks once a minute. Components read time through this hook
 * instead of calling `new Date()` during render, which keeps rendering pure.
 */
const TICK_MS = 60_000;
let current = Date.now();
let timer: ReturnType<typeof setInterval> | undefined;
const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  if (listeners.size === 0) {
    current = Date.now();
    timer = setInterval(() => {
      current = Date.now();
      listeners.forEach((l) => l());
    }, TICK_MS);
  }
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0 && timer !== undefined) {
      clearInterval(timer);
      timer = undefined;
    }
  };
}

const getSnapshot = () => current;

export function useNow(): Date {
  const timestamp = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
  return useMemo(() => new Date(timestamp), [timestamp]);
}
