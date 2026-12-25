import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { api, clearToken, getToken, logIn, LOGGED_OUT_EVENT, setToken, startGuest, type UserRead } from "./api/client";
import { DEMO } from "./config";
import { forgetDemo, getGuestToken, saveGuestToken } from "./demo";

interface AuthState {
  user: UserRead | null;
  /** True while a stored token is being checked on first load. */
  checking: boolean;
  signIn: (email: string, password: string) => Promise<UserRead>;
  signOut: () => void;
  /** Demo: become a temporary citizen (no email or password). */
  startAsCitizen: () => Promise<UserRead>;
  /** Demo: switch to the demo official, keeping the citizen sign-in to come back to. */
  switchToOfficial: () => Promise<UserRead>;
  /** Demo: back to the saved citizen; null if that sign-in has expired. */
  switchToCitizen: () => Promise<UserRead | null>;
  /** Demo: the citizen side, reusing this visitor's citizen sign-in if they have one. */
  enterAsCitizen: () => Promise<UserRead>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserRead | null>(null);
  const [checking, setChecking] = useState(() => getToken() !== null);

  useEffect(() => {
    if (!getToken()) return;
    api
      .me()
      .then(setUser)
      .catch(() => clearToken())
      .finally(() => setChecking(false));
  }, []);

  useEffect(() => {
    const onLoggedOut = () => setUser(null);
    window.addEventListener(LOGGED_OUT_EVENT, onLoggedOut);
    return () => window.removeEventListener(LOGGED_OUT_EVENT, onLoggedOut);
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    await logIn(email, password);
    const me = await api.me();
    setUser(me);
    return me;
  }, []);

  const signOut = useCallback(() => {
    clearToken();
    forgetDemo();
    setUser(null);
  }, []);

  const startAsCitizen = useCallback(async () => {
    forgetDemo();
    await startGuest();
    const me = await api.me();
    saveGuestToken(getToken());
    setUser(me);
    return me;
  }, []);

  const switchToOfficial = useCallback(async () => {
    if (!DEMO) throw new Error("The demo isn't set up on this site.");
    if (user?.is_guest) saveGuestToken(getToken());
    return signIn(DEMO.email, DEMO.password);
  }, [user, signIn]);

  const switchToCitizen = useCallback(async () => {
    const guest = getGuestToken();
    if (!guest) return null;
    setToken(guest);
    try {
      const me = await api.me();
      setUser(me);
      return me;
    } catch {
      saveGuestToken(null); // expired (2 hours) or removed by the daily reset
      return null;
    }
  }, []);

  const enterAsCitizen = useCallback(async () => {
    if (user?.is_guest) return user;
    return (await switchToCitizen()) ?? startAsCitizen();
  }, [user, switchToCitizen, startAsCitizen]);

  const value = useMemo(
    () => ({ user, checking, signIn, signOut, startAsCitizen, switchToOfficial, switchToCitizen, enterAsCitizen }),
    [user, checking, signIn, signOut, startAsCitizen, switchToOfficial, switchToCitizen, enterAsCitizen],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth must be used inside <AuthProvider>");
  return auth;
}

/** Officials' pages. Demo citizens go back to their survey (e.g. right after switching sides); others to sign-in. */
export function RequireOfficial({ children }: { children: ReactNode }) {
  const { user, checking } = useAuth();
  const location = useLocation();
  if (checking) return <p className="muted center">Loading…</p>;
  if (user?.is_guest) return <Navigate to="/demo/answer" replace />;
  if (!user || user.role !== "government") {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return children;
}
