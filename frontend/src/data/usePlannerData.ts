import { useEffect, useState } from "react";
import type {
  Agent4Outcome,
  Agent4Summary,
  AgentRow,
  DemandTrend,
  EvaluationSummary,
  SuppliersByStore,
  SuppliersSummary,
} from "../types";

export type PlannerData = {
  rows: AgentRow[];
  summary: Agent4Summary | null;
  evaluation: EvaluationSummary | null;
  suppliers: SuppliersSummary | null;
  suppliersByStore: SuppliersByStore | null;
  productToSupplier: Record<string, string> | null;
  demandTrend: DemandTrend | null;
  agent4Outcomes: Record<string, Agent4Outcome> | null;
  loading: boolean;
  error: string | null;
};

async function loadJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`Could not load ${url}`);
  }
  return res.json() as Promise<T>;
}

function mergePlannerRows(
  agent3: AgentRow[],
  agent2: AgentRow[],
  agent1: AgentRow[],
): AgentRow[] {
  // Prefer Agent 3 (has reorder + urgency). Fill gaps from earlier agents.
  const byKey = new Map<string, AgentRow>();

  for (const row of agent1) {
    byKey.set(`${row.product_id}__${row.store_id}`, { ...row });
  }
  for (const row of agent2) {
    const key = `${row.product_id}__${row.store_id}`;
    byKey.set(key, { ...(byKey.get(key) ?? {}), ...row });
  }
  for (const row of agent3) {
    const key = `${row.product_id}__${row.store_id}`;
    byKey.set(key, { ...(byKey.get(key) ?? {}), ...row });
  }

  return Array.from(byKey.values());
}

export function usePlannerData(): PlannerData {
  const [rows, setRows] = useState<AgentRow[]>([]);
  const [summary, setSummary] = useState<Agent4Summary | null>(null);
  const [evaluation, setEvaluation] = useState<EvaluationSummary | null>(null);
  const [suppliers, setSuppliers] = useState<SuppliersSummary | null>(null);
  const [suppliersByStore, setSuppliersByStore] = useState<SuppliersByStore | null>(null);
  const [productToSupplier, setProductToSupplier] = useState<Record<string, string> | null>(null);
  const [demandTrend, setDemandTrend] = useState<DemandTrend | null>(null);
  const [agent4Outcomes, setAgent4Outcomes] = useState<Record<string, Agent4Outcome> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const [
          a1,
          a2,
          a3,
          a4,
          evalSummary,
          suppliersSummary,
          suppliersByStoreRaw,
          productSupplier,
          trend,
          a4Outcomes,
        ] = await Promise.all([
          loadJson<AgentRow[]>("/data/agent1.json"),
          loadJson<AgentRow[]>("/data/agent2.json"),
          loadJson<AgentRow[]>("/data/agent3.json"),
          loadJson<Agent4Summary>("/data/agent4_summary.json"),
          loadJson<EvaluationSummary>("/data/evaluation_summary.json").catch(
            () => null,
          ),
          loadJson<SuppliersSummary>("/data/suppliers_summary.json").catch(
            () => null,
          ),
          loadJson<SuppliersByStore>("/data/suppliers_by_store.json").catch(
            () => null,
          ),
          loadJson<{ product_to_supplier: Record<string, string> }>(
            "/data/product_supplier_lookup.json",
          )
            .then((res) => res.product_to_supplier)
            .catch(() => null),
          loadJson<DemandTrend>("/data/demand_trend.json").catch(() => null),
          loadJson<Record<string, Agent4Outcome>>(
            "/data/agent4_outcome_lookup.json",
          ).catch(() => null),
        ]);

        if (cancelled) return;
        setRows(mergePlannerRows(a3, a2, a1));
        setSummary(a4);
        setEvaluation(evalSummary);
        setSuppliers(suppliersSummary);
        setSuppliersByStore(suppliersByStoreRaw);
        setProductToSupplier(productSupplier);
        setDemandTrend(trend);
        setAgent4Outcomes(a4Outcomes);
        setError(null);
      } catch (err) {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "Failed to load plan data");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  return {
    rows,
    summary,
    evaluation,
    suppliers,
    suppliersByStore,
    productToSupplier,
    demandTrend,
    agent4Outcomes,
    loading,
    error,
  };
}

export function urgencyRank(urgency?: string): number {
  const map: Record<string, number> = {
    Urgent: 0,
    High: 1,
    Medium: 2,
    Low: 3,
  };
  return map[urgency ?? ""] ?? 9;
}

export function formatQty(value?: number | null): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "—";
  return value.toLocaleString(undefined, {
    maximumFractionDigits: 1,
  });
}

export function formatPct(value?: number | null): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "—";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(1)}%`;
}

export function formatDays(value?: number | null): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "N/A";
  return `${value.toFixed(1)} d`;
}

export function keyFor(productId?: string, storeId?: string): string | null {
  if (!productId || !storeId) return null;
  return `${productId}__${storeId}`;
}
