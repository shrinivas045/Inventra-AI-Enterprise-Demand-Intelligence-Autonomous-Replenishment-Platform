export type RiskColor = "Green" | "Yellow" | "Red" | string;
export type Urgency = "Low" | "Medium" | "High" | "Urgent" | string;

export type AgentRow = {
  product_id: string;
  store_id: string;
  as_of_date?: string;
  segment?: string;
  current_inventory?: number;
  safety_stock?: number;
  adjusted_forecast_7day?: number;
  avg_daily_adjusted?: number;
  recent_avg_daily_sales?: number;
  prior_avg_daily_sales?: number;
  sales_pct_change_recent_vs_prior?: number;
  is_promotion?: number;
  is_festival?: number;
  is_holiday?: number;
  holiday_name?: string;
  risk_color?: RiskColor;
  risk_reason?: string;
  explanation?: string;
  lead_time_days?: number;
  purchase_order_date?: string;
  reorder_quantity?: number;
  urgency?: Urgency;
  decision_explanation?: string;
  decision_source?: string;
  reorder_point?: number;
  adjustment_reasons?: string;
  adjustment_factor?: number;
  base_forecast_7day?: number;
};

export type Agent4Summary = {
  agent?: string;
  simulate_arrival?: boolean;
  n_applied?: number;
  n_pending?: number;
  n_skipped?: number;
  note?: string;
};

export type EvaluationSummary = {
  required_metrics?: {
    ensemble?: {
      sMAPE?: number;
      WAPE?: number;
      MAE?: number;
    };
  };
  n_rows?: number;
};

export type Supplier = {
  supplier_id: string;
  supplier_name?: string | null;
  lead_time_days?: number | null;
  moq?: number | null;
  reliability?: number | null;
  city?: string | null;
  state?: string | null;
  country?: string | null;
  total_orders?: number;
  active_orders?: number;
  late_deliveries?: number;
  products_supplied?: string[];
  n_products_supplied?: number;
  status?: "Excellent" | "Good" | "Average" | "Busy" | string;
};

export type SuppliersSummary = {
  kpis: {
    total_suppliers: number;
    active_orders_total: number;
    avg_lead_time_days?: number | null;
  };
  suppliers: Supplier[];
};

export type SuppliersByStore = {
  by_store: Record<string, Supplier[]>;
  by_product_store: Record<string, Supplier[]>;
};

export type Agent4Outcome = {
  product_id: string;
  store_id: string;
  purchase_order_date?: string | null;
  inventory_arrival_date?: string | null;
  po_reference?: string | null;
  reorder_quantity?: number | null;
  new_inventory?: number | null;
  inventory_before?: number | null;
  status?: string;
  outcome?: string;
};

export type TrendSeriesPoint = { date: string; value: number };
export type TrendKPIs = {
  product_id: string;
  store_id: string;
  avg_historical_demand?: number | null;
  current_demand_7d_avg?: number | null;
  next_7_day_forecast_total?: number | null;
};
export type DemandTrend = {
  today: string;
  series: Record<string, { historical: TrendSeriesPoint[]; forecast: TrendSeriesPoint[] }>;
  kpis: Record<string, TrendKPIs>;
};
