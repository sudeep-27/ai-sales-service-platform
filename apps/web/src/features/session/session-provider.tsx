"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { fetchMe, logout as apiLogout } from "@/lib/api/auth";
import { ApiError } from "@/lib/api/errors";

import { toSessionUser, type SessionUser } from "./roles";

export type SessionState =
  | { status: "loading" }
  | { status: "authenticated"; user: SessionUser }
  | { status: "anonymous"; reason: "no_session" | "signed_out" }
  | { status: "error"; error: ApiError };

interface SessionContextValue {
  state: SessionState;
  /** Re-read the session from the server (after login, or to recover from an error). */
  refresh: () => Promise<void>;
  signOut: () => Promise<void>;
}

const SessionContext = createContext<SessionContextValue | null>(null);

/**
 * Holds the signed-in user as reported by `/api/v1/auth/me`. The session itself is an
 * httpOnly cookie the browser script never sees (docs/DECISIONS.md ADR-020).
 */
/** Ask the server who is signed in. Never throws: every outcome is a session state. */
async function readSession(): Promise<SessionState> {
  try {
    const me = await fetchMe();
    return { status: "authenticated", user: toSessionUser(me) };
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      return { status: "anonymous", reason: "no_session" };
    }
    return {
      status: "error",
      error:
        error instanceof ApiError
          ? error
          : new ApiError({
              type: "about:blank",
              title: "Unexpected error",
              status: 0,
              code: "UNKNOWN",
              detail: String(error),
              errors: [],
              request_id: null,
            }),
    };
  }
}

/**
 * Holds the signed-in user as reported by `/api/v1/auth/me`. The session itself is an
 * httpOnly cookie the browser script never sees (docs/DECISIONS.md ADR-020).
 */
export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<SessionState>({ status: "loading" });

  useEffect(() => {
    // Initial load: state is set in the promise callback, never synchronously in the effect.
    let cancelled = false;
    readSession().then((next) => {
      if (!cancelled) setState(next);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const refresh = useCallback(async () => {
    setState(await readSession());
  }, []);

  const signOut = useCallback(async () => {
    try {
      await apiLogout();
    } finally {
      // Even if the request failed, forget the user locally; the server session expires.
      setState({ status: "anonymous", reason: "signed_out" });
    }
  }, []);

  const value = useMemo(() => ({ state, refresh, signOut }), [state, refresh, signOut]);
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSessionState(): SessionContextValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSessionState must be used inside <SessionProvider>");
  return value;
}

/**
 * The signed-in user. Only valid inside <RequireSession>, which renders its children only
 * once the user is known.
 */
export function useSession(): { user: SessionUser; signOut: () => Promise<void> } {
  const { state, signOut } = useSessionState();
  if (state.status !== "authenticated") {
    throw new Error("useSession must be used inside <RequireSession>");
  }
  return { user: state.user, signOut };
}
