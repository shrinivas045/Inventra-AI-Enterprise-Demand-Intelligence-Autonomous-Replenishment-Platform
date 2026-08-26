"""
Inventra AI — Step 6b: Train Prophet locally or on Amazon SageMaker.

LOCAL MODE:
  TRAIN_LOCAL_MODE=true

  Loads the feature table from:
    data/curated/fact_demand_features/
      fact_demand_features_with_segment.parquet

  Uses the same time-based 28-day validation split as XGBoost.

  Trains one Prophet model per selected product_id + store_id series
  and writes:
    data/curated/models/prophet/val_forecast_prophet.csv
    data/curated/models/prophet/val_metrics_prophet.json

SAGEMAKER MODE:
  TRAIN_LOCAL_MODE=false

  Uses the existing SageMaker custom Prophet training flow.
"""

import json
import sys
import tarfile
from pathlib import Path

import pandas as pd

from src.training.data_utils import (
    load_training_frame,
    time_based_split,
    training_output_dir,
)
from src.training.metrics import all_metrics
from src.training.sagemaker_helpers import (
    create_sagemaker_session,
    require_sagemaker_config,
    s3_uri,
)
from src.utils.config import load_config


# ============================================================
# LOCAL PROPHET TRAINING
# ============================================================

def train_prophet_local(train_df, val_df, out_dir, max_series=10):
    """
    Train Prophet locally for a limited number of product-store series.

    Only Stable and General segments are considered.

    Parameters:
        train_df:
            Historical training data.

        val_df:
            Last 28-day validation data.

        out_dir:
            Local model output directory.

        max_series:
            Maximum number of product-store series to train.
    """

    print("Step 6b: LOCAL Prophet training ...")
    print(f"  Maximum product-store series: {max_series}")

    # --------------------------------------------------------
    # Import Prophet only when local training is requested.
    # --------------------------------------------------------
    try:
        from prophet import Prophet
    except ImportError as error:
        raise ImportError(
            "Prophet is not installed in the current virtual environment.\n"
            "Install it with:\n"
            ".\\venv\\Scripts\\python.exe -m pip install prophet"
        ) from error

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # --------------------------------------------------------
    # Ensure dates are datetime
    # --------------------------------------------------------
    train_df = train_df.copy()
    val_df = val_df.copy()

    train_df["date"] = pd.to_datetime(train_df["date"])
    val_df["date"] = pd.to_datetime(val_df["date"])

    # --------------------------------------------------------
    # Use Stable and General segments.
    #
    # If segment column does not exist, use all series.
    # --------------------------------------------------------
    if "segment" in train_df.columns:
        allowed_segments = ["Stable", "General"]

        eligible_train = train_df[
            train_df["segment"].isin(allowed_segments)
        ].copy()

        eligible_val = val_df[
            val_df["segment"].isin(allowed_segments)
        ].copy()

        print(
            "  Using segments: "
            + ", ".join(allowed_segments)
        )
    else:
        eligible_train = train_df.copy()
        eligible_val = val_df.copy()

        print("  Segment column not found; using all series.")

    # --------------------------------------------------------
    # Identify product-store series.
    # --------------------------------------------------------
    series_keys = (
        eligible_train[
            ["product_id", "store_id"]
        ]
        .drop_duplicates()
        .sort_values(["product_id", "store_id"])
    )

    if series_keys.empty:
        raise RuntimeError(
            "No eligible product-store series found for local Prophet."
        )

    # Limit number of series for laptop training.
    series_keys = series_keys.head(max_series)

    print(
        f"  Selected {len(series_keys)} product-store series "
        "for Prophet."
    )

    # --------------------------------------------------------
    # Train one Prophet model per product-store series.
    # --------------------------------------------------------
    forecast_rows = []
    successful = 0
    failed = 0

    for idx, (_, key) in enumerate(series_keys.iterrows(), start=1):

        product_id = key["product_id"]
        store_id = key["store_id"]

        print(
            f"  [{idx}/{len(series_keys)}] "
            f"Training Prophet: "
            f"product={product_id}, store={store_id}"
        )

        series_train = eligible_train[
            (eligible_train["product_id"] == product_id)
            & (eligible_train["store_id"] == store_id)
        ].copy()

        series_val = eligible_val[
            (eligible_val["product_id"] == product_id)
            & (eligible_val["store_id"] == store_id)
        ].copy()

        # Need enough historical data.
        if len(series_train) < 30:
            print(
                "    SKIP: not enough training history."
            )
            failed += 1
            continue

        # Need validation rows.
        if series_val.empty:
            print(
                "    SKIP: no validation rows."
            )
            failed += 1
            continue

        # ----------------------------------------------------
        # Prophet expects:
        #   ds = date
        #   y  = target
        # ----------------------------------------------------
        prophet_train = series_train[
            ["date", "units_sold"]
        ].rename(
            columns={
                "date": "ds",
                "units_sold": "y",
            }
        )

        prophet_train["y"] = pd.to_numeric(
            prophet_train["y"],
            errors="coerce",
        )

        prophet_train = prophet_train.dropna(
            subset=["ds", "y"]
        )

        if prophet_train.empty:
            print(
                "    SKIP: training data became empty after cleaning."
            )
            failed += 1
            continue

        try:
            # ------------------------------------------------
            # Create Prophet model.
            # ------------------------------------------------
            model = Prophet(
                daily_seasonality=False,
                weekly_seasonality=True,
                yearly_seasonality=True,
                seasonality_mode="additive",
            )

            # ------------------------------------------------
            # Train
            # ------------------------------------------------
            model.fit(prophet_train)

            # ------------------------------------------------
            # Predict exactly the validation dates.
            # ------------------------------------------------
            future = series_val[
                ["date"]
            ].drop_duplicates().sort_values("date")

            future = future.rename(
                columns={"date": "ds"}
            )

            prediction = model.predict(future)

            # ------------------------------------------------
            # Keep only date + prediction.
            # ------------------------------------------------
            prediction = prediction[
                ["ds", "yhat"]
            ].copy()

            prediction = prediction.rename(
                columns={
                    "ds": "date",
                    "yhat": "yhat_prophet",
                }
            )

            # ------------------------------------------------
            # Join predictions back to actual validation rows.
            # ------------------------------------------------
            actual = series_val[
                [
                    "date",
                    "product_id",
                    "store_id",
                    "units_sold",
                ]
            ].copy()

            forecast = actual.merge(
                prediction,
                on="date",
                how="inner",
            )

            forecast["yhat_prophet"] = forecast[
                "yhat_prophet"
            ].clip(lower=0)

            forecast_rows.extend(
                forecast[
                    [
                        "date",
                        "product_id",
                        "store_id",
                        "units_sold",
                        "yhat_prophet",
                    ]
                ].to_dict("records")
            )

            successful += 1

            print(
                f"    SUCCESS: {len(forecast)} validation predictions"
            )

        except Exception as error:
            print(
                f"    ERROR training series: {error}"
            )
            failed += 1

    # --------------------------------------------------------
    # Check whether anything was produced.
    # --------------------------------------------------------
    if not forecast_rows:
        raise RuntimeError(
            "Local Prophet produced no forecasts."
        )

    # --------------------------------------------------------
    # Build final forecast dataframe.
    # --------------------------------------------------------
    forecast_df = pd.DataFrame(forecast_rows)

    forecast_df["date"] = pd.to_datetime(
        forecast_df["date"]
    )

    forecast_df = forecast_df.sort_values(
        [
            "product_id",
            "store_id",
            "date",
        ]
    ).reset_index(drop=True)

    # --------------------------------------------------------
    # Save forecast.
    # --------------------------------------------------------
    forecast_path = (
        out_dir / "val_forecast_prophet.csv"
    )

    forecast_df.to_csv(
        forecast_path,
        index=False,
    )

    # --------------------------------------------------------
    # Calculate Prophet validation metrics.
    # --------------------------------------------------------
    metrics = all_metrics(
        forecast_df["units_sold"].values,
        forecast_df["yhat_prophet"].values,
    )

    metrics_path = (
        out_dir / "val_metrics_prophet.json"
    )

    with open(
        metrics_path,
        "w",
        encoding="utf-8",
    ) as f:
        json.dump(
            metrics,
            f,
            indent=2,
        )

    print()
    print("  Local Prophet summary:")
    print(f"    Successful series: {successful}")
    print(f"    Failed/skipped series: {failed}")
    print(f"    Forecast rows: {len(forecast_df)}")

    print()
    print("  Prophet validation metrics:")

    for name, value in metrics.items():
        print(
            f"    {name}: {value:.4f}"
        )

    print()
    print(f"  Saved forecast: {forecast_path}")
    print(f"  Saved metrics:  {metrics_path}")
    print("  Local Prophet done.")

    return forecast_path


# ============================================================
# SAGEMAKER PROPHET TRAINING
# ============================================================

def train_prophet_sagemaker(config, wait=True):
    """
    Launch a SageMaker SKLearn job that runs our Prophet entry point.

    Output:
      (estimator, job_name)
    """

    print(
        "Step 6b: launching SageMaker Prophet "
        "custom training job ..."
    )

    print(
        "  Prophet is not a built-in algorithm, "
        "so we use a custom script."
    )

    from sagemaker.inputs import TrainingInput
    from sagemaker.sklearn.estimator import SKLearn

    sm_session = create_sagemaker_session(config)

    bucket = config["S3_CURATED_BUCKET"]
    role = config["SAGEMAKER_ROLE_ARN"]

    entrypoints = (
        Path(config["PROJECT_ROOT"])
        / "src"
        / "training"
        / "sagemaker_entrypoints"
    )

    estimator = SKLearn(
        entry_point="prophet_train_entry.py",
        source_dir=str(entrypoints),
        role=role,
        instance_count=1,
        instance_type=config.get(
            "SAGEMAKER_INSTANCE_TYPE",
            "ml.m5.xlarge",
        ),
        framework_version="1.2-1",
        py_version="py3",
        output_path=s3_uri(
            bucket,
            "models/prophet/",
        ),
        sagemaker_session=sm_session,
        hyperparameters={
            "max_series": int(
                config.get(
                    "PROPHET_MAX_SERIES",
                    "10",
                )
            ),
        },
        base_job_name="inventra-prophet",
    )

    channels = {
        "train": TrainingInput(
            s3_uri(
                bucket,
                "training/prophet/train/",
            )
        ),
        "validation": TrainingInput(
            s3_uri(
                bucket,
                "training/prophet/validation/",
            )
        ),
    }

    print(
        f"  Calling fit(wait={wait}) ..."
    )

    estimator.fit(
        channels,
        wait=wait,
    )

    job_name = (
        estimator.latest_training_job.name
    )

    print(
        f"  SageMaker job name: {job_name}"
    )

    return estimator, job_name


def download_prophet_artifact(
    sm_session,
    estimator,
    out_dir,
):
    """Download and extract Prophet model.tar.gz locally."""

    print(
        "  Downloading SageMaker Prophet "
        "model artifact ..."
    )

    out_dir = Path(out_dir)
    out_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    model_data = estimator.model_data

    bucket = (
        model_data
        .replace("s3://", "")
        .split("/")[0]
    )

    key = "/".join(
        model_data
        .replace("s3://", "")
        .split("/")[1:]
    )

    local_tar = (
        out_dir / "model.tar.gz"
    )

    sm_session.boto_session.client(
        "s3"
    ).download_file(
        bucket,
        key,
        str(local_tar),
    )

    with tarfile.open(
        local_tar,
        "r:gz",
    ) as tar:
        tar.extractall(
            path=out_dir
        )

    matches = list(
        out_dir.rglob(
            "val_forecast_prophet.csv"
        )
    )

    if not matches:
        raise FileNotFoundError(
            "val_forecast_prophet.csv "
            "not found in model artifact"
        )

    print(
        f"  Extracted forecast: {matches[0]}"
    )

    return matches[0]


# ============================================================
# MAIN
# ============================================================

def main():
    """
    Run Step 6b.

    TRAIN_LOCAL_MODE=true:
        Train Prophet locally.

    TRAIN_LOCAL_MODE=false:
        Launch SageMaker Prophet.
    """

    print("=" * 60)
    print(
        "Inventra AI - Step 6b: Train Prophet"
    )
    print("=" * 60)

    try:
        config = load_config()

        local_mode = (
            str(
                config.get(
                    "TRAIN_LOCAL_MODE",
                    "false",
                )
            ).lower()
            == "true"
        )

        out_dir = training_output_dir(
            config,
            "prophet",
        )

        # ====================================================
        # LOCAL MODE
        # ====================================================
        if local_mode:

            print(
                "TRAIN_LOCAL_MODE=true"
            )

            df = load_training_frame(
                config
            )

            train_df, val_df = time_based_split(
                df,
                val_days=28,
            )

            max_series = int(
                config.get(
                    "PROPHET_MAX_SERIES",
                    "10",
                )
            )

            train_prophet_local(
                train_df=train_df,
                val_df=val_df,
                out_dir=out_dir,
                max_series=max_series,
            )

            print()
            print(
                "Step 6b complete (LOCAL)."
            )

            return

        # ====================================================
        # SAGEMAKER MODE
        # ====================================================

        print(
            "TRAIN_LOCAL_MODE=false"
        )

        wait = (
            str(
                config.get(
                    "SAGEMAKER_WAIT",
                    "true",
                )
            ).lower()
            == "true"
        )

        config = require_sagemaker_config(
            config
        )

        estimator, job_name = (
            train_prophet_sagemaker(
                config,
                wait=wait,
            )
        )

        if wait:

            sm_session = (
                create_sagemaker_session(
                    config
                )
            )

            download_prophet_artifact(
                sm_session,
                estimator,
                out_dir,
            )

            print(
                "Step 6b complete (SageMaker)."
            )

        else:

            with open(
                out_dir / "latest_job.json",
                "w",
                encoding="utf-8",
            ) as f:
                json.dump(
                    {
                        "job_name": job_name,
                        "model": "prophet",
                    },
                    f,
                    indent=2,
                )

            print(
                "Step 6b launched "
                "(wait=False). "
                "Job is running in AWS."
            )

    except Exception as error:

        print(
            "ERROR in Step 6b:",
            error,
        )

        sys.exit(1)


if __name__ == "__main__":
    main()