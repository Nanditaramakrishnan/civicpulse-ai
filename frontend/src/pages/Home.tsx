import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { API_URL } from "../api/client";
import { useAuth } from "../auth";
import { DEMO, REPO_URL } from "../config";
import { productionHeldoutAccuracy } from "../evaluation";
import { useSlowHint, WAKING_UP } from "../useSlowHint";

const accuracy = productionHeldoutAccuracy();

const HOW_IT_WORKS = [
  "Counts come straight from the database, never from AI.",
  "AI tags each comment by sentiment and topic.",
  accuracy === null
    ? "The AI is checked against comments labeled by hand."
    : `Checked against hand-labeled comments: ${Math.round(accuracy * 100)}% accurate on unseen data.`,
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
        <h1>From citizen feedback to decisions officials can trust</h1>
        <p className="lead">Residents comment on a proposal. AI summarizes it. Officials decide.</p>
      </section>

      {DEMO && (
        <section className="entry" aria-label="Try the demo">
          <div className="entry-cards">
            <article className="card entry-card citizen">
              <span className="side-label">Citizen portal</span>
              <p>Share your view on a proposal.</p>
              <button type="button" className="button primary" onClick={() => enter("citizen")} disabled={busy !== null}>
                {busy === "citizen" ? "One moment…" : "Enter as a citizen"}
              </button>
            </article>
            <article className="card entry-card official">
              <span className="side-label">Official dashboard</span>
              <p>Review responses, run the AI report, decide.</p>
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
        </section>
      )}

      <section className="how" aria-labelledby="how-heading">
        <h2 id="how-heading">How it works</h2>
        <ul>
          {HOW_IT_WORKS.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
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
