import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { API_URL } from "../api/client";
import { useAuth } from "../auth";
import { DEMO, REPO_URL } from "../config";
import { useSlowHint, WAKING_UP } from "../useSlowHint";

const STEPS = [
  {
    title: "Exact numbers from the database",
    body: "Response counts and daily participation come straight from PostgreSQL. No AI is involved, so they are always exact.",
  },
  {
    title: "AI labels, counted in code",
    body: "The model must return JSON that matches a strict schema: a sentiment and up to three topics for every response. Totals are counted from those labels, never copied from the model's own summary.",
  },
  {
    title: "Measured against human labels",
    body: "60 hand-labeled responses, including a held-out survey kept out of prompt design. Accuracy, Cohen's kappa, topic F1 and run-to-run consistency for every prompt version.",
  },
];

export default function Home() {
  const { user, signIn } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const slow = useSlowHint(busy);

  async function tryDemo() {
    if (!DEMO) return;
    setBusy(true);
    setError(null);
    try {
      await signIn(DEMO.email, DEMO.password);
      navigate("/overview");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="home">
      <section className="hero">
        <p className="eyebrow">Civic feedback · LLM analysis · evaluation</p>
        <h1>Turn citizen feedback into a report officials can check</h1>
        <p className="lead">
          Residents comment on a government proposal. An LLM labels every comment and drafts an advisory decision
          report, and the project measures how far that report can be trusted.
        </p>

        <div className="actions">
          {user?.role === "government" ? (
            <Link className="button primary" to="/overview">
              Open the dashboard
            </Link>
          ) : DEMO ? (
            <button type="button" className="button primary" onClick={tryDemo} disabled={busy}>
              {busy ? "Signing in…" : "Try the demo as an official"}
            </button>
          ) : null}
          <Link className="button" to="/evaluation">
            How the AI is evaluated
          </Link>
        </div>
        {DEMO && !user && <p className="hint">Read-only demo account. No sign-up needed.</p>}
        {slow && <p className="hint" role="status">{WAKING_UP}</p>}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </section>

      <section className="steps" aria-label="How it works">
        {STEPS.map((step, i) => (
          <article key={step.title} className="card">
            <span className="step-number">{i + 1}</span>
            <h2>{step.title}</h2>
            <p>{step.body}</p>
          </article>
        ))}
      </section>

      <section className="stack">
        <h2>Under the hood</h2>
        <ul className="tags">
          {["FastAPI", "PostgreSQL", "SQLAlchemy", "Alembic", "JWT auth", "Gemini", "Structured LLM output", "pytest", "React", "TypeScript"].map(
            (t) => (
              <li key={t}>{t}</li>
            ),
          )}
        </ul>
        <p className="muted">
          The full API is documented and testable in its <a href={`${API_URL}/docs`}>interactive docs</a>. Source, design decisions and evaluation
          results are on <a href={REPO_URL}>GitHub</a>.
        </p>
      </section>
    </div>
  );
}
