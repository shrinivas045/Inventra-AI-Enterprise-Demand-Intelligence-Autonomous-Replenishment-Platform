"""
SageMaker entry-point script for XGBoost (Tweedie) training.

Runs INSIDE the SageMaker XGBoost container.
Reads:
  train channel      - CSV (label col 0, no header)
  validation channel - CSV (label col 0, no header)
  meta channel       - CSV with date,product_id,store_id,units_sold (with header)

Writes into /opt/ml/model/:
  xgboost_model.json
  val_forecast_xgboost.csv   (with date/product_id/store_id for ensemble)
  val_metrics_xgboost.json
"""

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb


def first_file(folder, pattern):
    """Return the first matching file in a SageMaker channel folder."""
    folder = Path(folder)
    files = sorted(folder.glob(pattern))
    if not files:
        raise FileNotFoundError(f"No files matching {pattern} in {folder}")
    return files[0]


def main():
    """Train XGBoost with Tweedie objective inside SageMaker."""
    print("XGBoost SageMaker entry point starting ...")

    train_dir = Path(os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train"))
    val_dir = Path(os.environ.get("SM_CHANNEL_VALIDATION", "/opt/ml/input/data/validation"))
    meta_dir = Path(os.environ.get("SM_CHANNEL_META", "/opt/ml/input/data/meta"))
    model_dir = Path(os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
    model_dir.mkdir(parents=True, exist_ok=True)

    train_path = first_file(train_dir, "*.csv")
    val_path = first_file(val_dir, "*.csv")
    print(f"train={train_path}")
    print(f"val={val_path}")

    train_df = pd.read_csv(train_path, header=None)
    val_df = pd.read_csv(val_path, header=None)

    y_train = train_df.iloc[:, 0]
    x_train = train_df.iloc[:, 1:]
    y_val = val_df.iloc[:, 0]
    x_val = val_df.iloc[:, 1:]

    max_depth = int(os.environ.get("SM_HP_MAX_DEPTH", "6"))
    eta = float(os.environ.get("SM_HP_ETA", "0.1"))
    num_round = int(os.environ.get("SM_HP_NUM_ROUND", "100"))
    subsample = float(os.environ.get("SM_HP_SUBSAMPLE", "0.8"))
    colsample_bytree = float(os.environ.get("SM_HP_COLSAMPLE_BYTREE", "0.8"))
    min_child_weight = float(os.environ.get("SM_HP_MIN_CHILD_WEIGHT", "1"))
    reg_lambda = float(os.environ.get("SM_HP_LAMBDA", os.environ.get("SM_HP_REG_LAMBDA", "1")))
    reg_alpha = float(os.environ.get("SM_HP_ALPHA", os.environ.get("SM_HP_REG_ALPHA", "0")))

    model = xgb.XGBRegressor(
        objective="reg:tweedie",
        tweedie_variance_power=1.5,
        n_estimators=num_round,
        max_depth=max_depth,
        learning_rate=eta,
        subsample=subsample,
        colsample_bytree=colsample_bytree,
        min_child_weight=min_child_weight,
        reg_lambda=reg_lambda,
        reg_alpha=reg_alpha,
        random_state=42,
        n_jobs=4,
    )
    print("Fitting XGBoost (Tweedie) ...")
    model.fit(x_train, y_train)

    pred = np.clip(model.predict(x_val), 0, None)
    mae = float(np.mean(np.abs(y_val.to_numpy() - pred)))
    denom = float(np.sum(np.abs(y_val.to_numpy())))
    wape = float(np.sum(np.abs(y_val.to_numpy() - pred)) / denom * 100.0) if denom else float("nan")

    model.save_model(model_dir / "xgboost_model.json")

    # Attach date/product/store from meta channel (same row order as validation CSV)
    if meta_dir.exists() and list(meta_dir.glob("*.csv")):
        meta = pd.read_csv(first_file(meta_dir, "*.csv"))
        forecast = meta.copy()
        if len(forecast) != len(pred):
            print(
                f"WARNING: meta rows ({len(forecast)}) != pred rows ({len(pred)}); "
                "falling back to row_id only"
            )
            forecast = pd.DataFrame(
                {"row_id": np.arange(len(pred)), "units_sold": y_val.to_numpy(), "yhat_xgboost": pred}
            )
        else:
            forecast["yhat_xgboost"] = pred
    else:
        forecast = pd.DataFrame(
            {"row_id": np.arange(len(pred)), "units_sold": y_val.to_numpy(), "yhat_xgboost": pred}
        )

    forecast.to_csv(model_dir / "val_forecast_xgboost.csv", index=False)
    with open(model_dir / "val_metrics_xgboost.json", "w", encoding="utf-8") as f:
        json.dump({"MAE": mae, "WAPE": wape}, f, indent=2)

    print(f"MAE={mae:.4f} WAPE={wape:.4f}")
    print("XGBoost SageMaker entry point finished.")


if __name__ == "__main__":
    main()
