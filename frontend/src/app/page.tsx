"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ApiRequestError } from "@/lib/api";
import { logout, me, type SessionUser } from "@/lib/auth";
import { strings } from "@/lib/strings";

import styles from "./ui.module.css";

export default function HomePage() {
  const router = useRouter();
  const [user, setUser] = useState<SessionUser | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    let active = true;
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
        if (caught instanceof ApiRequestError && (caught.status === 401 || caught.status === 403)) {
          // The absolute lifetime says "expired"; an anonymous request keeps the documented 403.
          const reason = caught.status === 401 ? "?reason=expired" : "";
          router.replace(`/login${reason}`);
          return;
        }
        setError(strings.home.loadError);
      });
    return () => {
      active = false;
    };
  }, [router]);

  async function onLogout() {
    setPending(true);
    setError(null);
    try {
      await logout();
    } catch {
      // The session may already be gone; either way the next step is the login page.
    } finally {
      setPending(false);
      router.replace("/login");
    }
  }

  if (error) {
    return (
      <section className={styles.card}>
        <h1>{strings.home.title}</h1>
        <p className={`${styles.message} ${styles.error}`} role="alert">
          {error}
        </p>
      </section>
    );
  }

  if (!user) {
    return (
      <section className={styles.card}>
        <h1>{strings.home.title}</h1>
        <p className={`${styles.message} ${styles.info}`} role="status">
          {strings.home.loading}
        </p>
      </section>
    );
  }

  return (
    <section className={styles.card}>
      <h1>{strings.home.title}</h1>
      <div className={styles.session}>
        <p>
          {strings.home.signedInAs} <span className={styles.email}>{user.email}</span>
        </p>
        <button className={styles.primary} type="button" onClick={onLogout} disabled={pending}>
          {pending ? strings.home.loggingOut : strings.home.logout}
        </button>
      </div>
    </section>
  );
}
