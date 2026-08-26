"""
Inventra AI — Step 7: Hyperparameter tuning with GridSearchCV.

What is overfitting? (plain English)
  Overfitting means the model memorizes training history (including noise)
  and then does poorly on new/future days.
  We try many hyperparameter combinations and keep the ones that look best
  on held-out folds / validation days.

What is GridSearchCV?
  Grid = try every combination from a parameter dictionary
  Search = train + score each combination
  CV = Cross-Validation = repeat the score on several train/test folds
  scikit-learn's GridSearchCV does all of that for us.

Why TimeSeriesSplit (not random KFold)?
  Demand data is ordered by date. Random folds can leak future days into
  training. TimeSeriesSplit always trains on earlier rows and tests on later
  rows — safer for forecasting.

How parameters help reduce overfitting:
  XGBoost
    - lower max_depth          -> simpler trees -> less memorization
    - lower learning_rate      -> smaller steps -> usually more stable
    - subsample < 1            -> each tree sees a random row sample
    - colsample_bytree < 1     -> each tree sees a random feature sample
    - higher min_child_weight  -> needs more evidence before splitting
    - higher reg_lambda/alpha  -> stronger regularization

  Prophet (simple grid; not sklearn GridSearchCV)
    - lower changepoint_prior_scale -> smoother trend
    - lower seasonality_prior_scale -> weaker seasonal wiggles

  DeepAR
    - GridSearchCV does not apply (SageMaker built-in algorithm).
      Tune on SageMaker later when your training instance quota is approved.

How to run:
  python -m src.training.hyperparameter_tuning
"""

import json
import sys
import warnings
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from sklearn.metrics import make_scorer

from src.training.data_utils import (
    get_feature_columns,
    load_training_frame,
    time_based_split,
    training_output_dir,
)
from src.training.metrics import all_metrics, wape
from src.utils.config import load_config

warnings.filterwarnings("ignore")


# ============================================================
# Tunable grids — edit here without digging through logic
# ============================================================

# Keep this grid small enough for a laptop beginner run
# (raise sizes later once you are comfortable)
# Laptop-friendly grid:
# 2 x 2 x 2 = 8 combinations.
# With 2 TimeSeriesSplit folds this means only 16 model fits.
XGB_PARAM_GRID = {
    "max_depth": [4, 6],
    "learning_rate": [0.05, 0.1],
    "n_estimators": [100, 200],
    "subsample": [0.8],
    "colsample_bytree": [0.8],
    "min_child_weight": [1],
    "reg_lambda": [1.0],
    "reg_alpha": [0.0],
}

PROPHET_PARAM_GRID = {
    # lower = smoother trend = less overfit
    "changepoint_prior_scale": [0.01, 0.05, 0.1],
    # lower = weaker seasonality = less overfit
    "seasonality_prior_scale": [1.0, 10.0],
}


def save_json(path, payload):
    """Write a JSON file with indentation."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"  Saved: {path}")


def wape_for_sklearn(y_true, y_pred):
    """
    WAPE helper for sklearn scorers.

    GridSearchCV maximizes scores by default, so we register this with
    greater_is_better=False (lower WAPE is better).
    """
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    pred = np.clip(y_pred, 0, None)
    denom = np.sum(np.abs(y_true))
    if denom == 0:
        return 0.0
    return float(np.sum(np.abs(y_true - pred)) / denom * 100.0)


def count_grid_combinations(param_grid):
    """Count how many combinations a param grid will try."""
    total = 1
    for values in param_grid.values():
        total = total * len(values)
    return total


def tune_xgboost_gridsearchcv(config, out_dir):
    """
    Tune XGBoost with sklearn GridSearchCV + TimeSeriesSplit.

    Steps (beginner map):
      1) Load features and sort by date
      2) Build an XGBRegressor (Tweedie objective)
      3) Define the parameter grid
      4) Use TimeSeriesSplit for CV folds
      5) Run GridSearchCV to minimize WAPE
      6) Save best params + refit model + held-out metrics

    Inputs:
      config  — load_config() dict
      out_dir — folder for outputs
    Output:
      dict with best params and held-out metrics
    """
    print("Step 7a: XGBoost GridSearchCV ...")
    print("  Using TimeSeriesSplit so folds respect time order.")

    df = load_training_frame(config)
    # Sort globally by date so TimeSeriesSplit is chronological
    df = df.sort_values("date").reset_index(drop=True)

    train_df, holdout_df = time_based_split(df, val_days=28)
    # get_feature_columns() already removes known leaky columns,
    # including zero_ratio_12w. Do NOT add zero_ratio_12w back here.
    feature_cols = get_feature_columns(train_df)

    x_train = train_df[feature_cols].fillna(0)
    y_train = train_df["units_sold"].fillna(0)
    x_holdout = holdout_df[feature_cols].fillna(0)
    y_holdout = holdout_df["units_sold"].fillna(0)

    n_combos = count_grid_combinations(XGB_PARAM_GRID)
    # Cap local CV at 2 folds so Step 7 stays practical on a laptop.
    # You can increase this later when running on a stronger machine.
    n_splits = min(int(config.get("HPO_CV_SPLITS", "2")), 2)
    print(f"  Parameter combinations: {n_combos}")
    print(f"  CV splits (TimeSeriesSplit): {n_splits}")
    print(f"  Total model fits roughly: {n_combos * n_splits} (+1 final refit)")

    # Base model — Tweedie is good for zero-heavy retail demand
    base_model = xgb.XGBRegressor(
        objective="reg:tweedie",
        tweedie_variance_power=1.5,
        random_state=42,
        n_jobs=2,
        tree_method="hist",
    )

    # Lower WAPE is better => greater_is_better=False
    wape_scorer = make_scorer(wape_for_sklearn, greater_is_better=False)

    tscv = TimeSeriesSplit(n_splits=n_splits)

    grid = GridSearchCV(
        estimator=base_model,
        param_grid=XGB_PARAM_GRID,
        scoring=wape_scorer,
        cv=tscv,
        n_jobs=1,          # keep simple/stable on Windows for beginners
        refit=True,        # refit best model on full training data
        verbose=1,
        return_train_score=False,
    )

    print("  Fitting GridSearchCV (this can take several minutes) ...")
    grid.fit(x_train, y_train)

    best_params = grid.best_params_
    # best_score_ is negative WAPE when greater_is_better=False? 
    # Actually with greater_is_better=False, sklearn negates internally for ranking
    # but best_score_ returns the score as computed by the scorer callable mean.
    # For make_scorer(..., greater_is_better=False), best_score_ is the WAPE value
    # with sign flipped for maximization — sklearn stores the *optimized* score.
    # Safest: evaluate held-out ourselves.
    print(f"  Best params from GridSearchCV: {best_params}")
    print(f"  Best CV score (sklearn internal): {grid.best_score_}")

    # Held-out final check (last 28 days — never used inside CV fits above
    # except as later rows in TimeSeriesSplit of train_df only)
    best_model = grid.best_estimator_
    holdout_pred = np.clip(best_model.predict(x_holdout), 0, None)
    holdout_metrics = all_metrics(y_holdout.values, holdout_pred)
    print("  Held-out 28-day metrics:")
    for name, value in holdout_metrics.items():
        print(f"    {name}: {value:.4f}")

    # Save model + params + CV table
    model_path = out_dir / "xgboost_model_gridsearchcv.json"
    best_model.save_model(model_path)
    print(f"  Saved tuned model: {model_path}")

    # Also overwrite the main xgboost model path so later steps can use it
    main_xgb_dir = Path(config["PROJECT_ROOT"]) / "data" / "curated" / "models" / "xgboost"
    main_xgb_dir.mkdir(parents=True, exist_ok=True)
    best_model.save_model(main_xgb_dir / "xgboost_model.json")
    with open(main_xgb_dir / "feature_columns.json", "w", encoding="utf-8") as f:
        json.dump(feature_cols, f, indent=2)

    # Save validation forecast for ensemble refresh
    forecast = holdout_df[["date", "product_id", "store_id", "units_sold"]].copy()
    forecast["yhat_xgboost"] = holdout_pred
    forecast.to_csv(main_xgb_dir / "val_forecast_xgboost.csv", index=False)
    save_json(main_xgb_dir / "val_metrics_xgboost.json", holdout_metrics)

    cv_results = pd.DataFrame(grid.cv_results_)
    cv_csv = out_dir / "xgboost_gridsearchcv_results.csv"
    cv_results.to_csv(cv_csv, index=False)
    print(f"  Saved full CV table: {cv_csv}")

    summary = {
        "method": "sklearn.GridSearchCV",
        "cv": f"TimeSeriesSplit(n_splits={n_splits})",
        "scoring": "WAPE (minimize)",
        "best_params": best_params,
        "holdout_metrics": holdout_metrics,
        "n_combinations": n_combos,
        "param_grid": XGB_PARAM_GRID,
    }
    save_json(out_dir / "xgboost_gridsearchcv_summary.json", summary)
    return summary


def tune_prophet_grid(config, out_dir, max_series=5):
    """
    Simple nested-loop grid for Prophet.

    Why not GridSearchCV?
      Prophet is not a scikit-learn estimator out of the box, so GridSearchCV
      does not plug in cleanly. A nested loop is the beginner-friendly version
      of the same idea: try every (changepoint, seasonality) pair and keep
      the best average validation WAPE.
    """
    print("Step 7b: Prophet parameter grid (nested loops) ...")
    print("  (Prophet is not a sklearn estimator, so we grid-search manually.)")

    from prophet import Prophet

    df = load_training_frame(config)
    train_df, val_df = time_based_split(df, val_days=28)
    val_days = int(val_df["date"].nunique())

    if "segment" in train_df.columns:
        allowed = ["Stable", "General"]
        train_df = train_df[train_df["segment"].isin(allowed)].copy()
        val_df = val_df[val_df["segment"].isin(allowed)].copy()

    pairs = (
        train_df[["product_id", "store_id"]]
        .drop_duplicates()
        .head(max_series)
    )
    print(f"  Using {len(pairs)} product-store series")

    results = []
    best = None

    for cp, sp in product(
        PROPHET_PARAM_GRID["changepoint_prior_scale"],
        PROPHET_PARAM_GRID["seasonality_prior_scale"],
    ):
        print(f"  Trying changepoint_prior_scale={cp}, seasonality_prior_scale={sp}")
        scores = []

        for _, row in pairs.iterrows():
            product_id = row["product_id"]
            store_id = row["store_id"]
            series_train = train_df[
                (train_df["product_id"] == product_id)
                & (train_df["store_id"] == store_id)
            ][["date", "units_sold"]].copy()
            series_val = val_df[
                (val_df["product_id"] == product_id)
                & (val_df["store_id"] == store_id)
            ][["date", "units_sold"]].copy()

            if len(series_train) < 30 or len(series_val) == 0:
                continue

            train = series_train.rename(columns={"date": "ds", "units_sold": "y"})
            train["ds"] = pd.to_datetime(train["ds"])

            try:
                model = Prophet(
                    daily_seasonality=False,
                    weekly_seasonality=True,
                    yearly_seasonality=True,
                    changepoint_prior_scale=cp,
                    seasonality_prior_scale=sp,
                )
                model.fit(train)
                future = model.make_future_dataframe(
                    periods=val_days, include_history=False
                )
                forecast = model.predict(future)[["ds", "yhat"]]
                merged = series_val.copy()
                merged["date"] = pd.to_datetime(merged["date"])
                forecast = forecast.rename(columns={"ds": "date"})
                merged = merged.merge(forecast, on="date", how="left")
                merged["yhat"] = merged["yhat"].clip(lower=0)
                score = wape(merged["units_sold"].values, merged["yhat"].values)
                if not np.isnan(score):
                    scores.append(score)
            except Exception as error:
                print(f"    skip {product_id}/{store_id}: {error}")

        avg_score = float(np.mean(scores)) if scores else float("nan")
        row_result = {
            "changepoint_prior_scale": cp,
            "seasonality_prior_scale": sp,
            "avg_val_wape": avg_score,
            "n_series_scored": len(scores),
        }
        results.append(row_result)
        print(f"    avg WAPE={avg_score:.4f} over {len(scores)} series")

        if scores and (best is None or avg_score < best["avg_val_wape"]):
            best = row_result

    payload = {
        "method": "manual_grid_search",
        "best": best,
        "all": results,
        "grid": PROPHET_PARAM_GRID,
        "note": "Prophet is not sklearn-compatible, so GridSearchCV is not used here.",
    }
    save_json(out_dir / "prophet_grid_search_results.json", payload)
    print(f"  Best Prophet params: {best}")
    return payload


def main():
    """Run Step 7 using GridSearchCV for XGBoost (+ Prophet manual grid)."""
    print("=" * 60)
    print("Inventra AI - Step 7: GridSearchCV hyperparameter tuning")
    print("=" * 60)
    print()
    print("Reminder: overfitting = memorizing training noise.")
    print("GridSearchCV tries every param combo and keeps the best CV score.")
    print()

    try:
        config = load_config()
        out_dir = training_output_dir(config, "hpo")

        summary = {"method": "GridSearchCV (+ Prophet manual grid)", "results": {}}

        # 1) XGBoost with sklearn GridSearchCV
        summary["results"]["xgboost"] = tune_xgboost_gridsearchcv(config, out_dir)

        # 2) Prophet manual grid
        max_series = int(config.get("PROPHET_MAX_SERIES", "5"))
        summary["results"]["prophet"] = tune_prophet_grid(
            config, out_dir, max_series=min(max_series, 5)
        )

        # 3) DeepAR note
        summary["results"]["deepar"] = {
            "skipped": True,
            "reason": (
                "DeepAR is a SageMaker built-in algorithm. GridSearchCV does not apply. "
                "Use SageMaker HyperparameterTuner after your ml.m5.xlarge training quota "
                "is approved (currently 0 on many new accounts)."
            ),
        }
        print("Step 7c: DeepAR GridSearchCV skipped (needs SageMaker HPO + quota).")

        save_json(out_dir / "hpo_overall_summary.json", summary)

        print()
        print("=" * 60)
        print("Step 7 complete (GridSearchCV).")
        print(f"Results folder: {out_dir}")
        print("Tuned XGBoost model also saved under data/curated/models/xgboost/")
        print("Optional next: python -m src.training.dynamic_weighted_ensemble")
        print("Then Step 8 evaluation.")
        print("=" * 60)

    except Exception as error:
        print("ERROR in Step 7:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()