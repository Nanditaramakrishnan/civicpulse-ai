import { useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { api, type AnalysisRead, type Sentiment, type Topic } from "../api/client";
import { useAuth } from "../auth";
import AnalysisPanel from "../components/AnalysisPanel";
import { FreshnessBadge, SignalPill, StatusBadge } from "../components/badges";
import { DailyChart, SentimentLegend, SentimentStack } from "../components/charts";
import DecisionPanel from "../components/DecisionPanel";
import { getMyAnswer, ownFirst } from "../demo";
import {
  formatDate,
  isSentiment,
  isTopic,
  plural,
  SENTIMENT_LABEL,
  sentimentLabel,
  signalLabel,
  topicLabel,
} from "../labels";
import { useLoad } from "../useLoad";
import { useSlowHint, WAKING_UP } from "../useSlowHint";

type Labels = AnalysisRead["report"]["response_labels"];

export default function SurveyDetail() {
  const id = Number(useParams().id);
  const [params, setParams] = useSearchParams();
  const topicParam = params.get("topic");
  const sentimentParam = params.get("sentiment");
  const topic = isTopic(topicParam) ? topicParam : null;
  const sentiment = isSentiment(sentimentParam) ? sentimentParam : null;
  const responsesRef = useRef<HTMLElement>(null);
  const { user, switchToCitizen } = useAuth();
  const navigate = useNavigate();
  const [version, setVersion] = useState(0); // bumped to reload after a new report
  const mine = getMyAnswer();
  const ownId = mine?.surveyId === id ? mine.responseId : null;

  const page = useLoad(() => Promise.all([api.survey(id), api.surveyAnalytics(id), api.latestAnalysis(id)]), [id, version]);
  const analysed = page.data?.[2] != null;
  const responses = useLoad(
    () => (page.data ? api.responses(id, analysed ? { topic: topic ?? undefined, sentiment: sentiment ?? undefined } : {}) : Promise.resolve([])),
    [id, topic, sentiment, page.data],
  );
  const slow = useSlowHint(page.loading);

  const labelById = useMemo(() => {
    const map = new Map<number, Labels[number]>();
    for (const label of page.data?.[2]?.report.response_labels ?? []) map.set(label.response_id, label);
    return map;
  }, [page.data]);

  function setFilter(next: { topic?: Topic | null; sentiment?: Sentiment | null }) {
    const updated = new URLSearchParams(params);
    for (const [key, value] of Object.entries(next)) {
      if (value) updated.set(key, value);
      else updated.delete(key);
    }
    setParams(updated, { replace: true });
    responsesRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  if (page.error) return <p className="error" role="alert">{page.error}</p>;
  if (!page.data) return <p className="muted">{slow ? WAKING_UP : "Loading…"}</p>;

  const [survey, analytics, analysis] = page.data;
  const { participation, freshness, ai } = analytics;
  const isOwner = user?.id === survey.created_by;
  const ownInReport = ownId !== null && labelById.has(ownId);
  const decisionPanel = survey.status !== "draft" && <DecisionPanel surveyId={id} canDecide={isOwner} />;

  return (
    <article className="page survey">
      <Link to="/overview" className="back">
        ← Overview
      </Link>
      <header className="page-head">
        <div className="title-row">
          <h1>{survey.title}</h1>
          <StatusBadge status={survey.status} />
        </div>
        <p className="description">{survey.description}</p>
        {survey.policy_context && <p className="muted small">{survey.policy_context}</p>}
      </header>

      {ownId !== null && user?.role === "government" && (
        <div className="demo-step" role="status">
          {freshness?.is_current && ownInReport ? (
            <>
              <p className="eyebrow">Demo · step 3 of 3</p>
              <p>
                <strong>The new AI report includes your response.</strong> {isOwner && "Last step: record a decision below the AI's signal."}
              </p>
            </>
          ) : (
            <>
              <p className="eyebrow">Demo · step 2 of 3</p>
              <p>
                <strong>Your response arrived.</strong> It's counted in Participation below
                {freshness && !freshness.is_current ? ", and the AI report is now marked Outdated" : ""}. It's highlighted as "Your
                response" in the list. {isOwner && "Next: generate a new AI report, then record a decision."}
              </p>
            </>
          )}
          <button type="button" className="link-button" onClick={() => switchToCitizen().finally(() => navigate("/demo/answer"))}>
            Back to the citizen view
          </button>
        </div>
      )}

      {freshness && (
        <div className={`freshness ${freshness.is_current ? "" : "stale"}`} role={freshness.is_current ? undefined : "status"}>
          <FreshnessBadge current={freshness.is_current} />
          <span>
            AI report from {formatDate(freshness.analysed_at)} covering {plural(freshness.analysed_responses, "response")}
            {!freshness.is_current && (
              <>
                {". "}
                {freshness.new_since > 0 && `${plural(freshness.new_since, "new response")} since then`}
                {freshness.new_since > 0 && freshness.removed_since > 0 && ", "}
                {freshness.removed_since > 0 && `${freshness.removed_since} withdrawn`}
                {freshness.new_since === 0 && freshness.removed_since === 0 && "Responses were edited since then"}
                {". The AI numbers below describe the responses as they were."}
              </>
            )}
            <span className="muted"> · {freshness.model}, prompt {freshness.prompt_version}</span>
          </span>
        </div>
      )}

      <div className="grid-2">
        <section className="card">
          <h2>Participation</h2>
          <p className="big-number">
            {participation.responses} <span className="muted">responses</span>
          </p>
          <DailyChart days={participation.per_day} />
        </section>

        <section className="card">
          <h2>Sentiment</h2>
          {ai ? (
            <>
              <p className="big-number">
                {sentimentLabel(ai.overall_sentiment)} <span className="muted">overall</span>
              </p>
              <SentimentStack
                counts={Object.fromEntries(Object.entries(ai.sentiment).map(([k, v]) => [k, v.count]))}
                label={`Sentiment of ${ai.labeled_responses} analysed responses`}
              />
              <SentimentLegend
                counts={Object.fromEntries(Object.entries(ai.sentiment).map(([k, v]) => [k, v.count]))}
                active={sentiment}
                onSelect={(s) => setFilter({ sentiment: s })}
              />
              <p className="muted small">Select a sentiment to read those responses.</p>
            </>
          ) : (
            <p className="muted">This survey hasn't been analysed yet.</p>
          )}
        </section>
      </div>

      {isOwner && survey.status !== "draft" && (
        <AnalysisPanel surveyId={id} current={freshness ? freshness.is_current : null} onDone={() => setVersion((v) => v + 1)} />
      )}

      {ai && analysis && (
        <>
          <section className="card signal-card">
            <div className="signal-head">
              <h2>AI decision signal</h2>
              <SignalPill label={signalLabel(ai.decision_signal)} />
              <span className="muted small">Confidence: {ai.confidence}</span>
            </div>
            <p>{analysis.report.decision_rationale}</p>
            <p className="muted">{analysis.report.summary}</p>
            <p className="notice">{ai.advisory_notice}</p>
          </section>

          {decisionPanel}

          <section className="card">
            <h2>Topics</h2>
            <p className="muted small">
              Share of analysed responses that discuss each topic. A response can have up to three topics, so shares don't add up to 100%.
            </p>
            <table className="topic-table">
              <thead>
                <tr>
                  <th scope="col">Topic</th>
                  <th scope="col" className="num">Responses</th>
                  <th scope="col">Sentiment split</th>
                </tr>
              </thead>
              <tbody>
                {ai.topics.map((t) => (
                  <tr key={t.topic} className={topic === t.topic ? "selected" : undefined}>
                    <th scope="row">
                      <button
                        type="button"
                        className="link-button strong"
                        aria-pressed={topic === t.topic}
                        onClick={() => setFilter({ topic: topic === t.topic ? null : (t.topic as Topic) })}
                      >
                        {topicLabel(t.topic)}
                      </button>
                    </th>
                    <td className="num">
                      {t.responses} <span className="muted">· {Math.round(t.percent)}%</span>
                    </td>
                    <td className="split">
                      <SentimentStack counts={t.sentiment} label={`Sentiment of responses about ${topicLabel(t.topic)}`} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <div className="grid-2">
            <section className="card">
              <h2>Key themes</h2>
              <ul className="items">
                {analysis.report.key_themes.map((theme) => (
                  <li key={theme.title}>
                    <h3>{theme.title}</h3>
                    <p>{theme.description}</p>
                    <p className="meta">
                      <span className={`dot sentiment-${theme.sentiment}`} aria-hidden="true" />
                      {SENTIMENT_LABEL[theme.sentiment]} · {topicLabel(theme.topic)} · {plural(theme.supporting_response_ids.length, "response")}
                    </p>
                  </li>
                ))}
              </ul>
            </section>
            <section className="card">
              <h2>Concerns</h2>
              <ul className="items">
                {analysis.report.concerns.map((c) => (
                  <li key={c.concern}>
                    <p>{c.concern}</p>
                    <p className="meta">{plural(c.supporting_response_ids.length, "response")}</p>
                  </li>
                ))}
              </ul>
              {analysis.report.recommendations.length > 0 && (
                <>
                  <h2 className="spaced">Recommendations</h2>
                  <ul className="items">
                    {analysis.report.recommendations.map((r) => (
                      <li key={r.recommendation}>
                        <p>{r.recommendation}</p>
                        <p className="meta">{r.rationale}</p>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </section>
          </div>

          {analysis.report.limitations.length > 0 && (
            <details className="card limitations">
              <summary>Limitations the AI reported</summary>
              <ul>
                {analysis.report.limitations.map((l) => (
                  <li key={l}>{l}</li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}

      {!(ai && analysis) && decisionPanel}

      <section className="responses" ref={responsesRef} aria-labelledby="responses-heading">
        <div className="responses-head">
          <h2 id="responses-heading">Responses</h2>
          {(topic || sentiment) && (
            <div className="filters">
              {topic && (
                <button type="button" className="chip" onClick={() => setFilter({ topic: null })}>
                  {topicLabel(topic)} <span aria-label="Remove filter">×</span>
                </button>
              )}
              {sentiment && (
                <button type="button" className="chip" onClick={() => setFilter({ sentiment: null })}>
                  {SENTIMENT_LABEL[sentiment]} <span aria-label="Remove filter">×</span>
                </button>
              )}
            </div>
          )}
        </div>
        {(topic || sentiment) && (
          <p className="muted small">Filtered by the AI report's labels. Responses submitted after the report aren't included.</p>
        )}
        <p className="muted small">Responses are shown without their authors' identities.</p>
        {responses.error && <p className="error" role="alert">{responses.error}</p>}
        {responses.loading && !responses.data && <p className="muted">Loading…</p>}
        {responses.data && (
          <>
            <p className="count">{plural(responses.data.length, "response")}</p>
            <ol className="response-list">
              {ownFirst(responses.data, ownId).map((r) => {
                const label = labelById.get(r.id);
                const own = r.id === ownId;
                return (
                  <li key={r.id} className={own ? "own" : undefined}>
                    {(own || r.from_visitor) && <span className={`tag ${own ? "tag-own" : ""}`}>{own ? "Your response" : "Visitor response"}</span>}
                    <p>{r.response_text}</p>
                    <p className="meta">
                      {formatDate(r.submitted_at)}
                      {label ? (
                        <>
                          {" · "}
                          <span className={`dot sentiment-${label.sentiment}`} aria-hidden="true" />
                          {SENTIMENT_LABEL[label.sentiment]} · {label.topics.map(topicLabel).join(", ")}
                        </>
                      ) : (
                        analysed && " · Not in the AI report yet"
                      )}
                    </p>
                  </li>
                );
              })}
            </ol>
          </>
        )}
      </section>
    </article>
  );
}
