"""
Inventra AI — Step 5: Volatility segmentation.

What this script does:
  For each product_id + store_id (our SKU-store grain):
    1. Look at the trailing 12 weeks of daily sales (84 days)
    2. Compute CV = std(sales) / mean(sales)
    3. Compute zero_ratio_12w = fraction of those 12 weeks with ZERO total sales
    4. Assign a segment: Stable / General / Volatile / Zero-heavy
  Then save a sku_segment table locally (and try S3 if credentials work).

Why per product_id + store_id (not product only)?
  The same product can be steady in one store and spiky in another.
  Replenishment decisions are also store-specific.

Window note:
  Default trailing window = 12 weeks (84 days). Tunable in SEGMENT_CONFIG below.
  If you want a different window later, change WINDOW_DAYS / WINDOW_WEEKS only.

How to run (from inventra-ai/, venv active):
  python -m src.segmentation.volatility_segmentation
"""

import json
import sys
from pathlib import Path

import boto3
import numpy as np
import pandas as pd
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from src.utils.config import load_config


# ============================================================
# Tunable thresholds — change these without touching the logic
# ============================================================
SEGMENT_CONFIG = {
    # How far back we look when measuring volatility
    "WINDOW_WEEKS": 12,
    "WINDOW_DAYS": 84,  # 12 weeks * 7 days (kept explicit for beginners)

    # CV thresholds (coefficient of variation = std / mean)
    # CV < 0.5      → Stable   (steady, predictable)
    # 0.5 <= CV < 1.0 → General  (normal retail noise)
    # CV >= 1.0      → Volatile (erratic)
    "CV_STABLE_MAX": 0.5,
    "CV_GENERAL_MAX": 1.0,

    # If this fraction of the last 12 weeks had zero sales,
    # override into Zero-heavy (intermittent demand)
    "ZERO_RATIO_ZERO_HEAVY_MIN": 0.4,
}


def load_feature_sales(config):
    """
    Load the Step 3 feature table (we only need date/product/store/sales).

    Input:
      config — load_config() dict
    Output:
      pandas DataFrame with date, product_id, store_id, units_sold
    """
    print("Step 5a: loading feature table ...")

    project_root = Path(config["PROJECT_ROOT"])
    feature_path = (
        project_root
        / "data"
        / "curated"
        / "fact_demand_features"
        / "fact_demand_features.parquet"
    )

    if not feature_path.exists():
        raise FileNotFoundError(
            f"Feature file not found: {feature_path}\n"
            "Fix: run Step 3 first → python -m src.features.build_features"
        )

    df = pd.read_parquet(feature_path)
    needed = ["date", "product_id", "store_id", "units_sold"]
    for col in needed:
        if col not in df.columns:
            raise ValueError(f"Missing required column: {col}")

    out = df[needed].copy()
    out["date"] = pd.to_datetime(out["date"])
    out["units_sold"] = pd.to_numeric(out["units_sold"], errors="coerce").fillna(0.0)
    print(f"  Loaded {len(out)} rows")
    return out


def compute_metrics_for_one_group(group_df, window_days, window_weeks):
    """
    Compute CV and zero_ratio_12w for ONE product-store history.

    Inputs:
      group_df     — rows for one product_id + store_id (any date order)
      window_days  — e.g. 84
      window_weeks — e.g. 12
    Output:
      dict with cv, zero_ratio_12w, mean_sales, std_sales, n_days_used
    """
    g = group_df.sort_values("date").copy()

    # Use the latest date in THIS group as "today"
    latest_date = g["date"].max()
    start_date = latest_date - pd.Timedelta(days=window_days - 1)
    recent = g[g["date"] >= start_date].copy()

    n_days = len(recent)
    if n_days == 0:
        return {
            "cv": np.nan,
            "zero_ratio_12w": np.nan,
            "mean_sales": np.nan,
            "std_sales": np.nan,
            "n_days_used": 0,
            "window_end_date": latest_date,
        }

    mean_sales = float(recent["units_sold"].mean())
    std_sales = float(recent["units_sold"].std(ddof=0))  # population std (simple)

    # CV = std / mean. If mean is 0, CV is undefined → use NaN
    # (those cases almost always become Zero-heavy via zero_ratio)
    if mean_sales == 0:
        cv = np.nan
    else:
        cv = std_sales / mean_sales

    # zero_ratio_12w:
    # Split the recent window into week buckets, then ask:
    # "What fraction of those weeks had total sales == 0?"
    recent["year_week"] = recent["date"].dt.strftime("%Y-%W")
    weekly_totals = recent.groupby("year_week")["units_sold"].sum()
    # Keep at most the last window_weeks week buckets
    weekly_totals = weekly_totals.tail(window_weeks)
    if len(weekly_totals) == 0:
        zero_ratio = np.nan
    else:
        zero_weeks = (weekly_totals == 0).sum()
        zero_ratio = float(zero_weeks) / float(len(weekly_totals))

    return {
        "cv": cv,
        "zero_ratio_12w": zero_ratio,
        "mean_sales": mean_sales,
        "std_sales": std_sales,
        "n_days_used": n_days,
        "window_end_date": latest_date,
    }


def assign_segment(cv, zero_ratio, config):
    """
    Assign one segment label using simple threshold rules.

    Priority:
      1) Zero-heavy overrides everything if zero_ratio is high
      2) Else Stable / General / Volatile by CV

    What the colors/labels mean (plain English):
      Stable     — demand is steady; easier to forecast
      General    — normal day-to-day retail variation
      Volatile   — demand swings a lot; harder to forecast
      Zero-heavy — many weeks with no sales (intermittent demand)

    Inputs:
      cv         — coefficient of variation (float or NaN)
      zero_ratio — fraction of zero-sales weeks (float or NaN)
      config     — SEGMENT_CONFIG dict
    Output:
      segment name string
    """
    zero_cut = config["ZERO_RATIO_ZERO_HEAVY_MIN"]
    stable_max = config["CV_STABLE_MAX"]
    general_max = config["CV_GENERAL_MAX"]

    # Rule 1: zero-heavy override
    if zero_ratio is not None and not pd.isna(zero_ratio) and zero_ratio > zero_cut:
        return "Zero-heavy"

    # Rule 2: if CV missing (e.g. mean sales = 0), treat as Zero-heavy
    if cv is None or pd.isna(cv):
        return "Zero-heavy"

    # Rule 3: CV bands
    if cv < stable_max:
        return "Stable"
    if cv < general_max:
        return "General"
    return "Volatile"


def build_sku_segment_table(sales_df, config=SEGMENT_CONFIG):
    """
    Build one row per product_id + store_id with metrics + segment.

    Input:
      sales_df — date/product_id/store_id/units_sold
      config   — SEGMENT_CONFIG thresholds
    Output:
      pandas DataFrame (sku_segment table)
    """
    print("Step 5b: computing CV and zero_ratio per product-store ...")
    print(f"  WINDOW_DAYS = {config['WINDOW_DAYS']}, WINDOW_WEEKS = {config['WINDOW_WEEKS']}")
    print(
        f"  Thresholds: CV_STABLE_MAX={config['CV_STABLE_MAX']}, "
        f"CV_GENERAL_MAX={config['CV_GENERAL_MAX']}, "
        f"ZERO_RATIO_ZERO_HEAVY_MIN={config['ZERO_RATIO_ZERO_HEAVY_MIN']}"
    )

    rows = []
    grouped = sales_df.groupby(["product_id", "store_id"], sort=True)

    for (product_id, store_id), group_df in grouped:
        metrics = compute_metrics_for_one_group(
            group_df,
            window_days=config["WINDOW_DAYS"],
            window_weeks=config["WINDOW_WEEKS"],
        )
        segment = assign_segment(
            metrics["cv"],
            metrics["zero_ratio_12w"],
            config,
        )
        rows.append(
            {
                "product_id": product_id,
                "store_id": store_id,
                "cv": metrics["cv"],
                "zero_ratio_12w": metrics["zero_ratio_12w"],
                "mean_sales_12w": metrics["mean_sales"],
                "std_sales_12w": metrics["std_sales"],
                "n_days_used": metrics["n_days_used"],
                "window_end_date": metrics["window_end_date"],
                "segment": segment,
            }
        )

    result = pd.DataFrame(rows)
    print(f"  Built segment table with {len(result)} product-store rows")
    print("  Segment counts:")
    print(result["segment"].value_counts().to_string())
    return result


def save_sku_segment_local(segment_df, config):
    """
    Save sku_segment as local Parquet + a small JSON summary.

    Input:
      segment_df — segment table
      config     — load_config() dict
    Output:
      Path to the Parquet file
    """
    print("Step 5c: saving sku_segment locally ...")

    project_root = Path(config["PROJECT_ROOT"])
    out_dir = project_root / "data" / "curated" / "sku_segment"
    out_dir.mkdir(parents=True, exist_ok=True)

    out_parquet = out_dir / "sku_segment.parquet"
    out_csv = out_dir / "sku_segment.csv"
    out_summary = out_dir / "sku_segment_summary.json"

    to_save = segment_df.copy()
    to_save["window_end_date"] = pd.to_datetime(to_save["window_end_date"]).dt.date

    to_save.to_parquet(out_parquet, index=False, engine="pyarrow")
    to_save.to_csv(out_csv, index=False)

    summary = {
        "row_count": int(len(to_save)),
        "segment_counts": to_save["segment"].value_counts().to_dict(),
        "thresholds_used": SEGMENT_CONFIG,
    }
    with open(out_summary, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(f"  SUCCESS: {out_parquet}")
    print(f"  Also wrote CSV preview: {out_csv}")
    print(f"  Summary JSON: {out_summary}")
    return out_parquet


def upload_sku_segment_to_s3(local_parquet, config):
    """
    Upload sku_segment.parquet to the curated S3 bucket (best-effort).

    Destination:
      s3://<S3_CURATED_BUCKET>/curated/sku_segment/sku_segment.parquet

    With placeholder credentials this prints a clear failure and returns False.
    """
    print("Step 5d: uploading sku_segment to S3 (optional until credentials are real) ...")

    bucket = config.get("S3_CURATED_BUCKET", "")
    if not bucket:
        print("  SKIP: S3_CURATED_BUCKET is empty")
        return False

    if config.get("AWS_ACCESS_KEY_ID") in ("", "demo_access_key"):
        print("  SKIP: placeholder AWS credentials — local file is enough for now")
        return False

    s3_key = "curated/sku_segment/sku_segment.parquet"
    try:
        client = boto3.client(
            "s3",
            aws_access_key_id=config["AWS_ACCESS_KEY_ID"],
            aws_secret_access_key=config["AWS_SECRET_ACCESS_KEY"],
            region_name=config["AWS_REGION"],
        )
        print(f"  Uploading -> s3://{bucket}/{s3_key}")
        client.upload_file(str(local_parquet), bucket, s3_key)
        print("  SUCCESS: uploaded sku_segment to S3")
        return True
    except (NoCredentialsError, ClientError, BotoCoreError) as error:
        print(f"  FAILURE uploading to S3: {error}")
        return False
    except Exception as error:
        print(f"  FAILURE (unexpected): {error}")
        return False


def merge_zero_ratio_onto_features(segment_df, config):
    """
    Convenience for later training (Step 6):
      Attach zero_ratio_12w + segment onto the feature table and save a copy.

    This does NOT overwrite the original feature file.
    Output file:
      data/curated/fact_demand_features/fact_demand_features_with_segment.parquet
    """
    print("Step 5e: merging segment + zero_ratio_12w onto features (for Step 6) ...")

    project_root = Path(config["PROJECT_ROOT"])
    feature_path = (
        project_root
        / "data"
        / "curated"
        / "fact_demand_features"
        / "fact_demand_features.parquet"
    )
    features = pd.read_parquet(feature_path)

    keep_cols = ["product_id", "store_id", "zero_ratio_12w", "cv", "segment"]
    merged = features.merge(
        segment_df[keep_cols],
        on=["product_id", "store_id"],
        how="left",
    )

    out_path = (
        project_root
        / "data"
        / "curated"
        / "fact_demand_features"
        / "fact_demand_features_with_segment.parquet"
    )
    merged.to_parquet(out_path, index=False, engine="pyarrow")
    print(f"  SUCCESS: {out_path}")
    return out_path


def main():
    """Run Step 5 end-to-end."""
    print("=" * 60)
    print("Inventra AI — Step 5: Volatility segmentation")
    print("=" * 60)

    try:
        config = load_config()
        sales_df = load_feature_sales(config)
        segment_df = build_sku_segment_table(sales_df, SEGMENT_CONFIG)
        local_parquet = save_sku_segment_local(segment_df, config)
        upload_sku_segment_to_s3(local_parquet, config)
        merge_zero_ratio_onto_features(segment_df, config)
    except Exception as error:
        print("ERROR during Step 5:", error)
        sys.exit(1)

    print()
    print("=" * 60)
    print("Step 5 complete.")
    print("Preview (first 10 product-store segments):")
    preview_cols = [
        "product_id",
        "store_id",
        "cv",
        "zero_ratio_12w",
        "mean_sales_12w",
        "segment",
    ]
    print(segment_df[preview_cols].head(10).to_string(index=False))
    print("=" * 60)


if __name__ == "__main__":
    main()
