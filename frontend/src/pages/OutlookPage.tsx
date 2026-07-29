import { useMemo } from "react";
import { formatPct, formatQty, usePlannerData } from "../data/usePlannerData";

export function OutlookPage() {
  const { rows, evaluation, loading, error } = usePlannerData();

  const sorted = useMemo(() => {
    const copy = [...rows];
    copy.sort(
      (a, b) =>
        (b.adjusted_forecast_7day ?? 0) - (a.adjusted_forecast_7day ?? 0),
    );
    return copy;
  }, [rows]);

  if (loading) {
    return <p className="animate-fade text-ink-soft">Loading outlook…</p>;
  }

  if (error) {
    return <p className="text-alert">{error}</p>;
  }

  const wape = evaluation?.required_metrics?.ensemble?.WAPE;

  return (
    <div className="animate-fade">
      <header className="max-w-2xl">
        <p className="text-sm font-medium uppercase tracking-[0.14em] text-sea">
          Outlook
        </p>
        <h1 className="mt-2 font-display text-3xl font-bold text-ink md:text-4xl">
          Next week’s demand at a glance
        </h1>
        <p className="mt-3 text-base leading-relaxed text-ink-soft md:text-lg">
          Compare expected demand with what you already hold. Cover days tell you
          how long current stock lasts at the forecast pace.
          {wape !== undefined
            ? ` Latest plan accuracy (WAPE): ${(wape * 100).toFixed(1)}%.`
            : null}
        </p>
      </header>

      <div className="mt-10 overflow-x-auto">
        <table className="w-full min-w-[640px] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-line text-ink-soft">
              <th className="py-3 pr-4 font-medium">Product · Store</th>
              <th className="py-3 pr-4 font-medium">7-day demand</th>
              <th className="py-3 pr-4 font-medium">On hand</th>
              <th className="py-3 pr-4 font-medium">Days of cover</th>
              <th className="py-3 font-medium">Recent vs prior</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((row) => {
              const daily = row.avg_daily_adjusted ?? 0;
              const cover =
                daily > 0 && row.current_inventory !== undefined
                  ? row.current_inventory / daily
                  : null;
              return (
                <tr
                  key={`${row.product_id}-${row.store_id}`}
                  className="border-b border-line/80"
                >
                  <td className="py-4 pr-4 font-medium text-ink">
                    {row.product_id} · {row.store_id}
                  </td>
                  <td className="py-4 pr-4 text-ink">
                    {formatQty(row.adjusted_forecast_7day)}
                  </td>
                  <td className="py-4 pr-4 text-ink">
                    {formatQty(row.current_inventory)}
                  </td>
                  <td className="py-4 pr-4 text-ink">
                    {cover === null ? "—" : `${cover.toFixed(1)} d`}
                  </td>
                  <td className="py-4 text-ink">
                    {formatPct(row.sales_pct_change_recent_vs_prior)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
