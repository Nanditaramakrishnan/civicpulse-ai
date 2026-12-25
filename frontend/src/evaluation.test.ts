import { describe, expect, it } from "vitest";

import { EVALUATION, heldoutAccuracyFor, type VersionResult } from "./evaluation";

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
