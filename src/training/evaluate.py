"""
Inventra AI — Step 8: Evaluate the final ensemble on a held-out period.

What this script does:
  1. Loads each model's held-out forecasts (XGBoost / Prophet / DeepAR)
  2. Loads ensemble weights from Step 6e (latest_weights.json)
  3. Builds the weighted ensemble prediction on shared rows
  4. Reports the required metrics: sMAPE, WAPE, MAE
  5. Prints a simple table and saves a CSV report

Note about the "test" window (IMPORTANT — honest metrics):
  With our beginner pipeline, the last 28 days were held out from training.
  Step 8 scores the ensemble on that SAME held-out window that was also used
  to set ensemble weights. That is convenient for demos, but it is NOT a
  fully independent final test.

  Hardening helpers now exist in data_utils.py:
    - LEAKY_FEATURE_COLS blocks revenue / closing_stock / cv / zero_ratio_12w
    - time_based_train_val_test_split() for a true train/val/test layout
  Re-run Step 7 (HPO) after the leaky-column fix so XGBoost metrics are honest.

How to run:
  python -m src.training.evaluate

Tip:
  After GridSearchCV (Step 7), re-run the ensemble first so weights match
  the new XGBoost forecasts:
    python -m src.training.dynamic_weighted_ensemble
    python -m src.training.evaluate
"""

import json
import sys
from pathlib import Path

import pandas as pd

from src.training.metrics import mae, smape, wape, all_metrics
from src.utils.config import load_config


def load_forecast(path, yhat_col):
    """
    Load one model forecast CSV.

    Inputs:
      path     — CSV path
      yhat_col — prediction column name
    Output:
      DataFrame with date, product_id, store_id, units_sold, yhat_col
    """
    if not path.exists():
        raise FileNotFoundError(
            f"Missing forecast file: {path}\n"
            "Fix: run the matching training / Step 7 / ensemble steps first."
        )
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"])
    needed = ["date", "product_id", "store_id", "units_sold", yhat_col]
    for col in needed:
        if col not in df.columns:
            raise ValueError(f"{path} is missing column: {col}")
    return df[needed]


def load_weights(path):
    """
    Load ensemble weights JSON.

    Input:
      path — latest_weights.json
    Output:
      dict like {"xgboost": 0.9, "prophet": 0.05, "deepar": 0.05}
    """
    if not path.exists():
        raise FileNotFoundError(
            f"Missing weights file: {path}\n"
            "Fix: python -m src.training.dynamic_weighted_ensemble"
        )
    with open(path, "r", encoding="utf-8") as f:
        payload = json.load(f)
    weights = payload.get("weights", {})
    for name in ["xgboost", "prophet", "deepar"]:
        if name not in weights:
            raise ValueError(f"weights JSON missing key: {name}")
    return weights


def print_metrics_table(rows):
    """
    Print a plain beginner-friendly metrics table.

    Input:
      rows — list of dicts with keys: model, sMAPE, WAPE, MAE, n_rows
    """
    print()
    print("=" * 72)
    print(f"{'Model':<12} {'sMAPE':>12} {'WAPE':>12} {'MAE':>12} {'Rows':>8}")
    print("-" * 72)
    for row in rows:
        print(
            f"{row['model']:<12} "
            f"{row['sMAPE']:>12.4f} "
            f"{row['WAPE']:>12.4f} "
            f"{row['MAE']:>12.4f} "
            f"{row['n_rows']:>8d}"
        )
    print("=" * 72)
    print("Lower is better for all three metrics.")
    print("Required reporting metrics for this project: sMAPE, WAPE, MAE.")


def evaluate():
    """
    Run Step 8 evaluation and write a CSV report.

    Output:
      Path to evaluation_report.csv
    """
    print("=" * 60)
    print("Inventra AI - Step 8: Evaluation")
    print("=" * 60)
    print(
        "NOTE: This scores the same held-out window used for ensemble weights.\n"
        "      After dropping leaky features, re-run Step 7 HPO for fairer XGBoost numbers.\n"
        "      See docs/hardening_checklist.md"
    )

    config = load_config()
    root = Path(config["PROJECT_ROOT"]) / "data" / "curated" / "models"

    print("Step 8a: loading model forecasts ...")
    xgb = load_forecast(root / "xgboost" / "val_forecast_xgboost.csv", "yhat_xgboost")
    prophet = load_forecast(root / "prophet" / "val_forecast_prophet.csv", "yhat_prophet")
    deepar = load_forecast(root / "deepar" / "val_forecast_deepar.csv", "yhat_deepar")
    weights = load_weights(root / "ensemble" / "latest_weights.json")

    print("  Ensemble weights:")
    for name, value in weights.items():
        print(f"    {name}: {value:.4f}")

    print("Step 8b: merging on shared held-out rows ...")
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
    print(f"  Shared evaluation rows: {len(merged)}")

    if len(merged) == 0:
        raise RuntimeError(
            "No overlapping rows across the three forecast files.\n"
            "Prophet may cover fewer product-stores. Re-run training/ensemble."
        )

    print("Step 8c: building weighted ensemble forecast ...")
    merged["yhat_ensemble"] = (
        weights["xgboost"] * merged["yhat_xgboost"]
        + weights["prophet"] * merged["yhat_prophet"]
        + weights["deepar"] * merged["yhat_deepar"]
    )

    # Per-model + ensemble metrics on the shared window
    candidates = [
        ("xgboost", "yhat_xgboost"),
        ("prophet", "yhat_prophet"),
        ("deepar", "yhat_deepar"),
        ("ensemble", "yhat_ensemble"),
    ]

    rows = []
    detailed = {}
    for model_name, col in candidates:
        y_true = merged["units_sold"].values
        y_pred = merged[col].values
        row = {
            "model": model_name,
            "sMAPE": smape(y_true, y_pred),
            "WAPE": wape(y_true, y_pred),
            "MAE": mae(y_true, y_pred),
            "n_rows": len(merged),
        }
        rows.append(row)
        detailed[model_name] = all_metrics(y_true, y_pred)

    print_metrics_table(rows)

    # Save report files
    out_dir = root / "evaluation"
    out_dir.mkdir(parents=True, exist_ok=True)

    report_csv = out_dir / "evaluation_report.csv"
    pd.DataFrame(rows).to_csv(report_csv, index=False)
    print(f"Saved CSV report: {report_csv}")

    forecast_path = out_dir / "test_forecast_ensemble.csv"
    merged.to_csv(forecast_path, index=False)
    print(f"Saved detailed forecasts: {forecast_path}")

    summary_path = out_dir / "evaluation_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "required_metrics": {
                    "ensemble": {
                        "sMAPE": rows[-1]["sMAPE"],
                        "WAPE": rows[-1]["WAPE"],
                        "MAE": rows[-1]["MAE"],
                    }
                },
                "all_models": detailed,
                "weights": weights,
                "n_rows": len(merged),
                "note": (
                    "Scored on the held-out last-28-day window used across Steps 6-8."
                ),
            },
            f,
            indent=2,
        )
    print(f"Saved JSON summary: {summary_path}")

    # Also refresh ensemble folder copies
    ens_dir = root / "ensemble"
    ens_dir.mkdir(parents=True, exist_ok=True)
    merged.to_csv(ens_dir / "val_forecast_ensemble.csv", index=False)
    with open(ens_dir / "val_metrics_ensemble.json", "w", encoding="utf-8") as f:
        json.dump(detailed["ensemble"], f, indent=2)

    print()
    print("Step 8 complete.")
    print(
        "Ensemble required metrics -> "
        f"sMAPE={rows[-1]['sMAPE']:.4f}, "
        f"WAPE={rows[-1]['WAPE']:.4f}, "
        f"MAE={rows[-1]['MAE']:.4f}"
    )
    return report_csv


def main():
    """CLI entry point for Step 8."""
    try:
        evaluate()
    except Exception as error:
        print("ERROR in Step 8:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
