import { NextRequest } from "next/server";

/**
 * The same-origin proxy (ADR-0013 D4/D4.1).
 *
 * The browser only ever talks to this Next.js origin, so the session and CSRF cookies are
 * first-party. This handler forwards `/api/*` to Django, and because Django's `csrftoken` cookie is
 * `HttpOnly` (D5), it copies the token into `X-CSRFToken` here, on the server. Cookie rotation at
 * login needs no client code: the cookie is re-read on every request.
 *
 * It forwards the cookies, the body and the origin, and returns Django's status, body and
 * `Set-Cookie` headers unchanged.
 */

export const dynamic = "force-dynamic";

const HOP_BY_HOP = [
  "connection",
  "keep-alive",
  "proxy-authenticate",
  "proxy-authorization",
  "te",
  "trailer",
  "transfer-encoding",
  "upgrade",
];

function backendOrigin(): string {
  return process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
}

async function forward(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const { path } = await context.params;
  const target = new URL(`/api/${path.map(encodeURIComponent).join("/")}/`, backendOrigin());
  target.search = request.nextUrl.search;

  const headers = new Headers(request.headers);
  for (const name of [...HOP_BY_HOP, "host", "content-length", "accept-encoding"]) {
    headers.delete(name);
  }
  // Client-supplied forwarding headers must never reach Django: this proxy is the only hop, and
  // D7 keys the IP limit on REMOTE_ADDR. A future trusted-proxy setup will set these explicitly.
  for (const name of [
    "forwarded",
    "x-forwarded-for",
    "x-forwarded-host",
    "x-forwarded-proto",
    "x-real-ip",
  ]) {
    headers.delete(name);
  }

  const csrfToken = request.cookies.get("csrftoken")?.value;
  if (csrfToken) {
    headers.set("X-CSRFToken", csrfToken);
  } else {
    headers.delete("X-CSRFToken");
  }

  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  const upstream = await fetch(target, {
    method: request.method,
    headers,
    body: hasBody ? await request.arrayBuffer() : undefined,
    redirect: "manual",
    cache: "no-store",
  });

  const responseHeaders = new Headers(upstream.headers);
  responseHeaders.delete("content-length");
  responseHeaders.delete("content-encoding");
  for (const name of HOP_BY_HOP) {
    responseHeaders.delete(name);
  }

  // `getSetCookie` keeps every cookie and its attributes exactly as Django wrote them.
  responseHeaders.delete("set-cookie");
  for (const cookie of upstream.headers.getSetCookie()) {
    responseHeaders.append("Set-Cookie", cookie);
  }

  const body = upstream.status === 204 || upstream.status === 304 ? null : upstream.body;
  return new Response(body, { status: upstream.status, headers: responseHeaders });
}

export function GET(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  return forward(request, context);
}

export function POST(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  return forward(request, context);
}
