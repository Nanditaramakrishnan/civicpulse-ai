import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { API_URL } from "../api/client";
import { useAuth } from "../auth";
import { DEMO, REPO_URL } from "../config";
import { productionHeldoutAccuracy } from "../evaluation";
import { useSlowHint, WAKING_UP } from "../useSlowHint";

const accuracy = productionHeldoutAccuracy();

const STEPS = [
  {
    title: "Accurate counts",
    body: "Response totals and participation trends come straight from the database, never from AI.",
  },
  {
    title: "Every comment classified",
    body: "AI tags each comment by sentiment and topic. Totals are calculated from those tags, so every number traces back to real responses.",
  },
  {
    title: "Tested against human review",
    body:
      "The AI was checked against 60 comments labeled by hand, including a survey kept aside for a fair test." +
      (accuracy === null ? "" : ` Accuracy on unseen data: ${Math.round(accuracy * 100)}%.`),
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
        <p className="eyebrow">Public feedback · AI analysis · Evaluation</p>
        <h1>From citizen feedback to decisions officials can trust</h1>
        <p className="lead">
          Residents comment on a government proposal. CivicPulse summarizes what they said, highlights their main concerns, and
          measures how accurate its AI really is.
        </p>

        <div className="actions">
          {user?.role === "government" ? (
            <Link className="button primary" to="/overview">
              Open the dashboard
            </Link>
          ) : DEMO ? (
            <button type="button" className="button primary" onClick={tryDemo} disabled={busy}>
              {busy ? "Signing in…" : "Try the live demo"}
            </button>
          ) : null}
          <Link className="button" to="/evaluation">
            See how the AI is tested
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
      <p className="notice home-advisory">AI recommendations are advisory. Officials make the final decision.</p>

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
