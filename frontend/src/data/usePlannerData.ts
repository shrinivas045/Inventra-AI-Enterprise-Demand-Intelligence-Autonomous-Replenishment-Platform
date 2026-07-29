import { useEffect, useState } from "react";
import type { Agent4Summary, AgentRow, EvaluationSummary } from "../types";

export type PlannerData = {
  rows: AgentRow[];
  summary: Agent4Summary | null;
  evaluation: EvaluationSummary | null;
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
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      try {
        const [a1, a2, a3, a4, evalSummary] = await Promise.all([
          loadJson<AgentRow[]>("/data/agent1.json"),
          loadJson<AgentRow[]>("/data/agent2.json"),
          loadJson<AgentRow[]>("/data/agent3.json"),
          loadJson<Agent4Summary>("/data/agent4_summary.json"),
          loadJson<EvaluationSummary>("/data/evaluation_summary.json").catch(
            () => null,
          ),
        ]);

        if (cancelled) return;
        setRows(mergePlannerRows(a3, a2, a1));
        setSummary(a4);
        setEvaluation(evalSummary);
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

  return { rows, summary, evaluation, loading, error };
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

export function formatQty(value?: number): string {
  if (value === undefined || Number.isNaN(value)) return "—";
  return value.toLocaleString(undefined, {
    maximumFractionDigits: 1,
  });
}

export function formatPct(value?: number): string {
  if (value === undefined || Number.isNaN(value)) return "—";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(1)}%`;
}
