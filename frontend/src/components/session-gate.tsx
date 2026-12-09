"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { LoadError } from "@/components/load-error";
import { ApiRequestError } from "@/lib/api";
import { logout, me, type SessionUser } from "@/lib/auth";
import { strings } from "@/lib/strings";

import styles from "./views.module.css";

/**
 * The single session gate of the protected route group. It calls `me()` once, redirects on the
 * documented `401`/`403` responses, and renders the header so every page shares one sign-out.
 */
export function SessionGate({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<SessionUser | null>(null);
  const [failed, setFailed] = useState(false);
  const [pending, setPending] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setFailed(false);
    me()
      .then((session) => {
        if (active) {
          setUser(session);
        }
      })
      .catch((caught: unknown) => {
        if (!active) {
          return;
        }
        if (caught instanceof ApiRequestError && caught.status === 401) {
          // The absolute lifetime says "expired"; an anonymous request keeps the documented 403.
          router.replace("/login?reason=expired");
          return;
        }
        if (caught instanceof ApiRequestError && caught.status === 403) {
          router.replace("/login");
          return;
        }
        setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [router, attempt]);

  async function onSignOut() {
    setPending(true);
    try {
      await logout();
    } catch {
      // The session may already be gone; either way the next step is the login page.
    } finally {
      setPending(false);
      router.replace("/login");
    }
  }

  if (failed) {
    return <LoadError onRetry={() => setAttempt((count) => count + 1)} />;
  }

  if (user === null) {
    return (
      <p className={styles.notice} role="status">
        {strings.common.loading}
      </p>
    );
  }

  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <Link className={styles.brand} href="/">
          {strings.appName}
        </Link>
        <nav className={styles.nav} aria-label={strings.header.navLabel}>
          <Link href="/">{strings.header.branches}</Link>
          <Link href="/products">{strings.header.products}</Link>
        </nav>
        <div className={styles.account}>
          <span className={styles.email}>{user.email}</span>
          <button className={styles.secondary} type="button" onClick={onSignOut} disabled={pending}>
            {pending ? strings.header.signingOut : strings.header.signOut}
          </button>
        </div>
      </header>
      {children}
    </div>
  );
}
