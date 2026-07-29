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
