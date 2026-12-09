import { strings } from "./strings";

/**
 * Formats the server's `as_of` timestamp for display in the pharmacy's timezone (ADR-0012).
 * A missing or unparsable value becomes the neutral "not available" mark; nothing here decides
 * freshness, which always comes from the API.
 */
const FORMATTER = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "Africa/Cairo",
});

export function formatAsOf(value: string | null): string {
  if (value === null) {
    return strings.common.notAvailable;
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return strings.common.notAvailable;
  }
  return FORMATTER.format(date);
}
