import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, detailMessage, getToken, logIn, LOGGED_OUT_EVENT } from "./client";

function reply(status: number, body?: unknown) {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => {
  localStorage.clear();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

describe("logIn", () => {
  it("sends the OAuth2 form with the email as username and stores the token", async () => {
    fetchMock.mockResolvedValueOnce(reply(200, { access_token: "abc", token_type: "bearer" }));
    await logIn("demo@example.com", "secret-password");

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/auth\/login$/);
    expect(init?.method).toBe("POST");
    expect(String(init?.body)).toBe("username=demo%40example.com&password=secret-password");
    expect(getToken()).toBe("abc");
  });

  it("surfaces the API's error message", async () => {
    fetchMock.mockResolvedValueOnce(reply(401, { detail: "Incorrect email or password" }));
    await expect(logIn("a@b.c", "wrong")).rejects.toEqual(new ApiError(401, "Incorrect email or password"));
    expect(getToken()).toBeNull();
  });
});

describe("request", () => {
  it("sends the stored token", async () => {
    localStorage.setItem("civicpulse.token", "abc");
    fetchMock.mockResolvedValueOnce(reply(200, { id: 1 }));
    await api.me();
    const headers = new Headers(fetchMock.mock.calls[0][1]?.headers);
    expect(headers.get("Authorization")).toBe("Bearer abc");
  });

  it("drops an expired token and announces the sign-out", async () => {
    localStorage.setItem("civicpulse.token", "expired");
    const listener = vi.fn();
    window.addEventListener(LOGGED_OUT_EVENT, listener);
    fetchMock.mockResolvedValueOnce(reply(401, { detail: "Could not validate credentials" }));

    await expect(api.me()).rejects.toBeInstanceOf(ApiError);
    expect(getToken()).toBeNull();
    expect(listener).toHaveBeenCalledOnce();
    window.removeEventListener(LOGGED_OUT_EVENT, listener);
  });

  it("turns a network failure into a readable error", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await expect(api.me()).rejects.toMatchObject({ status: 0, message: expect.stringContaining("Can't reach the server") });
  });
});

describe("detailMessage", () => {
  it("reads every error shape the backend uses", () => {
    expect(detailMessage({ detail: "The demo account is read-only" }, "x")).toBe("The demo account is read-only");
    expect(detailMessage({ detail: { message: "The AI provider is busy", run_ids: [1] } }, "x")).toBe("The AI provider is busy");
    expect(detailMessage({ detail: [{ msg: "field required" }, { msg: "too short" }] }, "x")).toBe("field required; too short");
    expect(detailMessage(null, "fallback")).toBe("fallback");
  });
});

describe("api.responses", () => {
  it("sends only the filters that are set", async () => {
    fetchMock.mockImplementation(async () => reply(200, []));
    await api.responses(3, { topic: "housing" });
    await api.responses(3);
    const urls = fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls[0]).toMatch(/\/surveys\/3\/responses\?topic=housing&limit=100&offset=0$/);
    expect(urls[1]).toMatch(/\/surveys\/3\/responses\?limit=100&offset=0$/);
  });
});

describe("api.latestAnalysis", () => {
  it("returns null for a survey that hasn't been analysed", async () => {
    fetchMock.mockResolvedValueOnce(reply(404, { detail: "This survey has not been analysed yet" }));
    expect(await api.latestAnalysis(3)).toBeNull();
  });

  it("still throws other errors", async () => {
    fetchMock.mockResolvedValueOnce(reply(500, { detail: "boom" }));
    await expect(api.latestAnalysis(3)).rejects.toMatchObject({ status: 500 });
  });
});
