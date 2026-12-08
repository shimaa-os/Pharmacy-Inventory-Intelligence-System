import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiRequestError } from "@/lib/api";
import { logout, me } from "@/lib/auth";
import { strings } from "@/lib/strings";

import HomePage from "./page";

const { replaceMock } = vi.hoisted(() => ({ replaceMock: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: replaceMock }),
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

describe("the protected page", () => {
  it("shows the signed-in email and signs out", async () => {
    meMock.mockResolvedValue({ id: 7, email: "pharmacist@example.com" });
    logoutMock.mockResolvedValue();
    const user = userEvent.setup();
    render(<HomePage />);

    expect(await screen.findByText("pharmacist@example.com")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: strings.home.logout }));

    expect(logoutMock).toHaveBeenCalledOnce();
    expect(replaceMock).toHaveBeenCalledWith("/login");
  });

  it("redirects to login with the expired message on 401", async () => {
    meMock.mockRejectedValue(new ApiRequestError(401, "session_expired", "expired"));
    render(<HomePage />);

    await vi.waitFor(() => expect(replaceMock).toHaveBeenCalledWith("/login?reason=expired"));
  });

  it("redirects to login without the message on 403", async () => {
    meMock.mockRejectedValue(new ApiRequestError(403, "not_authenticated", "anonymous"));
    render(<HomePage />);

    await vi.waitFor(() => expect(replaceMock).toHaveBeenCalledWith("/login"));
  });

  it("shows a load error when the API fails for another reason", async () => {
    meMock.mockRejectedValue(new ApiRequestError(500, "server_error", "boom"));
    render(<HomePage />);

    await vi.waitFor(() =>
      expect((screen.getByRole("alert").textContent ?? "").includes(strings.home.loadError)).toBe(true),
    );
  });
});
