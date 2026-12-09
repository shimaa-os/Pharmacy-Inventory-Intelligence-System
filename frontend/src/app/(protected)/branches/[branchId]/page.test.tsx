import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiRequestError } from "@/lib/api";
import { fetchPage, type Page, type Snapshot } from "@/lib/inventory";
import { strings } from "@/lib/strings";

import StockPage from "./page";

vi.mock("next/navigation", () => ({
  useParams: () => ({ branchId: "branch-01-01" }),
}));

vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

vi.mock("@/components/session-gate", () => ({
  SessionGate: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

vi.mock("@/lib/inventory", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/inventory")>();
  return { ...actual, fetchPage: vi.fn() };
});

const fetchPageMock = vi.mocked(fetchPage);

function envelope(results: Snapshot[]): Page<Snapshot> {
  return { count: results.length, next: null, previous: null, results };
}

const FRESH: Snapshot = {
  product_id: "p1",
  product_name: "Amoxicillin 500 mg",
  quantity: 12,
  as_of: "2026-04-01T09:30:00Z",
  freshness: "fresh",
  issue: null,
};
const STALE: Snapshot = {
  product_id: "p2",
  product_name: "Cough Syrup",
  quantity: 3,
  as_of: null,
  freshness: "stale",
  issue: "missing_as_of",
};
const UNKNOWN: Snapshot = {
  product_id: "p3",
  product_name: "Insulin",
  quantity: 0,
  as_of: "2026-04-02T09:30:00Z",
  freshness: "unknown",
  issue: "future_as_of",
};

beforeEach(() => {
  fetchPageMock.mockReset();
});

describe("the stock view", () => {
  it("renders a row per snapshot with the server's freshness and issue", async () => {
    fetchPageMock.mockResolvedValue(envelope([FRESH, STALE, UNKNOWN]));
    render(<StockPage />);

    expect(await screen.findByText(FRESH.product_name)).toBeTruthy();
    expect(fetchPageMock).toHaveBeenCalledWith(
      "/api/v1/inventory/snapshots/?branch=branch-01-01",
    );
    expect(screen.getByText(String(FRESH.quantity))).toBeTruthy();
    expect(screen.getByText("1 Apr 2026, 11:30")).toBeTruthy();
    expect(screen.getByText(strings.common.notAvailable)).toBeTruthy();
    expect(screen.getByText(strings.freshness.fresh)).toBeTruthy();
    expect(screen.getByText(strings.freshness.stale)).toBeTruthy();
    expect(screen.getByText(strings.freshness.unknown)).toBeTruthy();
    expect(screen.getByText(strings.issues.missing_as_of)).toBeTruthy();
    expect(screen.getByText(strings.issues.future_as_of)).toBeTruthy();
    expect(screen.getByRole("link", { name: strings.stock.back }).getAttribute("href")).toBe("/");
  });

  it("shows the empty state", async () => {
    fetchPageMock.mockResolvedValue(envelope([]));
    render(<StockPage />);

    expect(await screen.findByText(strings.stock.empty)).toBeTruthy();
  });

  it("shows the not-found message for an invalid branch", async () => {
    fetchPageMock.mockRejectedValue(new ApiRequestError(400, "invalid_parameter", "bad branch"));
    render(<StockPage />);

    expect(await screen.findByText(strings.stock.notFound)).toBeTruthy();
    expect(screen.getByRole("link", { name: strings.stock.back })).toBeTruthy();
    expect(screen.queryByRole("button", { name: strings.common.retry })).toBeNull();
  });

  it("retries after a server error", async () => {
    fetchPageMock
      .mockRejectedValueOnce(new ApiRequestError(500, "server_error", "boom"))
      .mockResolvedValueOnce(envelope([FRESH]));
    const user = userEvent.setup();
    render(<StockPage />);

    expect((await screen.findByRole("alert")).textContent).toBe(strings.common.loadError);
    await user.click(screen.getByRole("button", { name: strings.common.retry }));

    expect(await screen.findByText(FRESH.product_name)).toBeTruthy();
    expect(fetchPageMock).toHaveBeenCalledTimes(2);
  });
});
