"""
Inventra AI — shared config helper.

What this file does:
  Loads all settings from a .env file (using python-dotenv)
  so we never hardcode passwords or API keys in our scripts.

How to use it from another script:
  from src.utils.config import load_config
  config = load_config()
  print(config["AWS_REGION"])
"""

import os
from pathlib import Path

from dotenv import load_dotenv


def load_config():
    """
    Load environment variables from the project .env file.

    Inputs:
      None (reads .env from the inventra-ai project root)

    Output:
      A plain dictionary of settings the rest of the app needs.
      Raises a clear error if .env is missing.
    """
    # Find the project root: inventra-ai/  (two folders up from this file)
    # This file lives at: inventra-ai/src/utils/config.py
    project_root = Path(__file__).resolve().parents[2]
    env_path = project_root / ".env"

    print("Step: loading config from .env ...")

    if not env_path.exists():
        # Fail loudly and simply — tell the beginner exactly what to do
        raise FileNotFoundError(
            "Could not find .env file.\n"
            "Fix: copy .env.example to .env, then edit .env with your values.\n"
            f"Expected path: {env_path}"
        )

    # Load key=value pairs from .env into the process environment
    load_dotenv(dotenv_path=env_path)

    # Build a simple dictionary. Each key is explained in a comment.
    config = {
        # --- AWS ---
        # Access key ID: identifies your AWS account (like a username)
        "AWS_ACCESS_KEY_ID": os.getenv("AWS_ACCESS_KEY_ID", ""),
        # Secret access key: the password that pairs with the access key
        "AWS_SECRET_ACCESS_KEY": os.getenv("AWS_SECRET_ACCESS_KEY", ""),
        # Region: which AWS data center to use (e.g. ap-south-1 = Mumbai)
        "AWS_REGION": os.getenv("AWS_REGION", "ap-south-1"),

        # --- S3 buckets ---
        # Raw bucket: where we upload original CSV files (Step 1)
        "S3_RAW_BUCKET": os.getenv("S3_RAW_BUCKET", ""),
        # Curated bucket: where cleaned/feature Parquet files go (Step 4+)
        "S3_CURATED_BUCKET": os.getenv("S3_CURATED_BUCKET", ""),

        # --- Snowflake ---
        # Account identifier (from Snowflake welcome email / console)
        "SNOWFLAKE_ACCOUNT": os.getenv("SNOWFLAKE_ACCOUNT", ""),
        "SNOWFLAKE_USER": os.getenv("SNOWFLAKE_USER", ""),
        "SNOWFLAKE_PASSWORD": os.getenv("SNOWFLAKE_PASSWORD", ""),
        "SNOWFLAKE_WAREHOUSE": os.getenv("SNOWFLAKE_WAREHOUSE", ""),
        "SNOWFLAKE_DATABASE": os.getenv("SNOWFLAKE_DATABASE", "INVENTRA_AI"),
        # RAW schema = one-to-one copy of CSVs; CURATED = cleaned joins
        "SNOWFLAKE_SCHEMA_RAW": os.getenv("SNOWFLAKE_SCHEMA_RAW", "RAW"),
        "SNOWFLAKE_SCHEMA_CURATED": os.getenv("SNOWFLAKE_SCHEMA_CURATED", "CURATED"),
        "SNOWFLAKE_ROLE": os.getenv("SNOWFLAKE_ROLE", ""),

        # --- SageMaker ---
        # IAM role ARN that SageMaker training jobs assume
        "SAGEMAKER_ROLE_ARN": os.getenv("SAGEMAKER_ROLE_ARN", ""),

        # --- LLM / Ollama (MobaXterm tunnel must already be running) ---
        # Local URL that forwards to the GPU server's Ollama port (default 11434)
        "OLLAMA_BASE_URL": os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        "LLAMA3_MODEL_NAME": os.getenv("LLAMA3_MODEL_NAME", "llama3"),
        "DEEPSEEK_MODEL_NAME": os.getenv("DEEPSEEK_MODEL_NAME", "deepseek-r1"),
        "LLM_FALLBACK_ENABLED": os.getenv("LLM_FALLBACK_ENABLED", "false"),
        "LLM_FALLBACK_API_KEY": os.getenv("LLM_FALLBACK_API_KEY", ""),

        # --- Local paths ---
        "RAW_DATA_DIR": os.getenv("RAW_DATA_DIR", "data/raw"),
        "PROJECT_ROOT": str(project_root),

        # --- Step 2 ETL ---
        # true = local CSV + local Parquet (good while credentials are placeholders)
        "ETL_LOCAL_MODE": os.getenv("ETL_LOCAL_MODE", "true"),
        # How many fact-table rows to keep in local tests (0 = full file)
        "ETL_SAMPLE_ROWS": os.getenv("ETL_SAMPLE_ROWS", "50000"),
        # Spark driver memory string, e.g. "4g"
        "SPARK_DRIVER_MEMORY": os.getenv("SPARK_DRIVER_MEMORY", "4g"),
        # Path to JDK 17 (required for PySpark on this machine)
        "JAVA_HOME": os.getenv("JAVA_HOME", ""),

        # --- Step 6 training / SageMaker ---
        # false = real SageMaker jobs; true = local dry-run helpers
        "TRAIN_LOCAL_MODE": os.getenv("TRAIN_LOCAL_MODE", "false"),
        "SAGEMAKER_WAIT": os.getenv("SAGEMAKER_WAIT", "true"),
        "SAGEMAKER_INSTANCE_TYPE": os.getenv("SAGEMAKER_INSTANCE_TYPE", "ml.m5.xlarge"),
        "DEEPAR_PREDICTION_LENGTH": os.getenv("DEEPAR_PREDICTION_LENGTH", "28"),
        "DEEPAR_CONTEXT_LENGTH": os.getenv("DEEPAR_CONTEXT_LENGTH", "28"),
        # Cap Prophet series count for fast beginner demos
        "PROPHET_MAX_SERIES": os.getenv("PROPHET_MAX_SERIES", "10"),
        # Step 7 HPO limits (keep small for cost control)
        "HPO_MAX_JOBS": os.getenv("HPO_MAX_JOBS", "6"),
        "HPO_MAX_PARALLEL_JOBS": os.getenv("HPO_MAX_PARALLEL_JOBS", "2"),
        # GridSearchCV time-series folds for Step 7
        "HPO_CV_SPLITS": os.getenv("HPO_CV_SPLITS", "3"),

        # --- Step 13 Agent 4 ---
        # true  = apply receipts immediately (beginner demo)
        # false = wait until inventory_arrival_date
        "AGENT4_SIMULATE_ARRIVAL": os.getenv("AGENT4_SIMULATE_ARRIVAL", "true"),
    }

    print("Step: config loaded successfully.")
    return config


if __name__ == "__main__":
    # Quick self-test: run this file directly to check .env loading
    try:
        cfg = load_config()
        print("AWS_REGION =", cfg["AWS_REGION"])
        print("S3_RAW_BUCKET =", cfg["S3_RAW_BUCKET"])
        print("RAW_DATA_DIR =", cfg["RAW_DATA_DIR"])
        print("Config self-test OK.")
    except Exception as error:
        print("ERROR while loading config:", error)
