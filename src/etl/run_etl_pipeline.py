"""
Inventra AI — Step 2: Run the full ETL pipeline (2a → 2f).

What this script does, in order:
  2a. Create a Spark session
  2b. Load all 11 raw tables (local CSV or S3 → Snowflake RAW)
  2c. Clean each table
  2d. Join the 3 fact tables
  2e. Join the dimension / lookup tables
  2f. Write fact_demand_curated (local Parquet or Snowflake CURATED)

How to run (from inventra-ai/, venv active):
  python -m src.etl.run_etl_pipeline

Tips for beginners:
  - Keep ETL_LOCAL_MODE=true in .env until AWS + Snowflake are ready
  - Keep ETL_SAMPLE_ROWS=50000 for a fast laptop test
  - Set ETL_SAMPLE_ROWS=0 to process full files (needs more RAM / time)
  - You need a Java JDK installed for PySpark (set JAVA_HOME)
"""

import sys

from src.etl.clean_tables import clean_all_tables
from src.etl.join_dimension_tables import join_dimension_tables, write_curated_table
from src.etl.join_fact_tables import join_fact_tables
from src.etl.load_raw_from_s3 import load_all_raw_tables
from src.etl.spark_session import create_spark_session
from src.utils.config import load_config


def run_etl_pipeline():
    """
    Run every Step 2 sub-step in order.

    Inputs:  none (reads settings from .env)
    Output:  path / table name of the curated result (also printed)
    """
    print("=" * 60)
    print("Inventra AI — Step 2: ETL pipeline (clean + join)")
    print("=" * 60)

    # --- Load settings ---
    try:
        config = load_config()
    except Exception as error:
        print("ERROR loading config:", error)
        sys.exit(1)

    local_mode = str(config.get("ETL_LOCAL_MODE", "true")).lower() == "true"
    print(f"ETL_LOCAL_MODE = {local_mode}")
    print(f"ETL_SAMPLE_ROWS = {config.get('ETL_SAMPLE_ROWS', '50000')}")

    # --- 2a: Spark session ---
    try:
        spark = create_spark_session()
    except Exception as error:
        print("ERROR creating Spark session:", error)
        sys.exit(1)

    try:
        # --- 2b: load raw ---
        raw_tables = load_all_raw_tables(spark, config)

        # --- 2c: clean ---
        cleaned_tables = clean_all_tables(raw_tables)

        # --- 2d: join facts ---
        main_fact = join_fact_tables(cleaned_tables)

        # --- 2e: join dimensions ---
        curated = join_dimension_tables(main_fact, cleaned_tables)

        # --- 2f: write result ---
        output_location = write_curated_table(curated, spark, config)

        print()
        print("=" * 60)
        print("Step 2 complete.")
        print(f"Curated output: {output_location}")
        print("Preview of 5 rows:")
        curated.show(5, truncate=False)
        print("=" * 60)
        return output_location

    except Exception as error:
        print("ERROR during ETL pipeline:", error)
        sys.exit(1)
    finally:
        spark.stop()
        print("Spark session stopped.")


if __name__ == "__main__":
    run_etl_pipeline()
