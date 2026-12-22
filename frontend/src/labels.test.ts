import { describe, expect, it } from "vitest";

import { formatDay, isSentiment, isTopic, plural, signalLabel, topicLabel } from "./labels";

describe("labels", () => {
  it("names topics readably", () => {
    expect(topicLabel("transport_and_traffic")).toBe("Transport & traffic");
    expect(topicLabel("quality_of_life")).toBe("Quality of life");
    expect(topicLabel("other")).toBe("Other");
  });

  it("only accepts known filter values from the URL", () => {
    expect(isTopic("housing")).toBe(true);
    expect(isTopic("nonsense")).toBe(false);
    expect(isSentiment("mixed")).toBe(true);
    expect(isSentiment(null)).toBe(false);
  });

  it("shows UTC days without shifting them into the viewer's time zone", () => {
    expect(formatDay("2026-12-01")).toMatch(/1/);
    expect(formatDay("2026-12-01")).not.toMatch(/30/);
  });

  it("handles plurals and unknown signals", () => {
    expect(plural(1, "response")).toBe("1 response");
    expect(plural(4, "response")).toBe("4 responses");
    expect(signalLabel("proceed_with_changes")).toBe("Proceed with changes");
    expect(signalLabel("something_new")).toBe("something_new");
  });
});
