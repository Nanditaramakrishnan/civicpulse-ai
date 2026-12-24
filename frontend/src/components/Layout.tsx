import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "../auth";
import { REPO_URL } from "../config";

export default function Layout() {
  const { user, signOut } = useAuth();
  const navigate = useNavigate();

  return (
    <div className="shell">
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
              <span className="account">
                {user.is_demo && <span className="badge">Demo official</span>}
                {user.is_guest && <span className="badge">Demo citizen</span>}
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
              </span>
            ) : (
              <NavLink to="/login">Sign in</NavLink>
            )}
          </nav>
        </div>
      </header>
      <main className="content">
        <Outlet />
      </main>
      <footer className="footer">
        All survey data in the demo is invented.
      </footer>
    </div>
  );
}
