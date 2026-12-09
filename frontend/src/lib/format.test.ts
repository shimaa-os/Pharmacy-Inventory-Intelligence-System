import { describe, expect, it } from "vitest";

import { formatAsOf } from "./format";
import { strings } from "./strings";

describe("formatAsOf", () => {
  it("formats in the pharmacy timezone", () => {
    // 09:30 UTC is 11:30 in Cairo (UTC+2 in April).
    expect(formatAsOf("2026-04-01T09:30:00Z")).toBe("1 Apr 2026, 11:30");
  });

  it("renders the neutral mark for a missing timestamp", () => {
    expect(formatAsOf(null)).toBe(strings.common.notAvailable);
  });

  it("renders the neutral mark for an unparsable timestamp", () => {
    expect(formatAsOf("not-a-date")).toBe(strings.common.notAvailable);
  });
});
