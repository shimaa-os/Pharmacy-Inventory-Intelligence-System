// @vitest-environment node

import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GET, POST } from "./route";

type RouteContext = { params: Promise<{ path: string[] }> };

function context(...path: string[]): RouteContext {
  return { params: Promise.resolve({ path }) };
}

function upstream(status: number, headers: Record<string, string> = {}, body?: string): Response {
  return new Response(body ?? null, { status, headers });
}

function request(
  path: string,
  init: ConstructorParameters<typeof NextRequest>[1] = {},
): NextRequest {
  return new NextRequest(`http://localhost:3000${path}`, init);
}

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("the same-origin proxy", () => {
  it("copies the csrftoken cookie into X-CSRFToken", async () => {
    vi.stubEnv("BACKEND_URL", "http://backend.test");
    const fetchMock = vi.fn().mockResolvedValue(upstream(204));
    vi.stubGlobal("fetch", fetchMock);

    await GET(request("/api/v1/auth/csrf/", { headers: { cookie: "csrftoken=token-123" } }), context("v1", "auth", "csrf"));

    const [target, init] = fetchMock.mock.calls[0] as [URL, RequestInit];
    expect(target.toString()).toBe("http://backend.test/api/v1/auth/csrf/");
    expect(new Headers(init.headers).get("x-csrftoken")).toBe("token-123");
  });

  it("does not send X-CSRFToken when the cookie is absent", async () => {
    const fetchMock = vi.fn().mockResolvedValue(upstream(200, {}, "{}"));
    vi.stubGlobal("fetch", fetchMock);

    await GET(
      request("/api/v1/auth/me/", { headers: { cookie: "sessionid=abc", "x-csrftoken": "forged" } }),
      context("v1", "auth", "me"),
    );

    const [, init] = fetchMock.mock.calls[0] as [URL, RequestInit];
    expect(new Headers(init.headers).has("x-csrftoken")).toBe(false);
  });

  it("forwards the session cookie and the body to Django", async () => {
    const fetchMock = vi.fn().mockResolvedValue(upstream(200, {}, '{"id":1}'));
    vi.stubGlobal("fetch", fetchMock);

    const response = await POST(
      request("/api/v1/auth/login/", {
        method: "POST",
        headers: {
          cookie: "csrftoken=t; sessionid=session-1",
          "content-type": "application/json",
          origin: "http://localhost:3000",
        },
        body: JSON.stringify({ email: "a@example.com", password: "secret" }),
      }),
      context("v1", "auth", "login"),
    );

    const [, init] = fetchMock.mock.calls[0] as [URL, RequestInit];
    const headers = new Headers(init.headers);
    expect(headers.get("cookie")).toBe("csrftoken=t; sessionid=session-1");
    expect(headers.get("origin")).toBe("http://localhost:3000");
    expect(init.body).toBeInstanceOf(ArrayBuffer);
    expect(new TextDecoder().decode(init.body as ArrayBuffer)).toContain("a@example.com");
    expect(await response.json()).toEqual({ id: 1 });
  });

  it("passes Set-Cookie back unchanged, one header per cookie", async () => {
    const cookies = [
      "sessionid=new; HttpOnly; Path=/; SameSite=Lax",
      "csrftoken=rotated; HttpOnly; Path=/; SameSite=Lax",
    ];
    const headers = new Headers();
    for (const cookie of cookies) {
      headers.append("set-cookie", cookie);
    }
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(null, { status: 204, headers })),
    );

    const response = await POST(
      request("/api/v1/auth/login/", { method: "POST", body: "{}" }),
      context("v1", "auth", "login"),
    );

    expect(response.status).toBe(204);
    expect(response.headers.getSetCookie()).toEqual(cookies);
  });

  it("does not forward client-supplied forwarding headers", async () => {
    const fetchMock = vi.fn().mockResolvedValue(upstream(200, {}, "{}"));
    vi.stubGlobal("fetch", fetchMock);

    await GET(
      request("/api/v1/auth/me/", {
        headers: { "x-forwarded-for": "203.0.113.7", forwarded: "for=203.0.113.7" },
      }),
      context("v1", "auth", "me"),
    );

    const [, init] = fetchMock.mock.calls[0] as [URL, RequestInit];
    const headers = new Headers(init.headers);
    expect(headers.has("x-forwarded-for")).toBe(false);
    expect(headers.has("forwarded")).toBe(false);
  });

  it("keeps the query string so Django can reject it with its own error", async () => {
    const fetchMock = vi.fn().mockResolvedValue(upstream(200, {}, "{}"));
    vi.stubGlobal("fetch", fetchMock);

    await GET(request("/api/v1/auth/me/?next=/"), context("v1", "auth", "me"));

    const [target] = fetchMock.mock.calls[0] as [URL];
    expect(target.search).toBe("?next=/");
  });
});
