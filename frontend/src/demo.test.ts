import { beforeEach, describe, expect, it } from "vitest";

import { forgetDemo, getGuestToken, getMyAnswer, ownFirst, saveGuestToken, saveMyAnswer, timeUntil } from "./demo";

beforeEach(() => localStorage.clear());

describe("ownFirst", () => {
  const items = [{ id: 1 }, { id: 2 }, { id: 3 }];

  it("moves the visitor's own response to the top and keeps the rest in order", () => {
    expect(ownFirst(items, 2).map((r) => r.id)).toEqual([2, 1, 3]);
  });

  it("leaves the list alone when there is no own response, or it isn't in this page", () => {
    expect(ownFirst(items, null)).toBe(items);
    expect(ownFirst(items, 99)).toBe(items);
  });
});

describe("timeUntil", () => {
  const now = new Date("2026-12-24T22:00:00Z");

  it("says minutes when the reset is close, hours otherwise", () => {
    expect(timeUntil("2026-12-24T22:25:00Z", now)).toBe("in 25 min");
    expect(timeUntil("2026-12-25T00:00:00Z", now)).toBe("in 2 h");
  });

  it("never says zero or a time in the past", () => {
    expect(timeUntil("2026-12-24T21:00:00Z", now)).toBe("in 1 min");
  });
});

describe("the remembered demo session", () => {
  it("keeps the visitor's answer and guest sign-in until the demo is forgotten", () => {
    saveMyAnswer({ surveyId: 3, responseId: 42 });
    saveGuestToken("guest-token");
    expect(getMyAnswer()).toEqual({ surveyId: 3, responseId: 42 });
    expect(getGuestToken()).toBe("guest-token");

    forgetDemo();
    expect(getMyAnswer()).toBeNull();
    expect(getGuestToken()).toBeNull();
  });

  it("ignores a damaged or unexpected stored answer", () => {
    localStorage.setItem("civicpulse.myAnswer", "{not json");
    expect(getMyAnswer()).toBeNull();
    localStorage.setItem("civicpulse.myAnswer", JSON.stringify({ surveyId: "3", responseId: 42 }));
    expect(getMyAnswer()).toBeNull();
  });
});
