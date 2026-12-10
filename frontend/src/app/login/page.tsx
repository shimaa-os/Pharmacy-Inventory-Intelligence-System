"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { ApiRequestError } from "@/lib/api";
import { login } from "@/lib/auth";
import { strings } from "@/lib/strings";

import styles from "../ui.module.css";

function messageFor(error: unknown): string {
  if (!(error instanceof ApiRequestError)) {
    return strings.login.unexpected;
  }
  if (error.status === 0) {
    return strings.login.network;
  }
  if (error.status === 400) {
    return strings.login.validation;
  }
  if (error.status === 401) {
    return strings.login.wrongCredentials;
  }
  if (error.status === 429) {
    return strings.login.tooManyAttempts;
  }
  return strings.login.unexpected;
}

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    // The smoke test waits for this flag instead of racing React hydration. Without hydration the
    // form must never fall back to a GET: that would put the password in the URL and history.
    setHydrated(true);
    // A redirect from the protected page carries the reason in the query string; the login page
    // is the only reader, so no server component and no Suspense boundary is needed.
    const reason = new URLSearchParams(window.location.search).get("reason");
    if (reason === "expired") {
      setInfo(strings.login.expired);
    }
  }, []);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setInfo(null);

    if (!email.trim()) {
      setError(strings.login.emptyEmail);
      return;
    }
    if (!password) {
      setError(strings.login.emptyPassword);
      return;
    }

    setPending(true);
    setError(null);
    try {
      await login(email.trim(), password);
      router.replace("/");
    } catch (caught) {
      setError(messageFor(caught));
    } finally {
      setPending(false);
    }
  }

  return (
    <section className={styles.card}>
      <h1>{strings.login.title}</h1>
      <p className={styles.subtitle}>{strings.login.subtitle}</p>

      {info ? (
        <p className={`${styles.message} ${styles.info}`} role="status">
          {info}
        </p>
      ) : null}
      {error ? (
        <p className={`${styles.message} ${styles.error}`} role="alert">
          {error}
        </p>
      ) : null}

      <form method="post" data-hydrated={hydrated ? "true" : "false"} onSubmit={onSubmit} noValidate>
        <div className={styles.field}>
          <label htmlFor="email">{strings.login.emailLabel}</label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="username"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            disabled={pending}
          />
        </div>

        <div className={styles.field}>
          <label htmlFor="password">{strings.login.passwordLabel}</label>
          <input
            id="password"
            name="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            disabled={pending}
          />
        </div>

        <button className={styles.primary} type="submit" disabled={pending}>
          {pending ? strings.login.submitting : strings.login.submit}
        </button>
      </form>
    </section>
  );
}
