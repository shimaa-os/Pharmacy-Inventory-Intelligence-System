import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiRequestError } from "@/lib/api";
import { listBranches, type Branch, type Page } from "@/lib/inventory";
import { strings } from "@/lib/strings";

import BranchesPage from "./page";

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
  return { ...actual, listBranches: vi.fn() };
});

const listBranchesMock = vi.mocked(listBranches);

function envelope(results: Branch[]): Page<Branch> {
  return { count: results.length, next: null, previous: null, results };
}

const CENTRAL: Branch = { branch_id: "branch-01-01", name: "Central Pharmacy" };
const AIRPORT: Branch = { branch_id: "branch-01-02", name: "Airport Pharmacy" };

beforeEach(() => {
  listBranchesMock.mockReset();
});

describe("the branch list", () => {
  it("shows the loading state first", () => {
    listBranchesMock.mockReturnValue(new Promise(() => undefined));
    render(<BranchesPage />);

    expect(screen.getByRole("status").textContent).toBe(strings.common.loading);
  });

  it("lists the branches with links to their stock views", async () => {
    listBranchesMock.mockResolvedValue(envelope([CENTRAL, AIRPORT]));
    render(<BranchesPage />);

    expect(await screen.findByText(CENTRAL.name)).toBeTruthy();
    expect(screen.getByText(AIRPORT.name)).toBeTruthy();
    expect(screen.getByRole("link", { name: new RegExp(CENTRAL.name) }).getAttribute("href")).toBe(
      "/branches/branch-01-01",
    );
  });

  it("shows the empty state", async () => {
    listBranchesMock.mockResolvedValue(envelope([]));
    render(<BranchesPage />);

    expect(await screen.findByText(strings.branches.empty)).toBeTruthy();
  });

  it("retries after an error", async () => {
    listBranchesMock
      .mockRejectedValueOnce(new ApiRequestError(500, "server_error", "boom"))
      .mockResolvedValueOnce(envelope([CENTRAL]));
    const user = userEvent.setup();
    render(<BranchesPage />);

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(strings.common.loadError);

    await user.click(screen.getByRole("button", { name: strings.common.retry }));

    expect(await screen.findByText(CENTRAL.name)).toBeTruthy();
    expect(listBranchesMock).toHaveBeenCalledTimes(2);
  });
});
