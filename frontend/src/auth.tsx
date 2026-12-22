import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { api, clearToken, getToken, logIn, LOGGED_OUT_EVENT, type UserRead } from "./api/client";

interface AuthState {
  user: UserRead | null;
  /** True while a stored token is being checked on first load. */
  checking: boolean;
  signIn: (email: string, password: string) => Promise<UserRead>;
  signOut: () => void;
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
    setUser(null);
  }, []);

  const value = useMemo(() => ({ user, checking, signIn, signOut }), [user, checking, signIn, signOut]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth must be used inside <AuthProvider>");
  return auth;
}

/** Officials' pages. Citizens and visitors are sent to the sign-in page. */
export function RequireOfficial({ children }: { children: ReactNode }) {
  const { user, checking } = useAuth();
  const location = useLocation();
  if (checking) return <p className="muted center">Loading…</p>;
  if (!user || user.role !== "government") {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return children;
}
