import type { Metadata } from "next";
import type { ReactNode } from "react";

import { strings } from "@/lib/strings";

import styles from "./ui.module.css";
import "./globals.css";

export const metadata: Metadata = {
  title: strings.appName,
  description: strings.appName,
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <main className={styles.page}>{children}</main>
      </body>
    </html>
  );
}
