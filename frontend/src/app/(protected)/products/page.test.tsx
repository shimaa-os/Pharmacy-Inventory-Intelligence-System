import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiRequestError } from "@/lib/api";
import { fetchPage, type Page, type Product } from "@/lib/inventory";
import { strings } from "@/lib/strings";

import ProductsPage from "./page";

vi.mock("@/lib/inventory", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/inventory")>();
  return { ...actual, fetchPage: vi.fn() };
});

const fetchPageMock = vi.mocked(fetchPage);

function envelope(
  results: Product[],
  next: string | null = null,
  previous: string | null = null,
): Page<Product> {
  return { count: results.length, next, previous, results };
}

const AMOXICILLIN: Product = {
  product_id: "p1",
  name: "Amoxicillin 500 mg",
  dosage_form: "Capsule",
  route: "Oral",
};
const COUGH: Product = {
  product_id: "p2",
  name: "Cough Syrup",
  dosage_form: "Syrup",
  route: "Oral",
};

beforeEach(() => {
  fetchPageMock.mockReset();
});

describe("the product list", () => {
  it("renders the first page from the API", async () => {
    fetchPageMock.mockResolvedValue(envelope([AMOXICILLIN]));
    render(<ProductsPage />);

    expect(await screen.findByText(AMOXICILLIN.name)).toBeTruthy();
    expect(screen.getByText(AMOXICILLIN.dosage_form)).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: strings.products.route })).toBeTruthy();
    expect(fetchPageMock).toHaveBeenCalledWith("/api/v1/products/");
  });

  it("submits the trimmed, encoded search and shows the new results", async () => {
    fetchPageMock
      .mockResolvedValueOnce(envelope([AMOXICILLIN]))
      .mockResolvedValueOnce(envelope([COUGH]));
    const user = userEvent.setup();
    render(<ProductsPage />);

    await screen.findByText(AMOXICILLIN.name);
    await user.type(screen.getByLabelText(strings.products.searchLabel), "cough syrup");
    await user.click(screen.getByRole("button", { name: strings.products.searchAction }));

    expect(await screen.findByText(COUGH.name)).toBeTruthy();
    expect(fetchPageMock).toHaveBeenLastCalledWith("/api/v1/products/?search=cough%20syrup");
  });

  it("starts a new search at page 1", async () => {
    fetchPageMock
      .mockResolvedValueOnce(envelope([AMOXICILLIN], "/api/v1/products/?page=2"))
      .mockResolvedValueOnce(envelope([COUGH], null, "/api/v1/products/?page=1"))
      .mockResolvedValueOnce(envelope([AMOXICILLIN]));
    const user = userEvent.setup();
    render(<ProductsPage />);

    await screen.findByText(AMOXICILLIN.name);
    await user.click(screen.getByRole("button", { name: strings.pagination.next }));
    await screen.findByText(COUGH.name);

    await user.type(screen.getByLabelText(strings.products.searchLabel), "amoxicillin");
    await user.click(screen.getByRole("button", { name: strings.products.searchAction }));

    expect(await screen.findByText(AMOXICILLIN.name)).toBeTruthy();
    expect(fetchPageMock).toHaveBeenLastCalledWith("/api/v1/products/?search=amoxicillin");
  });

  it("follows the server next and previous URLs", async () => {
    fetchPageMock
      .mockResolvedValueOnce(envelope([AMOXICILLIN], "/api/v1/products/?page=2"))
      .mockResolvedValueOnce(envelope([COUGH], null, "/api/v1/products/?page=1"))
      .mockResolvedValueOnce(envelope([AMOXICILLIN]));
    const user = userEvent.setup();
    render(<ProductsPage />);

    await screen.findByText(AMOXICILLIN.name);
    await user.click(screen.getByRole("button", { name: strings.pagination.next }));

    await vi.waitFor(() =>
      expect(fetchPageMock).toHaveBeenLastCalledWith("/api/v1/products/?page=2"),
    );
    expect(await screen.findByText(COUGH.name)).toBeTruthy();

    await user.click(screen.getByRole("button", { name: strings.pagination.previous }));

    await vi.waitFor(() =>
      expect(fetchPageMock).toHaveBeenLastCalledWith("/api/v1/products/?page=1"),
    );
    expect(await screen.findByText(AMOXICILLIN.name)).toBeTruthy();
  });

  it("distinguishes an empty catalogue from an empty search", async () => {
    fetchPageMock.mockResolvedValueOnce(envelope([])).mockResolvedValueOnce(envelope([]));
    const user = userEvent.setup();
    render(<ProductsPage />);

    expect(await screen.findByText(strings.products.empty)).toBeTruthy();

    await user.type(screen.getByLabelText(strings.products.searchLabel), "zzz");
    await user.click(screen.getByRole("button", { name: strings.products.searchAction }));

    expect(await screen.findByText(strings.products.noMatch)).toBeTruthy();
  });

  it("retries after an error", async () => {
    fetchPageMock
      .mockRejectedValueOnce(new ApiRequestError(500, "server_error", "boom"))
      .mockResolvedValueOnce(envelope([AMOXICILLIN]));
    const user = userEvent.setup();
    render(<ProductsPage />);

    expect((await screen.findByRole("alert")).textContent).toBe(strings.common.loadError);
    await user.click(screen.getByRole("button", { name: strings.common.retry }));

    expect(await screen.findByText(AMOXICILLIN.name)).toBeTruthy();
    expect(fetchPageMock).toHaveBeenCalledTimes(2);
  });
});
