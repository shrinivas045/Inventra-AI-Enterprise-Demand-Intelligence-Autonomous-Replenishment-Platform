"""
Inventra AI — Step 6b: Train Prophet on Amazon SageMaker (custom script).

Why a custom SageMaker script?
  Prophet is NOT a built-in SageMaker algorithm (unlike XGBoost / DeepAR).
  We bring our own entry point (prophet_train_entry.py) and run it on a
  managed SKLearn training container. That container installs prophet from
  sagemaker_entrypoints/requirements.txt.

Granularity:
  One Prophet model per product_id + store_id for Stable / General segments.

Prereq:
  python -m src.training.prepare_and_upload_training_data

How to run:
  python -m src.training.train_prophet
"""

import json
import sys
import tarfile
from pathlib import Path

from src.training.data_utils import training_output_dir
from src.training.sagemaker_helpers import (
    create_sagemaker_session,
    require_sagemaker_config,
    s3_uri,
)
from src.utils.config import load_config


def train_prophet_sagemaker(config, wait=True):
    """
    Launch a SageMaker SKLearn job that runs our Prophet entry point.

    Output:
      (estimator, job_name)
    """
    print("Step 6b: launching SageMaker Prophet custom training job ...")
    print("  Prophet is not a built-in algorithm, so we use a custom script.")

    from sagemaker.inputs import TrainingInput
    from sagemaker.sklearn.estimator import SKLearn

    sm_session = create_sagemaker_session(config)
    bucket = config["S3_CURATED_BUCKET"]
    role = config["SAGEMAKER_ROLE_ARN"]
    entrypoints = Path(config["PROJECT_ROOT"]) / "src" / "training" / "sagemaker_entrypoints"

    estimator = SKLearn(
        entry_point="prophet_train_entry.py",
        source_dir=str(entrypoints),
        role=role,
        instance_count=1,
        instance_type=config.get("SAGEMAKER_INSTANCE_TYPE", "ml.m5.xlarge"),
        framework_version="1.2-1",
        py_version="py3",
        output_path=s3_uri(bucket, "models/prophet/"),
        sagemaker_session=sm_session,
        hyperparameters={
            "max_series": int(config.get("PROPHET_MAX_SERIES", "10")),
        },
        base_job_name="inventra-prophet",
    )

    channels = {
        "train": TrainingInput(s3_uri(bucket, "training/prophet/train/")),
        "validation": TrainingInput(s3_uri(bucket, "training/prophet/validation/")),
    }

    print(f"  Calling fit(wait={wait}) ...")
    estimator.fit(channels, wait=wait)
    job_name = estimator.latest_training_job.name
    print(f"  SageMaker job name: {job_name}")
    return estimator, job_name


def download_prophet_artifact(sm_session, estimator, out_dir):
    """Download and extract Prophet model.tar.gz locally."""
    print("  Downloading Prophet model artifact ...")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    model_data = estimator.model_data
    bucket = model_data.replace("s3://", "").split("/")[0]
    key = "/".join(model_data.replace("s3://", "").split("/")[1:])
    local_tar = out_dir / "model.tar.gz"
    sm_session.boto_session.client("s3").download_file(bucket, key, str(local_tar))
    with tarfile.open(local_tar, "r:gz") as tar:
        tar.extractall(path=out_dir)
    matches = list(out_dir.rglob("val_forecast_prophet.csv"))
    if not matches:
        raise FileNotFoundError("val_forecast_prophet.csv not found in model artifact")
    print(f"  Extracted forecast: {matches[0]}")
    return matches[0]


def main():
    """Run Step 6b on SageMaker."""
    print("=" * 60)
    print("Inventra AI - Step 6b: Train Prophet on SageMaker")
    print("=" * 60)

    try:
        config = load_config()
        local_mode = str(config.get("TRAIN_LOCAL_MODE", "false")).lower() == "true"
        if local_mode:
            print(
                "TRAIN_LOCAL_MODE=true is set, but this Step 6b script is SageMaker-first.\n"
                "Set TRAIN_LOCAL_MODE=false in .env to launch the SageMaker Prophet job."
            )
            sys.exit(1)

        out_dir = training_output_dir(config, "prophet")
        wait = str(config.get("SAGEMAKER_WAIT", "true")).lower() == "true"
        config = require_sagemaker_config(config)

        estimator, job_name = train_prophet_sagemaker(config, wait=wait)

        if wait:
            sm_session = create_sagemaker_session(config)
            download_prophet_artifact(sm_session, estimator, out_dir)
            print("Step 6b complete (SageMaker).")
        else:
            with open(out_dir / "latest_job.json", "w", encoding="utf-8") as f:
                json.dump({"job_name": job_name, "model": "prophet"}, f, indent=2)
            print("Step 6b launched (wait=False). Job is running in AWS.")

    except Exception as error:
        print("ERROR in Step 6b:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
