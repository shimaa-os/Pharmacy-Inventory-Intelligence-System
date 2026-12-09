import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { strings } from "@/lib/strings";

import { FreshnessBadge } from "./freshness-badge";

describe("the freshness badge", () => {
  it.each([
    ["fresh", strings.freshness.fresh],
    ["stale", strings.freshness.stale],
    ["unknown", strings.freshness.unknown],
  ])("renders the %s state with its label", (freshness, label) => {
    render(<FreshnessBadge freshness={freshness} issue={null} />);

    expect(screen.getByText(label)).toBeTruthy();
  });

  it("shows the issue as supporting text", () => {
    render(<FreshnessBadge freshness="stale" issue="missing_as_of" />);

    expect(screen.getByText(strings.issues.missing_as_of)).toBeTruthy();
  });

  it("falls back to the neutral state for an unexpected freshness value", () => {
    render(<FreshnessBadge freshness="mystery" issue="unexpected" />);

    expect(screen.getByText(strings.freshness.unknown)).toBeTruthy();
    expect(screen.getByText(strings.issues.unknown)).toBeTruthy();
  });

  it("shows no supporting text without an issue", () => {
    render(<FreshnessBadge freshness="fresh" issue={null} />);

    expect(screen.queryByText(strings.issues.missing_as_of)).toBeNull();
  });
});
