import { useMemo, useState } from "react";
import { SelectField } from "../components/SelectField";
import { RiskLabel, StatusPill, UrgencyLabel } from "../components/StatusLabels";
import { formatQty, usePlannerData } from "../data/usePlannerData";
import type { AgentRow } from "../types";

type StepCardProps = {
  index: number;
  title: string;
  subtitle?: string;
  statusLabel?: string;
  body?: React.ReactNode;
  highlight?: boolean;
  last?: boolean;
};

function StepCard({
  index,
  title,
  subtitle,
  statusLabel,
  body,
  highlight,
  last,
}: StepCardProps) {
  return (
    <div className="relative flex flex-col gap-3 md:flex-1">
      <div
        className={[
          "rounded-lg border p-4 shadow-sm ring-1 ring-inset transition",
          highlight
            ? "border-sea/40 bg-sea/5 ring-sea/15"
            : "border-line bg-fog/80 ring-line",
        ].join(" ")}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-ink text-xs font-bold text-fog">
              {index}
            </span>
            <div>
              <p className="font-display text-lg font-bold text-ink">{title}</p>
              {subtitle ? (
                <p className="text-xs text-ink-soft">{subtitle}</p>
              ) : null}
            </div>
          </div>
          <StatusPill status={statusLabel ?? "Available"} />
        </div>
        <div className="mt-4 space-y-2 text-sm">{body}</div>
      </div>
      {last ? null : (
        <div
          className="hidden items-center justify-center pt-2 md:flex md:flex-col"
          aria-hidden="true"
        >
          <div className="h-6 w-px bg-line" />
          <div className="my-1 text-sea">↓</div>
          <div className="h-6 w-px bg-line" />
        </div>
      )}
      {last ? null : (
        <div
          className="flex items-center justify-center gap-3 py-1 md:hidden"
          aria-hidden="true"
        >
          <div className="h-px flex-1 bg-line" />
          <div className="text-sea">↓</div>
          <div className="h-px flex-1 bg-line" />
        </div>
      )}
    </div>
  );
}

function shortExplanation(row?: AgentRow | null): string {
  if (!row) return "Not available";
  if (row.risk_reason) {
    return row.risk_reason.replaceAll("_", " ");
  }
  if (row.adjustment_reasons && row.adjustment_reasons !== "none") {
    return String(row.adjustment_reasons).replaceAll("_", " ");
  }
  return "Stable forecast and inventory position";
}

export function AiAgentsPage() {
  const { rows, loading, error } = usePlannerData();
  const [product, setProduct] = useState<string>("");
  const [store, setStore] = useState<string>("");

  const productOptions = useMemo(
    () =>
      Array.from(new Set(rows.map((r) => r.product_id)))
        .sort()
        .map((v) => ({ value: v, label: v })),
    [rows],
  );

  const storeOptions = useMemo(() => {
    const base = product
      ? rows.filter((r) => r.product_id === product)
      : rows;
    return Array.from(new Set(base.map((r) => r.store_id)))
      .sort()
      .map((v) => ({ value: v, label: v }));
  }, [rows, product]);

  const defaultKey = useMemo(() => {
    if (rows.length === 0) return null;
    const hi = rows.find((r) => (r.reorder_quantity ?? 0) > 0);
    return hi ?? rows[0];
  }, [rows]);

  const selectedProduct = product || defaultKey?.product_id || "";
  const selectedStore =
    store ||
    (product && defaultKey?.product_id === product
      ? rows.find((r) => r.product_id === product)?.store_id
      : defaultKey?.store_id) ||
    "";

  const active = useMemo(
    () =>
      rows.find(
        (r) => r.product_id === selectedProduct && r.store_id === selectedStore,
      ) ?? null,
    [rows, selectedProduct, selectedStore],
  );

  if (loading) {
    return <p className="animate-fade text-ink-soft">Loading agent activity…</p>;
  }

  if (error) {
    return <p className="text-alert">{error}</p>;
  }

  return (
    <div className="animate-fade">
      <header className="max-w-2xl">
        <p className="text-sm font-medium uppercase tracking-[0.14em] text-sea">
          AI Agents
        </p>
        <h1 className="mt-2 font-display text-3xl font-bold text-ink md:text-4xl">
          From forecast to reorder — how the system decides
        </h1>
        <p className="mt-3 text-base leading-relaxed text-ink-soft md:text-lg">
          Our system uses separate AI agents for demand forecasting, risk
          explanation, and replenishment decision. Pick a product and store to
          walk through the flow step by step.
        </p>
      </header>

      <section className="mt-8 grid gap-4 md:grid-cols-2 md:gap-6">
        <SelectField
          label="Product"
          value={selectedProduct}
          options={productOptions}
          placeholder="Pick a product"
          onChange={(next) => {
            setProduct(next);
            const firstStore = rows.find((r) => r.product_id === next)?.store_id;
            setStore(firstStore ?? "");
          }}
        />
        <SelectField
          label="Store"
          value={selectedStore}
          options={storeOptions}
          placeholder="Pick a store"
          onChange={(next) => setStore(next)}
        />
      </section>

      {selectedProduct && selectedStore ? (
        <section className="mt-4 rounded-lg border border-line bg-fog/60 p-4 text-sm text-ink">
          <p>
            Viewing decision flow for{" "}
            <span className="font-semibold">
              {selectedProduct} · {selectedStore}
            </span>
            .
          </p>
        </section>
      ) : null}

      <section className="mt-10 flex flex-col gap-4 md:flex-row md:items-start md:gap-6">
        <StepCard
          index={1}
          title="Demand Forecast"
          subtitle="Agent 1 — demand_forecast"
          statusLabel={active?.adjusted_forecast_7day ? "Completed" : "Not available"}
          highlight
          body={
            <div className="space-y-1.5">
              <div>
                <p className="text-ink-soft">Product</p>
                <p className="font-semibold text-ink">
                  {selectedProduct || "Not available"}
                </p>
              </div>
              <div>
                <p className="text-ink-soft">Store</p>
                <p className="font-semibold text-ink">
                  {selectedStore || "Not available"}
                </p>
              </div>
              <div>
                <p className="text-ink-soft">Forecast</p>
                <p className="text-lg font-semibold text-ink">
                  {active?.adjusted_forecast_7day !== undefined
                    ? `${formatQty(active.adjusted_forecast_7day)} units / 7 days`
                    : "Not available"}
                </p>
              </div>
              {active?.adjustment_reasons &&
              active.adjustment_reasons !== "none" ? (
                <p className="text-xs text-ink-soft">
                  Adjustments: {String(active.adjustment_reasons)}
                </p>
              ) : null}
            </div>
          }
        />

        <StepCard
          index={2}
          title="Explanation & Risk"
          subtitle="Agent 2 — explanation_risk"
          statusLabel={active?.risk_color ? "Completed" : "Not available"}
          body={
            <div className="space-y-1.5">
              <p className="text-ink-soft">Risk</p>
              <RiskLabel risk={active?.risk_color} />
              <p className="mt-2 text-ink-soft">Reason</p>
              <p className="text-sm font-medium text-ink">
                {shortExplanation(active)}
              </p>
            </div>
          }
        />

        <StepCard
          index={3}
          title="Reorder Decision"
          subtitle="Agent 3 — reorder_decision"
          statusLabel={
            active?.reorder_quantity !== undefined ? "Completed" : "Not available"
          }
          last
          body={
            <div className="space-y-1.5">
              <p className="text-ink-soft">Recommended order</p>
              <p className="text-lg font-semibold text-ink">
                {active?.reorder_quantity !== undefined
                  ? `${formatQty(active.reorder_quantity)} units`
                  : "Not available"}
              </p>
              <div className="flex items-center gap-4 pt-1">
                <div>
                  <p className="text-ink-soft">Urgency</p>
                  <UrgencyLabel urgency={active?.urgency} />
                </div>
              </div>
            </div>
          }
        />
      </section>

      <section className="mt-10 border-t border-line pt-6">
        <p className="text-sm font-medium uppercase tracking-[0.14em] text-sea">
          Quick summary
        </p>
        <div className="mt-3 grid gap-4 sm:grid-cols-2 md:grid-cols-3">
          <div className="rounded-md border border-line bg-fog/70 p-3 text-sm">
            <p className="text-xs text-ink-soft">Forecast</p>
            <p className="mt-1 font-semibold text-ink">
              {active?.adjusted_forecast_7day !== undefined
                ? `${formatQty(active.adjusted_forecast_7day)} units`
                : "N/A"}
            </p>
          </div>
          <div className="rounded-md border border-line bg-fog/70 p-3 text-sm">
            <p className="text-xs text-ink-soft">Risk</p>
            <p className="mt-1 font-semibold text-ink">
              {active?.risk_color ?? "N/A"}
            </p>
          </div>
          <div className="rounded-md border border-line bg-fog/70 p-3 text-sm">
            <p className="text-xs text-ink-soft">Reorder</p>
            <p className="mt-1 font-semibold text-ink">
              {active?.reorder_quantity !== undefined
                ? `${formatQty(active.reorder_quantity)} units`
                : "N/A"}
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
