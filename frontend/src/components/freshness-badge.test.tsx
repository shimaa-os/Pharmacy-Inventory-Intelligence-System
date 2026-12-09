import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { strings } from "@/lib/strings";

import { FreshnessBadge } from "./freshness-badge";
import styles from "./views.module.css";

describe("the freshness badge", () => {
  it.each([
    ["fresh", strings.freshness.fresh, styles.fresh],
    ["stale", strings.freshness.stale, styles.stale],
    ["unknown", strings.freshness.unknown, styles.neutral],
  ])("renders the %s state with its label and class", (freshness, label, expectedClass) => {
    render(<FreshnessBadge freshness={freshness} issue={null} />);

    const badge = screen.getByText(label);
    expect(badge).toBeTruthy();
    expect(badge.classList.contains(expectedClass)).toBe(true);
  });

  it("shows the issue as supporting text", () => {
    render(<FreshnessBadge freshness="stale" issue="missing_as_of" />);

    expect(screen.getByText(strings.issues.missing_as_of)).toBeTruthy();
  });

  it("falls back to the neutral state for an unexpected freshness value", () => {
    render(<FreshnessBadge freshness="mystery" issue="unexpected" />);

    const badge = screen.getByText(strings.freshness.unknown);
    expect(badge.classList.contains(styles.neutral)).toBe(true);
    expect(screen.getByText(strings.issues.unknown)).toBeTruthy();
  });

  it("shows no supporting text without an issue", () => {
    render(<FreshnessBadge freshness="fresh" issue={null} />);

    expect(screen.queryByText(strings.issues.missing_as_of)).toBeNull();
  });
});
