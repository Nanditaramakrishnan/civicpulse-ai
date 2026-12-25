import { useState } from "react";

import { api, ApiError } from "../api/client";
import { timeUntil } from "../demo";
import { useLoad } from "../useLoad";

/** The survey owner's "Generate AI report" button, with today's remaining analyses. */
export default function AnalysisPanel({
  surveyId,
  current,
  onDone,
}: {
  surveyId: number;
  /** Whether the latest report still matches the responses (null: never analysed). */
  current: boolean | null;
  onDone: () => void;
}) {
  const [running, setRunning] = useState(false);
  const [message, setMessage] = useState<{ text: string; error?: boolean } | null>(null);
  const [version, setVersion] = useState(0);
  const quota = useLoad(() => api.quota(), [version]);
  const q = quota.data;
  const usedUp = q?.remaining === 0;

  async function run() {
    setRunning(true);
    setMessage(null);
    try {
      const report = await api.runAnalysis(surveyId);
      setMessage({ text: report.reused ? "Nothing changed since the last report, so it was reused (no AI call)." : "New AI report ready." });
      onDone();
    } catch (e) {
      if (e instanceof ApiError && e.status === 429 && e.resetsAt) {
        setMessage({ text: `Today's AI analyses are used up. The latest report is shown below; the limit resets ${timeUntil(e.resetsAt)}.` });
      } else {
        setMessage({ text: e instanceof Error ? e.message : "The analysis failed.", error: true });
      }
    } finally {
      setRunning(false);
      setVersion((v) => v + 1);
    }
  }

  return (
    <section className="card action-card" aria-labelledby="analysis-heading">
      <div className="action-head">
        <h2 id="analysis-heading">Generate AI report</h2>
        {q && q.limit !== null && (
          <span className="muted small">
            {q.remaining} of {q.limit} AI analyses left today
          </span>
        )}
      </div>
      {usedUp && q ? (
        <p className="notice">
          Today's {q.limit} AI analyses are used up, so the latest report is shown below. The limit resets {timeUntil(q.resets_at)} (midnight UTC).
        </p>
      ) : (
        <>
          <p className="muted small">
            {current === false
              ? "Responses changed since the last report. Generate a new one to include them."
              : current === null
                ? "This survey hasn't been analysed yet."
                : "The report is up to date. Generating again reuses it without an AI call."}
          </p>
          <button type="button" className="button primary" onClick={run} disabled={running}>
            {running ? "Analysing… (1–2 minutes)" : "Generate AI report"}
          </button>
        </>
      )}
      {message && (
        <p className={message.error ? "error" : "hint"} role={message.error ? "alert" : "status"}>
          {message.text}
        </p>
      )}
    </section>
  );
}
