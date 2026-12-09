import type { components } from "@/api/schema";

import { apiFetch } from "./api";

/**
 * Typed reads of the read-only inventory API (P3 batch C). The types come from the generated
 * schema, so a contract change fails the type gate instead of drifting silently.
 */
export type Branch = components["schemas"]["Branch"];
export type Product = components["schemas"]["Product"];
export type Snapshot = components["schemas"]["Snapshot"];

/**
 * The pagination envelope shared by the three list endpoints. It is derived from the generated
 * schema instead of being retyped, so a contract change cannot drift silently.
 */
type Envelope = components["schemas"]["ProductPage"];
export type Page<T> = Omit<Envelope, "results"> & { results: T[] };

const API_ROOT = "/api/v1";

/** `/api/v1/products/`, with `search` only when the trimmed term is not empty. */
export function productsUrl(search: string): string {
  const term = search.trim();
  return term
    ? `${API_ROOT}/products/?search=${encodeURIComponent(term)}`
    : `${API_ROOT}/products/`;
}

/** The stock URL of one branch; the branch id is always encoded. */
export function snapshotsUrl(branchId: string): string {
  return `${API_ROOT}/inventory/snapshots/?branch=${encodeURIComponent(branchId)}`;
}

/**
 * Fetches any page URL the API returned in `next`/`previous`. Those links are relative to the API
 * root (the schema documents `uri-reference`), so they go through the same proxy as every call.
 */
export function fetchPage<T>(url: string): Promise<Page<T>> {
  return apiFetch<Page<T>>(url);
}

export function listBranches(): Promise<Page<Branch>> {
  return apiFetch<Page<Branch>>(`${API_ROOT}/branches/`);
}
