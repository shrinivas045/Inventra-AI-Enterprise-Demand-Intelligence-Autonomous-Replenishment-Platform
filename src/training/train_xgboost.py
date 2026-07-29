"""
Inventra AI — Step 6a: Train XGBoost on Amazon SageMaker (Tweedie).

Default for this stage: SageMaker script-mode training.
Set TRAIN_LOCAL_MODE=true only if you want a laptop-only dry run.

SageMaker flow (beginner map):
  1) Create an XGBoost estimator (script mode + our entry point)
  2) Point it at S3 train / validation / meta channels
  3) Call .fit(wait=...) 
  4) Download model.tar.gz and extract validation forecasts for the ensemble

Prereq:
  python -m src.training.prepare_and_upload_training_data

How to run:
  python -m src.training.train_xgboost
"""

import json
import sys
import tarfile
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from src.training.data_utils import (
    get_feature_columns,
    load_training_frame,
    time_based_split,
    training_output_dir,
)
from src.training.metrics import all_metrics
from src.training.sagemaker_helpers import (
    create_sagemaker_session,
    get_s3_client,
    require_sagemaker_config,
    s3_uri,
)
from src.utils.config import load_config


def train_xgboost_local(train_df, val_df, feature_cols, out_dir):
    """Local laptop fallback (same as before)."""
    print("Step 6a: LOCAL fallback training (not SageMaker) ...")
    model = xgb.XGBRegressor(
        objective="reg:tweedie",
        tweedie_variance_power=1.5,
        n_estimators=100,
        max_depth=6,
        learning_rate=0.1,
        subsample=0.8,
        colsample_bytree=0.8,
        random_state=42,
        n_jobs=4,
    )
    model.fit(train_df[feature_cols], train_df["units_sold"])
    pred = np.clip(model.predict(val_df[feature_cols]), 0, None)
    metrics = all_metrics(val_df["units_sold"].values, pred)
    model.save_model(out_dir / "xgboost_model.json")
    forecast = val_df[["date", "product_id", "store_id", "units_sold"]].copy()
    forecast["yhat_xgboost"] = pred
    forecast.to_csv(out_dir / "val_forecast_xgboost.csv", index=False)
    with open(out_dir / "val_metrics_xgboost.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)
    print("  Local XGBoost done.")
    return out_dir / "val_forecast_xgboost.csv"


def download_and_extract_model_artifact(sm_session, estimator, out_dir):
    """
    Download SageMaker model.tar.gz and extract forecast files locally.

    Output:
      Path to val_forecast_xgboost.csv if found
    """
    print("  Downloading SageMaker model artifact ...")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    model_data = estimator.model_data  # s3://.../model.tar.gz
    print(f"  model_data = {model_data}")

    local_tar = out_dir / "model.tar.gz"
    # sagemaker.Session.download_data needs bucket/prefix style
    bucket = model_data.replace("s3://", "").split("/")[0]
    key = "/".join(model_data.replace("s3://", "").split("/")[1:])
    s3 = sm_session.boto_session.client("s3")
    s3.download_file(bucket, key, str(local_tar))

    with tarfile.open(local_tar, "r:gz") as tar:
        tar.extractall(path=out_dir)

    forecast_path = out_dir / "val_forecast_xgboost.csv"
    if not forecast_path.exists():
        # Sometimes nested
        matches = list(out_dir.rglob("val_forecast_xgboost.csv"))
        if matches:
            forecast_path = matches[0]
    print(f"  Extracted forecast: {forecast_path}")
    return forecast_path


def train_xgboost_sagemaker(config, wait=True):
    """
    Launch SageMaker XGBoost script-mode training.

    Inputs:
      config — validated config
      wait   — if False, return estimator immediately (for parallel launch)
    Output:
      (estimator, job_name)
    """
    print("Step 6a: launching SageMaker XGBoost training job ...")

    from sagemaker.inputs import TrainingInput
    from sagemaker.xgboost.estimator import XGBoost

    sm_session = create_sagemaker_session(config)
    bucket = config["S3_CURATED_BUCKET"]
    role = config["SAGEMAKER_ROLE_ARN"]

    entrypoints = Path(config["PROJECT_ROOT"]) / "src" / "training" / "sagemaker_entrypoints"

    # 1) Define estimator
    xgb_estimator = XGBoost(
        entry_point="xgboost_train_entry.py",
        source_dir=str(entrypoints),
        framework_version="1.7-1",
        py_version="py3",
        role=role,
        instance_count=1,
        instance_type=config.get("SAGEMAKER_INSTANCE_TYPE", "ml.m5.xlarge"),
        output_path=s3_uri(bucket, "models/xgboost/"),
        sagemaker_session=sm_session,
        hyperparameters={
            "max_depth": 6,
            "eta": 0.1,
            "num_round": 100,
        },
        base_job_name="inventra-xgboost",
    )

    # 2) Point at S3 channels
    channels = {
        "train": TrainingInput(
            s3_uri(bucket, "training/xgboost/train/"),
            content_type="text/csv",
        ),
        "validation": TrainingInput(
            s3_uri(bucket, "training/xgboost/validation/"),
            content_type="text/csv",
        ),
        "meta": TrainingInput(
            s3_uri(bucket, "training/xgboost/meta/"),
            content_type="text/csv",
        ),
    }

    # 3) Fit
    print(f"  Calling fit(wait={wait}) ...")
    xgb_estimator.fit(channels, wait=wait)
    job_name = xgb_estimator.latest_training_job.name
    print(f"  SageMaker job name: {job_name}")
    return xgb_estimator, job_name


def main():
    """Run Step 6a (SageMaker by default when TRAIN_LOCAL_MODE=false)."""
    print("=" * 60)
    print("Inventra AI - Step 6a: Train XGBoost")
    print("=" * 60)

    try:
        config = load_config()
        local_mode = str(config.get("TRAIN_LOCAL_MODE", "false")).lower() == "true"
        out_dir = training_output_dir(config, "xgboost")
        wait = str(config.get("SAGEMAKER_WAIT", "true")).lower() == "true"

        if local_mode:
            df = load_training_frame(config)
            train_df, val_df = time_based_split(df, val_days=28)
            feature_cols = get_feature_columns(train_df)
            if "zero_ratio_12w" in train_df.columns and "zero_ratio_12w" not in feature_cols:
                feature_cols.append("zero_ratio_12w")
            train_xgboost_local(train_df, val_df, feature_cols, out_dir)
            print("Step 6a complete (LOCAL).")
            return

        config = require_sagemaker_config(config)
        estimator, job_name = train_xgboost_sagemaker(config, wait=wait)

        if wait:
            sm_session = create_sagemaker_session(config)
            download_and_extract_model_artifact(sm_session, estimator, out_dir)
            print("Step 6a complete (SageMaker).")
        else:
            # Save job name so the parallel runner / collector can find it later
            with open(out_dir / "latest_job.json", "w", encoding="utf-8") as f:
                json.dump({"job_name": job_name, "model": "xgboost"}, f, indent=2)
            print("Step 6a launched (wait=False). Job is running in AWS.")

    except Exception as error:
        print("ERROR in Step 6a:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
