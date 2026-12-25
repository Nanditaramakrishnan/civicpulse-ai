import { describe, expect, it } from "vitest";

import { EVALUATION, evaluationSummary, heldoutAccuracyFor, timesOutOf, type VersionResult } from "./evaluation";

const production = EVALUATION.versions.find((v) => v.prompt_version === EVALUATION.production_prompt)!;
const heldout = production.splits.heldout!;

describe("heldoutAccuracyFor", () => {
  it("quotes the held-out accuracy for the exact model and prompt that made the report", () => {
    const report = { provider: production.provider, model: production.model, prompt_version: production.prompt_version };
    expect(heldoutAccuracyFor(report)).toBe(heldout.sentiment_accuracy);
  });

  it("has no number for a setup that wasn't evaluated", () => {
    expect(heldoutAccuracyFor({ provider: "fake", model: "fake-keyword-v1", prompt_version: "v1" })).toBeNull();
    expect(heldoutAccuracyFor({ provider: production.provider, model: "another-model", prompt_version: "v1" })).toBeNull();
    expect(heldoutAccuracyFor({ provider: production.provider, model: production.model, prompt_version: "v9" })).toBeNull();
  });

  it("has no number when that setup's held-out run is incomplete", () => {
    const incomplete: VersionResult = { ...production, splits: { ...production.splits, heldout: { ...heldout, complete: false } } };
    const report = { provider: production.provider, model: production.model, prompt_version: production.prompt_version };
    expect(heldoutAccuracyFor(report, [incomplete])).toBeNull();
  });
});

describe("evaluationSummary", () => {
  it("reads the live prompt's held-out numbers, and how many extra topics it adds", () => {
    const facts = evaluationSummary()!;
    expect(facts.accuracy).toBe(heldout.sentiment_accuracy);
    expect(facts.topicF1).toBe(heldout.topic_micro_f1);
    const topics = Object.values(heldout.per_topic!);
    const ratio = topics.reduce((n, t) => n + t.predicted, 0) / topics.reduce((n, t) => n + t.support, 0);
    expect(facts.topicRatio).toBeCloseTo(ratio);
    expect(facts.topicRatio).toBeGreaterThan(1); // the model over-tags
  });

  it("names another prompt as better only if it is visibly better on the held-out survey", () => {
    const other = (accuracy: number, f1: number): VersionResult => ({
      ...production,
      prompt_version: "v9",
      splits: { ...production.splits, heldout: { ...heldout, sentiment_accuracy: accuracy, topic_micro_f1: f1 } },
    });
    const data = (v: VersionResult) => ({ ...EVALUATION, versions: [production, v] });
    // Within rounding of the live prompt: not better.
    expect(evaluationSummary(data(other(heldout.sentiment_accuracy! + 0.001, heldout.topic_micro_f1! + 0.001)))!.betterPrompts).toEqual([]);
    expect(evaluationSummary(data(other(heldout.sentiment_accuracy! + 0.05, heldout.topic_micro_f1!)))!.betterPrompts).toEqual(["v9"]);
  });

  it("has no summary when the live prompt's held-out run is incomplete", () => {
    const incomplete = { ...production, splits: { ...production.splits, heldout: { ...heldout, complete: false } } };
    expect(evaluationSummary({ ...EVALUATION, versions: [incomplete] })).toBeNull();
  });
});

describe("timesOutOf", () => {
  it("uses fifths when exact, tenths otherwise", () => {
    expect(timesOutOf(0.8)).toBe("4 times out of 5");
    expect(timesOutOf(0.7)).toBe("about 7 times out of 10");
  });
});
