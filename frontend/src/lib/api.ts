import { strings } from "./strings";

/** Shape of the `{detail, code}` body that the Django API returns for every error. */
type ErrorPayload = { detail?: unknown; code?: unknown };

/**
 * One error type for the whole client. `status` is 0 when the request never reached the server
 * (offline, DNS, proxy down), which the UI shows as a network error.
 */
export class ApiRequestError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiRequestError";
  }
}

function toApiError(status: number, payload: ErrorPayload | null): ApiRequestError {
  const code = typeof payload?.code === "string" ? payload.code : "unexpected_error";
  const detail = typeof payload?.detail === "string" ? payload.detail : strings.errors.unexpected;
  return new ApiRequestError(status, code, detail);
}

/**
 * The single fetch wrapper (P3 batch B plan, section 5):
 * - same-origin: the path is always relative, so cookies are sent by the browser;
 * - `credentials: "include"` keeps the session and CSRF cookies attached;
 * - parses the API error format and never logs the body, which may contain a password on login.
 */
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(path, { ...init, headers, credentials: "include" });
  } catch {
    throw new ApiRequestError(0, "network_error", strings.errors.network);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const body = payload !== null && typeof payload === "object" ? (payload as ErrorPayload) : null;
    throw toApiError(response.status, body);
  }

  if (payload === null) {
    throw new ApiRequestError(response.status, "invalid_response", strings.errors.invalidResponse);
  }

  return payload as T;
}
