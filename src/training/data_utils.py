"""
Inventra AI — small helpers shared by training scripts.

What this file does:
  - Load the feature table (with segment + zero_ratio_12w from Step 5)
  - Make a simple time-based train / validation split
  - Optional stricter train / val / test split (for honest final metrics)
  - List which columns are model features vs the target
  - Block known leaky columns from XGBoost features
"""

from pathlib import Path

import pandas as pd

from src.utils.config import load_config


# Columns we never feed into XGBoost as raw features (IDs / text / target)
ID_AND_TEXT_COLS = [
    "date",
    "product_id",
    "store_id",
    "supplier_id",
    "warehouse_id",
    "store_city",
    "store_state",
    "store_region",
    "warehouse_city",
    "warehouse_region",
    "category",
    "sub_category",
    "brand",
    "weekday",
    "season",
    "holiday_name",
    "weather_condition",
    "store_size",
    "segment",  # useful for filtering, not as a raw numeric feature here
]

# ------------------------------------------------------------
# Known leakage risks (beginner hardening — honest metrics)
# ------------------------------------------------------------
# revenue        ≈ units_sold * price  → almost the target itself
# closing_stock  often moves with today's sales (inventory identity)
# cv / zero_ratio_12w were computed using the series end (includes holdout)
#   then pasted onto ALL history → train sees future-ish summary stats
# ------------------------------------------------------------
LEAKY_FEATURE_COLS = [
    "revenue",
    "closing_stock",
    "cv",
    "zero_ratio_12w",
]


def load_training_frame(config=None):
    """
    Load fact_demand_features_with_segment.parquet from Step 5.

    Input:
      config — optional load_config() dict
    Output:
      pandas DataFrame ready for training
    """
    if config is None:
        config = load_config()

    project_root = Path(config["PROJECT_ROOT"])
    path = (
        project_root
        / "data"
        / "curated"
        / "fact_demand_features"
        / "fact_demand_features_with_segment.parquet"
    )

    if not path.exists():
        raise FileNotFoundError(
            f"Missing: {path}\n"
            "Fix: run Step 5 first → python -m src.segmentation.volatility_segmentation"
        )

    df = pd.read_parquet(path)
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["product_id", "store_id", "date"]).reset_index(drop=True)
    print(f"Loaded training frame: {len(df)} rows from {path}")
    return df


def time_based_split(df, val_days=28):
    """
    Split by time (not random): last val_days = validation, earlier = train.

    Why time-based?
      Random splits leak future information into training.
      Forecasting must always train on the past and test on the future.

    Inputs:
      df       — full feature table
      val_days — how many days at the end to hold out (default 28 ≈ 4 weeks)
    Output:
      (train_df, val_df)
    """
    print(f"Making time-based split: last {val_days} days = validation ...")
    max_date = df["date"].max()
    cutoff = max_date - pd.Timedelta(days=val_days - 1)

    train_df = df[df["date"] < cutoff].copy()
    val_df = df[df["date"] >= cutoff].copy()

    print(f"  Train rows: {len(train_df)} (before {cutoff.date()})")
    print(f"  Val rows:   {len(val_df)} ({cutoff.date()} to {max_date.date()})")
    return train_df, val_df


def time_based_train_val_test_split(df, val_days=28, test_days=28):
    """
    Stricter three-way time split for honest reporting.

    Layout (newest → oldest):
      TEST  = last test_days
      VAL   = the val_days just before test
      TRAIN = everything before val

    Use VAL to pick models / ensemble weights.
    Use TEST only once for the final score in evaluate.py.

    Inputs:
      df / val_days / test_days
    Output:
      (train_df, val_df, test_df)
    """
    print(
        f"Making train/val/test split: "
        f"val={val_days} days, test={test_days} days ..."
    )
    max_date = df["date"].max()
    test_start = max_date - pd.Timedelta(days=test_days - 1)
    val_start = test_start - pd.Timedelta(days=val_days)

    train_df = df[df["date"] < val_start].copy()
    val_df = df[(df["date"] >= val_start) & (df["date"] < test_start)].copy()
    test_df = df[df["date"] >= test_start].copy()

    print(f"  Train rows: {len(train_df)} (before {val_start.date()})")
    print(
        f"  Val rows:   {len(val_df)} "
        f"({val_start.date()} to {(test_start - pd.Timedelta(days=1)).date()})"
    )
    print(f"  Test rows:  {len(test_df)} ({test_start.date()} to {max_date.date()})")
    return train_df, val_df, test_df


def get_feature_columns(df):
    """
    Pick numeric feature columns for XGBoost.

    Skips IDs/text AND known leaky columns listed in LEAKY_FEATURE_COLS.

    Input:
      df — training DataFrame
    Output:
      list of column name strings (does NOT include units_sold target)
    """
    feature_cols = []
    skipped_leaky = []
    for col in df.columns:
        if col == "units_sold":
            continue
        if col in ID_AND_TEXT_COLS:
            continue
        if col in LEAKY_FEATURE_COLS:
            skipped_leaky.append(col)
            continue
        # Keep only numeric-like columns
        if pd.api.types.is_numeric_dtype(df[col]):
            feature_cols.append(col)

    if skipped_leaky:
        print(
            "  Skipping leaky feature columns: "
            + ", ".join(sorted(skipped_leaky))
        )
    print(f"Using {len(feature_cols)} numeric feature columns for XGBoost")
    return feature_cols


def training_output_dir(config, model_name):
    """
    Create/return data/curated/models/<model_name>/ folder.

    Inputs:
      config     — load_config() dict
      model_name — e.g. "xgboost", "prophet", "deepar"
    Output:
      Path object
    """
    out = Path(config["PROJECT_ROOT"]) / "data" / "curated" / "models" / model_name
    out.mkdir(parents=True, exist_ok=True)
    return out
