import { useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "../auth";
import { DEMO, REPO_URL } from "../config";
import { getMyAnswer } from "../demo";

type Side = "citizen" | "official";

export default function Layout() {
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const onHome = useLocation().pathname === "/";
  // The home page offers both sides equally, so it stays neutral.
  const side: Side | null = onHome ? null : user?.role === "government" ? "official" : user ? "citizen" : null;

  return (
    <div className="shell" data-side={side ?? undefined}>
      <header className="topbar">
        <div className="topbar-inner">
          <Link to="/" className="brand" aria-label="CivicPulse home">
            <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden="true">
              <rect width="32" height="32" rx="7" fill="currentColor" />
              <path d="M6 17h5l3-7 4 13 3-6h5" fill="none" stroke="var(--bg)" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            CivicPulse
          </Link>
          <nav className="nav">
            {user?.role === "government" && <NavLink to="/overview">Overview</NavLink>}
            {user?.is_guest && <NavLink to="/demo/answer">Your survey</NavLink>}
            <NavLink to="/evaluation">Evaluation</NavLink>
            <a href={REPO_URL} target="_blank" rel="noreferrer">
              GitHub
            </a>
            {user ? (
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  signOut();
                  navigate("/");
                }}
              >
                Sign out
              </button>
            ) : (
              <NavLink to="/login">Sign in</NavLink>
            )}
          </nav>
        </div>
      </header>
      {side && <SideBand side={side} demo={Boolean(user?.is_guest || user?.is_demo)} />}
      <main className="content">
        <Outlet />
      </main>
      <footer className="footer">All survey data in the demo is invented.</footer>
    </div>
  );
}

const SIDES = {
  citizen: { label: "Citizen portal", text: "You're a resident answering a government survey.", switchTo: "Switch to the official view →" },
  official: { label: "Official dashboard", text: "Review responses, run the AI report and record decisions.", switchTo: "Switch to the citizen view →" },
};

/** The coloured band under the top bar that says which side of the demo the visitor is on. */
function SideBand({ side, demo }: { side: Side; demo: boolean }) {
  const { switchToOfficial, enterAsCitizen } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { label, text, switchTo } = SIDES[side];

  async function switchSide() {
    setBusy(true);
    setError(null);
    try {
      if (side === "citizen") {
        await switchToOfficial();
        const mine = getMyAnswer();
        navigate(mine ? `/surveys/${mine.surveyId}` : "/overview");
      } else {
        await enterAsCitizen();
        navigate("/demo/answer");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't switch sides.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="side-band" role="region" aria-label={label}>
      <div className="side-band-inner">
        <span className="side-label">{label}</span>
        <span className="side-text">
          {text}
          {demo && <span className="muted"> Demo account.</span>}
        </span>
        {demo && DEMO && (
          <button type="button" className="side-switch" onClick={switchSide} disabled={busy}>
            {busy ? "Switching…" : switchTo}
          </button>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}
