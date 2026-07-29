"""
Inventra AI — Step 1: Upload raw CSV datasets to Amazon S3.

What this script does (in plain English):
  1. Loads AWS settings from your .env file
  2. Looks in data/raw/ for every CSV file
  3. Uploads each file to:
       s3://<S3_RAW_BUCKET>/raw/<table_name>/<filename>
     Example:
       s3://inventra-ai-raw-demo/raw/fact_sales/Fact_Sales.csv

How to run (from inventra-ai/ with venv active):
  python -m src.ingestion.upload_to_s3

Note:
  Credentials start as placeholders. Replace them in .env before a real upload.
  If AWS rejects the credentials, you will see a clear error message.
"""

import sys
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

# Make sure we can import src.utils.config when run as a module
from src.utils.config import load_config


# ------------------------------------------------------------
# Our 11 raw tables (confirmed from data/raw/).
# Keys we will use later: Product_ID, Store_ID, Date
# (We keep original CSV column names for now; Step 2 cleans them.)
# ------------------------------------------------------------
EXPECTED_FILES = [
    "Fact_Sales.csv",
    "Fact_Inventory.csv",
    "Fact_PurchaseOrders.csv",
    "Dim_Product.csv",
    "Dim_Store.csv",
    "Dim_Supplier.csv",
    "Dim_Warehouse.csv",
    "Dim_Date.csv",
    "Holiday.csv",
    "Promotion.csv",
    "Weather.csv",
]


def table_name_from_filename(filename):
    """
    Turn a CSV filename into a simple lowercase table name.

    Input:
      filename — e.g. "Fact_Sales.csv"
    Output:
      table name — e.g. "fact_sales"
    """
    # Remove the .csv ending, then make it lowercase
    name_without_ext = Path(filename).stem
    return name_without_ext.lower()


def get_s3_client(config):
    """
    Create a boto3 S3 client using credentials from .env.

    Input:
      config — dictionary from load_config()
    Output:
      A boto3 S3 client object ready to upload files
    """
    print("Step 1a: creating S3 client ...")

    client = boto3.client(
        "s3",
        aws_access_key_id=config["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=config["AWS_SECRET_ACCESS_KEY"],
        region_name=config["AWS_REGION"],
    )
    return client


def list_raw_csv_files(raw_dir):
    """
    Find every .csv file inside the raw data folder.

    Input:
      raw_dir — Path to data/raw/
    Output:
      A list of Path objects (one per CSV file), sorted by name
    """
    print(f"Step 1b: looking for CSV files in: {raw_dir}")

    if not raw_dir.exists():
        raise FileNotFoundError(
            f"Raw data folder not found: {raw_dir}\n"
            "Fix: put your CSV files in inventra-ai/data/raw/ "
            "(or point RAW_DATA_DIR in .env to the correct folder)."
        )

    csv_files = sorted(raw_dir.glob("*.csv"))

    if len(csv_files) == 0:
        raise FileNotFoundError(
            f"No CSV files found in: {raw_dir}\n"
            "Fix: copy your 11 dataset CSVs into that folder."
        )

    print(f"Found {len(csv_files)} CSV file(s).")
    return csv_files


def upload_one_file(s3_client, local_path, bucket, table_name):
    """
    Upload a single local CSV file to S3.

    Inputs:
      s3_client  — boto3 S3 client
      local_path — Path to the local CSV file
      bucket     — S3 bucket name (from .env)
      table_name — lowercase table name used in the S3 key prefix

    Output:
      True if upload succeeded, False if it failed
    """
    filename = local_path.name
    # S3 "key" = the full path inside the bucket
    s3_key = f"raw/{table_name}/{filename}"

    print(f"  Uploading: {filename}")
    print(f"    -> s3://{bucket}/{s3_key}")

    try:
        s3_client.upload_file(
            Filename=str(local_path),
            Bucket=bucket,
            Key=s3_key,
        )
        print(f"  SUCCESS: {filename}")
        return True
    except NoCredentialsError:
        print(
            "  FAILURE: AWS credentials are missing or invalid.\n"
            "  Fix: edit .env and set real AWS_ACCESS_KEY_ID / "
            "AWS_SECRET_ACCESS_KEY (placeholders will not work for real uploads)."
        )
        return False
    except ClientError as error:
        # Common causes: wrong bucket name, no permission, bucket does not exist
        print(f"  FAILURE (AWS ClientError): {filename}")
        print(f"  Details: {error}")
        return False
    except BotoCoreError as error:
        print(f"  FAILURE (boto3/network error): {filename}")
        print(f"  Details: {error}")
        return False
    except Exception as error:
        # boto3 upload_file often wraps ClientError inside a generic Exception
        message = str(error)
        if "InvalidAccessKeyId" in message or "InvalidClientTokenId" in message:
            print(f"  FAILURE (bad AWS credentials): {filename}")
            print(
                "  Fix: replace demo_access_key / demo_secret_key in .env "
                "with your real AWS keys, and make sure the bucket exists."
            )
            print(f"  Details: {error}")
            return False
        print(f"  FAILURE (unexpected error): {filename}")
        print(f"  Details: {error}")
        return False


def main():
    """
    Main entry point for Step 1.

    Loads config, finds CSVs, uploads each one, prints a summary.
    """
    print("=" * 60)
    print("Inventra AI — Step 1: Upload raw data to S3")
    print("=" * 60)

    # --- Load settings ---
    try:
        config = load_config()
    except Exception as error:
        print("ERROR loading config:", error)
        sys.exit(1)

    bucket = config["S3_RAW_BUCKET"]
    if not bucket or bucket.strip() == "":
        print("ERROR: S3_RAW_BUCKET is empty in .env")
        sys.exit(1)

    # Warn clearly if still using demo placeholders
    if config["AWS_ACCESS_KEY_ID"] in ("", "demo_access_key"):
        print()
        print("WARNING: You are still using placeholder AWS credentials.")
        print("Uploads will fail until you put real keys in .env.")
        print("That is OK for now — you said you will add credentials later.")
        print()

    # --- Resolve raw data folder ---
    project_root = Path(config["PROJECT_ROOT"])
    raw_dir = project_root / config["RAW_DATA_DIR"]

    try:
        csv_files = list_raw_csv_files(raw_dir)
    except Exception as error:
        print("ERROR finding CSV files:", error)
        sys.exit(1)

    # Friendly note if some expected files are missing
    found_names = [f.name for f in csv_files]
    for expected in EXPECTED_FILES:
        if expected not in found_names:
            print(f"NOTE: expected file not found (skipping): {expected}")

    # --- Create S3 client ---
    try:
        s3_client = get_s3_client(config)
    except Exception as error:
        print("ERROR creating S3 client:", error)
        sys.exit(1)

    # --- Upload each file ---
    print("Step 1c: uploading files one by one ...")
    success_count = 0
    fail_count = 0

    for local_path in csv_files:
        table_name = table_name_from_filename(local_path.name)
        ok = upload_one_file(s3_client, local_path, bucket, table_name)
        if ok:
            success_count = success_count + 1
        else:
            fail_count = fail_count + 1

    # --- Summary ---
    print()
    print("=" * 60)
    print("Upload summary")
    print(f"  Success: {success_count}")
    print(f"  Failed:  {fail_count}")
    print("=" * 60)

    if fail_count > 0:
        # Non-zero exit so the beginner can see the command "failed"
        sys.exit(1)

    print("Step 1 complete: all files uploaded.")


if __name__ == "__main__":
    main()
