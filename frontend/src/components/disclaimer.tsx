import { strings } from "@/lib/strings";

import styles from "./views.module.css";

/** The approved "decision support, not clinical advice" statement, rendered in the footer. */
export function Disclaimer() {
  return <p className={styles.disclaimer}>{strings.footer.disclaimer}</p>;
}
