"""
Inventra AI — after SageMaker jobs finish, download artifacts for the ensemble.

Use this when you launched jobs with SAGEMAKER_WAIT=false (parallel mode).

What it does:
  - Reads data/curated/models/<model>/latest_job.json
  - Asks SageMaker for ModelArtifacts S3 path
  - Downloads + extracts model.tar.gz for xgboost and prophet
  - For DeepAR: runs Batch Transform (needs a completed training job) then collects CSV

How to run:
  python -m src.training.collect_sagemaker_artifacts
"""

import json
import sys
import tarfile
from pathlib import Path

from src.training.sagemaker_helpers import (
    create_boto_session,
    create_sagemaker_session,
    require_sagemaker_config,
)
from src.training.train_deepar import collect_deepar_forecasts, run_deepar_batch_transform
from src.utils.config import load_config


def download_job_artifact(sm_client, s3_client, job_name, out_dir):
    """Download model.tar.gz for a completed training job and extract it."""
    print(f"  DescribeTrainingJob: {job_name}")
    resp = sm_client.describe_training_job(TrainingJobName=job_name)
    status = resp["TrainingJobStatus"]
    if status != "Completed":
        raise RuntimeError(f"Job {job_name} status is {status}, not Completed")

    model_s3 = resp["ModelArtifacts"]["S3ModelArtifacts"]
    print(f"  Artifact: {model_s3}")
    bucket = model_s3.replace("s3://", "").split("/")[0]
    key = "/".join(model_s3.replace("s3://", "").split("/")[1:])

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    local_tar = out_dir / "model.tar.gz"
    s3_client.download_file(bucket, key, str(local_tar))
    with tarfile.open(local_tar, "r:gz") as tar:
        tar.extractall(path=out_dir)
    print(f"  Extracted into {out_dir}")
    return out_dir


def attach_estimator_from_job(config, job_name):
    """
    Rebuild a DeepAR Estimator attachment from a finished job name
    so we can call .transformer().
    """
    from sagemaker import image_uris
    from sagemaker.estimator import Estimator

    sm_session = create_sagemaker_session(config)
    image_uri = image_uris.retrieve(
        framework="forecasting-deepar",
        region=config["AWS_REGION"],
    )
    estimator = Estimator(
        image_uri=image_uri,
        role=config["SAGEMAKER_ROLE_ARN"],
        instance_count=1,
        instance_type=config.get("SAGEMAKER_INSTANCE_TYPE", "ml.m5.xlarge"),
        sagemaker_session=sm_session,
    )
    estimator.latest_training_job = type("Job", (), {"name": job_name})()
    # Attach model data from describe
    sm = create_boto_session(config).client("sagemaker")
    resp = sm.describe_training_job(TrainingJobName=job_name)
    estimator._current_job_name = job_name
    estimator.model_data = resp["ModelArtifacts"]["S3ModelArtifacts"]
    return estimator


def main():
    print("=" * 60)
    print("Inventra AI - Collect SageMaker artifacts")
    print("=" * 60)

    try:
        config = require_sagemaker_config(load_config())
        root = Path(config["PROJECT_ROOT"]) / "data" / "curated" / "models"
        boto_session = create_boto_session(config)
        sm_client = boto_session.client("sagemaker")
        s3_client = boto_session.client("s3")

        # XGBoost
        xgb_job_file = root / "xgboost" / "latest_job.json"
        if xgb_job_file.exists():
            job_name = json.loads(xgb_job_file.read_text(encoding="utf-8"))["job_name"]
            print(f"Collecting XGBoost job {job_name} ...")
            download_job_artifact(sm_client, s3_client, job_name, root / "xgboost")
        else:
            print("SKIP xgboost: no latest_job.json")

        # Prophet
        prophet_job_file = root / "prophet" / "latest_job.json"
        if prophet_job_file.exists():
            job_name = json.loads(prophet_job_file.read_text(encoding="utf-8"))["job_name"]
            print(f"Collecting Prophet job {job_name} ...")
            download_job_artifact(sm_client, s3_client, job_name, root / "prophet")
        else:
            print("SKIP prophet: no latest_job.json")

        # DeepAR: transform + collect
        deepar_job_file = root / "deepar" / "latest_job.json"
        if deepar_job_file.exists():
            job_name = json.loads(deepar_job_file.read_text(encoding="utf-8"))["job_name"]
            print(f"Collecting DeepAR job {job_name} (batch transform) ...")
            estimator = attach_estimator_from_job(config, job_name)
            # Ensure training job name is visible to transformer
            from sagemaker.estimator import Estimator

            # Use attach API if available
            try:
                estimator = Estimator.attach(job_name, sagemaker_session=create_sagemaker_session(config))
            except Exception as attach_error:
                print(f"  Estimator.attach note: {attach_error}")
            transform_prefix = run_deepar_batch_transform(config, estimator, wait=True)
            collect_deepar_forecasts(config, transform_prefix, root / "deepar")
        else:
            print("SKIP deepar: no latest_job.json")

        print()
        print("Done collecting. Next:")
        print("  python -m src.training.dynamic_weighted_ensemble")

    except Exception as error:
        print("ERROR collecting artifacts:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
