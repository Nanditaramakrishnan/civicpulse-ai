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
  const { user, enterAsCitizen, switchToOfficial } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState<"citizen" | "official" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const slow = useSlowHint(busy !== null);

  async function enter(side: "citizen" | "official") {
    setBusy(side);
    setError(null);
    try {
      if (side === "citizen") {
        await enterAsCitizen();
        navigate("/demo/answer");
      } else {
        if (user?.role !== "government") await switchToOfficial();
        navigate("/overview");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Sign-in failed");
    } finally {
      setBusy(null);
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
      </section>

      {DEMO ? (
        <section className="entry" aria-label="Try the demo">
          <div className="entry-cards">
            <article className="card entry-card citizen">
              <span className="side-label">Citizen portal</span>
              <h2>Citizen: answer a government survey</h2>
              <p>Get a temporary resident account (no email or password) and share your view on an open proposal.</p>
              <button type="button" className="button primary" onClick={() => enter("citizen")} disabled={busy !== null}>
                {busy === "citizen" ? "One moment…" : "Enter as a citizen"}
              </button>
            </article>
            <article className="card entry-card official">
              <span className="side-label">Official dashboard</span>
              <h2>Official: review responses, run the AI report and decide</h2>
              <p>See every response, generate the AI analysis and record the final decision.</p>
              <button type="button" className="button primary" onClick={() => enter("official")} disabled={busy !== null}>
                {busy === "official" ? "One moment…" : "Enter as an official"}
              </button>
            </article>
          </div>
          <p className="hint">Tip: try the citizen side first, then switch to see your answer arrive.</p>
          {slow && <p className="hint" role="status">{WAKING_UP}</p>}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <Link className="button" to="/evaluation">
            See how the AI is tested
          </Link>
        </section>
      ) : (
        <div className="actions">
          <Link className="button" to="/evaluation">
            See how the AI is tested
          </Link>
        </div>
      )}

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
