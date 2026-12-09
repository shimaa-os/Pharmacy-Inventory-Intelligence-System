import { strings } from "@/lib/strings";

import styles from "./views.module.css";

/** A retryable error state shared by the lists and the session gate. */
export function LoadError({ onRetry }: { onRetry: () => void }) {
  return (
    <section className={styles.notice}>
      <p role="alert">{strings.common.loadError}</p>
      <button className={styles.secondary} type="button" onClick={onRetry}>
        {strings.common.retry}
      </button>
    </section>
  );
}
