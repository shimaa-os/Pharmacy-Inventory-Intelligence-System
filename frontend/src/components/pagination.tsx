import { strings } from "@/lib/strings";

import styles from "./views.module.css";

/**
 * Previous/next controls that navigate with the URLs the API returned unchanged, so `page` and
 * `search` can never drift from the pagination contract.
 */
export function Pagination({
  next,
  previous,
  onNavigate,
}: {
  next: string | null;
  previous: string | null;
  onNavigate: (url: string) => void;
}) {
  return (
    <nav className={styles.pagination} aria-label={strings.pagination.navLabel}>
      <button
        className={styles.secondary}
        type="button"
        disabled={previous === null}
        onClick={() => {
          if (previous !== null) {
            onNavigate(previous);
          }
        }}
      >
        {strings.pagination.previous}
      </button>
      <button
        className={styles.secondary}
        type="button"
        disabled={next === null}
        onClick={() => {
          if (next !== null) {
            onNavigate(next);
          }
        }}
      >
        {strings.pagination.next}
      </button>
    </nav>
  );
}
