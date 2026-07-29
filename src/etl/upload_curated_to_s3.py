"""
Inventra AI — Step 4: Upload curated feature Parquet files to S3.

What this script does:
  1. Loads fact_demand_features.parquet from Step 3
  2. Adds a year_month column (e.g. "2023-01") derived from date
  3. Writes partitioned Parquet locally under:
       data/curated/fact_demand_features_partitioned/year_month=YYYY-MM/...
  4. Uploads those files to:
       s3://<S3_CURATED_BUCKET>/curated/fact_demand_features/year_month=YYYY-MM/...

Why partition by year_month (not every single date)?
  Our sample has ~1000 unique dates. One folder per day = lots of tiny files
  (slow and messy). Month partitions are still "by date", just grouped sensibly.
  (product_id would also work; with the 50k sample we only have 2 products.)

How to run (from inventra-ai/, venv active):
  python -m src.etl.upload_curated_to_s3

Note:
  Placeholder AWS keys will fail the upload — that is expected until you
  put real credentials in .env. The local partitioned files will still be created.
"""

import sys
from pathlib import Path

import boto3
import pandas as pd
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from src.utils.config import load_config


def load_feature_table(config):
    """
    Load the Step 3 feature Parquet file.

    Input:
      config — load_config() dictionary
    Output:
      pandas DataFrame of features
    """
    print("Step 4a: loading feature table from Step 3 ...")

    project_root = Path(config["PROJECT_ROOT"])
    feature_path = (
        project_root
        / "data"
        / "curated"
        / "fact_demand_features"
        / "fact_demand_features.parquet"
    )

    if not feature_path.exists():
        raise FileNotFoundError(
            f"Feature file not found: {feature_path}\n"
            "Fix: run Step 3 first → python -m src.features.build_features"
        )

    df = pd.read_parquet(feature_path)
    print(f"  Loaded {len(df)} rows from {feature_path}")
    return df


def add_year_month(df):
    """
    Create a year_month partition column from date.

    Example: date 2023-01-15 → year_month "2023-01"

    Input:
      df — feature DataFrame
    Output:
      DataFrame with year_month column added
    """
    print("Step 4b: creating year_month partition column ...")

    out = df.copy()
    out["date"] = pd.to_datetime(out["date"])
    # strftime makes a simple text label like 2023-01
    out["year_month"] = out["date"].dt.strftime("%Y-%m")
    print(f"  Unique year_month values: {out['year_month'].nunique()}")
    return out


def write_partitioned_local(df, config):
    """
    Write partitioned Parquet files to a local folder (so you can inspect them).

    Layout:
      data/curated/fact_demand_features_partitioned/year_month=2023-01/part.parquet
      data/curated/fact_demand_features_partitioned/year_month=2023-02/part.parquet
      ...

    Input:
      df     — feature DataFrame with year_month
      config — load_config() dict
    Output:
      Path to the local partitioned root folder
    """
    print("Step 4c: writing local partitioned Parquet files ...")

    project_root = Path(config["PROJECT_ROOT"])
    out_root = project_root / "data" / "curated" / "fact_demand_features_partitioned"

    # Clean old partitions so re-runs do not mix old + new files
    if out_root.exists():
        print(f"  Clearing old folder: {out_root}")
        for old_file in out_root.rglob("*"):
            if old_file.is_file():
                old_file.unlink()
        for old_dir in sorted(out_root.rglob("*"), reverse=True):
            if old_dir.is_dir():
                old_dir.rmdir()
    out_root.mkdir(parents=True, exist_ok=True)

    # Write one small Parquet file per year_month
    groups = df.groupby("year_month", sort=True)
    file_count = 0

    for year_month, group_df in groups:
        partition_dir = out_root / f"year_month={year_month}"
        partition_dir.mkdir(parents=True, exist_ok=True)
        out_file = partition_dir / "part.parquet"

        # Drop year_month from file body — it is already in the folder name
        # (standard Hive-style partitioning habit)
        to_save = group_df.drop(columns=["year_month"])
        to_save["date"] = pd.to_datetime(to_save["date"]).dt.date
        to_save.to_parquet(out_file, index=False, engine="pyarrow")
        file_count = file_count + 1

    print(f"  SUCCESS: wrote {file_count} partition file(s) under:")
    print(f"  {out_root}")
    return out_root


def get_s3_client(config):
    """
    Create a boto3 S3 client using credentials from .env.

    Input:
      config — load_config() dict
    Output:
      boto3 S3 client
    """
    print("Step 4d: creating S3 client ...")
    client = boto3.client(
        "s3",
        aws_access_key_id=config["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=config["AWS_SECRET_ACCESS_KEY"],
        region_name=config["AWS_REGION"],
    )
    return client


def upload_partition_files(local_root, config, s3_client):
    """
    Upload every local partition Parquet file to S3.

    S3 key pattern:
      curated/fact_demand_features/year_month=YYYY-MM/part.parquet

    Inputs:
      local_root — Path to local partitioned folder
      config     — load_config() dict
      s3_client  — boto3 S3 client
    Output:
      (success_count, fail_count) tuple of integers
    """
    print("Step 4e: uploading partition files to S3 ...")

    bucket = config["S3_CURATED_BUCKET"]
    if not bucket or bucket.strip() == "":
        raise ValueError("S3_CURATED_BUCKET is empty in .env")

    parquet_files = sorted(local_root.rglob("*.parquet"))
    if len(parquet_files) == 0:
        raise FileNotFoundError(f"No Parquet files found under {local_root}")

    print(f"  Found {len(parquet_files)} local file(s) to upload")
    print(f"  Target: s3://{bucket}/curated/fact_demand_features/")

    success_count = 0
    fail_count = 0
    stop_early_due_to_credentials = False

    for local_path in parquet_files:
        # Build the relative path after the partitioned root, e.g.
        # year_month=2023-01/part.parquet
        relative = local_path.relative_to(local_root).as_posix()
        s3_key = f"curated/fact_demand_features/{relative}"

        print(f"  Uploading: {relative}")
        print(f"    -> s3://{bucket}/{s3_key}")

        try:
            s3_client.upload_file(
                Filename=str(local_path),
                Bucket=bucket,
                Key=s3_key,
            )
            print("  SUCCESS")
            success_count = success_count + 1
        except NoCredentialsError:
            print(
                "  FAILURE: AWS credentials missing/invalid.\n"
                "  Fix: put real AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY in .env"
            )
            fail_count = fail_count + 1
            stop_early_due_to_credentials = True
        except ClientError as error:
            print(f"  FAILURE (AWS ClientError): {error}")
            fail_count = fail_count + 1
            message = str(error)
            if "InvalidAccessKeyId" in message or "InvalidClientTokenId" in message:
                stop_early_due_to_credentials = True
        except BotoCoreError as error:
            print(f"  FAILURE (boto3/network error): {error}")
            fail_count = fail_count + 1
        except Exception as error:
            message = str(error)
            if "InvalidAccessKeyId" in message or "InvalidClientTokenId" in message:
                print("  FAILURE (bad AWS credentials)")
                print(
                    "  Fix: replace demo keys in .env with real keys, "
                    "and make sure S3_CURATED_BUCKET exists."
                )
                stop_early_due_to_credentials = True
            else:
                print(f"  FAILURE (unexpected error): {error}")
            fail_count = fail_count + 1

        # Do not spam 30+ identical credential errors — stop after the first
        if stop_early_due_to_credentials:
            remaining = len(parquet_files) - success_count - fail_count
            if remaining > 0:
                print()
                print(
                    f"  Stopping early: bad AWS credentials. "
                    f"Skipped remaining {remaining} file(s)."
                )
                print(
                    "  Local partitioned files are ready; "
                    "re-run this script after you update .env."
                )
                fail_count = fail_count + remaining
            break

    return success_count, fail_count


def main():
    """
    Run Step 4 end-to-end: partition locally, then upload to S3.
    """
    print("=" * 60)
    print("Inventra AI — Step 4: Upload curated features to S3")
    print("=" * 60)

    try:
        config = load_config()
    except Exception as error:
        print("ERROR loading config:", error)
        sys.exit(1)

    # Warn early if still on placeholders
    if config["AWS_ACCESS_KEY_ID"] in ("", "demo_access_key"):
        print()
        print("WARNING: placeholder AWS credentials detected.")
        print("Local partitioned files will still be created.")
        print("S3 upload will fail until you add real keys to .env.")
        print()

    try:
        df = load_feature_table(config)
        df = add_year_month(df)
        local_root = write_partitioned_local(df, config)
        s3_client = get_s3_client(config)
        success_count, fail_count = upload_partition_files(
            local_root, config, s3_client
        )
    except Exception as error:
        print("ERROR during Step 4:", error)
        sys.exit(1)

    print()
    print("=" * 60)
    print("Upload summary")
    print(f"  Success: {success_count}")
    print(f"  Failed:  {fail_count}")
    print(f"  Local partitions: {local_root}")
    print("=" * 60)

    if fail_count > 0:
        print(
            "Step 4 finished with upload failures "
            "(OK for now if you still use demo credentials)."
        )
        # Exit 0 if local write worked but upload failed due to placeholders,
        # so a beginner still sees "local success". Use exit 1 only when asked?
        # Spec for step 1 used exit 1 on failures. Keep exit 1 for honesty.
        sys.exit(1)

    print("Step 4 complete: all feature partitions uploaded to S3.")


if __name__ == "__main__":
    main()
