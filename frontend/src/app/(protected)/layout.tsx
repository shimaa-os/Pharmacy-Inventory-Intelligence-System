"use client";

import type { ReactNode } from "react";

import { SessionGate } from "@/components/session-gate";

/**
 * The single session gate of the protected route group (P3 batch C plan, section 2). The layout
 * stays mounted across client-side navigation, so `me()` runs once per page load rather than once
 * per protected page.
 */
export default function ProtectedLayout({ children }: { children: ReactNode }) {
  return <SessionGate>{children}</SessionGate>;
}
