"""
Inventra AI — shared SageMaker / AWS helpers for Step 6+.

What this file does:
  - Reads AWS + SageMaker settings from .env
  - Refuses to start if credentials still look like placeholders
  - Builds a boto3 + SageMaker Session the training scripts can reuse
"""

import os

import boto3
from botocore.exceptions import ClientError, NoCredentialsError

from src.utils.config import load_config


def require_sagemaker_config(config=None):
    """
    Load config and fail clearly if SageMaker prerequisites are missing.

    Input:
      config — optional existing config dict
    Output:
      config dict (validated)
    """
    if config is None:
        config = load_config()

    print("Checking SageMaker prerequisites ...")

    problems = []

    if config.get("AWS_ACCESS_KEY_ID") in ("", "demo_access_key"):
        problems.append("AWS_ACCESS_KEY_ID is still a placeholder")
    if config.get("AWS_SECRET_ACCESS_KEY") in ("", "demo_secret_key"):
        problems.append("AWS_SECRET_ACCESS_KEY is still a placeholder")

    role = config.get("SAGEMAKER_ROLE_ARN", "")
    if (not role) or ("123456789012" in role) or ("InventraSageMakerRole" in role and "demo" in role.lower()):
        # Still allow a real-looking customer role; only block the example account id
        if "123456789012" in role or role.strip() == "" or role.strip() == "arn:aws:iam::123456789012:role/InventraSageMakerRole":
            problems.append(
                "SAGEMAKER_ROLE_ARN is still the demo example — put your real role ARN in .env"
            )

    if not config.get("S3_CURATED_BUCKET"):
        problems.append("S3_CURATED_BUCKET is empty")

    if problems:
        print("ERROR: SageMaker is not ready yet:")
        for item in problems:
            print(f"  - {item}")
        print()
        print("What you need in .env:")
        print("  AWS_ACCESS_KEY_ID=...")
        print("  AWS_SECRET_ACCESS_KEY=...")
        print("  AWS_REGION=ap-south-1")
        print("  S3_CURATED_BUCKET=your-real-bucket")
        print("  SAGEMAKER_ROLE_ARN=arn:aws:iam::<account-id>:role/<your-sagemaker-role>")
        print("  TRAIN_LOCAL_MODE=false")
        raise ValueError("SageMaker prerequisites missing. Fix .env and try again.")

    print("  Prerequisites look filled in.")
    return config


def apply_aws_env(config):
    """
    Put AWS keys into environment variables so boto3 / SageMaker can see them.

    Input:
      config — load_config() dict
    Output:
      None
    """
    os.environ["AWS_ACCESS_KEY_ID"] = config["AWS_ACCESS_KEY_ID"]
    os.environ["AWS_SECRET_ACCESS_KEY"] = config["AWS_SECRET_ACCESS_KEY"]
    os.environ["AWS_DEFAULT_REGION"] = config["AWS_REGION"]


def create_boto_session(config):
    """
    Create a boto3 Session from .env credentials.

    Output:
      boto3.Session
    """
    apply_aws_env(config)
    return boto3.Session(
        aws_access_key_id=config["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=config["AWS_SECRET_ACCESS_KEY"],
        region_name=config["AWS_REGION"],
    )


def create_sagemaker_session(config):
    """
    Create a SageMaker Session used by estimators.

    Output:
      sagemaker.session.Session
    """
    from sagemaker.session import Session

    boto_session = create_boto_session(config)
    return Session(boto_session=boto_session)


def get_s3_client(config):
    """Return a boto3 S3 client using .env credentials."""
    apply_aws_env(config)
    return boto3.client(
        "s3",
        aws_access_key_id=config["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=config["AWS_SECRET_ACCESS_KEY"],
        region_name=config["AWS_REGION"],
    )


def upload_file_to_s3(s3_client, local_path, bucket, key):
    """
    Upload one local file to S3 and print a beginner-friendly message.

    Returns True on success, False on failure.
    """
    print(f"  Uploading {local_path}")
    print(f"    -> s3://{bucket}/{key}")
    try:
        s3_client.upload_file(str(local_path), bucket, key)
        print("  SUCCESS")
        return True
    except (NoCredentialsError, ClientError) as error:
        print(f"  FAILURE: {error}")
        return False
    except Exception as error:
        print(f"  FAILURE (unexpected): {error}")
        return False


def s3_uri(bucket, key):
    """Build an s3://bucket/key URI (no leading slash issues)."""
    key = key.lstrip("/")
    return f"s3://{bucket}/{key}"
