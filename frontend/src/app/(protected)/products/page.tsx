"use client";

import { type FormEvent, useEffect, useState } from "react";

import { LoadError } from "@/components/load-error";
import { Pagination } from "@/components/pagination";
import { SessionGate } from "@/components/session-gate";
import styles from "@/components/views.module.css";
import { fetchPage, productsUrl, type Page, type Product } from "@/lib/inventory";
import { strings } from "@/lib/strings";

export default function ProductsPage() {
  return (
    <SessionGate>
      <ProductList />
    </SessionGate>
  );
}

function ProductList() {
  const [search, setSearch] = useState("");
  const [term, setTerm] = useState("");
  const [url, setUrl] = useState(productsUrl(""));
  const [page, setPage] = useState<Page<Product> | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setFailed(false);
    setPage(null);
    fetchPage<Product>(url)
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
  }, [url, attempt]);

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setTerm(search);
    setUrl(productsUrl(search));
    setAttempt((count) => count + 1);
  }

  function navigate(target: string) {
    setUrl(target);
    setAttempt((count) => count + 1);
  }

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
      <h1>{strings.products.title}</h1>
      <p className={styles.subtitle}>{strings.products.subtitle}</p>

      <form className={styles.search} role="search" onSubmit={onSubmit}>
        <label htmlFor="product-search">{strings.products.searchLabel}</label>
        <input
          id="product-search"
          name="search"
          type="search"
          value={search}
          placeholder={strings.products.searchPlaceholder}
          onChange={(event) => setSearch(event.target.value)}
        />
        <button className={styles.primary} type="submit">
          {strings.products.searchAction}
        </button>
      </form>

      {page.results.length === 0 ? (
        <p className={styles.notice}>
          {term.trim() ? strings.products.noMatch : strings.products.empty}
        </p>
      ) : (
        <table className={styles.table}>
          <caption className={styles.caption}>{strings.products.tableLabel}</caption>
          <thead>
            <tr>
              <th scope="col">{strings.products.name}</th>
              <th scope="col">{strings.products.dosageForm}</th>
              <th scope="col">{strings.products.route}</th>
            </tr>
          </thead>
          <tbody>
            {page.results.map((product) => (
              <tr key={product.product_id}>
                <th scope="row">{product.name}</th>
                <td>{product.dosage_form}</td>
                <td>{product.route}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <Pagination next={page.next} previous={page.previous} onNavigate={navigate} />
    </section>
  );
}
