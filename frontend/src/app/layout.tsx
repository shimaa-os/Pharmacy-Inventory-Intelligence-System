import type { Metadata } from "next";
import type { ReactNode } from "react";

import { strings } from "@/lib/strings";

import "./globals.css";

export const metadata: Metadata = {
  title: strings.appName,
  description: strings.appName,
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <main className="page">{children}</main>
      </body>
    </html>
  );
}
