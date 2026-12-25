import { useState, type CSSProperties } from "react";

import { REPO_URL } from "../config";
import { EVALUATION, evaluationSummary, timesOutOf, type SplitName, type SplitResult, type VersionResult } from "../evaluation";
import { SENTIMENT_LABEL, SENTIMENTS, topicLabel } from "../labels";

const SPLIT_TITLE: Record<SplitName, string> = {
  dev: "Development surveys",
  heldout: "Held-out survey",
};

const SPLIT_NOTE: Record<SplitName, string> = {
  dev: "3 surveys, 45 responses. Seen while the prompt was revised, so v2 could be flattered here.",
  heldout: "1 survey, 15 responses, written and labeled after v1 and never used to revise the prompt. The fairer test.",
};

function pct(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : `${Math.round(value * 100)}%`;
}

function num(value: number | null | undefined, digits = 2): string {
  return value === null || value === undefined ? "—" : value.toFixed(digits);
}

function seconds(ms: number | null | undefined): string {
  return ms === null || ms === undefined ? "—" : `${Math.round(ms / 1000)} s`;
}

function splitOf(version: VersionResult, split: SplitName): SplitResult | undefined {
  return version.splits[split];
}

function ResultsTable({ split }: { split: SplitName }) {
  const rows = EVALUATION.versions.filter((v) => splitOf(v, split));
  return (
    <section className="eval-block">
      <h2>{SPLIT_TITLE[split]}</h2>
      <p className="muted small">{SPLIT_NOTE[split]}</p>
      <div className="table-wrap">
        <table className="eval-table">
          <thead>
            <tr>
              <th scope="col">Prompt</th>
              <th scope="col" className="num">Runs</th>
              <th scope="col" className="num">Valid JSON</th>
              <th scope="col" className="num">Sentiment accuracy</th>
              <th scope="col" className="num">Cohen's κ</th>
              <th scope="col" className="num">Topic F1</th>
              <th scope="col" className="num">Exact topics</th>
              <th scope="col" className="num">Same sentiment every run</th>
              <th scope="col" className="num">Same topics every run</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((v) => {
              const r = splitOf(v, split)!;
              return (
                <tr key={v.prompt_version} className={r.complete ? undefined : "incomplete"}>
                  <th scope="row">
                    {v.prompt_version}
                    {!r.complete && <span className="pill fresh-stale pending">{r.successful_runs === 0 ? "Pending" : "Incomplete"}</span>}
                  </th>
                  <td className="num">
                    {r.successful_runs} / {r.expected_runs}
                  </td>
                  <td className="num">{pct(r.valid_rate)}</td>
                  <td className="num">{pct(r.sentiment_accuracy)}</td>
                  <td className="num">{num(r.sentiment_kappa)}</td>
                  <td className="num">{num(r.topic_micro_f1)}</td>
                  <td className="num">{pct(r.topic_exact_match)}</td>
                  <td className="num">{pct(r.sentiment_stable)}</td>
                  <td className="num">{pct(r.topics_stable)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {rows.some((v) => !splitOf(v, split)!.complete) && (
        <p className="muted small">
          Incomplete rows have fewer than {EVALUATION.runs_per_survey} successful runs per survey, because the provider was busy or the
          free tier's daily quota ran out. Their numbers cover fewer response labels, so compare them with care.
        </p>
      )}
    </section>
  );
}

/** The largest off-diagonal cell, e.g. "labeled mixed, model said negative". */
function biggestMistake(result: SplitResult): string | null {
  let best: { gold: string; predicted: string; count: number; total: number } | null = null;
  for (const [gold, row] of Object.entries(result.confusion ?? {})) {
    const total = Object.values(row).reduce((a, b) => a + b, 0);
    for (const [predicted, count] of Object.entries(row)) {
      if (gold !== predicted && count > (best?.count ?? 0)) best = { gold, predicted, count, total };
    }
  }
  if (!best) return null;
  const name = (s: string) => SENTIMENT_LABEL[s as keyof typeof SENTIMENT_LABEL].toLowerCase();
  return `Most common disagreement: labeled ${name(best.gold)}, model said ${name(best.predicted)} (${best.count} of ${best.total}).`;
}

function Confusion({ result }: { result: SplitResult }) {
  const matrix = result.confusion ?? {};
  const mistake = biggestMistake(result);
  return (
    <>
    {mistake && <p className="finding">{mistake}</p>}
    <div className="table-wrap">
      <table className="confusion">
        <caption className="sr-only">Rows: the human label. Columns: the model's label. Cells: number of response-runs.</caption>
        <thead>
          <tr>
            <th scope="col">Human label ↓ / Model →</th>
            {SENTIMENTS.map((s) => (
              <th key={s} scope="col" className="num">
                {SENTIMENT_LABEL[s]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {SENTIMENTS.map((gold) => {
            const row = matrix[gold] ?? {};
            const total = SENTIMENTS.reduce((sum, s) => sum + (row[s] ?? 0), 0);
            return (
              <tr key={gold}>
                <th scope="row">{SENTIMENT_LABEL[gold]}</th>
                {SENTIMENTS.map((predicted) => {
                  const count = row[predicted] ?? 0;
                  const share = total ? count / total : 0;
                  return (
                    <td
                      key={predicted}
                      className={`num heat ${gold === predicted ? "diagonal" : ""} ${share > 0.55 ? "on-dark" : ""}`}
                      style={{ "--heat": `${Math.round(share * 85)}%` } as CSSProperties}
                      data-tip={`Labeled ${SENTIMENT_LABEL[gold].toLowerCase()}, model said ${SENTIMENT_LABEL[predicted].toLowerCase()}: ${count} of ${total}`}
                    >
                      {count}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
    </>
  );
}

function TopicScores({ result }: { result: SplitResult }) {
  const topics = Object.entries(result.per_topic ?? {}).sort((a, b) => b[1].support - a[1].support || a[0].localeCompare(b[0]));
  return (
    <div className="table-wrap">
      <table className="eval-table">
        <thead>
          <tr>
            <th scope="col">Topic</th>
            <th scope="col" className="num">Human labels</th>
            <th scope="col" className="num">Model labels</th>
            <th scope="col" className="num">Precision</th>
            <th scope="col" className="num">Recall</th>
            <th scope="col" className="num">F1</th>
          </tr>
        </thead>
        <tbody>
          {topics.map(([topic, s]) => (
            <tr key={topic}>
              <th scope="row">{topicLabel(topic)}</th>
              <td className="num">{s.support}</td>
              <td className={`num ${s.predicted >= 2 * s.support && s.predicted >= 6 ? "over" : ""}`}>{s.predicted}</td>
              <td className="num">{num(s.precision)}</td>
              <td className="num">{num(s.recall)}</td>
              <td className="num">{num(s.f1)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Two or three plain sentences on what the results mean, every number read from the data. */
function Summary() {
  const facts = evaluationSummary();
  if (!facts) return null;
  const live = EVALUATION.production_prompt;
  const others = EVALUATION.versions.map((v) => v.prompt_version).filter((v) => v !== live && v !== undefined);
  const notBetter = others.filter((v) => !facts.betterPrompts.includes(v));
  return (
    <div className="eval-summary">
      <p>
        <strong>In short:</strong> on a survey it never saw while the prompt was being written, the AI agreed with a person's
        sentiment label {timesOutOf(facts.accuracy)} ({Math.round(facts.accuracy * 100)}%).
      </p>
      <p>
        Topics are less reliable (F1 {facts.topicF1.toFixed(2)}): it tends to add extra topics, using about{" "}
        {facts.topicRatio.toFixed(1)} times as many as the person did.
        {notBetter.length > 0 &&
          ` Prompt ${notBetter.join(", ")} didn't do better on that new survey, so prompt ${live} stays live.`}
      </p>
    </div>
  );
}

export default function Evaluation() {
  const complete = EVALUATION.versions.filter((v) => Object.values(v.splits).some((s) => s?.complete));
  // Open on the live prompt and the fair test (the held-out survey), when those results are complete.
  const live = complete.find((v) => v.prompt_version === EVALUATION.production_prompt);
  const [version, setVersion] = useState(live?.prompt_version ?? complete[complete.length - 1]?.prompt_version ?? "");
  const [split, setSplit] = useState<SplitName>(live?.splits.heldout?.complete ? "heldout" : "dev");
  const selected = complete.find((v) => v.prompt_version === version);
  const detail = selected && splitOf(selected, split);
  const model = EVALUATION.versions[0];

  return (
    <article className="page evaluation">
      <header className="page-head">
        <h1>How the AI is evaluated</h1>
        <Summary />
        <p className="lead small-lead">
          Every response in a hand-labeled test set gets a sentiment and up to three topics from a human. The model analyses the same
          surveys {EVALUATION.runs_per_survey} times per prompt version, and its labels are compared with the human ones.
        </p>
      </header>

      <div className="stats">
        <div className="stat">
          <span className="stat-label">Hand-labeled responses</span>
          <span className="stat-value">60</span>
          <span className="stat-note">labeled before any analysis ran</span>
        </div>
        <div className="stat">
          <span className="stat-label">Surveys</span>
          <span className="stat-value">4</span>
          <span className="stat-note">3 development · 1 held-out</span>
        </div>
        <div className="stat">
          <span className="stat-label">Runs per survey</span>
          <span className="stat-value">{EVALUATION.runs_per_survey}</span>
          <span className="stat-note">to measure consistency</span>
        </div>
        <div className="stat">
          <span className="stat-label">Model</span>
          <span className="stat-value stat-text">{model?.model ?? "—"}</span>
          <span className="stat-note">{model ? `${model.provider} · free tier` : ""}</span>
        </div>
      </div>

      <ResultsTable split="dev" />
      <ResultsTable split="heldout" />

      <section className="eval-block">
        <h2>Where the model and the human labels disagree</h2>
        <div className="toggles" role="group" aria-label="Choose results">
          <div className="segmented" role="group" aria-label="Prompt version">
            {complete.map((v) => (
              <button key={v.prompt_version} type="button" aria-pressed={v.prompt_version === version} onClick={() => setVersion(v.prompt_version)}>
                Prompt {v.prompt_version}
              </button>
            ))}
          </div>
          <div className="segmented" role="group" aria-label="Surveys">
            {(["dev", "heldout"] as SplitName[]).map((s) => (
              <button key={s} type="button" aria-pressed={s === split} onClick={() => setSplit(s)}>
                {s === "dev" ? "Development" : "Held-out"}
              </button>
            ))}
          </div>
        </div>
        {detail && detail.successful_runs > 0 && detail.labeled_pairs ? (
          <div className="eval-cards">
            {detail.complete ? (
              <p className="muted small">
                Counts are over all runs: {detail.labeled_pairs} = {detail.labeled_pairs / EVALUATION.runs_per_survey} responses ×{" "}
                {EVALUATION.runs_per_survey} runs.
              </p>
            ) : (
              <p className="muted small">
                Incomplete: {detail.successful_runs} of {detail.expected_runs} runs succeeded, so these counts cover {detail.labeled_pairs}{" "}
                response labels instead of {detail.surveys.reduce((sum, s) => sum + s.responses, 0) * EVALUATION.runs_per_survey}.
              </p>
            )}
            <section className="card">
              <h3>Sentiment</h3>
              <p className="muted small">
                Each row is a human label; each column is what the model said, over all runs. The diagonal is agreement.
              </p>
              <Confusion result={detail} />
            </section>
            <section className="card">
              <h3>Topics</h3>
              <p className="muted small">
                Precision: how often the model's topic was right. Recall: how many of the human's topics it found. Highlighted: the model
                used the topic at least twice as often as the human.
              </p>
              <TopicScores result={detail} />
            </section>
          </div>
        ) : (
          <p className="muted">No successful runs for this prompt and survey set yet.</p>
        )}
      </section>

      <section className="eval-block method">
        <h2>How to read this</h2>
        <ul>
          <li>
            <strong>Cohen's κ</strong> corrects accuracy for agreement by chance. 0.61–0.80 is usually called substantial agreement.
          </li>
          <li>
            <strong>Topic F1</strong> is micro-averaged over every (response, topic) pair. <strong>Exact topics</strong> needs the whole
            topic set to match, so it is much stricter.
          </li>
          <li>
            <strong>Consistency</strong> is the share of responses that got the same label in every run. It needs at least two runs, so
            it shows "—" until then.
          </li>
          <li>
            Runs that failed because the provider was busy or timed out are retried, then left out of the scores. Invalid JSON counts
            against the model.
          </li>
          <li>
            Limits: 60 responses and one human labeler, so differences of a few points are within noise. Median time per survey
            analysis: {seconds(complete[0]?.splits.dev?.latency_ms_median)}.
          </li>
        </ul>
        <p className="muted small">
          The labels, test set, scoring code and raw results are in the <a href={`${REPO_URL}/tree/main/backend/evaluation`}>repository</a>.
        </p>
      </section>
    </article>
  );
}
