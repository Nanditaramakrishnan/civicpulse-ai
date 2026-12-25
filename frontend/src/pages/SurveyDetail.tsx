import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { api, type AnalysisRead, type ResponseRead, type Sentiment, type Topic } from "../api/client";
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
import { heldoutAccuracyFor } from "../evaluation";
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
  const reportRef = useRef<HTMLElement>(null);
  const scrollToReport = useRef(false); // set after generating, so the page scrolls once the new report loads
  const { user } = useAuth();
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

  useEffect(() => {
    if (!scrollToReport.current || !page.data) return;
    scrollToReport.current = false;
    reportRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [page.data]);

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
                <strong>The new AI report includes your response.</strong> {isOwner && "Last step: record a decision below the report."}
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
        </div>
      )}

      <section className="card">
        <h2>Participation</h2>
        <p className="big-number">
          {participation.responses} <span className="muted">responses</span>
        </p>
        <DailyChart days={participation.per_day} />
      </section>

      {isOwner && survey.status !== "draft" && (
        <AnalysisPanel
          surveyId={id}
          current={freshness ? freshness.is_current : null}
          onDone={() => {
            scrollToReport.current = true;
            setVersion((v) => v + 1);
          }}
        />
      )}

      <section className="card report" ref={reportRef} aria-labelledby="report-heading">
        <div className="report-head">
          <h2 id="report-heading">AI report</h2>
          {freshness && <FreshnessBadge current={freshness.is_current} />}
        </div>
        {!(ai && analysis && freshness) ? (
          <p className="muted">This survey hasn't been analysed yet.</p>
        ) : (
          <>
            <p className="muted small">
              From {formatDate(freshness.analysed_at)}, covering {plural(freshness.analysed_responses, "response")} · {freshness.model}, prompt{" "}
              {freshness.prompt_version}
            </p>
            <AccuracyLine report={freshness} />
            {!freshness.is_current && (
              <p className="freshness stale" role="status">
                {freshness.new_since > 0 && `${plural(freshness.new_since, "new response")} since then`}
                {freshness.new_since > 0 && freshness.removed_since > 0 && ", "}
                {freshness.removed_since > 0 && `${freshness.removed_since} withdrawn`}
                {freshness.new_since === 0 && freshness.removed_since === 0 && "Responses were edited since then"}
                {". This report describes the responses as they were."}
              </p>
            )}

            <ReportPart title="Summary">
              <p>{analysis.report.summary}</p>
            </ReportPart>

            <ReportPart title="Decision signal">
              <p className="signal-line">
                <SignalPill label={signalLabel(ai.decision_signal)} />
                <span className="muted small">
                  AI's self-reported confidence: {ai.confidence} (not measured)
                </span>
              </p>
              <p>{analysis.report.decision_rationale}</p>
            </ReportPart>

            <ReportPart title="Key themes">
              <ul className="items">
                {analysis.report.key_themes.map((theme) => (
                  <li key={theme.title}>
                    <h4>{theme.title}</h4>
                    <p>{theme.description}</p>
                    <p className="meta">
                      <span className={`dot sentiment-${theme.sentiment}`} aria-hidden="true" />
                      {SENTIMENT_LABEL[theme.sentiment]} · {topicLabel(theme.topic)}
                    </p>
                    <Cited surveyId={id} ids={theme.supporting_response_ids} ownId={ownId} labelById={labelById} stale={!freshness.is_current} />
                  </li>
                ))}
              </ul>
            </ReportPart>

            <ReportPart title="Concerns">
              {analysis.report.concerns.length === 0 ? (
                <p className="muted">None reported.</p>
              ) : (
                <ul className="items">
                  {analysis.report.concerns.map((c) => (
                    <li key={c.concern}>
                      <p className="claim">{c.concern}</p>
                      <Cited surveyId={id} ids={c.supporting_response_ids} ownId={ownId} labelById={labelById} stale={!freshness.is_current} />
                    </li>
                  ))}
                </ul>
              )}
            </ReportPart>

            <ReportPart title="Recommendations">
              {analysis.report.recommendations.length === 0 ? (
                <p className="muted">None given.</p>
              ) : (
                <ul className="items">
                  {analysis.report.recommendations.map((r) => (
                    <li key={r.recommendation}>
                      <p className="claim">{r.recommendation}</p>
                      <p className="meta">Why: {r.rationale}</p>
                    </li>
                  ))}
                </ul>
              )}
            </ReportPart>

            <ReportPart title="Limitations">
              {analysis.report.limitations.length === 0 ? (
                <p className="muted">None reported.</p>
              ) : (
                <ul className="items">
                  {analysis.report.limitations.map((l) => (
                    <li key={l}>
                      <p className="claim">{l}</p>
                    </li>
                  ))}
                </ul>
              )}
            </ReportPart>

            <p className="notice">{ai.advisory_notice}</p>
          </>
        )}
      </section>

      {ai && (
        <section className="charts" aria-labelledby="charts-heading">
          <h2 id="charts-heading">Charts from the AI report</h2>
          <section className="card">
            <h3>Sentiment</h3>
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
          </section>

          <section className="card">
            <h3>Topics</h3>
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
        </section>
      )}

      {decisionPanel}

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
              {ownFirst(responses.data, ownId).map((r) => (
                <ResponseItem key={r.id} response={r} own={r.id === ownId} label={labelById.get(r.id)} analysed={analysed} />
              ))}
            </ol>
          </>
        )}
      </section>
    </article>
  );
}

/** One titled part of the AI report. */
function ReportPart({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="report-part">
      <h3>{title}</h3>
      {children}
    </div>
  );
}

type Label = Labels[number];

function ResponseItem({ response: r, own, label, analysed }: { response: ResponseRead; own: boolean; label?: Label; analysed: boolean }) {
  return (
    <li className={own ? "own" : undefined}>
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
}

/** "Show the 5 cited responses": the exact responses the AI cited for a theme or concern, so its claim can be checked. */
function Cited({
  surveyId,
  ids,
  ownId,
  labelById,
  stale,
}: {
  surveyId: number;
  ids: number[];
  ownId: number | null;
  labelById: Map<number, Label>;
  stale: boolean;
}) {
  const unique = useMemo(() => [...new Set(ids)], [ids]);
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<ResponseRead[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const listId = useId();

  function toggle() {
    setOpen((o) => !o);
    if (data || unique.length === 0) return;
    setError(null);
    api.citedResponses(surveyId, unique).then(setData, (e: unknown) => setError(e instanceof Error ? e.message : "Couldn't load the responses."));
  }

  if (unique.length === 0) return <p className="meta">No responses cited.</p>;
  const missing = data ? unique.length - data.length : 0;

  return (
    <div className="cited">
      <button type="button" className="link-button strong cited-toggle" aria-expanded={open} aria-controls={listId} onClick={toggle}>
        {`${open ? "Hide" : "Show"} the ${plural(unique.length, "cited response")} ${open ? "▴" : "▾"}`}
      </button>
      {open && (
        <div id={listId} className="cited-list">
          {error && <p className="error" role="alert">{error}</p>}
          {!data && !error && <p className="meta">Loading…</p>}
          {data && (
            <>
              {missing > 0 && <p className="meta">{plural(missing, "cited response")} {missing === 1 ? "was" : "were"} withdrawn since the report.</p>}
              {stale && <p className="meta">This report is outdated, so some of these answers may have been edited since.</p>}
              <ol className="response-list">
                {ownFirst(data, ownId).map((r) => (
                  <ResponseItem key={r.id} response={r} own={r.id === ownId} label={labelById.get(r.id)} analysed />
                ))}
              </ol>
            </>
          )}
        </div>
      )}
    </div>
  );
}


/** How often this exact AI setup matched human sentiment labels on unseen data: read from the evaluation results, never typed in. */
function AccuracyLine({ report }: { report: { provider: string; model: string; prompt_version: string } }) {
  const accuracy = heldoutAccuracyFor(report);
  if (accuracy === null) return null; // not the evaluated model and prompt, so there is no measured number to quote
  return (
    <p className="muted small accuracy-line">
      This AI matched human sentiment labels {Math.round(accuracy * 100)}% of the time on unseen data ·{" "}
      <Link to="/evaluation">See how it's tested</Link>
    </p>
  );
}
