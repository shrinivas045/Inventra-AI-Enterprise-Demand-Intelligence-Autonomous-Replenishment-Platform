"""
Inventra AI — Step 9: Reorder point / reorder quantity calculator.

For each product_id + store_id, this script:
  1) Gets a 7-day sales forecast (from ensemble when available)
  2) Gets current inventory (latest closing_stock)
  3) Gets safety_stock + lead_time_days
  4) Computes lead-time demand, reorder point, reorder flag, reorder qty
  5) Saves one row per product-store for the agents (Steps 10+)

Formulas (plain English):
  avg_daily_forecast     = forecast_7day_total / 7
  lead_time_demand       = avg_daily_forecast * lead_time_days
  reorder_point          = lead_time_demand + safety_stock
  needs_reorder          = current_inventory <= reorder_point
  reorder_quantity       = max(0, forecast_7day_total + safety_stock - current_inventory)

Why clamp reorder_quantity with max(0, ...)?
  If we already have more stock than (7-day forecast + safety stock),
  we do NOT want a negative order. Ordering zero is the correct action.

How to run:
  python -m src.inventory_logic.reorder_calculator
"""

import json
import sys
from pathlib import Path

import pandas as pd

from src.utils.config import load_config


def load_feature_table(config):
    """
    Load the feature table that already includes inventory + product fields.

    Output:
      pandas DataFrame
    """
    print("Step 9a: loading feature table ...")
    path = (
        Path(config["PROJECT_ROOT"])
        / "data"
        / "curated"
        / "fact_demand_features"
        / "fact_demand_features_with_segment.parquet"
    )
    if not path.exists():
        raise FileNotFoundError(
            f"Missing: {path}\n"
            "Fix: run Steps 3 and 5 first."
        )
    df = pd.read_parquet(path)
    df["date"] = pd.to_datetime(df["date"])
    print(f"  Loaded {len(df)} rows")
    return df


def load_ensemble_daily_forecast(config):
    """
    Load ensemble daily forecasts if they exist (from Step 6e / Step 8).

    Output:
      DataFrame with product_id, store_id, yhat_ensemble
      or None if the file is missing
    """
    print("Step 9b: looking for ensemble forecasts ...")
    candidates = [
        Path(config["PROJECT_ROOT"])
        / "data"
        / "curated"
        / "models"
        / "evaluation"
        / "test_forecast_ensemble.csv",
        Path(config["PROJECT_ROOT"])
        / "data"
        / "curated"
        / "models"
        / "ensemble"
        / "val_forecast_ensemble.csv",
    ]
    for path in candidates:
        if path.exists():
            df = pd.read_csv(path)
            if "yhat_ensemble" in df.columns:
                print(f"  Using ensemble file: {path}")
                return df
    print("  No ensemble forecast file found — will use recent sales history instead.")
    return None


def estimate_forecast_7day(history_df, ensemble_df, product_id, store_id):
    """
    Estimate the next 7 days of demand for one product-store.

    Preference order:
      1) Mean daily ensemble forecast * 7  (from Step 6e/8)
      2) Mean daily units_sold over the last 28 history days * 7

    Inputs:
      history_df  — full feature history
      ensemble_df — ensemble forecast table or None
      product_id, store_id
    Output:
      dict with forecast_7day_total, avg_daily_forecast, forecast_source
    """
    # --- Try ensemble first ---
    if ensemble_df is not None:
        part = ensemble_df[
            (ensemble_df["product_id"] == product_id)
            & (ensemble_df["store_id"] == store_id)
        ]
        if len(part) > 0 and part["yhat_ensemble"].notna().any():
            avg_daily = float(part["yhat_ensemble"].mean())
            avg_daily = max(0.0, avg_daily)
            return {
                "forecast_7day_total": avg_daily * 7.0,
                "avg_daily_forecast": avg_daily,
                "forecast_source": "ensemble_mean_daily",
            }

    # --- Fallback: recent history ---
    hist = history_df[
        (history_df["product_id"] == product_id)
        & (history_df["store_id"] == store_id)
    ].sort_values("date")
    recent = hist.tail(28)
    if len(recent) == 0:
        return {
            "forecast_7day_total": 0.0,
            "avg_daily_forecast": 0.0,
            "forecast_source": "no_history",
        }
    avg_daily = float(recent["units_sold"].mean())
    avg_daily = max(0.0, avg_daily)
    return {
        "forecast_7day_total": avg_daily * 7.0,
        "avg_daily_forecast": avg_daily,
        "forecast_source": "history_last_28d_mean",
    }


def get_latest_inventory_and_product_info(history_df, product_id, store_id):
    """
    Read the newest row for this product-store.

    Output:
      dict with as_of_date, current_inventory, safety_stock, lead_time_days
    """
    part = history_df[
        (history_df["product_id"] == product_id)
        & (history_df["store_id"] == store_id)
    ].sort_values("date")
    if len(part) == 0:
        return None

    latest = part.iloc[-1]
    return {
        "as_of_date": pd.to_datetime(latest["date"]).date().isoformat(),
        "current_inventory": float(latest.get("closing_stock", 0) or 0),
        "safety_stock": float(latest.get("safety_stock", 0) or 0),
        "lead_time_days": float(latest.get("lead_time_days", 7) or 7),
    }


def calculate_reorder_for_one(sku_info, forecast_info):
    """
    Step-by-step reorder math for one product-store.

    Inputs:
      sku_info      — current inventory + safety stock + lead time
      forecast_info — 7-day forecast totals
    Output:
      dict with all reorder fields (ready for Agent 1/3)
    """
    current_inventory = sku_info["current_inventory"]
    safety_stock = sku_info["safety_stock"]
    lead_time_days = sku_info["lead_time_days"]
    forecast_7day_total = forecast_info["forecast_7day_total"]
    avg_daily_forecast = forecast_info["avg_daily_forecast"]

    # 1) Demand we expect during supplier lead time
    lead_time_demand = avg_daily_forecast * lead_time_days

    # 2) Reorder point: when stock falls to this level, place an order
    reorder_point = lead_time_demand + safety_stock

    # 3) Do we need to reorder now?
    needs_reorder = current_inventory <= reorder_point

    # 4) How much to order?
    #    Cover the next week + keep safety stock, minus what we already have.
    #    Never go below 0 (no negative purchase orders).
    raw_qty = forecast_7day_total + safety_stock - current_inventory
    reorder_quantity = max(0.0, raw_qty)

    return {
        "forecast_7day_total": round(forecast_7day_total, 4),
        "avg_daily_forecast": round(avg_daily_forecast, 4),
        "forecast_source": forecast_info["forecast_source"],
        "current_inventory": round(current_inventory, 4),
        "safety_stock": round(safety_stock, 4),
        "lead_time_days": round(lead_time_days, 4),
        "lead_time_demand": round(lead_time_demand, 4),
        "reorder_point": round(reorder_point, 4),
        "needs_reorder": bool(needs_reorder),
        "reorder_quantity": round(reorder_quantity, 4),
        "as_of_date": sku_info["as_of_date"],
    }


def build_reorder_table(config):
    """
    Build one reorder decision row for every product-store.

    Output:
      pandas DataFrame
    """
    print("Step 9c: calculating reorder decisions per product-store ...")
    history_df = load_feature_table(config)
    ensemble_df = load_ensemble_daily_forecast(config)

    pairs = history_df[["product_id", "store_id"]].drop_duplicates().sort_values(
        ["product_id", "store_id"]
    )
    print(f"  Product-store pairs: {len(pairs)}")

    rows = []
    for _, pair in pairs.iterrows():
        product_id = pair["product_id"]
        store_id = pair["store_id"]

        sku_info = get_latest_inventory_and_product_info(
            history_df, product_id, store_id
        )
        if sku_info is None:
            continue

        forecast_info = estimate_forecast_7day(
            history_df, ensemble_df, product_id, store_id
        )
        decision = calculate_reorder_for_one(sku_info, forecast_info)
        decision["product_id"] = product_id
        decision["store_id"] = store_id
        rows.append(decision)

    result = pd.DataFrame(rows)
    # Put key columns first for easy reading
    preferred = [
        "product_id",
        "store_id",
        "as_of_date",
        "current_inventory",
        "safety_stock",
        "lead_time_days",
        "avg_daily_forecast",
        "forecast_7day_total",
        "lead_time_demand",
        "reorder_point",
        "needs_reorder",
        "reorder_quantity",
        "forecast_source",
    ]
    cols = [c for c in preferred if c in result.columns] + [
        c for c in result.columns if c not in preferred
    ]
    result = result[cols]

    n_flagged = int(result["needs_reorder"].sum()) if len(result) else 0
    print(f"  Done. Rows={len(result)}, needs_reorder=True: {n_flagged}")
    return result


def save_reorder_table(result, config):
    """
    Save CSV + JSON for downstream agents.

    Output:
      (csv_path, json_path)
    """
    print("Step 9d: saving reorder table ...")
    out_dir = Path(config["PROJECT_ROOT"]) / "data" / "curated" / "inventory_logic"
    out_dir.mkdir(parents=True, exist_ok=True)

    csv_path = out_dir / "reorder_decisions.csv"
    json_path = out_dir / "reorder_decisions.json"

    result.to_csv(csv_path, index=False)
    # JSON list-of-dicts is easy for Agent scripts to load
    records = result.to_dict(orient="records")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2)

    print(f"  Saved CSV:  {csv_path}")
    print(f"  Saved JSON: {json_path}")
    return csv_path, json_path


def main():
    """Run Step 9 end-to-end."""
    print("=" * 60)
    print("Inventra AI - Step 9: Reorder calculator")
    print("=" * 60)

    try:
        config = load_config()
        result = build_reorder_table(config)
        csv_path, json_path = save_reorder_table(result, config)

        print()
        print("Preview (first 10 rows):")
        preview_cols = [
            "product_id",
            "store_id",
            "current_inventory",
            "reorder_point",
            "needs_reorder",
            "reorder_quantity",
        ]
        print(result[preview_cols].head(10).to_string(index=False))
        print()
        print("Step 9 complete.")
        print(f"Agents can read: {json_path}")
    except Exception as error:
        print("ERROR in Step 9:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
