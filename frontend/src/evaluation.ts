/**
 * Evaluation results, exported from backend/evaluation/results by
 * `python -m scripts.export_evaluation` (a backend test fails if this copy is stale).
 */
import raw from "./data/evaluation.json";

export interface TopicScore {
  precision: number | null;
  recall: number | null;
  f1: number | null;
  support: number; // times the human labels used the topic
  predicted: number; // times the model used it
}

export interface SplitResult {
  surveys: { title: string; responses: number; successful_runs: number }[];
  successful_runs: number;
  expected_runs: number;
  complete: boolean;
  valid_rate: number | null;
  invalid: number;
  labeled_pairs: number | null;
  sentiment_accuracy: number | null;
  sentiment_kappa: number | null;
  /** human label -> model label -> count */
  confusion: Record<string, Record<string, number>> | null;
  topic_micro_f1: number | null;
  topic_exact_match: number | null;
  per_topic: Record<string, TopicScore> | null;
  sentiment_stable: number | null;
  topics_stable: number | null;
  decision_signal_stable: number | null;
  latency_ms_median: number | null;
}

export type SplitName = "dev" | "heldout";

export interface VersionResult {
  provider: string;
  model: string;
  prompt_version: string;
  splits: Partial<Record<SplitName, SplitResult>>;
}

export const EVALUATION = raw as { production_prompt: string; runs_per_survey: number; versions: VersionResult[] };

/** Held-out sentiment accuracy of the prompt officials use, or null until all its runs are in. */
export function productionHeldoutAccuracy(): number | null {
  const version = EVALUATION.versions.find((v) => v.prompt_version === EVALUATION.production_prompt);
  const heldout = version?.splits.heldout;
  return heldout?.complete ? heldout.sentiment_accuracy : null;
}

/**
 * Held-out sentiment accuracy for the exact setup that produced a report, or null when that
 * setup wasn't evaluated (another model or prompt, the offline fake) or its held-out run is incomplete.
 */
export function heldoutAccuracyFor(
  report: { provider: string; model: string; prompt_version: string },
  versions: VersionResult[] = EVALUATION.versions,
): number | null {
  const version = versions.find(
    (v) => v.provider === report.provider && v.model === report.model && v.prompt_version === report.prompt_version,
  );
  const heldout = version?.splits.heldout;
  return heldout?.complete ? heldout.sentiment_accuracy : null;
}

export interface EvaluationSummary {
  /** The live prompt's held-out sentiment accuracy (0-1). */
  accuracy: number;
  /** Its held-out topic F1 (0-1). */
  topicF1: number;
  /** How many topic labels the model used for every one a person used, on the held-out survey. */
  topicRatio: number;
  /** Other evaluated prompts that did better than the live one on the held-out survey (rounded as shown). */
  betterPrompts: string[];
}

/** The headline facts for the Evaluation page, read from the results; null if the live prompt's held-out run is incomplete. */
export function evaluationSummary(data: typeof EVALUATION = EVALUATION): EvaluationSummary | null {
  const heldout = (v: VersionResult) => (v.splits.heldout?.complete ? v.splits.heldout : null);
  const live = data.versions.find((v) => v.prompt_version === data.production_prompt);
  const h = live && heldout(live);
  if (!h || h.sentiment_accuracy === null || h.topic_micro_f1 === null || !h.per_topic) return null;
  const topics = Object.values(h.per_topic);
  const human = topics.reduce((n, t) => n + t.support, 0);
  const model = topics.reduce((n, t) => n + t.predicted, 0);
  // Compare as the page shows them (whole percent, two-decimal F1), so "better" means visibly better.
  const shown = (x: VersionResult) => {
    const s = heldout(x);
    return s && s.sentiment_accuracy !== null && s.topic_micro_f1 !== null
      ? [Math.round(s.sentiment_accuracy * 100), Math.round(s.topic_micro_f1 * 100)]
      : null;
  };
  const base = shown(live)!;
  const betterPrompts = data.versions
    .filter((v) => v !== live)
    .filter((v) => {
      const o = shown(v);
      return o !== null && (o[0] > base[0] || o[1] > base[1]);
    })
    .map((v) => v.prompt_version);
  return { accuracy: h.sentiment_accuracy, topicF1: h.topic_micro_f1, topicRatio: human ? model / human : 0, betterPrompts };
}

/** "4 times out of 5" when the share is a clean fifth, otherwise "about 7 times out of 10". */
export function timesOutOf(share: number): string {
  const fifths = share * 5;
  if (Math.abs(fifths - Math.round(fifths)) < 0.05) return `${Math.round(fifths)} times out of 5`;
  return `about ${Math.round(share * 10)} times out of 10`;
}

