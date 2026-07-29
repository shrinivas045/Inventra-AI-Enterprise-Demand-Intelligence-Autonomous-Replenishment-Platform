"""
Inventra AI — Step 10: Agent 1 — Demand Forecasting Agent.

What this agent does (plain English):
  1) Loads the saved ensemble weights from Step 6e
  2) Loads the ensemble daily forecasts (from Step 6e / Step 8)
  3) Loads current inventory + context (segment, promo, festival)
  4) Builds an ADJUSTED 7-day demand forecast per product-store
  5) Saves CSV + JSON for Agent 2 to read next

What "adjusted" means here (beginner-friendly rules):
  base_forecast_7day  = mean(ensemble daily yhat) * 7
  Then we nudge the base a little for riskier situations:
    - Volatile segment  → +10%  (harder to predict, order a bit more buffer)
    - Active promotion  → +15%  (discounts usually lift demand)
    - Festival / holiday→ +20%  (festival demand spikes are common)
  These multipliers STACK by multiplying (1 + uplift) factors.
  Final forecast is never negative (we clamp with max(0, ...)).

Why a small class?
  Beginner-friendly shape: DemandForecastAgent(config).run()
  No LangChain / CrewAI — just plain Python.

How to run:
  python -m src.agents.agent1_demand_forecast
"""

import json
import sys
from pathlib import Path

import pandas as pd

from src.utils.config import load_config

# ---------------------------------------------------------------------------
# Tunable uplift percentages (change these later if your business prefers
# different buffers). Values are fractions, e.g. 0.10 = +10%.
# ---------------------------------------------------------------------------
VOLATILE_UPLIFT = 0.10
PROMOTION_UPLIFT = 0.15
FESTIVAL_UPLIFT = 0.20


class DemandForecastAgent:
    """
    Agent 1: packages ensemble demand forecasts for each product-store.

    Inputs (via __init__):
      config — dictionary from load_config()

    Main method:
      run() — loads data, builds adjusted forecasts, saves files, returns DataFrame
    """

    def __init__(self, config):
        """
        Store config and remember useful folder paths.

        Input:
          config — dict from src.utils.config.load_config()
        """
        self.config = config
        self.project_root = Path(config["PROJECT_ROOT"])
        self.models_dir = self.project_root / "data" / "curated" / "models"
        self.features_path = (
            self.project_root
            / "data"
            / "curated"
            / "fact_demand_features"
            / "fact_demand_features_with_segment.parquet"
        )
        self.out_dir = (
            self.project_root / "data" / "curated" / "agents" / "agent1_demand_forecast"
        )

    def load_ensemble_weights(self):
        """
        Load Step 6e weights JSON.

        Output:
          dict like {"xgboost": 0.9, "prophet": 0.05, "deepar": 0.05}
        """
        print("Step 10a: loading ensemble weights (Step 6e) ...")
        path = self.models_dir / "ensemble" / "latest_weights.json"
        if not path.exists():
            raise FileNotFoundError(
                f"Missing: {path}\n"
                "Fix: python -m src.training.dynamic_weighted_ensemble"
            )
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        weights = payload.get("weights", {})
        for name in ("xgboost", "prophet", "deepar"):
            if name not in weights:
                raise ValueError(f"latest_weights.json is missing key: {name}")
        print("  Ensemble weights:")
        for name, value in weights.items():
            print(f"    {name}: {float(value):.4f}")
        return weights

    def load_ensemble_forecast(self):
        """
        Load daily ensemble forecasts (prefer Step 8 evaluation file).

        Output:
          DataFrame with date, product_id, store_id, yhat_ensemble
          (and units_sold when available)
        """
        print("Step 10b: loading ensemble daily forecasts ...")
        candidates = [
            self.models_dir / "evaluation" / "test_forecast_ensemble.csv",
            self.models_dir / "ensemble" / "val_forecast_ensemble.csv",
        ]
        path = None
        for candidate in candidates:
            if candidate.exists():
                path = candidate
                break
        if path is None:
            raise FileNotFoundError(
                "No ensemble forecast CSV found.\n"
                "Fix: run Steps 6e and 8 first:\n"
                "  python -m src.training.dynamic_weighted_ensemble\n"
                "  python -m src.training.evaluate"
            )

        df = pd.read_csv(path)
        df["date"] = pd.to_datetime(df["date"])
        if "yhat_ensemble" not in df.columns:
            raise ValueError(f"{path} is missing column: yhat_ensemble")
        print(f"  Using: {path}")
        print(f"  Rows: {len(df)}")
        return df

    def load_feature_context(self):
        """
        Load feature table for inventory + segment + promo/festival context.

        Output:
          pandas DataFrame
        """
        print("Step 10c: loading feature table (inventory + context) ...")
        if not self.features_path.exists():
            raise FileNotFoundError(
                f"Missing: {self.features_path}\n"
                "Fix: run Steps 3 and 5 first."
            )
        df = pd.read_parquet(self.features_path)
        df["date"] = pd.to_datetime(df["date"])
        print(f"  Loaded {len(df)} feature rows")
        return df

    def latest_inventory_and_context(self, features_df):
        """
        Keep the newest row per product-store for inventory + event context.

        Also compute recent vs prior average sales (useful for Agent 2).

        Input:
          features_df — full feature history
        Output:
          DataFrame with one row per product_id + store_id
        """
        print("Step 10d: building latest inventory + recent/prior sales ...")
        rows = []
        # Group by product-store (plain loop style — easy to read)
        grouped = features_df.groupby(["product_id", "store_id"], sort=False)
        for (product_id, store_id), group in grouped:
            group = group.sort_values("date")
            latest = group.iloc[-1]

            # Recent = last 7 history days; prior = the 7 days before that
            recent = group.tail(7)
            prior = group.tail(14).head(7)
            recent_avg = float(recent["units_sold"].mean()) if len(recent) else 0.0
            prior_avg = float(prior["units_sold"].mean()) if len(prior) else 0.0

            # Percent change (avoid divide-by-zero)
            if prior_avg > 0:
                pct_change = ((recent_avg - prior_avg) / prior_avg) * 100.0
            else:
                pct_change = 0.0

            rows.append(
                {
                    "product_id": product_id,
                    "store_id": store_id,
                    "as_of_date": str(pd.Timestamp(latest["date"]).date()),
                    "current_inventory": float(latest.get("closing_stock", 0) or 0),
                    "safety_stock": float(latest.get("safety_stock", 0) or 0),
                    "segment": str(latest.get("segment", "General")),
                    "is_promotion": int(latest.get("is_promotion", 0) or 0),
                    "is_festival": int(latest.get("is_festival", 0) or 0),
                    "is_holiday": int(latest.get("is_holiday", 0) or 0),
                    "promo_discount_pct": float(latest.get("promo_discount_pct", 0) or 0),
                    "holiday_name": str(latest.get("holiday_name", "") or ""),
                    "recent_avg_daily_sales": round(recent_avg, 4),
                    "prior_avg_daily_sales": round(prior_avg, 4),
                    "sales_pct_change_recent_vs_prior": round(pct_change, 2),
                }
            )
        context_df = pd.DataFrame(rows)
        print(f"  Product-store pairs from features: {len(context_df)}")
        return context_df

    def forecast_7day_by_product_store(self, ensemble_df):
        """
        Collapse daily ensemble rows into a 7-day total per product-store.

        Preference:
          Use the last 7 forecast dates available for each pair.
          If fewer than 7 days exist, scale the mean daily * 7.

        Input:
          ensemble_df — daily forecasts with yhat_ensemble
        Output:
          DataFrame: product_id, store_id, base_forecast_7day, avg_daily_ensemble
        """
        print("Step 10e: aggregating ensemble into 7-day base forecasts ...")
        rows = []
        grouped = ensemble_df.groupby(["product_id", "store_id"], sort=False)
        for (product_id, store_id), group in grouped:
            group = group.sort_values("date")
            last7 = group.tail(7)
            avg_daily = float(last7["yhat_ensemble"].mean())
            # Always report a 7-day horizon for the agents
            base_7day = avg_daily * 7.0
            rows.append(
                {
                    "product_id": product_id,
                    "store_id": store_id,
                    "avg_daily_ensemble": round(avg_daily, 4),
                    "base_forecast_7day": round(base_7day, 4),
                    "n_forecast_days_used": int(len(last7)),
                }
            )
        forecast_df = pd.DataFrame(rows)
        print(f"  Product-store pairs from ensemble: {len(forecast_df)}")
        return forecast_df

    def apply_adjustments(self, merged_df):
        """
        Apply simple business uplifts on top of the ensemble base forecast.

        Input:
          merged_df — one row per product-store with base forecast + context
        Output:
          same DataFrame plus adjusted_forecast_7day and adjustment notes
        """
        print("Step 10f: applying beginner adjustment rules ...")
        print(
            f"  Uplifts: volatile={VOLATILE_UPLIFT:.0%}, "
            f"promo={PROMOTION_UPLIFT:.0%}, festival={FESTIVAL_UPLIFT:.0%}"
        )

        adjusted_rows = []
        for _, row in merged_df.iterrows():
            base = float(row["base_forecast_7day"])
            factor = 1.0
            reasons = []

            segment = str(row.get("segment", "General"))
            if segment.lower() == "volatile":
                factor = factor * (1.0 + VOLATILE_UPLIFT)
                reasons.append(f"volatile_segment_+{int(VOLATILE_UPLIFT * 100)}pct")

            if int(row.get("is_promotion", 0) or 0) == 1:
                factor = factor * (1.0 + PROMOTION_UPLIFT)
                reasons.append(f"promotion_+{int(PROMOTION_UPLIFT * 100)}pct")

            # Festival OR holiday both count as festival-style demand lift
            if int(row.get("is_festival", 0) or 0) == 1 or int(row.get("is_holiday", 0) or 0) == 1:
                factor = factor * (1.0 + FESTIVAL_UPLIFT)
                reasons.append(f"festival_or_holiday_+{int(FESTIVAL_UPLIFT * 100)}pct")

            adjusted = max(0.0, base * factor)
            adjusted_rows.append(
                {
                    "adjustment_factor": round(factor, 4),
                    "adjusted_forecast_7day": round(adjusted, 4),
                    "avg_daily_adjusted": round(adjusted / 7.0, 4),
                    "adjustment_reasons": ";".join(reasons) if reasons else "none",
                }
            )

        adj_df = pd.DataFrame(adjusted_rows)
        out = pd.concat([merged_df.reset_index(drop=True), adj_df], axis=1)
        return out

    def save_outputs(self, result_df, weights):
        """
        Save CSV + JSON for Agent 2 (and humans).

        Output:
          (csv_path, json_path)
        """
        print("Step 10g: saving Agent 1 outputs ...")
        self.out_dir.mkdir(parents=True, exist_ok=True)

        csv_path = self.out_dir / "agent1_demand_forecast.csv"
        json_path = self.out_dir / "agent1_demand_forecast.json"
        meta_path = self.out_dir / "agent1_run_metadata.json"

        result_df.to_csv(csv_path, index=False)
        print(f"  Saved CSV:  {csv_path}")

        # JSON list-of-dicts is easy for Agent 2 to loop over
        records = result_df.to_dict(orient="records")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2)
        print(f"  Saved JSON: {json_path}")

        meta = {
            "agent": "agent1_demand_forecast",
            "ensemble_weights_used": weights,
            "uplift_rules": {
                "volatile_segment": VOLATILE_UPLIFT,
                "promotion": PROMOTION_UPLIFT,
                "festival_or_holiday": FESTIVAL_UPLIFT,
            },
            "n_product_stores": len(result_df),
            "note": "Agent 2 should read agent1_demand_forecast.json",
        }
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)
        print(f"  Saved meta: {meta_path}")
        return csv_path, json_path

    def run(self):
        """
        Full Agent 1 pipeline.

        Output:
          pandas DataFrame of adjusted forecasts (also saved to disk)
        """
        print("=" * 60)
        print("Inventra AI - Step 10: Agent 1 Demand Forecasting")
        print("=" * 60)

        weights = self.load_ensemble_weights()
        ensemble_df = self.load_ensemble_forecast()
        features_df = self.load_feature_context()

        context_df = self.latest_inventory_and_context(features_df)
        forecast_df = self.forecast_7day_by_product_store(ensemble_df)

        print("Step 10e2: joining forecast + inventory/context ...")
        merged = forecast_df.merge(
            context_df,
            on=["product_id", "store_id"],
            how="inner",
        )
        print(f"  Joined rows (product-stores Agent 1 will score): {len(merged)}")
        if len(merged) == 0:
            raise RuntimeError(
                "No overlapping product-stores between ensemble forecasts and features.\n"
                "Fix: re-run Steps 5–8 on the same sample."
            )

        result = self.apply_adjustments(merged)

        # Keep a tidy column order for Agent 2
        preferred_cols = [
            "product_id",
            "store_id",
            "as_of_date",
            "segment",
            "current_inventory",
            "safety_stock",
            "avg_daily_ensemble",
            "base_forecast_7day",
            "adjustment_factor",
            "adjustment_reasons",
            "adjusted_forecast_7day",
            "avg_daily_adjusted",
            "recent_avg_daily_sales",
            "prior_avg_daily_sales",
            "sales_pct_change_recent_vs_prior",
            "is_promotion",
            "promo_discount_pct",
            "is_festival",
            "is_holiday",
            "holiday_name",
            "n_forecast_days_used",
        ]
        cols = [c for c in preferred_cols if c in result.columns]
        result = result[cols]

        csv_path, json_path = self.save_outputs(result, weights)

        print("\nPreview (first 8 rows):")
        preview_cols = [
            "product_id",
            "store_id",
            "base_forecast_7day",
            "adjusted_forecast_7day",
            "adjustment_reasons",
            "current_inventory",
        ]
        print(result[preview_cols].head(8).to_string(index=False))

        print("\nStep 10 complete.")
        print(f"Agent 2 can read: {json_path}")
        return result


def main():
    """
    Script entry point for beginners.

    Output:
      Exit code 0 on success, 1 on failure
    """
    try:
        config = load_config()
        agent = DemandForecastAgent(config)
        agent.run()
        return 0
    except Exception as error:
        print("ERROR in Agent 1:", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
