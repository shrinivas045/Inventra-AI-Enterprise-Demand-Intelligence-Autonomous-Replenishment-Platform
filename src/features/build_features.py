"""
Inventra AI — Step 3: Feature engineering for demand forecasting.

Why pandas (not PySpark) for this step:
  Lag and rolling features need "look back N days within each store+product".
  In pandas that is a plain groupby + shift / rolling — easier for a beginner
  to read than Spark Window functions. Our local curated file is already a
  Parquet file, so pandas + pyarrow is a natural fit.
  (If we later process tens of millions of rows in the cloud, we can rewrite
   the same logic in Spark — the feature names stay the same.)

What this script adds (grouped by product_id + store_id, ordered by date):
  - Lag features: sales_lag_1, sales_lag_7, sales_lag_28
  - Rolling stats: mean/std over 7 and 28 days
  - Calendar: day_of_week, is_weekend
  - Pricing: discount_ratio, price_competitiveness
  - Event flags: is_holiday, is_promotion, is_festival (already joined in Step 2)

How to run (from inventra-ai/, venv active):
  python -m src.features.build_features
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from src.utils.config import load_config


def load_curated_table(config):
    """
    Load fact_demand_curated from the local Parquet file (Step 2 output).

    Input:
      config — dictionary from load_config()
    Output:
      pandas DataFrame
    """
    print("Step 3: loading curated table ...")

    project_root = Path(config["PROJECT_ROOT"])
    curated_path = (
        project_root
        / "data"
        / "curated"
        / "fact_demand_curated"
        / "fact_demand_curated.parquet"
    )

    if not curated_path.exists():
        raise FileNotFoundError(
            f"Curated file not found: {curated_path}\n"
            "Fix: run Step 2 first → python -m src.etl.run_etl_pipeline"
        )

    df = pd.read_parquet(curated_path)
    print(f"  Loaded {len(df)} rows, {len(df.columns)} columns from:")
    print(f"  {curated_path}")
    return df


def prepare_sorted_frame(df):
    """
    Make sure date is a real date type, and sort by product + store + date.

    Why sort?
      Lag/rolling features only make sense when each product-store history
      is in chronological order.

    Input:
      df — curated DataFrame
    Output:
      sorted DataFrame (new copy)
    """
    print("Step 3: preparing / sorting by product_id, store_id, date ...")

    out = df.copy()
    out["date"] = pd.to_datetime(out["date"])

    # Keys confirmed from your data: product_id (not sku_id), store_id, date
    out = out.sort_values(by=["product_id", "store_id", "date"])
    out = out.reset_index(drop=True)
    print("  Sort complete.")
    return out


def add_lag_features(df):
    """
    Add lag features: yesterday, 7 days ago, 28 days ago sales.

    For each product_id + store_id group:
      sales_lag_1  = units_sold from 1 day earlier in that group
      sales_lag_7  = units_sold from 7 rows earlier (≈ 1 week if daily data)
      sales_lag_28 = units_sold from 28 rows earlier (≈ 4 weeks)

    Note about NaNs:
      The first 1 / 7 / 28 rows of each product-store group have no history,
      so those lag values are NaN (missing). We LEAVE them as NaN on purpose.
      Why? Tree models (XGBoost) can handle missing values, and filling with 0
      would falsely mean "zero sales yesterday", which is different from
      "we do not know yet".

    Input:
      df — sorted curated DataFrame
    Output:
      DataFrame with lag columns added
    """
    print("Step 3a: adding lag features (1 / 7 / 28) ...")

    grouped = df.groupby(["product_id", "store_id"], sort=False)["units_sold"]

    df["sales_lag_1"] = grouped.shift(1)
    df["sales_lag_7"] = grouped.shift(7)
    df["sales_lag_28"] = grouped.shift(28)

    print("  Added: sales_lag_1, sales_lag_7, sales_lag_28")
    print("  NaNs at the start of each product-store history are expected.")
    return df


def add_rolling_features(df):
    """
    Add rolling mean and rolling standard deviation of sales.

    Windows used:
      7 days  → short-term recent demand
      28 days → roughly one-month demand pattern

    Important pandas detail:
      We use shift(1) BEFORE rolling so the window only uses PAST days,
      not today's units_sold. That avoids "leaking" the answer into features.

    NaNs:
      Until a product-store has enough past days, rolling values are NaN.
      We leave those NaNs (same reason as lag features).

    Input:
      df — DataFrame with lag features
    Output:
      DataFrame with rolling columns added
    """
    print("Step 3b: adding rolling mean / std (7 and 28 day windows) ...")

    # Build a helper series that is "yesterday's sales" inside each group
    past_sales = (
        df.groupby(["product_id", "store_id"], sort=False)["units_sold"]
        .shift(1)
    )

    # Attach temporarily so we can groupby + rolling on it
    df["_past_sales"] = past_sales

    grouped_past = df.groupby(["product_id", "store_id"], sort=False)["_past_sales"]

    # min_periods=1 means: start computing as soon as 1 past day exists
    # (still NaN on the very first row of each group because past_sales is NaN)
    df["sales_rolling_mean_7"] = grouped_past.transform(
        lambda s: s.rolling(window=7, min_periods=1).mean()
    )
    df["sales_rolling_std_7"] = grouped_past.transform(
        lambda s: s.rolling(window=7, min_periods=1).std()
    )
    df["sales_rolling_mean_28"] = grouped_past.transform(
        lambda s: s.rolling(window=28, min_periods=1).mean()
    )
    df["sales_rolling_std_28"] = grouped_past.transform(
        lambda s: s.rolling(window=28, min_periods=1).std()
    )

    # Remove the temporary helper column
    df = df.drop(columns=["_past_sales"])

    print(
        "  Added: sales_rolling_mean_7, sales_rolling_std_7, "
        "sales_rolling_mean_28, sales_rolling_std_28"
    )
    return df


def add_calendar_features(df):
    """
    Add simple calendar features from the date column.

    Columns:
      day_of_week — Monday=0 ... Sunday=6 (pandas default)
      is_weekend  — 1 if Saturday(5) or Sunday(6), else 0
                    (rebuilds/overwrites so it always matches the date)

    Input:
      df — feature DataFrame
    Output:
      DataFrame with calendar columns
    """
    print("Step 3c: adding calendar features ...")

    df["day_of_week"] = df["date"].dt.dayofweek
    df["is_weekend"] = df["day_of_week"].isin([5, 6]).astype(int)

    print("  Added/updated: day_of_week, is_weekend")
    return df


def add_pricing_features(df):
    """
    Add pricing features used by the demand model.

    discount_ratio:
      How much cheaper is the selling price vs the product list price?
        (product_list_price - price) / product_list_price
      Example: list 100, sell 80 → discount_ratio = 0.20

    price_competitiveness:
      Our price divided by competitor price.
        price / competitor_price
      < 1 means we are cheaper than the competitor (often good for demand).
      > 1 means we are more expensive.

    We already have competitor_price from Fact_Sales, so we do NOT need
    a separate pricing table.

    Division-by-zero:
      If list_price or competitor_price is 0 / missing, result is NaN.
      We leave NaN rather than inventing a fake ratio.

    Input:
      df — feature DataFrame
    Output:
      DataFrame with pricing columns
    """
    print("Step 3d: adding pricing features ...")

    list_price = df["product_list_price"].replace(0, np.nan)
    competitor = df["competitor_price"].replace(0, np.nan)

    df["discount_ratio"] = (list_price - df["price"]) / list_price
    df["price_competitiveness"] = df["price"] / competitor

    print("  Added: discount_ratio, price_competitiveness")
    return df


def ensure_event_flags(df):
    """
    Make sure event flag columns exist and are simple 0/1 integers.

    These were joined in Step 2 from holiday / promotion tables:
      is_holiday, is_festival, is_promotion

    Per your rule: every holiday is also a festival (already set in Step 2).

    Input:
      df — feature DataFrame
    Output:
      DataFrame with cleaned event flags
    """
    print("Step 3e: ensuring event flags (holiday / promo / festival) ...")

    for col_name in ["is_holiday", "is_festival", "is_promotion"]:
        if col_name not in df.columns:
            print(f"  WARNING: {col_name} missing — creating as 0")
            df[col_name] = 0
        df[col_name] = df[col_name].fillna(0).astype(int)

    print("  Ready: is_holiday, is_festival, is_promotion")
    return df


def save_feature_table(df, config):
    """
    Save the feature table as Parquet for Step 4 / training.

    Input:
      df     — final feature DataFrame
      config — load_config() dict
    Output:
      Path to the written Parquet file (as a string)
    """
    print("Step 3f: saving feature table ...")

    project_root = Path(config["PROJECT_ROOT"])
    out_dir = project_root / "data" / "curated" / "fact_demand_features"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "fact_demand_features.parquet"

    # Keep date as date (not datetime) for cleaner downstream joins
    df_to_save = df.copy()
    df_to_save["date"] = pd.to_datetime(df_to_save["date"]).dt.date

    df_to_save.to_parquet(out_file, index=False, engine="pyarrow")
    print(f"  SUCCESS: wrote {len(df_to_save)} rows to:")
    print(f"  {out_file}")
    return str(out_file)


def build_features():
    """
    Run the full Step 3 feature pipeline.

    Inputs:  none (reads Step 2 curated Parquet + .env)
    Output:  path to fact_demand_features.parquet
    """
    print("=" * 60)
    print("Inventra AI — Step 3: Feature engineering")
    print("=" * 60)

    try:
        config = load_config()
    except Exception as error:
        print("ERROR loading config:", error)
        sys.exit(1)

    try:
        df = load_curated_table(config)
        df = prepare_sorted_frame(df)
        df = add_lag_features(df)
        df = add_rolling_features(df)
        df = add_calendar_features(df)
        df = add_pricing_features(df)
        df = ensure_event_flags(df)
        out_path = save_feature_table(df, config)
    except Exception as error:
        print("ERROR during feature engineering:", error)
        sys.exit(1)

    # Small beginner-friendly preview of the new columns
    preview_cols = [
        "date",
        "store_id",
        "product_id",
        "units_sold",
        "sales_lag_1",
        "sales_lag_7",
        "sales_rolling_mean_7",
        "day_of_week",
        "is_weekend",
        "discount_ratio",
        "price_competitiveness",
        "is_holiday",
        "is_festival",
        "is_promotion",
    ]
    existing_preview = [c for c in preview_cols if c in df.columns]

    print()
    print("=" * 60)
    print("Step 3 complete.")
    print(f"Feature file: {out_path}")
    print("Preview (first 5 rows of key feature columns):")
    print(df[existing_preview].head(5).to_string(index=False))
    print()
    print("NaN reminder:")
    print("  Early rows per product-store have NaN lags/rolling values.")
    print("  That is normal — we leave them for the model to handle.")
    print("=" * 60)
    return out_path


if __name__ == "__main__":
    build_features()
