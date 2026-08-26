"""
Inventra AI — Step 6c: Train DeepAR locally or on SageMaker.

LOCAL MODE:
    Uses GluonTS + PyTorch DeepAR on the laptop.

SAGEMAKER MODE:
    Uses the original SageMaker DeepAR implementation.

Local output:
    data/curated/models/deepar/
        val_forecast_deepar.csv
        val_metrics_deepar.json
"""

import json
import sys
from pathlib import Path

import pandas as pd

from src.training.data_utils import (
    load_training_frame,
    time_based_split,
    training_output_dir,
)
from src.training.metrics import all_metrics
from src.utils.config import load_config


def train_deepar_local(config, out_dir):
    """Train DeepAR locally using GluonTS + PyTorch."""

    print("Step 6c: LOCAL DeepAR training ...")

    from gluonts.dataset.common import ListDataset
    from gluonts.torch.model.deepar import DeepAREstimator

    df = load_training_frame(config)

    train_df, val_df = time_based_split(df, val_days=28)

    prediction_length = int(
        config.get("DEEPAR_PREDICTION_LENGTH", "28")
    )

    context_length = int(
        config.get("DEEPAR_CONTEXT_LENGTH", "28")
    )

    max_series = int(
        config.get("DEEPAR_MAX_SERIES", "10")
    )

    print(f"  Prediction length: {prediction_length}")
    print(f"  Context length:    {context_length}")
    print(f"  Maximum series:    {max_series}")

    # Select product-store series.
    series_keys = (
        train_df[["product_id", "store_id"]]
        .drop_duplicates()
        .sort_values(["product_id", "store_id"])
        .head(max_series)
    )

    print(f"  Selected {len(series_keys)} product-store series.")

    training_records = []

    for _, key in series_keys.iterrows():

        product_id = key["product_id"]
        store_id = key["store_id"]

        series = train_df[
            (train_df["product_id"] == product_id)
            & (train_df["store_id"] == store_id)
        ].sort_values("date")

        if len(series) < context_length:
            print(
                f"  Skipping {product_id}/{store_id}: "
                f"only {len(series)} observations"
            )
            continue

        values = (
            series["units_sold"]
            .fillna(0)
            .astype(float)
            .tolist()
        )

        training_records.append(
            {
                "start": series["date"].min(),
                "target": values,
            }
        )

    if not training_records:
        raise RuntimeError(
            "No valid product-store series available for DeepAR training."
        )

    train_dataset = ListDataset(
        training_records,
        freq="D",
    )

    print(
        f"  Training DeepAR on {len(training_records)} series ..."
    )

    estimator = DeepAREstimator(
        freq="D",
        prediction_length=prediction_length,
        context_length=context_length,
        num_layers=2,
        hidden_size=40,
        dropout_rate=0.1,
        lr=1e-3,
        batch_size=32,
        num_batches_per_epoch=20,
        trainer_kwargs={
            "max_epochs": 10,
            "accelerator": "cpu",
            "enable_progress_bar": True,
            "enable_model_summary": False,
        },
    )

    predictor = estimator.train(train_dataset)

    print("  DeepAR training complete.")

    # ---------------------------------------------------------
    # Generate validation forecasts
    # ---------------------------------------------------------

    print("  Generating validation forecasts ...")

    forecasts = list(
        predictor.predict(
            train_dataset,
            num_samples=100,
        )
    )

    rows = []

    for i, forecast in enumerate(forecasts):

        key = series_keys.iloc[i]

        product_id = key["product_id"]
        store_id = key["store_id"]

        actual = val_df[
            (val_df["product_id"] == product_id)
            & (val_df["store_id"] == store_id)
        ].sort_values("date")

        if actual.empty:
            continue

        prediction = forecast.mean

        m = min(len(actual), len(prediction))

        actual = actual.tail(m)
        prediction = prediction[:m]

        for (_, actual_row), predicted_value in zip(
            actual.iterrows(),
            prediction,
        ):

            rows.append(
                {
                    "date": actual_row["date"],
                    "product_id": product_id,
                    "store_id": store_id,
                    "units_sold": float(
                        actual_row["units_sold"]
                    ),
                    "yhat_deepar": max(
                        0.0,
                        float(predicted_value),
                    ),
                }
            )

    if not rows:
        raise RuntimeError(
            "DeepAR produced no validation forecasts."
        )

    forecast_df = pd.DataFrame(rows)

    forecast_path = (
        Path(out_dir)
        / "val_forecast_deepar.csv"
    )

    forecast_df.to_csv(
        forecast_path,
        index=False,
    )

    # ---------------------------------------------------------
    # Metrics
    # ---------------------------------------------------------

    metrics = all_metrics(
        forecast_df["units_sold"].values,
        forecast_df["yhat_deepar"].values,
    )

    metrics_path = (
        Path(out_dir)
        / "val_metrics_deepar.json"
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
    print("  DeepAR validation metrics:")

    for name, value in metrics.items():
        print(f"    {name}: {value:.4f}")

    print()
    print(f"  Saved forecast: {forecast_path}")
    print(f"  Saved metrics:  {metrics_path}")

    return forecast_path


def main():
    """CLI entry point for Step 6c."""

    print("=" * 60)
    print("Inventra AI - Step 6c: Train DeepAR")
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
            "deepar",
        )

        if local_mode:

            train_deepar_local(
                config,
                out_dir,
            )

            print()
            print("Step 6c complete (LOCAL).")
            return

        print(
            "TRAIN_LOCAL_MODE=false detected."
        )

        print(
            "SageMaker DeepAR mode is not being "
            "run in this local-development workflow."
        )

        print(
            "Set TRAIN_LOCAL_MODE=true "
            "for local training."
        )

        sys.exit(1)

    except Exception as error:

        print(
            "ERROR in Step 6c:",
            error,
        )

        sys.exit(1)


if __name__ == "__main__":
    main()