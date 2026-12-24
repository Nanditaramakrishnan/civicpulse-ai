import { useState, type FormEvent } from "react";

import { api, type DecisionOutcome } from "../api/client";
import { formatDate, OUTCOME_DONE, OUTCOME_LABEL, OUTCOMES } from "../labels";
import { useLoad } from "../useLoad";

const MAX_REASON = 500;

/** The latest decision on a survey, and the owner's form to record one. */
export default function DecisionPanel({ surveyId, canDecide }: { surveyId: number; canDecide: boolean }) {
  const [version, setVersion] = useState(0);
  const decisions = useLoad(() => api.decisions(surveyId), [surveyId, version]);
  const [outcome, setOutcome] = useState<DecisionOutcome | null>(null);
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const latest = decisions.data?.[0];

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!outcome) return;
    setSaving(true);
    setError(null);
    try {
      await api.decide(surveyId, outcome, reason.trim());
      setOutcome(null);
      setReason("");
      setVersion((v) => v + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The decision wasn't saved.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="card action-card" aria-labelledby="decision-heading">
      <h2 id="decision-heading">Decision</h2>
      {latest ? (
        <div className="decision">
          <p className="decision-outcome">
            <strong>{OUTCOME_DONE[latest.outcome]}</strong>
            <span className="muted small"> · {formatDate(latest.decided_at)}</span>
          </p>
          <p>{latest.reason}</p>
          <p className="muted small">
            {latest.report_was_current === null
              ? "Decided without an AI report."
              : latest.report_was_current
                ? "Based on an up-to-date AI report."
                : "Based on an AI report that was already outdated."}
            {decisions.data!.length > 1 && ` ${decisions.data!.length - 1} earlier decision${decisions.data!.length > 2 ? "s" : ""} kept.`}
          </p>
        </div>
      ) : (
        !decisions.loading && <p className="muted small">No decision recorded yet. The AI's signal is advisory; the decision is yours.</p>
      )}

      {canDecide && (
        <form className="form decision-form" onSubmit={submit}>
          <fieldset className="choices">
            <legend>{latest ? "Record a new decision" : "Your decision"}</legend>
            {OUTCOMES.map((o) => (
              <label key={o} className="choice">
                <input type="radio" name="outcome" value={o} checked={outcome === o} onChange={() => setOutcome(o)} />
                {OUTCOME_LABEL[o]}
              </label>
            ))}
          </fieldset>
          <label>
            Reason
            <textarea
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              maxLength={MAX_REASON}
              rows={3}
              required
              placeholder="A sentence or two on why."
            />
            <span className="muted small char-count">
              {reason.length} / {MAX_REASON}
            </span>
          </label>
          <div>
            <button type="submit" className="button primary" disabled={saving || !outcome || !reason.trim()}>
              {saving ? "Saving…" : "Record decision"}
            </button>
          </div>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
        </form>
      )}
    </section>
  );
}
