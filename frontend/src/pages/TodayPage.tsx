import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { RiskLabel, UrgencyLabel } from "../components/StatusLabels";
import {
  formatQty,
  urgencyRank,
  usePlannerData,
} from "../data/usePlannerData";
import type { AgentRow } from "../types";

function needsAction(row: AgentRow): boolean {
  return (row.reorder_quantity ?? 0) > 0;
}

export function TodayPage() {
  const { rows, summary, loading, error } = usePlannerData();
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);

  const sorted = useMemo(() => {
    const copy = [...rows];
    copy.sort((a, b) => {
      const aAction = needsAction(a) ? 0 : 1;
      const bAction = needsAction(b) ? 0 : 1;
      if (aAction !== bAction) return aAction - bAction;
      return urgencyRank(a.urgency) - urgencyRank(b.urgency);
    });
    return copy;
  }, [rows]);

  const actionRows = sorted.filter(needsAction);
  const visible = showAll ? sorted : actionRows.length > 0 ? actionRows : sorted;

  if (loading) {
    return <p className="animate-fade text-ink-soft">Preparing today’s plan…</p>;
  }

  if (error) {
    return (
      <p className="text-alert">
        We couldn’t load your plan ({error}). Refresh after the agents finish a run.
      </p>
    );
  }

  return (
    <div className="animate-fade">
      <header className="max-w-2xl">
        <p className="text-sm font-medium uppercase tracking-[0.14em] text-sea">
          Today
        </p>
        <h1 className="mt-2 font-display text-3xl font-bold text-ink md:text-4xl">
          What needs your attention
        </h1>
        <p className="mt-3 text-base leading-relaxed text-ink-soft md:text-lg">
          {actionRows.length === 0
            ? "Nothing urgent to reorder in this sample. Browse the full list or check Outlook."
            : `${actionRows.length} product–store pair${actionRows.length === 1 ? "" : "s"} should be reordered. Start at the top.`}
        </p>
      </header>

      <div className="mt-6 flex flex-wrap items-center gap-4 text-sm text-ink-soft">
        <span>
          Watching {rows.length} locations
          {summary?.n_applied !== undefined
            ? ` · ${summary.n_applied} receipt${summary.n_applied === 1 ? "" : "s"} posted back to inventory`
            : null}
        </span>
        <button
          type="button"
          onClick={() => setShowAll((v) => !v)}
          className="font-medium text-sea underline-offset-4 hover:underline"
        >
          {showAll ? "Show action list only" : "Show every location"}
        </button>
      </div>

      <ul className="mt-8 divide-y divide-line border-y border-line">
        {visible.map((row, index) => {
          const key = `${row.product_id}__${row.store_id}`;
          const open = selectedKey === key;
          return (
            <li
              key={key}
              className="animate-rise"
              style={{ animationDelay: `${Math.min(index, 8) * 0.05}s` }}
            >
              <button
                type="button"
                onClick={() => setSelectedKey(open ? null : key)}
                className="grid w-full grid-cols-1 gap-2 px-1 py-5 text-left transition-colors hover:bg-mist/60 md:grid-cols-[1.2fr_0.7fr_0.7fr_0.8fr] md:items-center"
              >
                <div>
                  <p className="font-display text-lg font-bold text-ink">
                    {row.product_id}
                    <span className="mx-2 text-line">·</span>
                    {row.store_id}
                  </p>
                  <p className="mt-1 text-sm text-ink-soft">
                    On hand {formatQty(row.current_inventory)}
                    {row.safety_stock !== undefined
                      ? ` · safety ${formatQty(row.safety_stock)}`
                      : null}
                  </p>
                </div>
                <div className="text-sm">
                  <p className="text-ink-soft">Order</p>
                  <p className="font-semibold text-ink">
                    {formatQty(row.reorder_quantity)} units
                  </p>
                </div>
                <div className="text-sm">
                  <p className="text-ink-soft">Urgency</p>
                  <UrgencyLabel urgency={row.urgency} />
                </div>
                <div className="text-sm">
                  <p className="text-ink-soft">Risk</p>
                  <RiskLabel risk={row.risk_color} />
                </div>
              </button>

              {open ? (
                <div className="border-t border-line/70 bg-fog/70 px-1 py-4 md:px-2">
                  <p className="max-w-3xl text-sm leading-relaxed text-ink-soft">
                    {row.decision_explanation ||
                      row.explanation ||
                      "No explanation was saved for this row yet."}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-4 text-sm">
                    <Link
                      to={`/why?focus=${encodeURIComponent(key)}`}
                      className="font-medium text-sea underline-offset-4 hover:underline"
                    >
                      Read the demand story
                    </Link>
                    <Link
                      to="/outlook"
                      className="font-medium text-sea underline-offset-4 hover:underline"
                    >
                      Check outlook
                    </Link>
                  </div>
                </div>
              ) : null}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
