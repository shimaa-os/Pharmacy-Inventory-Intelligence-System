"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { LoadError } from "@/components/load-error";
import { SessionGate } from "@/components/session-gate";
import styles from "@/components/views.module.css";
import { listBranches, type Branch, type Page } from "@/lib/inventory";
import { strings } from "@/lib/strings";

export default function BranchesPage() {
  return (
    <SessionGate>
      <BranchList />
    </SessionGate>
  );
}

function BranchList() {
  const [page, setPage] = useState<Page<Branch> | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setFailed(false);
    listBranches()
      .then((result) => {
        if (active) {
          setPage(result);
        }
      })
      .catch(() => {
        if (active) {
          setFailed(true);
        }
      });
    return () => {
      active = false;
    };
  }, [attempt]);

  if (failed) {
    return <LoadError onRetry={() => setAttempt((count) => count + 1)} />;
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
      <h1>{strings.branches.title}</h1>
      <p className={styles.subtitle}>{strings.branches.subtitle}</p>
      {page.results.length === 0 ? (
        <p className={styles.notice}>{strings.branches.empty}</p>
      ) : (
        <ul className={styles.branchList}>
          {page.results.map((branch) => (
            <li key={branch.branch_id}>
              <Link
                className={styles.branchLink}
                href={`/branches/${encodeURIComponent(branch.branch_id)}`}
              >
                <span className={styles.branchName}>{branch.name}</span>
                <span className={styles.branchMeta}>{branch.branch_id}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
