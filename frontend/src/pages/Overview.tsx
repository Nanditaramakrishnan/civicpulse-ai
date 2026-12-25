import { Link } from "react-router-dom";

import { api } from "../api/client";
import { FreshnessBadge, SignalPill, StatusBadge } from "../components/badges";
import { formatDate, OUTCOME_DONE, sentimentLabel, signalLabel } from "../labels";
import { useLoad } from "../useLoad";
import { useSlowHint, WAKING_UP } from "../useSlowHint";

export default function Overview() {
  const { data, error, loading } = useLoad(() => api.overview(), []);
  const slow = useSlowHint(loading);

  if (error) return <p className="error" role="alert">{error}</p>;
  if (!data) return <p className="muted">{slow ? WAKING_UP : "Loading…"}</p>;

  const surveys = Object.values(data.surveys_by_status).reduce((a, b) => a + b, 0);
  const stats = [
    { label: "Surveys", value: surveys, note: `${data.surveys_by_status.open ?? 0} open · ${data.surveys_by_status.closed ?? 0} closed` },
    { label: "Responses", value: data.total_responses, note: "all surveys" },
    { label: "Last 7 days", value: data.responses_last_7_days, note: "new responses" },
    { label: "Last 30 days", value: data.responses_last_30_days, note: "new responses" },
  ];

  return (
    <section className="page">
      <header className="page-head">
        <h1>Overview</h1>
        <p className="muted">Every survey at a glance. Counts come from the database; sentiment and signals from the latest AI report.</p>
      </header>

      <div className="stats">
        {stats.map((s) => (
          <div key={s.label} className="stat">
            <span className="stat-label">{s.label}</span>
            <span className="stat-value">{s.value}</span>
            <span className="stat-note">{s.note}</span>
          </div>
        ))}
      </div>

      <div className="table-wrap">
        <table className="survey-table">
          <thead>
            <tr>
              <th scope="col">Survey</th>
              <th scope="col">Status</th>
              <th scope="col" className="num">Responses</th>
              <th scope="col">Last response</th>
              <th scope="col">Overall sentiment</th>
              <th scope="col">AI signal</th>
              <th scope="col">Decision</th>
              <th scope="col">Report</th>
            </tr>
          </thead>
          <tbody>
            {data.surveys.map((s) => (
              <tr key={s.survey_id}>
                <th scope="row">
                  <Link to={`/surveys/${s.survey_id}`}>{s.title}</Link>
                </th>
                <td data-label="Status">
                  <StatusBadge status={s.status} />
                </td>
                <td data-label="Responses" className="num">
                  {s.responses}
                </td>
                <td data-label="Last response">{formatDate(s.last_response_at)}</td>
                <td data-label="Sentiment">
                  {s.overall_sentiment ? sentimentLabel(s.overall_sentiment) : "—"}
                </td>
                <td data-label="AI signal">
                  {s.decision_signal ? <SignalPill label={signalLabel(s.decision_signal)} /> : "—"}
                </td>
                <td data-label="Decision">
                  {s.decision ? (
                    <span className="decision-cell">
                      {OUTCOME_DONE[s.decision]}
                      <span className="muted small">{formatDate(s.decided_at)}</span>
                    </span>
                  ) : s.status === "draft" ? (
                    "—"
                  ) : (
                    <span className="muted">Pending</span>
                  )}
                </td>
                <td data-label="Report">
                  <FreshnessBadge current={s.analysis_is_current} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.surveys.length === 0 && <p className="muted">No surveys yet.</p>}
      <p className="notice">{data.advisory_notice}</p>
    </section>
  );
}
