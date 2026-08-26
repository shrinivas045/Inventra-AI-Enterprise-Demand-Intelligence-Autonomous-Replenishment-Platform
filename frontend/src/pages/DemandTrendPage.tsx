import { useMemo, useState } from "react";
import { KpiCard } from "../components/KpiCard";
import { SelectField } from "../components/SelectField";
import { formatQty, keyFor, usePlannerData } from "../data/usePlannerData";
import type { TrendSeriesPoint } from "../types";

type ChartPoint = {
  kind: "actual" | "forecast" | "today";
  date: string;
  value: number | null;
};

function combine(
  historical: TrendSeriesPoint[],
  forecast: TrendSeriesPoint[],
  today: string,
): ChartPoint[] {
  const series: ChartPoint[] = [];
  for (const h of historical) {
    series.push({ kind: "actual", date: h.date, value: h.value });
  }
  series.push({ kind: "today", date: today, value: null });
  for (const f of forecast) {
    series.push({ kind: "forecast", date: f.date, value: f.value });
  }
  return series;
}

function formatDayMonth(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit",
    month: "short",
    timeZone: "UTC",
  }).format(d);
}

function buildTickLabels(points: ChartPoint[]): Array<{ i: number; label: string }> {
  if (points.length === 0) return [];
  const todayIdx = points.findIndex((p) => p.kind === "today");
  if (todayIdx < 0) return [];
  const labels: Array<{ i: number; label: string }> = [];
  labels.push({ i: 0, label: formatDayMonth(points[0].date) });
  for (let weekOffset = 7; weekOffset < todayIdx; weekOffset += 7) {
    labels.push({ i: weekOffset, label: formatDayMonth(points[weekOffset].date) });
  }
  labels.push({ i: todayIdx, label: "TODAY" });
  const afterFirst = todayIdx + 1;
  const afterLast = points.length - 1;
  if (afterFirst <= afterLast) {
    labels.push({ i: afterFirst, label: formatDayMonth(points[afterFirst].date) });
    if (afterLast !== afterFirst) {
      labels.push({ i: afterLast, label: formatDayMonth(points[afterLast].date) });
    }
  }
  return labels;
}

function SimpleLineChart({
  points,
  todayLabel,
  todayIso,
}: {
  points: ChartPoint[];
  todayLabel: string;
  todayIso?: string;
}) {
  if (!points || points.length === 0) return null;
  const W = 900;
  const H = 280;
  const PAD_L = 44;
  const PAD_R = 16;
  const PAD_T = 20;
  const PAD_B = 40;
  const innerW = W - PAD_L - PAD_R;
  const innerH = H - PAD_T - PAD_B;

  const actuals = points.filter(
    (p) => p.value !== null,
  ) as Array<{ date: string; value: number }>;
  const maxV = actuals.reduce((m, p) => Math.max(m, p.value), 1);
  const xFor = (i: number, n: number) =>
    n <= 1 ? PAD_L + innerW / 2 : PAD_L + (i / (n - 1)) * innerW;
  const yFor = (v: number) =>
    PAD_T + (1 - v / Math.max(maxV, 1)) * innerH;

  const n = points.length;
  const dots: Array<{ x: number; y: number; pt: ChartPoint }> = [];
  points.forEach((pt, i) => {
    if (pt.value === null || pt.kind === "today") return;
    dots.push({ x: xFor(i, n), y: yFor(pt.value), pt });
  });

  function pathFor(kind: "actual" | "forecast") {
    let d = "";
    points.forEach((pt, i) => {
      if (pt.value === null) return;
      if (pt.kind !== kind) return;
      const x = xFor(i, n);
      const y = yFor(pt.value);
      d += d === "" ? `M ${x} ${y}` : ` L ${x} ${y}`;
    });
    return d;
  }

  const todayIdx = points.findIndex((p) => p.kind === "today");
  const todayX = todayIdx >= 0 ? xFor(todayIdx, n) : null;

  const yTicks = 4;
  const tickLabels = buildTickLabels(points);
  const todayChipText =
    todayIso ? `${todayLabel} · ${formatDayMonth(todayIso)}` : todayLabel;
  const todayChipWidth = 92 + (todayChipText.length - 11) * 5;

  return (
    <div className="w-full overflow-x-auto rounded-lg border border-line bg-fog/70 p-3">
      <svg viewBox={`0 0 ${W} ${H}`} className="min-w-[720px] w-full h-auto">
        {Array.from({ length: yTicks + 1 }).map((_, i) => {
          const v = (maxV * i) / yTicks;
          const y = yFor(v);
          return (
            <g key={`yt-${i}`}>
              <line
                x1={PAD_L}
                x2={W - PAD_R}
                y1={y}
                y2={y}
                stroke="var(--color-line)"
                strokeDasharray="3 3"
              />
              <text
                x={PAD_L - 8}
                y={y + 4}
                textAnchor="end"
                fontSize="11"
                fill="var(--color-ink-soft)"
              >
                {v.toFixed(1)}
              </text>
            </g>
          );
        })}
        <g>
          {tickLabels.map((t) => {
            const x = xFor(t.i, n);
            const isToday = t.label === "TODAY";
            return (
              <g key={`x-${t.i}`}>
                <line
                  x1={x}
                  x2={x}
                  y1={H - PAD_B + 2}
                  y2={H - PAD_B + 8}
                  stroke={isToday ? "var(--color-sea)" : "var(--color-line)"}
                  strokeWidth={isToday ? 2 : 1}
                />
                <text
                  x={x}
                  y={H - PAD_B + 22}
                  textAnchor="middle"
                  fontSize="11"
                  fontWeight={isToday ? 700 : 500}
                  fill={isToday ? "var(--color-sea)" : "var(--color-ink-soft)"}
                >
                  {t.label}
                </text>
              </g>
            );
          })}
        </g>
        {todayX !== null ? (
          <g>
            <line
              x1={todayX}
              x2={todayX}
              y1={PAD_T}
              y2={H - PAD_B}
              stroke="var(--color-sea)"
              strokeWidth="2"
              strokeDasharray="4 3"
            />
            <rect
              x={Math.min(todayX + 4, W - todayChipWidth - 8)}
              y={PAD_T - 2}
              width={todayChipWidth}
              height="20"
              rx="4"
              fill="var(--color-sea)"
            />
            <text
              x={Math.min(todayX + 4 + todayChipWidth / 2, W - todayChipWidth / 2 - 8)}
              y={PAD_T + 13}
              textAnchor="middle"
              fontSize="11"
              fontWeight={700}
              fill="#f4f7f6"
            >
              {todayChipText}
            </text>
          </g>
        ) : null}
        <path
          d={pathFor("actual")}
          fill="none"
          stroke="var(--color-ink)"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d={pathFor("forecast")}
          fill="none"
          stroke="var(--color-sea)"
          strokeWidth="2.5"
          strokeDasharray="6 4"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {dots.map((d, i) => {
          const fill =
            d.pt.kind === "actual"
              ? "var(--color-ink)"
              : "var(--color-sea)";
          return <circle key={`dot-${i}`} cx={d.x} cy={d.y} r="3" fill={fill} />;
        })}
        <g transform={`translate(${PAD_L}, ${H - 14})`}>
          <line
            x1="0"
            x2="18"
            y1="0"
            y2="0"
            stroke="var(--color-ink)"
            strokeWidth="2.5"
            strokeLinecap="round"
          />
          <text x="24" y="4" fontSize="11" fill="var(--color-ink)">
            Actual
          </text>
          <line
            x1="84"
            x2="102"
            y1="0"
            y2="0"
            stroke="var(--color-sea)"
            strokeWidth="2.5"
            strokeDasharray="6 4"
            strokeLinecap="round"
          />
          <text x="108" y="4" fontSize="11" fill="var(--color-ink)">
            Forecast
          </text>
        </g>
      </svg>
    </div>
  );
}

export function DemandTrendPage() {
  const { demandTrend, rows, loading, error } = usePlannerData();
  const [product, setProduct] = useState<string>("");
  const [store, setStore] = useState<string>("");

  const productOptions = useMemo(() => {
    const rowProducts = Array.from(new Set(rows.map((r) => r.product_id)));
    const trendProducts = demandTrend?.kpis
      ? Object.values(demandTrend.kpis).map((k) => k.product_id)
      : [];
    return Array.from(new Set([...rowProducts, ...trendProducts]))
      .sort()
      .map((v) => ({ value: v, label: v }));
  }, [rows, demandTrend]);

  const storeOptions = useMemo(() => {
    const baseStores = product
      ? rows.filter((r) => r.product_id === product).map((r) => r.store_id)
      : rows.map((r) => r.store_id);
    const trendStores = demandTrend?.kpis
      ? Object.values(demandTrend.kpis)
          .filter((k) => !product || k.product_id === product)
          .map((k) => k.store_id)
      : [];
    return Array.from(new Set([...baseStores, ...trendStores]))
      .sort()
      .map((v) => ({ value: v, label: v }));
  }, [rows, demandTrend, product]);

  // Default selection: first trend combination available, else first overall row.
  const defaultSelection = useMemo(() => {
    if (demandTrend?.kpis) {
      const firstKey = Object.keys(demandTrend.kpis)[0];
      if (firstKey) {
        const [p, s] = firstKey.split("__");
        if (p && s) return { product_id: p, store_id: s };
      }
    }
    return rows[0] ?? null;
  }, [demandTrend, rows]);

  const selectedProduct = product || defaultSelection?.product_id || "";
  const selectedStore =
    store ||
    (product
      ? storeOptions[0]?.value ||
        rows.find((r) => r.product_id === product)?.store_id ||
        ""
      : defaultSelection?.store_id || "");

  const kpiKey = keyFor(selectedProduct, selectedStore);
  const kpis = kpiKey && demandTrend?.kpis?.[kpiKey] ? demandTrend.kpis[kpiKey] : null;
  const series = kpiKey && demandTrend?.series?.[kpiKey] ? demandTrend.series[kpiKey] : null;

  const chartPoints = useMemo(() => {
    if (!series || !demandTrend?.today) return [];
    return combine(series.historical, series.forecast, demandTrend.today);
  }, [demandTrend?.today, series]);

  const todayIso = demandTrend?.today ?? undefined;
  const rangeSubtitle = useMemo(() => {
    if (!series || !todayIso) return null;
    const firstActual = series.historical[0]?.date;
    const lastActual = series.historical[series.historical.length - 1]?.date;
    const firstForecast = series.forecast[0]?.date;
    const lastForecast = series.forecast[series.forecast.length - 1]?.date;
    if (!firstActual || !lastActual) return null;
    return {
      actual:
        firstActual === lastActual
          ? formatDayMonth(firstActual)
          : `${formatDayMonth(firstActual)} – ${formatDayMonth(lastActual)}`,
      today: formatDayMonth(todayIso),
      forecast:
        firstForecast && lastForecast
          ? firstForecast === lastForecast
            ? formatDayMonth(firstForecast)
            : `${formatDayMonth(firstForecast)} – ${formatDayMonth(lastForecast)}`
          : null,
    };
  }, [series, todayIso]);

  if (loading) {
    return <p className="animate-fade text-ink-soft">Loading demand trend…</p>;
  }

  if (error) {
    return <p className="text-alert">{error}</p>;
  }

  return (
    <div className="animate-fade">
      <header className="max-w-2xl">
        <p className="text-sm font-medium uppercase tracking-[0.14em] text-sea">
          Demand Trend
        </p>
        <h1 className="mt-2 font-display text-3xl font-bold text-ink md:text-4xl">
          What happened before, and what is expected next
        </h1>
        <p className="mt-3 text-base leading-relaxed text-ink-soft md:text-lg">
          Compare the last 30 days of real demand with the next 7 day forecast. The
          solid line is what happened, the dashed line is what the system expects
          next.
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
            const firstStore =
              rows.find((r) => r.product_id === next)?.store_id ??
              storeOptions[0]?.value ??
              "";
            setStore(firstStore);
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

      <section className="mt-8 grid gap-4 md:grid-cols-3">
        <KpiCard
          label="Average historical demand"
          value={
            kpis?.avg_historical_demand !== undefined &&
            kpis?.avg_historical_demand !== null
              ? `${formatQty(kpis.avg_historical_demand)} units / day`
              : "N/A"
          }
        />
        <KpiCard
          label="Current demand (7-day avg)"
          value={
            kpis?.current_demand_7d_avg !== undefined &&
            kpis?.current_demand_7d_avg !== null
              ? `${formatQty(kpis.current_demand_7d_avg)} units / day`
              : "N/A"
          }
        />
        <KpiCard
          label="Next 7-day forecast"
          value={
            kpis?.next_7_day_forecast_total !== undefined &&
            kpis?.next_7_day_forecast_total !== null
              ? `${formatQty(kpis.next_7_day_forecast_total)} units`
              : "N/A"
          }
          tone="success"
        />
      </section>

      <section className="mt-10">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="text-sm font-semibold text-ink">
              30 days actual · next 7 days forecast
            </p>
            {rangeSubtitle ? (
              <p className="mt-1 text-xs text-ink-soft">
                <span className="font-medium text-ink">Actual:</span>{" "}
                {rangeSubtitle.actual}
                <span className="mx-2 text-line">·</span>
                <span className="font-medium text-sea">TODAY:</span>{" "}
                {rangeSubtitle.today}
                {rangeSubtitle.forecast ? (
                  <>
                    <span className="mx-2 text-line">·</span>
                    <span className="font-medium text-ink">Forecast:</span>{" "}
                    {rangeSubtitle.forecast}
                  </>
                ) : null}
              </p>
            ) : null}
            <p className="text-xs text-ink-soft">
              {selectedProduct && selectedStore
                ? `${selectedProduct} · ${selectedStore}`
                : "No selection yet"}
            </p>
          </div>
        </div>
        {chartPoints.length > 0 && demandTrend?.today ? (
          <SimpleLineChart
            points={chartPoints}
            todayLabel="TODAY"
            todayIso={demandTrend.today}
          />
        ) : (
          <div className="rounded-lg border border-line bg-fog/70 p-8 text-center text-sm text-ink-soft">
            No historical demand or forecast available for this combination.
          </div>
        )}
      </section>
    </div>
  );
}
