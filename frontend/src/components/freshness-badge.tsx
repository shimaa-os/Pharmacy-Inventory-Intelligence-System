import { strings } from "@/lib/strings";

import styles from "./views.module.css";

const FRESHNESS_TEXT: Record<string, string> = {
  fresh: strings.freshness.fresh,
  stale: strings.freshness.stale,
  unknown: strings.freshness.unknown,
};

const FRESHNESS_CLASS: Record<string, string> = {
  fresh: styles.fresh,
  stale: styles.stale,
  unknown: styles.neutral,
};

const ISSUE_TEXT: Record<string, string> = {
  missing_as_of: strings.issues.missing_as_of,
  invalid_as_of: strings.issues.invalid_as_of,
  future_as_of: strings.issues.future_as_of,
};

/**
 * Renders only what the API returned: the badge comes from `freshness`, and an unknown value
 * falls back to the neutral state instead of guessing. `issue` is supporting text, never a
 * client-side judgement.
 */
export function FreshnessBadge({ freshness, issue }: { freshness: string; issue: string | null }) {
  const className = FRESHNESS_CLASS[freshness] ?? styles.neutral;
  return (
    <div className={styles.freshness}>
      <span className={`${styles.badge} ${className}`}>
        {FRESHNESS_TEXT[freshness] ?? strings.freshness.unknown}
      </span>
      {issue ? (
        <span className={styles.issue}>{ISSUE_TEXT[issue] ?? strings.issues.unknown}</span>
      ) : null}
    </div>
  );
}
