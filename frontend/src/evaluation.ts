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

