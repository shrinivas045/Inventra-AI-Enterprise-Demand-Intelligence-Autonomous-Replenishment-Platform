"""
Inventra AI — Step 2: Run the full ETL pipeline (2a → 2f).

What this script does:

  2a. Create Spark session
  2b. Load all raw tables
  2c. Clean each table
  2d. Join the 3 fact tables
      + merge Agent 4 inventory feedback
  2e. Join dimension / lookup tables
  2f. Write fact_demand_curated

How to run:

  python -m src.etl.run_etl_pipeline

Agent 4 feedback:

  data/raw_feedback/fact_inventory/

The join_fact_tables() function receives:

  cleaned_tables
  spark
  config
"""

import sys

from src.etl.clean_tables import clean_all_tables
from src.etl.join_dimension_tables import (
    join_dimension_tables,
    write_curated_table,
)
from src.etl.join_fact_tables import join_fact_tables
from src.etl.load_raw_from_s3 import load_all_raw_tables
from src.etl.spark_session import create_spark_session
from src.utils.config import load_config


def run_etl_pipeline():
    """
    Run the complete ETL pipeline.

    Pipeline:

        2a → Spark session
        2b → Load raw tables
        2c → Clean tables
        2d → Join fact tables + Agent 4 feedback
        2e → Join dimensions
        2f → Write curated output

    Returns:
        Output location of curated dataset.
    """

    print("=" * 60)
    print("Inventra AI — Step 2: ETL pipeline")
    print("=" * 60)

    # ============================================================
    # LOAD CONFIGURATION
    # ============================================================

    try:
        config = load_config()
    except Exception as error:
        print("ERROR loading config:", error)
        sys.exit(1)

    local_mode = (
        str(
            config.get(
                "ETL_LOCAL_MODE",
                "true",
            )
        ).lower()
        == "true"
    )

    sample_rows = config.get(
        "ETL_SAMPLE_ROWS",
        "50000",
    )

    print(f"ETL_LOCAL_MODE = {local_mode}")
    print(f"ETL_SAMPLE_ROWS = {sample_rows}")

    # ============================================================
    # STEP 2a — CREATE SPARK SESSION
    # ============================================================

    print()
    print("Step 2a: creating Spark session ...")

    try:
        spark = create_spark_session()
    except Exception as error:
        print("ERROR creating Spark session:", error)
        sys.exit(1)

    try:

        # ========================================================
        # STEP 2b — LOAD RAW TABLES
        # ========================================================

        print()
        print("Step 2b: loading raw tables ...")

        raw_tables = load_all_raw_tables(
            spark,
            config,
        )

        print(
            f"  Loaded {len(raw_tables)} raw tables."
        )

        # ========================================================
        # STEP 2c — CLEAN TABLES
        # ========================================================

        print()
        print("Step 2c: cleaning raw tables ...")

        cleaned_tables = clean_all_tables(
            raw_tables
        )

        print(
            f"  Cleaned {len(cleaned_tables)} tables."
        )

        # ========================================================
        # STEP 2d — JOIN FACT TABLES
        # ========================================================

        print()
        print("Step 2d: joining fact tables ...")

        print(
            "  Agent 4 inventory feedback integration: ENABLED"
        )

        print(
            "  Feedback location:"
        )

        print(
            "  data/raw_feedback/fact_inventory/"
        )

        # IMPORTANT:
        #
        # Pass spark + config.
        #
        # join_fact_tables() uses these to load
        # Agent 4 inventory feedback and merge it
        # with historical inventory.

        main_fact = join_fact_tables(
            cleaned_tables,
            spark=spark,
            config=config,
        )

        print()
        print(
            "Step 2d complete: main fact table created."
        )

        # ========================================================
        # STEP 2e — JOIN DIMENSION TABLES
        # ========================================================

        print()
        print("Step 2e: joining dimension tables ...")

        curated = join_dimension_tables(
            main_fact,
            cleaned_tables,
        )

        print(
            "Step 2e complete: curated dataset created."
        )

        # ========================================================
        # STEP 2f — WRITE CURATED DATASET
        # ========================================================

        print()
        print("Step 2f: writing curated output ...")

        output_location = write_curated_table(
            curated,
            spark,
            config,
        )

        # ========================================================
        # FINAL OUTPUT
        # ========================================================

        print()
        print("=" * 60)
        print("STEP 2 COMPLETE")
        print("=" * 60)

        print(
            f"Curated output: {output_location}"
        )

        print()
        print("Preview of 5 rows:")

        curated.show(
            5,
            truncate=False,
        )

        print("=" * 60)

        return output_location

    except Exception as error:

        print()
        print("=" * 60)
        print("ERROR DURING ETL PIPELINE")
        print("=" * 60)

        print(error)

        raise

    finally:

        try:
            spark.stop()
            print()
            print("Spark session stopped.")
        except Exception:
            pass


def main():
    """
    CLI entry point.
    """

    try:
        run_etl_pipeline()

    except Exception as error:

        print()
        print("ETL pipeline failed:", error)

        sys.exit(1)


if __name__ == "__main__":
    main()