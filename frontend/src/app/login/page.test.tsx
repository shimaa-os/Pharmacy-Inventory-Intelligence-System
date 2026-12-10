import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiRequestError } from "@/lib/api";
import { login } from "@/lib/auth";
import { strings } from "@/lib/strings";

import LoginPage from "./page";

const { replaceMock } = vi.hoisted(() => ({ replaceMock: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: replaceMock }),
}));

vi.mock("@/lib/auth", () => ({
  login: vi.fn(),
}));

const loginMock = vi.mocked(login);

function input(label: string): HTMLInputElement {
  return screen.getByLabelText(label) as HTMLInputElement;
}

function button(name: string): HTMLButtonElement {
  return screen.getByRole("button", { name }) as HTMLButtonElement;
}

function alertText(): string {
  return screen.getByRole("alert").textContent ?? "";
}

async function fillAndSubmit() {
  const user = userEvent.setup();
  await user.type(input(strings.login.emailLabel), "pharmacist@example.com");
  await user.type(input(strings.login.passwordLabel), "correct-horse-battery-9");
  await user.click(button(strings.login.submit));
}

beforeEach(() => {
  replaceMock.mockReset();
  loginMock.mockReset();
  window.history.replaceState({}, "", "/login");
});

describe("the login form", () => {
  it("idle: renders the fields and an enabled button", () => {
    render(<LoginPage />);

    expect(input(strings.login.emailLabel).disabled).toBe(false);
    expect(input(strings.login.passwordLabel).disabled).toBe(false);
    expect(button(strings.login.submit).disabled).toBe(false);
    expect(screen.queryByRole("alert")).toBeNull();

    const form = document.querySelector("form");
    expect(form?.method).toBe("post");
    expect(form?.getAttribute("data-hydrated")).toBe("true");
  });

  it("pending: disables the form and says it is signing in", async () => {
    loginMock.mockReturnValue(new Promise(() => {}));
    render(<LoginPage />);

    await fillAndSubmit();

    expect(loginMock).toHaveBeenCalledWith("pharmacist@example.com", "correct-horse-battery-9");
    expect(button(strings.login.submitting).disabled).toBe(true);
    expect(input(strings.login.emailLabel).disabled).toBe(true);
  });

  it("wrong password: shows the credentials message and stays on the page", async () => {
    loginMock.mockRejectedValue(
      new ApiRequestError(401, "authentication_failed", "Incorrect authentication credentials."),
    );
    render(<LoginPage />);

    await fillAndSubmit();

    await vi.waitFor(() => expect(alertText()).toContain(strings.login.wrongCredentials));
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it("validation error: shows the validation message", async () => {
    loginMock.mockRejectedValue(new ApiRequestError(400, "validation_error", "Invalid"));
    render(<LoginPage />);

    await fillAndSubmit();

    await vi.waitFor(() => expect(alertText()).toContain(strings.login.validation));
  });

  it("network error: shows the connection message", async () => {
    loginMock.mockRejectedValue(new ApiRequestError(0, "network_error", "offline"));
    render(<LoginPage />);

    await fillAndSubmit();

    await vi.waitFor(() => expect(alertText()).toContain(strings.login.network));
  });

  it("rejects empty fields before calling the API", async () => {
    const user = userEvent.setup();
    render(<LoginPage />);

    await user.click(button(strings.login.submit));

    await vi.waitFor(() => expect(alertText()).toContain(strings.login.emptyEmail));
    expect(loginMock).not.toHaveBeenCalled();
  });

  it("explains an expired session after the redirect", () => {
    window.history.replaceState({}, "", "/login?reason=expired");
    render(<LoginPage />);

    expect(screen.getByRole("status").textContent ?? "").toContain(strings.login.expired);
  });

  it("signs in and redirects to the protected page", async () => {
    loginMock.mockResolvedValue({ id: 1, email: "pharmacist@example.com" });
    render(<LoginPage />);

    await fillAndSubmit();

    await vi.waitFor(() => expect(replaceMock).toHaveBeenCalledWith("/"));
  });
});
