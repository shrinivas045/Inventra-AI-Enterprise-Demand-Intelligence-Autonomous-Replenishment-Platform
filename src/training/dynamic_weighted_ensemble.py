"""
Inventra AI — Step 6e: Dynamic weighted ensemble of the three models.

Idea (beginner version):
  1) Load each model's validation forecasts
  2) Score each model with WAPE (or another error) on the shared rows
  3) Convert errors into weights:
       weight_i = (1 / error_i) / sum(1 / error_j for all j)
     Lower error → larger weight.
  4) Final forecast = weighted average of the three yhat columns
  5) Save weights JSON so production inference can reload them later

NOTE:
  Re-run this script after every retraining cycle so weights stay fresh.

How to run:
  python -m src.training.dynamic_weighted_ensemble
"""

import json
import sys
from pathlib import Path

import boto3
import numpy as np
import pandas as pd
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from src.training.metrics import all_metrics, wape
from src.utils.config import load_config


def load_forecast_csv(path, yhat_col):
    """
    Load one model's validation forecast file.

    Inputs:
      path     — CSV path
      yhat_col — name of prediction column
    Output:
      DataFrame with date/product_id/store_id/units_sold/yhat_col
    """
    if not path.exists():
        raise FileNotFoundError(f"Missing forecast file: {path}")
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"])
    needed = ["date", "product_id", "store_id", "units_sold", yhat_col]
    for col in needed:
        if col not in df.columns:
            raise ValueError(f"{path} is missing column: {col}")
    return df[needed]


def compute_inverse_error_weights(errors):
    """
    Convert model errors into weights.

    Formula:
      weight_i = (1 / error_i) / sum_j (1 / error_j)

    Why this works:
      If model A has half the error of model B, it gets about twice the weight.
      Models that are worse automatically get a smaller say in the ensemble.

    Input:
      errors — dict like {"xgboost": 12.5, "prophet": 20.0, "deepar": 18.0}
    Output:
      dict of weights that sum to 1.0
    """
    print("  Computing inverse-error weights ...")
    print("  Formula: weight_i = (1/error_i) / sum(1/error_j)")

    inv = {}
    for name, err in errors.items():
        # Guard against zero/NaN error (perfect score → huge weight, clamp tiny)
        if err is None or np.isnan(err) or err <= 0:
            inv[name] = 1e6
        else:
            inv[name] = 1.0 / float(err)

    total = sum(inv.values())
    weights = {name: value / total for name, value in inv.items()}
    return weights


def save_weights(weights, metrics_by_model, config):
    """
    Save latest_weights.json locally (and try S3 if credentials are real).

    Output path:
      data/curated/models/ensemble/latest_weights.json
      s3://<bucket>/model_weights/latest_weights.json
    """
    project_root = Path(config["PROJECT_ROOT"])
    out_dir = project_root / "data" / "curated" / "models" / "ensemble"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "latest_weights.json"

    payload = {
        "weights": weights,
        "metric_used_for_weights": "WAPE",
        "validation_metrics": metrics_by_model,
        "note": "Refresh these weights after every retraining cycle.",
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"  Saved weights locally: {out_path}")

    # Best-effort S3 upload
    if config.get("AWS_ACCESS_KEY_ID") in ("", "demo_access_key"):
        print("  SKIP S3 upload (placeholder AWS credentials)")
        return out_path

    bucket = config.get("S3_CURATED_BUCKET", "")
    key = "model_weights/latest_weights.json"
    try:
        client = boto3.client(
            "s3",
            aws_access_key_id=config["AWS_ACCESS_KEY_ID"],
            aws_secret_access_key=config["AWS_SECRET_ACCESS_KEY"],
            region_name=config["AWS_REGION"],
        )
        client.upload_file(str(out_path), bucket, key)
        print(f"  Uploaded weights -> s3://{bucket}/{key}")
    except (NoCredentialsError, ClientError, BotoCoreError, Exception) as error:
        print(f"  S3 upload failed (local file still OK): {error}")

    return out_path


def main():
    """Build the weighted ensemble from the three validation forecast files."""
    print("=" * 60)
    print("Inventra AI — Step 6e: Dynamic weighted ensemble")
    print("=" * 60)

    try:
        config = load_config()
        root = Path(config["PROJECT_ROOT"]) / "data" / "curated" / "models"

        xgb = load_forecast_csv(root / "xgboost" / "val_forecast_xgboost.csv", "yhat_xgboost")
        prophet = load_forecast_csv(root / "prophet" / "val_forecast_prophet.csv", "yhat_prophet")
        deepar = load_forecast_csv(root / "deepar" / "val_forecast_deepar.csv", "yhat_deepar")

        print("Step 6e: merging forecasts on shared validation rows ...")
        merged = xgb.merge(
            prophet,
            on=["date", "product_id", "store_id", "units_sold"],
            how="inner",
        )
        merged = merged.merge(
            deepar,
            on=["date", "product_id", "store_id", "units_sold"],
            how="inner",
        )
        print(f"  Shared validation rows: {len(merged)}")

        if len(merged) == 0:
            raise RuntimeError(
                "No overlapping validation rows across the three models.\n"
                "Prophet only trains Stable/General and may use a max_series cap.\n"
                "Try raising PROPHET_MAX_SERIES or re-run trainings."
            )

        # Per-model metrics on the shared window
        metrics_by_model = {
            "xgboost": all_metrics(merged["units_sold"], merged["yhat_xgboost"]),
            "prophet": all_metrics(merged["units_sold"], merged["yhat_prophet"]),
            "deepar": all_metrics(merged["units_sold"], merged["yhat_deepar"]),
        }

        print("  Per-model validation metrics (shared rows):")
        for model_name, metrics in metrics_by_model.items():
            print(f"    {model_name}:")
            for metric_name, value in metrics.items():
                print(f"      {metric_name}: {value:.4f}")

        # Use WAPE for weighting (stable with zeros)
        errors = {
            "xgboost": metrics_by_model["xgboost"]["WAPE"],
            "prophet": metrics_by_model["prophet"]["WAPE"],
            "deepar": metrics_by_model["deepar"]["WAPE"],
        }
        weights = compute_inverse_error_weights(errors)
        print("  Ensemble weights:")
        for name, weight in weights.items():
            print(f"    {name}: {weight:.4f}")

        merged["yhat_ensemble"] = (
            weights["xgboost"] * merged["yhat_xgboost"]
            + weights["prophet"] * merged["yhat_prophet"]
            + weights["deepar"] * merged["yhat_deepar"]
        )

        ensemble_metrics = all_metrics(merged["units_sold"], merged["yhat_ensemble"])
        print("  Ensemble validation metrics:")
        for metric_name, value in ensemble_metrics.items():
            print(f"    {metric_name}: {value:.4f}")

        out_dir = root / "ensemble"
        out_dir.mkdir(parents=True, exist_ok=True)
        forecast_path = out_dir / "val_forecast_ensemble.csv"
        merged.to_csv(forecast_path, index=False)
        print(f"  Saved ensemble forecasts: {forecast_path}")

        with open(out_dir / "val_metrics_ensemble.json", "w", encoding="utf-8") as f:
            json.dump(ensemble_metrics, f, indent=2)

        save_weights(weights, metrics_by_model, config)
        print("Step 6e complete.")

    except Exception as error:
        print("ERROR in Step 6e:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
