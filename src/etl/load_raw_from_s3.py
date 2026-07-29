"""
Inventra AI — Step 2b: Load each raw table into Spark (and optionally Snowflake).

What this script does:
  For each of our 11 raw tables:
    - LOCAL mode: read the CSV from data/raw/ into a Spark DataFrame
    - CLOUD mode: read the CSV from S3, then write it into Snowflake RAW schema
                  (one-to-one copy, no cleaning yet)

How to run:
  python -m src.etl.load_raw_from_s3
"""

from pathlib import Path

from src.etl.spark_session import create_spark_session, get_snowflake_options
from src.utils.config import load_config


# Our 11 confirmed raw tables (filename -> logical table name)
RAW_TABLES = [
    ("Fact_Sales.csv", "fact_sales"),
    ("Fact_Inventory.csv", "fact_inventory"),
    ("Fact_PurchaseOrders.csv", "fact_purchaseorders"),
    ("Dim_Product.csv", "dim_product"),
    ("Dim_Store.csv", "dim_store"),
    ("Dim_Supplier.csv", "dim_supplier"),
    ("Dim_Warehouse.csv", "dim_warehouse"),
    ("Dim_Date.csv", "dim_date"),
    ("Holiday.csv", "holiday"),
    ("Promotion.csv", "promotion"),
    ("Weather.csv", "weather"),
]


def read_local_csv(spark, file_path, sample_rows=None):
    """
    Read one local CSV file into a Spark DataFrame.

    Inputs:
      spark       — SparkSession
      file_path   — full path to the CSV
      sample_rows — if set (e.g. 50000), only keep that many rows (for laptop tests)

    Output:
      Spark DataFrame
    """
    print(f"  Reading local CSV: {file_path}")

    df = (
        spark.read
        .option("header", "true")
        # inferSchema tries to guess types (int, double, date-like strings, etc.)
        .option("inferSchema", "true")
        .csv(str(file_path))
    )

    if sample_rows is not None and sample_rows > 0:
        # limit() is a simple way to keep the first N rows for faster local testing
        print(f"  Applying sample limit: first {sample_rows} rows")
        df = df.limit(sample_rows)

    return df


def read_from_s3(spark, config, table_name, filename):
    """
    Read one raw CSV from S3 into a Spark DataFrame.

    S3 path pattern (same as Step 1 upload):
      s3a://<S3_RAW_BUCKET>/raw/<table_name>/<filename>
    """
    bucket = config["S3_RAW_BUCKET"]
    s3_path = f"s3a://{bucket}/raw/{table_name}/{filename}"
    print(f"  Reading from S3: {s3_path}")

    # Pass AWS keys so Spark's S3A filesystem can authenticate
    hadoop_conf = spark._jsc.hadoopConfiguration()
    hadoop_conf.set("fs.s3a.access.key", config["AWS_ACCESS_KEY_ID"])
    hadoop_conf.set("fs.s3a.secret.key", config["AWS_SECRET_ACCESS_KEY"])
    hadoop_conf.set("fs.s3a.endpoint.region", config["AWS_REGION"])
    hadoop_conf.set("fs.s3a.impl", "org.apache.hadoop.fs.s3a.S3AFileSystem")

    df = (
        spark.read
        .option("header", "true")
        .option("inferSchema", "true")
        .csv(s3_path)
    )
    return df


def write_to_snowflake_raw(df, table_name, config, sf_options):
    """
    Write a DataFrame into Snowflake RAW schema (no transforms).

    Inputs:
      df         — Spark DataFrame
      table_name — e.g. "fact_sales"
      config     — load_config() dict
      sf_options — Snowflake connection options
    """
    database = config["SNOWFLAKE_DATABASE"]
    schema = config["SNOWFLAKE_SCHEMA_RAW"]
    full_table = f"{database}.{schema}.{table_name}".upper()

    print(f"  Writing to Snowflake RAW table: {full_table}")

    options = dict(sf_options)
    options["dbtable"] = f"{schema}.{table_name}".upper()

    (
        df.write
        .format("snowflake")
        .options(**options)
        .mode("overwrite")
        .save()
    )
    print(f"  SUCCESS: wrote {table_name} to Snowflake RAW")


def load_all_raw_tables(spark, config):
    """
    Load every raw table into a dictionary of Spark DataFrames.

    Inputs:
      spark  — SparkSession
      config — load_config() dict

    Output:
      dict like {"fact_sales": DataFrame, "dim_product": DataFrame, ...}
    """
    print("Step 2b: loading all raw tables ...")

    local_mode = str(config.get("ETL_LOCAL_MODE", "true")).lower() == "true"
    project_root = Path(config["PROJECT_ROOT"])
    raw_dir = project_root / config["RAW_DATA_DIR"]

    # Optional row limit for laptop-friendly runs (0 or empty = use full file)
    sample_raw = str(config.get("ETL_SAMPLE_ROWS", "50000")).strip()
    sample_rows = None
    if local_mode and sample_raw not in ("", "0"):
        try:
            sample_rows = int(sample_raw)
            if sample_rows <= 0:
                sample_rows = None
        except ValueError:
            print("WARNING: ETL_SAMPLE_ROWS is not a number — using full files.")
            sample_rows = None

    tables = {}
    sf_options = None
    if not local_mode:
        sf_options = get_snowflake_options(config)

    for filename, table_name in RAW_TABLES:
        print(f"Step 2b: loading table '{table_name}' ...")
        try:
            if local_mode:
                file_path = raw_dir / filename
                if not file_path.exists():
                    raise FileNotFoundError(f"Missing file: {file_path}")
                # Only sample the big fact tables; keep small dims fully loaded
                use_sample = sample_rows if table_name.startswith("fact_") else None
                df = read_local_csv(spark, file_path, sample_rows=use_sample)
            else:
                df = read_from_s3(spark, config, table_name, filename)
                write_to_snowflake_raw(df, table_name, config, sf_options)

            row_count = df.count()
            print(f"  Loaded {table_name}: {row_count} rows, columns = {df.columns}")
            tables[table_name] = df

        except Exception as error:
            print(f"ERROR loading {table_name}: {error}")
            raise

    print("Step 2b: all raw tables loaded.")
    return tables


def main():
    """Run Step 2b on its own for testing."""
    print("=" * 60)
    print("Inventra AI — Step 2b: Load raw tables")
    print("=" * 60)

    config = load_config()
    spark = create_spark_session()

    try:
        tables = load_all_raw_tables(spark, config)
        print()
        print("Summary:")
        for name, df in tables.items():
            print(f"  {name}: {df.count()} rows")
        print("Step 2b complete.")
    finally:
        spark.stop()
        print("Spark session stopped.")


if __name__ == "__main__":
    main()
