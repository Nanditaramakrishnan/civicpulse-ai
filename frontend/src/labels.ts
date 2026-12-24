import type { DecisionOutcome, DecisionSignal, Sentiment, Topic } from "./api/client";

/** Fixed display order: stance from support to opposition, then no stance. */
export const SENTIMENTS: Sentiment[] = ["positive", "mixed", "negative", "neutral"];

export const SENTIMENT_LABEL: Record<Sentiment, string> = {
  positive: "Positive",
  mixed: "Mixed",
  negative: "Negative",
  neutral: "Neutral",
};

export const SIGNAL_LABEL: Record<DecisionSignal, string> = {
  proceed: "Proceed",
  proceed_with_changes: "Proceed with changes",
  reconsider: "Reconsider",
  insufficient_feedback: "Insufficient feedback",
};

export const TOPICS: Topic[] = [
  "cost_and_budget",
  "safety",
  "environment",
  "transport_and_traffic",
  "accessibility_and_equity",
  "public_health",
  "housing",
  "local_economy",
  "quality_of_life",
  "process_and_trust",
  "other",
];

export function topicLabel(topic: string): string {
  const text = topic.replaceAll("_and_", " & ").replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function isSentiment(value: string | null): value is Sentiment {
  return value !== null && (SENTIMENTS as string[]).includes(value);
}

export function isTopic(value: string | null): value is Topic {
  return value !== null && (TOPICS as string[]).includes(value);
}

const dateFormat = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });
const dayFormat = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", timeZone: "UTC" });

export function formatDate(iso: string | null | undefined): string {
  return iso ? dateFormat.format(new Date(iso)) : "—";
}

/** A UTC calendar day from the API ("2026-12-01"), shown without shifting time zones. */
export function formatDay(day: string): string {
  return dayFormat.format(new Date(`${day}T00:00:00Z`));
}

export function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

/** For API fields typed as plain strings; falls back to the raw value. */
export function sentimentLabel(value: string): string {
  return SENTIMENT_LABEL[value as Sentiment] ?? value;
}

export function signalLabel(value: string): string {
  return SIGNAL_LABEL[value as DecisionSignal] ?? value;
}

export const OUTCOMES: DecisionOutcome[] = ["approve", "approve_with_changes", "reject"];

/** The choice on the form. */
export const OUTCOME_LABEL: Record<DecisionOutcome, string> = {
  approve: "Approve",
  approve_with_changes: "Approve with changes",
  reject: "Reject",
};

/** A recorded decision. */
export const OUTCOME_DONE: Record<DecisionOutcome, string> = {
  approve: "Approved",
  approve_with_changes: "Approved with changes",
  reject: "Rejected",
};
