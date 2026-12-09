"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { FreshnessBadge } from "@/components/freshness-badge";
import { LoadError } from "@/components/load-error";
import { Pagination } from "@/components/pagination";
import { SessionGate } from "@/components/session-gate";
import styles from "@/components/views.module.css";
import { ApiRequestError } from "@/lib/api";
import { formatAsOf } from "@/lib/format";
import { fetchPage, snapshotsUrl, type Page, type Snapshot } from "@/lib/inventory";
import { strings } from "@/lib/strings";

export default function StockPage() {
  const params = useParams<{ branchId: string }>();
  const branchId = typeof params.branchId === "string" ? params.branchId : "";
  return (
    <SessionGate>
      <StockList key={branchId} branchId={branchId} />
    </SessionGate>
  );
}

function StockList({ branchId }: { branchId: string }) {
  const [url, setUrl] = useState(snapshotsUrl(branchId));
  const [page, setPage] = useState<Page<Snapshot> | null>(null);
  const [failure, setFailure] = useState<{ status: number } | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setFailure(null);
    setPage(null);
    fetchPage<Snapshot>(url)
      .then((result) => {
        if (active) {
          setPage(result);
        }
      })
      .catch((caught: unknown) => {
        if (active) {
          setFailure({ status: caught instanceof ApiRequestError ? caught.status : 0 });
        }
      });
    return () => {
      active = false;
    };
  }, [url, attempt]);

  const backLink = (
    <Link className={styles.back} href="/">
      {strings.stock.back}
    </Link>
  );

  if (failure !== null) {
    if (failure.status === 400) {
      return (
        <section className={styles.page}>
          {backLink}
          <p className={styles.notice} role="alert">
            {strings.stock.notFound}
          </p>
        </section>
      );
    }
    return (
      <section className={styles.page}>
        {backLink}
        <LoadError onRetry={() => setAttempt((count) => count + 1)} />
      </section>
    );
  }

  if (page === null) {
    return (
      <p className={styles.notice} role="status">
        {strings.common.loading}
      </p>
    );
  }

  return (
    <section className={styles.page}>
      {backLink}
      <h1>{strings.stock.title}</h1>
      <p className={styles.subtitle}>
        {strings.stock.forBranch} <span className={styles.code}>{branchId}</span>
      </p>

      {page.results.length === 0 ? (
        <p className={styles.notice}>{strings.stock.empty}</p>
      ) : (
        <table className={styles.table}>
          <caption className={styles.caption}>{strings.stock.tableLabel}</caption>
          <thead>
            <tr>
              <th scope="col">{strings.stock.product}</th>
              <th scope="col">{strings.stock.quantity}</th>
              <th scope="col">{strings.stock.asOf}</th>
              <th scope="col">{strings.stock.freshness}</th>
            </tr>
          </thead>
          <tbody>
            {page.results.map((snapshot) => (
              <tr key={snapshot.product_id}>
                <th scope="row">{snapshot.product_name}</th>
                <td>{snapshot.quantity}</td>
                <td>{formatAsOf(snapshot.as_of)}</td>
                <td>
                  <FreshnessBadge freshness={snapshot.freshness} issue={snapshot.issue} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <Pagination next={page.next} previous={page.previous} onNavigate={setUrl} />
    </section>
  );
}
