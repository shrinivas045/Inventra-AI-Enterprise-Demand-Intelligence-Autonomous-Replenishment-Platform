"""
Inventra AI — Step 2a: Create a PySpark session.

What this file does:
  Builds one SparkSession that the other ETL scripts share.
  In local mode we only need a normal Spark session.
  In cloud mode we also attach Snowflake connection options.

How to use:
  from src.etl.spark_session import create_spark_session
  spark = create_spark_session()
"""

import os
from pathlib import Path

from pyspark.sql import SparkSession

from src.utils.config import load_config


def ensure_compatible_java(config):
    """
    Make sure Spark uses a compatible Java (17 is safest).

    Why this exists:
      PySpark often breaks on very new JDKs (like Java 26).
      If JAVA_HOME is set in .env, we use that.
      Otherwise we look for a common Windows JDK 17 install path.

    Input:
      config — dictionary from load_config()
    Output:
      None (sets os.environ['JAVA_HOME'] and updates PATH)
    """
    print("Step 2a: checking Java for Spark ...")

    # 1) Prefer JAVA_HOME from .env if the beginner set it
    java_home_from_env = config.get("JAVA_HOME", "").strip()
    if java_home_from_env and Path(java_home_from_env).exists():
        os.environ["JAVA_HOME"] = java_home_from_env
        os.environ["PATH"] = str(Path(java_home_from_env) / "bin") + os.pathsep + os.environ.get("PATH", "")
        print(f"  Using JAVA_HOME from .env: {java_home_from_env}")
        return

    # 2) If JAVA_HOME already points at a good folder, keep it
    existing = os.environ.get("JAVA_HOME", "").strip()
    if existing and "jdk-17" in existing.lower() and Path(existing).exists():
        print(f"  Using existing JAVA_HOME: {existing}")
        return

    # 3) Try the common Microsoft OpenJDK 17 path on this machine
    default_jdk17 = Path(r"C:\Program Files\Microsoft\jdk-17.0.19.10-hotspot")
    if default_jdk17.exists():
        os.environ["JAVA_HOME"] = str(default_jdk17)
        os.environ["PATH"] = str(default_jdk17 / "bin") + os.pathsep + os.environ.get("PATH", "")
        print(f"  Auto-selected JDK 17: {default_jdk17}")
        return

    print("  WARNING: Could not auto-find JDK 17.")
    print("  If Spark fails, install JDK 17 and set JAVA_HOME in .env.")


def create_spark_session(app_name="InventraAI_ETL"):
    """
    Create and return a PySpark SparkSession.

    Inputs:
      app_name — a short name shown in Spark logs (optional)

    Output:
      A SparkSession object ready to read/write DataFrames
    """
    print("Step 2a: creating Spark session ...")

    config = load_config()
    ensure_compatible_java(config)
    local_mode = str(config.get("ETL_LOCAL_MODE", "true")).lower() == "true"

    # Start building the session in a beginner-friendly, step-by-step way
    builder = (
        SparkSession.builder
        .appName(app_name)
        # Use all local CPU cores (fine for learning on a laptop)
        .master("local[*]")
        # Give Spark a bit more memory for our large sales file
        .config("spark.driver.memory", config.get("SPARK_DRIVER_MEMORY", "4g"))
        # Helps keep shuffle files manageable on a laptop
        .config("spark.sql.shuffle.partitions", "8")
        .config("spark.sql.session.timeZone", "UTC")
    )

    if not local_mode:
        # Snowflake Spark connector package (only needed for cloud mode)
        # Format: group:artifact:version
        print("Step 2a: cloud mode — adding Snowflake Spark package ...")
        builder = builder.config(
            "spark.jars.packages",
            "net.snowflake:spark-snowflake_2.12:2.12.0-spark_3.4",
        )

    try:
        spark = builder.getOrCreate()
        # Reduce noisy Spark logs so beginners can read our print() messages
        spark.sparkContext.setLogLevel("WARN")
        print("Step 2a: Spark session ready.")
        print(f"  ETL_LOCAL_MODE = {local_mode}")
        print(f"  JAVA_HOME = {os.environ.get('JAVA_HOME', '(not set)')}")
        return spark
    except Exception as error:
        print("ERROR: could not create Spark session.")
        print("Common fix on Windows: install JDK 17 and set JAVA_HOME in .env.")
        print(r"  Example: JAVA_HOME=C:\Program Files\Microsoft\jdk-17.0.19.10-hotspot")
        print("Details:", error)
        raise


def get_snowflake_options(config):
    """
    Build the dictionary of options Spark needs to talk to Snowflake.

    Input:
      config — dictionary from load_config()
    Output:
      A plain dict of Snowflake connection options
    """
    print("Step 2a: building Snowflake connection options ...")

    sf_options = {
        "sfURL": f"{config['SNOWFLAKE_ACCOUNT']}.snowflakecomputing.com",
        "sfUser": config["SNOWFLAKE_USER"],
        "sfPassword": config["SNOWFLAKE_PASSWORD"],
        "sfDatabase": config["SNOWFLAKE_DATABASE"],
        "sfWarehouse": config["SNOWFLAKE_WAREHOUSE"],
        "sfRole": config["SNOWFLAKE_ROLE"],
    }
    return sf_options


if __name__ == "__main__":
    # Quick self-test: create a session, then stop it
    try:
        session = create_spark_session()
        print("Spark version:", session.version)
        session.stop()
        print("Step 2a self-test OK.")
    except Exception as error:
        print("ERROR in spark_session self-test:", error)
