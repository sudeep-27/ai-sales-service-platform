"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export type AsyncStatus = "loading" | "success" | "error";

export interface AsyncResult<T> {
  status: AsyncStatus;
  /** Latest successful data; kept while reloading so the UI does not flash. */
  data: T | undefined;
  error: Error | null;
  reload: () => void;
}

interface Settled<T> {
  key: string;
  data: T | undefined;
  error: Error | null;
}

/** Anything that can announce data changes (e.g. a repository after a mutation). */
export interface ChangeSource {
  subscribe(listener: () => void): () => void;
}

/**
 * Run an async loader whenever `deps` change (they must be JSON-serialisable),
 * when `reload()` is called, or when `source` announces a change. Stale responses are ignored.
 */
export function useAsync<T>(
  load: () => Promise<T>,
  deps: readonly unknown[],
  source?: ChangeSource,
): AsyncResult<T> {
  const [version, setVersion] = useState(0);
  const key = `${JSON.stringify(deps)}#${version}`;
  const [settled, setSettled] = useState<Settled<T>>({ key: "", data: undefined, error: null });
  const loadRef = useRef(load);

  useEffect(() => {
    loadRef.current = load;
  });

  useEffect(() => {
    let cancelled = false;
    loadRef.current().then(
      (data) => {
        if (!cancelled) setSettled({ key, data, error: null });
      },
      (error: unknown) => {
        if (!cancelled) {
          setSettled((prev) => ({
            key,
            data: prev.data,
            error: error instanceof Error ? error : new Error(String(error)),
          }));
        }
      },
    );
    return () => {
      cancelled = true;
    };
  }, [key]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  useEffect(() => (source ? source.subscribe(reload) : undefined), [source, reload]);

  const status: AsyncStatus = settled.key !== key ? "loading" : settled.error ? "error" : "success";
  return { status, data: settled.data, error: status === "error" ? settled.error : null, reload };
}
