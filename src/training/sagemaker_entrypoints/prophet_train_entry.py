"""
SageMaker entry-point script for Prophet training.

This file runs INSIDE the SageMaker training container (not on your laptop).
SageMaker copies it there when we set entry_point=... on the estimator.

It expects:
  /opt/ml/input/data/train/prophet_train.parquet
  /opt/ml/input/data/validation/prophet_validation.parquet

It writes:
  /opt/ml/model/val_forecast_prophet.csv
  /opt/ml/model/val_metrics_prophet.json
"""

import json
import os
import warnings
from pathlib import Path

import pandas as pd

warnings.filterwarnings("ignore")


def find_parquet(folder):
    """Return the first .parquet file inside a SageMaker channel folder."""
    folder = Path(folder)
    files = list(folder.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"No parquet files in {folder}")
    return files[0]


def train_one(series_df, periods):
    """Fit one Prophet model and forecast `periods` days."""
    from prophet import Prophet

    train = series_df[["date", "units_sold"]].copy()
    train = train.rename(columns={"date": "ds", "units_sold": "y"})
    train["ds"] = pd.to_datetime(train["ds"])
    if len(train) < 30:
        return None

    model = Prophet(
        daily_seasonality=False,
        weekly_seasonality=True,
        yearly_seasonality=True,
    )
    model.fit(train)
    future = model.make_future_dataframe(periods=periods, include_history=False)
    forecast = model.predict(future)
    return forecast[["ds", "yhat"]]


def main():
    """SageMaker training entry point."""
    print("Prophet SageMaker entry point starting ...")

    train_dir = Path(os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train"))
    val_dir = Path(os.environ.get("SM_CHANNEL_VALIDATION", "/opt/ml/input/data/validation"))
    model_dir = Path(os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
    model_dir.mkdir(parents=True, exist_ok=True)

    max_series = int(os.environ.get("SM_HP_MAX_SERIES", "10"))
    print(f"max_series={max_series}")

    train_df = pd.read_parquet(find_parquet(train_dir))
    val_df = pd.read_parquet(find_parquet(val_dir))
    train_df["date"] = pd.to_datetime(train_df["date"])
    val_df["date"] = pd.to_datetime(val_df["date"])

    # Stable + General only (same rule as local mode)
    if "segment" in train_df.columns:
        allowed = ["Stable", "General"]
        train_df = train_df[train_df["segment"].isin(allowed)].copy()
        val_df = val_df[val_df["segment"].isin(allowed)].copy()

    val_days = int(val_df["date"].nunique())
    pairs = train_df[["product_id", "store_id"]].drop_duplicates().head(max_series)

    all_forecasts = []
    for _, row in pairs.iterrows():
        product_id = row["product_id"]
        store_id = row["store_id"]
        print(f"Fitting Prophet for {product_id} / {store_id}")

        series_train = train_df[
            (train_df["product_id"] == product_id) & (train_df["store_id"] == store_id)
        ]
        series_val = val_df[
            (val_df["product_id"] == product_id) & (val_df["store_id"] == store_id)
        ]
        try:
            forecast = train_one(series_train, periods=val_days)
            if forecast is None:
                continue
            merged = series_val[["date", "product_id", "store_id", "units_sold"]].copy()
            forecast = forecast.rename(columns={"ds": "date", "yhat": "yhat_prophet"})
            merged = merged.merge(forecast, on="date", how="left")
            merged["yhat_prophet"] = merged["yhat_prophet"].clip(lower=0)
            all_forecasts.append(merged)
        except Exception as error:
            print(f"Skip {product_id}/{store_id}: {error}")

    if not all_forecasts:
        raise RuntimeError("No Prophet models trained successfully in the container.")

    result = pd.concat(all_forecasts, ignore_index=True)
    out_csv = model_dir / "val_forecast_prophet.csv"
    result.to_csv(out_csv, index=False)
    print(f"Wrote {out_csv}")

    # Simple metrics without importing inventra package (container is isolated)
    import numpy as np

    y_true = result["units_sold"].to_numpy(dtype=float)
    y_pred = result["yhat_prophet"].to_numpy(dtype=float)
    mae = float(np.mean(np.abs(y_true - y_pred)))
    denom = np.sum(np.abs(y_true))
    wape = float(np.sum(np.abs(y_true - y_pred)) / denom * 100.0) if denom else float("nan")
    metrics = {"MAE": mae, "WAPE": wape}
    with open(model_dir / "val_metrics_prophet.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)
    print("Prophet SageMaker entry point finished.")


if __name__ == "__main__":
    main()
