import { useMemo, useState } from "react";
import type { Supplier } from "../types";
import { KpiCard } from "../components/KpiCard";
import { SelectField } from "../components/SelectField";
import { StatusPill } from "../components/StatusLabels";
import { formatDays, usePlannerData } from "../data/usePlannerData";

const SAMPLE_SIZE = 40;

function supplierStatus(s: Supplier): "Excellent" | "Good" | "Busy" | "Average" {
  const relRaw = s.reliability;
  const rel = typeof relRaw === "number" && !Number.isNaN(relRaw) ? relRaw : null;
  const pending = Math.max(0, Math.trunc(s.active_orders ?? 0));
  if (rel !== null && rel >= 0.97 && pending === 0) return "Excellent";
  if (rel !== null && rel >= 0.9 && pending < 200) return "Good";
  if (pending >= 200) return "Busy";
  return "Average";
}

function normalizeRow(s: Supplier): Supplier {
  return { ...s, status: supplierStatus(s) };
}

function kpisFromList(list: Supplier[]) {
  const total_suppliers = list.length;
  const active_orders_total = list.reduce(
    (acc, s) => acc + (s.active_orders ?? 0),
    0,
  );
  const withLt = list.filter((s) => typeof s.lead_time_days === "number");
  const avg_lead_time_days =
    withLt.length > 0
      ? round1(
          withLt.reduce((a, s) => a + (s.lead_time_days as number), 0) /
            withLt.length,
        )
      : null;
  return { total_suppliers, active_orders_total, avg_lead_time_days };
}

function round1(v: number): number {
  return Math.round(v * 10) / 10;
}

export function SuppliersPage() {
  const { suppliers, suppliersByStore, productToSupplier, rows, loading, error } =
    usePlannerData();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [productFilter, setProductFilter] = useState<string>("");
  const [storeFilter, setStoreFilter] = useState<string>("");

  const productOptions = useMemo(
    () =>
      Array.from(new Set(rows.map((r) => r.product_id)))
        .sort()
        .map((v) => ({ value: v, label: v })),
    [rows],
  );

  const storeOptions = useMemo(
    () =>
      Array.from(new Set(rows.map((r) => r.store_id)))
        .sort()
        .map((v) => ({ value: v, label: v })),
    [rows],
  );

  const highlightedSupplierForSelection = useMemo(() => {
    if (!productFilter || !productToSupplier) return null;
    const supId = productToSupplier[productFilter];
    if (!supId) return null;
    return (suppliers?.suppliers ?? []).find((s) => s.supplier_id === supId) ?? null;
  }, [productFilter, productToSupplier, suppliers]);

  const filteredList = useMemo<Supplier[]>(() => {
    const baseAll = suppliers?.suppliers ?? [];
    let raw: Supplier[];
    if (!productFilter && !storeFilter) {
      raw = baseAll.slice();
    } else if (storeFilter && productFilter) {
      const key = `${productFilter}__${storeFilter}`;
      raw = suppliersByStore?.by_product_store?.[key] ?? [];
    } else if (storeFilter) {
      raw = suppliersByStore?.by_store?.[storeFilter] ?? [];
    } else {
      const supId = productToSupplier?.[productFilter];
      if (!supId) raw = [];
      else {
        const one = baseAll.find((s) => s.supplier_id === supId);
        raw = one ? [one] : [];
      }
    }
    return raw.map((s) => normalizeRow(s));
  }, [productFilter, storeFilter, suppliers, suppliersByStore, productToSupplier]);

  const visibleList = useMemo(
    () => filteredList.slice(0, SAMPLE_SIZE),
    [filteredList],
  );

  const filteredKpis = useMemo(() => kpisFromList(filteredList), [filteredList]);

  const active = useMemo(() => {
    const source = filteredList;
    const pref = highlightedSupplierForSelection
      ? highlightedSupplierForSelection
      : selectedId
        ? source.find((s) => s.supplier_id === selectedId) ?? null
        : null;
    if (pref) {
      const inList = source.find((s) => s.supplier_id === pref.supplier_id);
      if (inList) return inList;
      return pref;
    }
    return source[0] ?? null;
  }, [highlightedSupplierForSelection, selectedId, filteredList]);

  if (loading) {
    return <p className="animate-fade text-ink-soft">Loading suppliers…</p>;
  }

  if (error) {
    return <p className="text-alert">{error}</p>;
  }

  if (!suppliers) {
    return (
      <p className="text-ink-soft">
        Supplier data is not available yet. Re-run the frontend data sync.
      </p>
    );
  }

  const kpis = filteredKpis;
  const empty = filteredList.length === 0;

  return (
    <div className="animate-fade">
      <header className="max-w-2xl">
        <p className="text-sm font-medium uppercase tracking-[0.14em] text-sea">
          Suppliers
        </p>
        <h1 className="mt-2 font-display text-3xl font-bold text-ink md:text-4xl">
          Who supplies what, and when they deliver
        </h1>
        <p className="mt-3 text-base leading-relaxed text-ink-soft md:text-lg">
          Check supplier lead time, pending orders and the products they supply.
          Lead time is important because it shapes how much safety stock we carry
          before we place a replenishment order.
        </p>
      </header>

      <section className="mt-8 grid gap-4 md:grid-cols-3">
        <KpiCard
          label="Total suppliers"
          value={kpis.total_suppliers}
          tone="success"
        />
        <KpiCard
          label="Active orders"
          value={kpis.active_orders_total}
          tone={(kpis.active_orders_total ?? 0) > 2000 ? "warn" : "default"}
        />
        <KpiCard
          label="Average lead time"
          value={
            kpis.avg_lead_time_days === undefined ||
            kpis.avg_lead_time_days === null
              ? "N/A"
              : formatDays(kpis.avg_lead_time_days)
          }
        />
      </section>

      {productOptions.length > 0 ? (
        <section className="mt-8 grid gap-4 md:grid-cols-2 md:gap-6">
          <SelectField
            label="Product (optional)"
            value={productFilter}
            placeholder="All products"
            options={productOptions}
            onChange={(next) => setProductFilter(next)}
          />
          <SelectField
            label="Store (optional)"
            value={storeFilter}
            placeholder="All stores"
            options={storeOptions}
            onChange={(next) => setStoreFilter(next)}
          />
        </section>
      ) : null}

      {highlightedSupplierForSelection ? (
        <section className="mt-4 rounded-lg border border-sea/30 bg-sea/5 p-4 text-sm text-ink">
          <p>
            <span className="font-semibold text-sea">{productFilter}</span> is
            supplied by{" "}
            <span className="font-semibold">
              {highlightedSupplierForSelection.supplier_name ??
                highlightedSupplierForSelection.supplier_id}
            </span>{" "}
            — lead time{" "}
            <span className="font-semibold">
              {formatDays(highlightedSupplierForSelection.lead_time_days ?? null)}
            </span>
            .
          </p>
        </section>
      ) : null}

      <section className="mt-8 overflow-x-auto">
        <table className="w-full min-w-[640px] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-line text-ink-soft">
              <th className="py-3 pr-4 font-medium">Supplier</th>
              <th className="py-3 pr-4 font-medium">Lead Time</th>
              <th className="py-3 pr-4 font-medium">Active Orders</th>
              <th className="py-3 pr-4 font-medium">Products Supplied</th>
              <th className="py-3 font-medium">Status</th>
            </tr>
          </thead>
          <tbody>
            {empty ? (
              <tr>
                <td
                  colSpan={5}
                  className="py-10 text-center text-sm text-ink-soft"
                >
                  No supplier data available for this store.
                </td>
              </tr>
            ) : (
              visibleList.map((sup) => {
                const selected = active?.supplier_id === sup.supplier_id;
                return (
                  <tr
                    key={sup.supplier_id}
                    className={[
                      "cursor-pointer border-b border-line/80 transition",
                      selected ? "bg-mist/70" : "hover:bg-mist/30",
                    ].join(" ")}
                    onClick={() =>
                      setSelectedId(selected ? null : sup.supplier_id)
                    }
                  >
                    <td className="py-4 pr-4">
                      <p className="font-semibold text-ink">
                        {sup.supplier_name ?? sup.supplier_id}
                      </p>
                      <p className="text-xs text-ink-soft">{sup.supplier_id}</p>
                    </td>
                    <td className="py-4 pr-4 text-ink">
                      {formatDays(sup.lead_time_days ?? null)}
                    </td>
                    <td className="py-4 pr-4 text-ink">
                      {sup.active_orders ?? 0}
                    </td>
                    <td className="py-4 pr-4 text-ink">
                      {sup.n_products_supplied ?? 0}
                    </td>
                    <td className="py-4">
                      <StatusPill status={sup.status} />
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
        {!empty && filteredList.length > SAMPLE_SIZE ? (
          <p className="mt-2 text-xs text-ink-soft">
            Showing {SAMPLE_SIZE} of {filteredList.length} suppliers.
          </p>
        ) : null}
      </section>

      {active ? (
        <section className="mt-10 grid gap-8 border-t border-line pt-8 lg:grid-cols-[220px_1fr]">
          <div>
            <p className="text-sm font-medium uppercase tracking-[0.14em] text-sea">
              Supplier detail
            </p>
            <h2 className="mt-2 font-display text-2xl font-bold text-ink">
              {active.supplier_name ?? active.supplier_id}
            </h2>
            <div className="mt-2">
              <StatusPill status={active.status} />
            </div>
          </div>

          <dl className="grid gap-4 sm:grid-cols-2">
            <div>
              <dt className="text-sm text-ink-soft">Supplier</dt>
              <dd className="mt-1 text-base font-semibold text-ink">
                {active.supplier_id}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-ink-soft">Lead Time</dt>
              <dd className="mt-1 text-base font-semibold text-ink">
                {formatDays(active.lead_time_days ?? null)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-ink-soft">Active Orders</dt>
              <dd className="mt-1 text-base font-semibold text-ink">
                {active.active_orders ?? 0}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-ink-soft">Products Supplied</dt>
              <dd className="mt-1 text-base font-semibold text-ink">
                {active.n_products_supplied ?? 0}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-ink-soft">Status</dt>
              <dd className="mt-1 text-base font-semibold text-ink">
                {active.status ?? "N/A"}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-ink-soft">City</dt>
              <dd className="mt-1 text-base font-semibold text-ink">
                {active.city && active.state
                  ? `${active.city}, ${active.state}`
                  : active.city ?? active.state ?? "Not available"}
              </dd>
            </div>
            <div className="sm:col-span-2">
              <dt className="text-sm text-ink-soft">Products supplied</dt>
              <dd className="mt-1 text-base text-ink">
                {active.products_supplied && active.products_supplied.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {active.products_supplied.slice(0, 40).map((p) => (
                      <span
                        key={p}
                        className="inline-flex items-center rounded-full bg-mist px-2.5 py-0.5 text-xs font-medium text-ink ring-1 ring-inset ring-line"
                      >
                        {p}
                      </span>
                    ))}
                    {active.products_supplied.length > 40 ? (
                      <span className="text-xs text-ink-soft">
                        +{active.products_supplied.length - 40} more
                      </span>
                    ) : null}
                  </div>
                ) : (
                  <span className="text-ink-soft">Not available</span>
                )}
              </dd>
            </div>
          </dl>
        </section>
      ) : null}
    </div>
  );
}
