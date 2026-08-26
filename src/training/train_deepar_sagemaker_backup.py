"""
Inventra AI — Step 6c: Train DeepAR on Amazon SageMaker (built-in algorithm).

DeepAR IS a built-in SageMaker algorithm, so we:
  1) Point the DeepAR container at our JSON Lines on S3
  2) Call estimator.fit()
  3) Run a Batch Transform on the test channel to get forecasts
  4) Convert transform output into val_forecast_deepar.csv for the ensemble

Prereq:
  python -m src.training.prepare_and_upload_training_data

How to run:
  python -m src.training.train_deepar
"""

import json
import sys
from pathlib import Path

import pandas as pd

from src.training.data_utils import training_output_dir
from src.training.sagemaker_helpers import (
    create_sagemaker_session,
    get_s3_client,
    require_sagemaker_config,
    s3_uri,
    upload_file_to_s3,
)
from src.utils.config import load_config


def train_deepar_sagemaker(config, wait=True):
    """
    Launch the built-in SageMaker DeepAR training job.

    Output:
      (estimator, job_name)
    """
    print("Step 6c: launching SageMaker DeepAR (built-in algorithm) ...")

    from sagemaker import image_uris
    from sagemaker.estimator import Estimator
    from sagemaker.inputs import TrainingInput

    sm_session = create_sagemaker_session(config)
    bucket = config["S3_CURATED_BUCKET"]
    role = config["SAGEMAKER_ROLE_ARN"]
    region = config["AWS_REGION"]

    image_uri = image_uris.retrieve(
        framework="forecasting-deepar",
        region=region,
    )
    print(f"  DeepAR image: {image_uri}")

    prediction_length = int(config.get("DEEPAR_PREDICTION_LENGTH", "28"))
    context_length = int(config.get("DEEPAR_CONTEXT_LENGTH", "28"))

    estimator = Estimator(
        image_uri=image_uri,
        role=role,
        instance_count=1,
        instance_type=config.get("SAGEMAKER_INSTANCE_TYPE", "ml.m5.xlarge"),
        output_path=s3_uri(bucket, "models/deepar/"),
        sagemaker_session=sm_session,
        base_job_name="inventra-deepar",
        hyperparameters={
            "time_freq": "D",
            "epochs": "30",
            "prediction_length": str(prediction_length),
            "context_length": str(context_length),
            "num_cells": "40",
            "num_layers": "2",
            "dropout_rate": "0.1",
            "early_stopping_patience": "10",
        },
    )

    channels = {
        "train": TrainingInput(
            s3_uri(bucket, "training/deepar/train/"),
            content_type="application/jsonlines",
        ),
        "test": TrainingInput(
            s3_uri(bucket, "training/deepar/test/"),
            content_type="application/jsonlines",
        ),
    }

    print(f"  Calling fit(wait={wait}) ...")
    estimator.fit(channels, wait=wait)
    job_name = estimator.latest_training_job.name
    print(f"  SageMaker job name: {job_name}")
    return estimator, job_name


def run_deepar_batch_transform(config, estimator, wait=True):
    """
    Run Batch Transform on the DeepAR test channel to get forecasts.

    Output:
      S3 prefix where transform results were written
    """
    print("Step 6c: running DeepAR Batch Transform for validation forecasts ...")
    bucket = config["S3_CURATED_BUCKET"]
    output_prefix = "models/deepar/transform_output/"

    transformer = estimator.transformer(
        instance_count=1,
        instance_type=config.get("SAGEMAKER_INSTANCE_TYPE", "ml.m5.xlarge"),
        strategy="SingleRecord",
        assemble_with="Line",
        output_path=s3_uri(bucket, output_prefix),
    )

    transformer.transform(
        data=s3_uri(bucket, "training/deepar/test/"),
        content_type="application/jsonlines",
        split_type="Line",
        wait=wait,
    )
    print(f"  Transform output: s3://{bucket}/{output_prefix}")
    return output_prefix


def collect_deepar_forecasts(config, transform_prefix, out_dir):
    """
    Download DeepAR transform output and build val_forecast_deepar.csv.

    DeepAR transform lines look like:
      {"mean": [...], "quantiles": {...}}
    We align them to deepar_test_index.json order.
    """
    print("  Collecting DeepAR transform results ...")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    bucket = config["S3_CURATED_BUCKET"]
    s3 = get_s3_client(config)

    # Load series index (product/store order)
    index_local = (
        Path(config["PROJECT_ROOT"])
        / "data"
        / "curated"
        / "models"
        / "sagemaker_input"
        / "deepar_test_index.json"
    )
    if not index_local.exists():
        # try download from S3
        index_local.parent.mkdir(parents=True, exist_ok=True)
        s3.download_file(
            bucket,
            "training/deepar/deepar_test_index.json",
            str(index_local),
        )
    with open(index_local, "r", encoding="utf-8") as f:
        series_index = json.load(f)

    # List transform output objects
    resp = s3.list_objects_v2(Bucket=bucket, Prefix=transform_prefix)
    contents = resp.get("Contents", [])
    if not contents:
        raise FileNotFoundError(
            f"No DeepAR transform files under s3://{bucket}/{transform_prefix}"
        )

    # Download first .out / json file
    key = contents[0]["Key"]
    local_out = out_dir / "deepar_transform_raw.jsonl"
    s3.download_file(bucket, key, str(local_out))
    print(f"  Downloaded transform file: {key}")

    # Also need actual validation units for metrics/ensemble join.
    # Reload from local staged prophet/features validation if available.
    features_path = (
        Path(config["PROJECT_ROOT"])
        / "data"
        / "curated"
        / "fact_demand_features"
        / "fact_demand_features_with_segment.parquet"
    )
    features = pd.read_parquet(features_path)
    features["date"] = pd.to_datetime(features["date"])
    max_date = features["date"].max()
    cutoff = max_date - pd.Timedelta(days=27)
    val_df = features[features["date"] >= cutoff].copy()

    rows = []
    with open(local_out, "r", encoding="utf-8") as f:
        lines = [line.strip() for line in f if line.strip()]

    n = min(len(lines), len(series_index))
    print(f"  Parsing {n} series forecasts ...")

    for i in range(n):
        meta = series_index[i]
        payload = json.loads(lines[i])
        means = payload.get("mean") or payload.get("predictions") or []
        product_id = meta["product_id"]
        store_id = meta["store_id"]

        actual = val_df[
            (val_df["product_id"] == product_id) & (val_df["store_id"] == store_id)
        ].sort_values("date")

        # Align lengths
        m = min(len(means), len(actual))
        actual = actual.tail(m)
        means = means[-m:]
        for (_, arow), yhat in zip(actual.iterrows(), means):
            rows.append(
                {
                    "date": arow["date"],
                    "product_id": product_id,
                    "store_id": store_id,
                    "units_sold": arow["units_sold"],
                    "yhat_deepar": max(0.0, float(yhat)),
                }
            )

    if not rows:
        raise RuntimeError("Could not build DeepAR validation forecasts from transform output.")

    forecast_df = pd.DataFrame(rows)
    forecast_path = out_dir / "val_forecast_deepar.csv"
    forecast_df.to_csv(forecast_path, index=False)
    print(f"  Saved: {forecast_path} ({len(forecast_df)} rows)")
    return forecast_path


def main():
    """Run Step 6c DeepAR on SageMaker."""
    print("=" * 60)
    print("Inventra AI - Step 6c: Train DeepAR on SageMaker")
    print("=" * 60)

    try:
        config = load_config()
        local_mode = str(config.get("TRAIN_LOCAL_MODE", "false")).lower() == "true"
        if local_mode:
            print(
                "TRAIN_LOCAL_MODE=true is set, but this script is SageMaker-first.\n"
                "Set TRAIN_LOCAL_MODE=false in .env to launch DeepAR on SageMaker."
            )
            sys.exit(1)

        out_dir = training_output_dir(config, "deepar")
        wait = str(config.get("SAGEMAKER_WAIT", "true")).lower() == "true"
        config = require_sagemaker_config(config)

        estimator, job_name = train_deepar_sagemaker(config, wait=wait)

        if wait:
            transform_prefix = run_deepar_batch_transform(config, estimator, wait=True)
            collect_deepar_forecasts(config, transform_prefix, out_dir)
            print("Step 6c complete (SageMaker DeepAR + Batch Transform).")
        else:
            with open(out_dir / "latest_job.json", "w", encoding="utf-8") as f:
                json.dump({"job_name": job_name, "model": "deepar"}, f, indent=2)
            print("Step 6c launched (wait=False). Job is running in AWS.")
            print("After it finishes, re-run with SAGEMAKER_WAIT=true to transform/collect.")

    except Exception as error:
        print("ERROR in Step 6c:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
