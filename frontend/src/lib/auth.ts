import type { components } from "@/api/schema";

import { apiFetch } from "./api";

/** The generated schema is the single source of truth for the `me` shape. */
export type SessionUser = components["schemas"]["Me"];

/** Sets the HttpOnly `csrftoken` cookie. Returns no data (204). */
export async function getCsrf(): Promise<void> {
  await apiFetch<void>("/api/v1/auth/csrf/");
}

/**
 * `getCsrf` first so the proxy has a token to copy into `X-CSRFToken` (D4.1). The proxy re-reads
 * the cookie on every request, so rotation at login needs no client code.
 */
export async function login(email: string, password: string): Promise<SessionUser> {
  await getCsrf();
  return apiFetch<SessionUser>("/api/v1/auth/login/", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export async function logout(): Promise<void> {
  await apiFetch<void>("/api/v1/auth/logout/", { method: "POST" });
}

export async function me(): Promise<SessionUser> {
  return apiFetch<SessionUser>("/api/v1/auth/me/");
}
