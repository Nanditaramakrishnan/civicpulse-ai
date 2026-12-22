import { useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "../auth";
import { DEMO } from "../config";
import { useSlowHint, WAKING_UP } from "../useSlowHint";

export default function Login() {
  const { signIn, signOut } = useAuth();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/overview";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const slow = useSlowHint(busy);
  const demo = DEMO;

  async function submit(emailValue: string, passwordValue: string) {
    setBusy(true);
    setError(null);
    try {
      const me = await signIn(emailValue, passwordValue);
      if (me.role !== "government") {
        signOut();
        setError("This site is for officials. Citizens respond to surveys through the API for now.");
        return;
      }
      navigate(from, { replace: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void submit(email, password);
  }

  return (
    <section className="page narrow">
      <h1>Sign in</h1>
      {demo && (
        <div className="callout">
          <p>Just looking around? Use the read-only demo account.</p>
          <button type="button" className="button primary" disabled={busy} onClick={() => void submit(demo.email, demo.password)}>
            Sign in as the demo official
          </button>
        </div>
      )}
      <form className="form" onSubmit={onSubmit}>
        <label>
          Email
          <input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>
          Password
          <input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <button type="submit" className="button" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
      {slow && <p className="hint" role="status">{WAKING_UP}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
