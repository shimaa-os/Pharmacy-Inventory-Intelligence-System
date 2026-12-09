import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiRequestError } from "@/lib/api";
import { logout, me } from "@/lib/auth";
import { strings } from "@/lib/strings";

import { SessionGate } from "./session-gate";

const { replaceMock } = vi.hoisted(() => ({ replaceMock: vi.fn() }));

vi.mock("next/navigation", () => {
  const router = { replace: replaceMock };
  return { useRouter: () => router };
});

vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

vi.mock("@/lib/auth", () => ({
  me: vi.fn(),
  logout: vi.fn(),
}));

const meMock = vi.mocked(me);
const logoutMock = vi.mocked(logout);

beforeEach(() => {
  replaceMock.mockReset();
  meMock.mockReset();
  logoutMock.mockReset();
});

describe("the session gate", () => {
  it("renders the header, the links and the protected children", async () => {
    meMock.mockResolvedValue({ id: 7, email: "pharmacist@example.com" });
    render(
      <SessionGate>
        <p>Protected content</p>
      </SessionGate>,
    );

    expect(await screen.findByText("pharmacist@example.com")).toBeTruthy();
    expect(screen.getByText("Protected content")).toBeTruthy();
    expect(screen.getByRole("link", { name: strings.header.products }).getAttribute("href")).toBe(
      "/products",
    );
    expect(screen.getByRole("link", { name: strings.header.branches }).getAttribute("href")).toBe(
      "/",
    );
  });

  it("redirects to the expired login message on 401", async () => {
    meMock.mockRejectedValue(new ApiRequestError(401, "session_expired", "expired"));
    render(<SessionGate>content</SessionGate>);

    await vi.waitFor(() => expect(replaceMock).toHaveBeenCalledWith("/login?reason=expired"));
  });

  it("redirects to login on 403", async () => {
    meMock.mockRejectedValue(new ApiRequestError(403, "not_authenticated", "anonymous"));
    render(<SessionGate>content</SessionGate>);

    await vi.waitFor(() => expect(replaceMock).toHaveBeenCalledWith("/login"));
  });

  it("shows a retryable error when the API fails for another reason", async () => {
    meMock
      .mockRejectedValueOnce(new ApiRequestError(500, "server_error", "boom"))
      .mockResolvedValueOnce({ id: 7, email: "pharmacist@example.com" });
    const user = userEvent.setup();
    render(<SessionGate>content</SessionGate>);

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(strings.common.loadError);

    await user.click(screen.getByRole("button", { name: strings.common.retry }));

    expect(await screen.findByText("pharmacist@example.com")).toBeTruthy();
    expect(meMock).toHaveBeenCalledTimes(2);
  });

  it("signs out through the API and redirects to login", async () => {
    meMock.mockResolvedValue({ id: 7, email: "pharmacist@example.com" });
    logoutMock.mockResolvedValue();
    const user = userEvent.setup();
    render(<SessionGate>content</SessionGate>);

    await screen.findByText("pharmacist@example.com");
    await user.click(screen.getByRole("button", { name: strings.header.signOut }));

    expect(logoutMock).toHaveBeenCalledOnce();
    expect(replaceMock).toHaveBeenCalledWith("/login");
  });
});
