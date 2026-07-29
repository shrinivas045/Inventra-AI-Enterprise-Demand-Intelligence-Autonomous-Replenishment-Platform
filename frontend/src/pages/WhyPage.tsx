import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { RiskLabel } from "../components/StatusLabels";
import { formatPct, formatQty, usePlannerData } from "../data/usePlannerData";

export function WhyPage() {
  const { rows, loading, error } = usePlannerData();
  const [params] = useSearchParams();
  const focus = params.get("focus");
  const [pickedKey, setPickedKey] = useState<string | null>(null);

  const sorted = useMemo(() => {
    const copy = [...rows];
    copy.sort((a, b) => {
      const order = { Red: 0, Yellow: 1, Green: 2 } as Record<string, number>;
      return (order[a.risk_color ?? ""] ?? 9) - (order[b.risk_color ?? ""] ?? 9);
    });
    return copy;
  }, [rows]);

  const activeKey =
    pickedKey ??
    (focus && sorted.some((r) => `${r.product_id}__${r.store_id}` === focus)
      ? focus
      : sorted[0]
        ? `${sorted[0].product_id}__${sorted[0].store_id}`
        : null);

  const active =
    sorted.find((r) => `${r.product_id}__${r.store_id}` === activeKey) ??
    sorted[0];

  if (loading) {
    return <p className="animate-fade text-ink-soft">Loading explanations…</p>;
  }

  if (error) {
    return <p className="text-alert">{error}</p>;
  }

  if (!active) {
    return <p className="text-ink-soft">No explanations available yet.</p>;
  }

  return (
    <div className="animate-fade">
      <header className="max-w-2xl">
        <p className="text-sm font-medium uppercase tracking-[0.14em] text-sea">
          Why
        </p>
        <h1 className="mt-2 font-display text-3xl font-bold text-ink md:text-4xl">
          The story behind the numbers
        </h1>
        <p className="mt-3 text-base leading-relaxed text-ink-soft md:text-lg">
          Pick a location to see why demand moved and how risk was rated — in
          plain language you can share with your team.
        </p>
      </header>

      <div className="mt-10 grid gap-10 lg:grid-cols-[240px_1fr]">
        <ul className="space-y-1">
          {sorted.map((row) => {
            const key = `${row.product_id}__${row.store_id}`;
            const selected = key === `${active.product_id}__${active.store_id}`;
            return (
              <li key={key}>
                <button
                  type="button"
                  onClick={() => setPickedKey(key)}
                  className={[
                    "w-full rounded-md px-3 py-2 text-left text-sm transition",
                    selected
                      ? "bg-ink text-fog"
                      : "text-ink-soft hover:bg-mist hover:text-ink",
                  ].join(" ")}
                >
                  {row.product_id} · {row.store_id}
                </button>
              </li>
            );
          })}
        </ul>

        <article className="max-w-2xl">
          <h2 className="font-display text-2xl font-bold text-ink">
            {active.product_id} at {active.store_id}
          </h2>
          <p className="mt-2 text-sm text-ink-soft">
            Risk <RiskLabel risk={active.risk_color} />
            {active.risk_reason
              ? ` · ${active.risk_reason.replaceAll("_", " ")}`
              : null}
          </p>

          <p className="mt-6 text-lg leading-relaxed text-ink">
            {active.explanation ||
              "No demand explanation was saved for this location."}
          </p>

          <dl className="mt-8 grid gap-4 sm:grid-cols-2">
            <div>
              <dt className="text-sm text-ink-soft">Recent vs prior sales</dt>
              <dd className="mt-1 text-base font-semibold text-ink">
                {formatPct(active.sales_pct_change_recent_vs_prior)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-ink-soft">7-day forecast</dt>
              <dd className="mt-1 text-base font-semibold text-ink">
                {formatQty(active.adjusted_forecast_7day)} units
              </dd>
            </div>
            <div>
              <dt className="text-sm text-ink-soft">On hand</dt>
              <dd className="mt-1 text-base font-semibold text-ink">
                {formatQty(active.current_inventory)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-ink-soft">Calendar context</dt>
              <dd className="mt-1 text-base font-semibold text-ink">
                {active.is_festival || active.is_holiday
                  ? active.holiday_name || "Festival / holiday"
                  : active.is_promotion
                    ? "Promotion active"
                    : "No special event flagged"}
              </dd>
            </div>
          </dl>
        </article>
      </div>
    </div>
  );
}
