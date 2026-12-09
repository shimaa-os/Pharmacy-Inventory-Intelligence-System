import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiRequestError, apiFetch } from "./api";
import { fetchPage, listBranches, productsUrl, snapshotsUrl } from "./inventory";

vi.mock("./api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./api")>();
  return { ...actual, apiFetch: vi.fn() };
});

const apiFetchMock = vi.mocked(apiFetch);

beforeEach(() => {
  apiFetchMock.mockReset();
});

describe("inventory URLs", () => {
  it("omits an empty or blank search", () => {
    expect(productsUrl("")).toBe("/api/v1/products/");
    expect(productsUrl("   ")).toBe("/api/v1/products/");
  });

  it("trims and encodes the search term", () => {
    expect(productsUrl("  cough syrup  ")).toBe("/api/v1/products/?search=cough%20syrup");
    expect(productsUrl("a&b")).toBe("/api/v1/products/?search=a%26b");
  });

  it("encodes the branch id in the stock URL", () => {
    expect(snapshotsUrl("branch 01/02")).toBe(
      "/api/v1/inventory/snapshots/?branch=branch%2001%2F02",
    );
  });
});

describe("the inventory reads", () => {
  it("lists branches and returns the typed envelope", async () => {
    const envelope = {
      count: 1,
      next: null,
      previous: null,
      results: [{ branch_id: "branch-01-01", name: "Central Pharmacy" }],
    };
    apiFetchMock.mockResolvedValue(envelope);

    await expect(listBranches()).resolves.toEqual(envelope);
    expect(apiFetchMock).toHaveBeenCalledWith("/api/v1/branches/");
  });

  it("fetches a server pagination URL unchanged", async () => {
    const envelope = { count: 0, next: null, previous: null, results: [] };
    apiFetchMock.mockResolvedValue(envelope);

    await expect(fetchPage("/api/v1/products/?page=2&search=amoxicillin")).resolves.toEqual(
      envelope,
    );
    expect(apiFetchMock).toHaveBeenCalledWith("/api/v1/products/?page=2&search=amoxicillin");
  });

  it("propagates an ApiRequestError", async () => {
    const error = new ApiRequestError(400, "invalid_parameter", "bad branch");
    apiFetchMock.mockRejectedValue(error);

    await expect(listBranches()).rejects.toBe(error);
  });
});
