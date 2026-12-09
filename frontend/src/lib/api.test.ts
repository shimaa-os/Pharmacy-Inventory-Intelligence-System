import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiRequestError, apiFetch } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("apiFetch", () => {
  it("sends cookies and accepts JSON", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: 1, email: "a@example.com" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/api/v1/auth/me/")).resolves.toEqual({
      id: 1,
      email: "a@example.com",
    });

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(init.credentials).toBe("include");
    expect(new Headers(init.headers).get("accept")).toBe("application/json");
  });

  it("returns undefined for 204 and does not try to parse a body", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 204 })));

    await expect(apiFetch("/api/v1/auth/csrf/")).resolves.toBeUndefined();
  });

  it("turns the API error body into ApiRequestError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Incorrect authentication credentials.", code: "authentication_failed" }), {
          status: 401,
          headers: { "content-type": "application/json" },
        }),
      ),
    );

    await expect(apiFetch("/api/v1/auth/login/", { method: "POST", body: "{}" })).rejects.toMatchObject({
      status: 401,
      code: "authentication_failed",
      message: "Incorrect authentication credentials.",
    });
  });

  it("reports an unreachable server as status 0", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));

    const error = await apiFetch("/api/v1/auth/me/").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiRequestError);
    expect(error).toMatchObject({ status: 0, code: "network_error" });
  });
});
