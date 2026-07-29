"""
Inventra AI — prepare training files and upload them to S3 for SageMaker.

What this script does:
  1. Loads the Step 5 feature table (with segment + zero_ratio_12w)
  2. Splits into train / validation by time
  3. Writes:
       - XGBoost CSV (label in FIRST column, no header — SageMaker format)
       - DeepAR JSON Lines
       - Prophet input Parquet (one file SageMaker script will read)
  4. Uploads everything to:
       s3://<S3_CURATED_BUCKET>/training/...

How to run (BEFORE launching SageMaker jobs):
  python -m src.training.prepare_and_upload_training_data
"""

import json
import sys
from pathlib import Path

import pandas as pd

from src.training.data_utils import (
    get_feature_columns,
    load_training_frame,
    time_based_split,
    training_output_dir,
)
from src.training.sagemaker_helpers import (
    get_s3_client,
    require_sagemaker_config,
    s3_uri,
    upload_file_to_s3,
)
from src.utils.config import load_config


def write_xgboost_csv(df, feature_cols, out_path):
    """
    Write SageMaker XGBoost CSV:
      first column = target (units_sold)
      remaining columns = features
      NO header row

    Input/Output: path string written
    """
    print(f"  Writing XGBoost CSV -> {out_path}")
    ordered = ["units_sold"] + feature_cols
    missing = [c for c in ordered if c not in df.columns]
    if missing:
        raise ValueError(f"Missing columns for XGBoost CSV: {missing}")

    out = df[ordered].copy()
    # XGBoost on SageMaker prefers numeric only; fill NaN with 0 for training CSV
    out = out.fillna(0)
    out.to_csv(out_path, index=False, header=False)
    return out_path


def write_deepar_jsonl(df, out_path, dynamic_cols, index_path=None):
    """
    Write DeepAR JSON Lines (one series per product-store).

    DeepAR only allows known fields (start, target, cat, dynamic_feat, ...).
    So we write product_id/store_id to a separate index JSON file, in the
    same order as the JSONL rows.
    """
    print(f"  Writing DeepAR JSONL -> {out_path}")
    series_index = []
    count = 0
    with open(out_path, "w", encoding="utf-8") as f:
        for (product_id, store_id), group in df.groupby(["product_id", "store_id"]):
            g = group.sort_values("date")
            record = {
                "start": str(pd.to_datetime(g["date"].iloc[0]).date()),
                "target": [float(x) for x in g["units_sold"].tolist()],
            }
            if dynamic_cols:
                feats = []
                for col in dynamic_cols:
                    if col in g.columns:
                        feats.append(
                            [
                                float(x) if pd.notna(x) else 0.0
                                for x in g[col].tolist()
                            ]
                        )
                if feats:
                    record["dynamic_feat"] = feats
            f.write(json.dumps(record) + "\n")
            series_index.append(
                {
                    "row": count,
                    "product_id": product_id,
                    "store_id": store_id,
                    "start": record["start"],
                    "n_targets": len(record["target"]),
                }
            )
            count += 1

    if index_path is not None:
        with open(index_path, "w", encoding="utf-8") as f:
            json.dump(series_index, f, indent=2)
        print(f"  Wrote series index -> {index_path}")

    print(f"  Wrote {count} DeepAR series")
    return out_path


def main():
    """Prepare local training artifacts and upload them to S3."""
    print("=" * 60)
    print("Inventra AI — Prepare + upload SageMaker training data")
    print("=" * 60)

    try:
        config = require_sagemaker_config(load_config())
        df = load_training_frame(config)
        train_df, val_df = time_based_split(df, val_days=28)

        feature_cols = get_feature_columns(train_df)
        if "zero_ratio_12w" not in feature_cols and "zero_ratio_12w" in train_df.columns:
            feature_cols.append("zero_ratio_12w")

        # Local staging folder
        stage_dir = Path(config["PROJECT_ROOT"]) / "data" / "curated" / "models" / "sagemaker_input"
        stage_dir.mkdir(parents=True, exist_ok=True)

        # --- XGBoost files ---
        xgb_train = stage_dir / "xgboost_train.csv"
        xgb_val = stage_dir / "xgboost_validation.csv"
        write_xgboost_csv(train_df, feature_cols, xgb_train)
        write_xgboost_csv(val_df, feature_cols, xgb_val)

        # Metadata for validation rows (so SageMaker forecasts can be joined later)
        xgb_val_meta = stage_dir / "xgboost_validation_meta.csv"
        val_df[["date", "product_id", "store_id", "units_sold"]].to_csv(
            xgb_val_meta, index=False
        )
        print(f"  Writing XGBoost validation meta -> {xgb_val_meta}")

        # Save feature column order for later inference / ensemble
        with open(stage_dir / "xgboost_feature_columns.json", "w", encoding="utf-8") as f:
            json.dump(feature_cols, f, indent=2)

        # --- DeepAR files ---
        dynamic_cols = [
            c
            for c in [
                "discount",
                "promo_discount_pct",
                "is_holiday",
                "is_festival",
                "is_promotion",
                "temperature",
                "zero_ratio_12w",
            ]
            if c in train_df.columns
        ]
        deepar_train = stage_dir / "deepar_train.jsonl"
        deepar_test = stage_dir / "deepar_test.jsonl"
        deepar_train_index = stage_dir / "deepar_train_index.json"
        deepar_test_index = stage_dir / "deepar_test_index.json"
        write_deepar_jsonl(train_df, deepar_train, dynamic_cols, index_path=deepar_train_index)
        write_deepar_jsonl(val_df, deepar_test, dynamic_cols, index_path=deepar_test_index)

        # --- Prophet input (Parquet the custom script will read) ---
        prophet_train = stage_dir / "prophet_train.parquet"
        prophet_val = stage_dir / "prophet_validation.parquet"
        keep_cols = [
            c
            for c in [
                "date",
                "product_id",
                "store_id",
                "units_sold",
                "segment",
                "is_holiday",
                "is_festival",
                "is_promotion",
            ]
            if c in train_df.columns
        ]
        train_df[keep_cols].to_parquet(prophet_train, index=False)
        val_df[keep_cols].to_parquet(prophet_val, index=False)
        print(f"  Wrote Prophet train/val Parquet files")

        # --- Upload to S3 ---
        print("Uploading training files to S3 ...")
        s3 = get_s3_client(config)
        bucket = config["S3_CURATED_BUCKET"]

        uploads = [
            (xgb_train, "training/xgboost/train/xgboost_train.csv"),
            (xgb_val, "training/xgboost/validation/xgboost_validation.csv"),
            (xgb_val_meta, "training/xgboost/meta/xgboost_validation_meta.csv"),
            (stage_dir / "xgboost_feature_columns.json", "training/xgboost/xgboost_feature_columns.json"),
            (deepar_train, "training/deepar/train/deepar_train.jsonl"),
            (deepar_test, "training/deepar/test/deepar_test.jsonl"),
            (deepar_train_index, "training/deepar/deepar_train_index.json"),
            (deepar_test_index, "training/deepar/deepar_test_index.json"),
            (prophet_train, "training/prophet/train/prophet_train.parquet"),
            (prophet_val, "training/prophet/validation/prophet_validation.parquet"),
        ]

        fail_count = 0
        for local_path, key in uploads:
            ok = upload_file_to_s3(s3, local_path, bucket, key)
            if not ok:
                fail_count += 1

        # Save a small manifest of S3 URIs for the training scripts
        manifest = {
            "bucket": bucket,
            "xgboost_train_s3": s3_uri(bucket, "training/xgboost/train/"),
            "xgboost_validation_s3": s3_uri(bucket, "training/xgboost/validation/"),
            "deepar_train_s3": s3_uri(bucket, "training/deepar/train/"),
            "deepar_test_s3": s3_uri(bucket, "training/deepar/test/"),
            "prophet_train_s3": s3_uri(bucket, "training/prophet/train/"),
            "prophet_validation_s3": s3_uri(bucket, "training/prophet/validation/"),
            "feature_columns": feature_cols,
        }
        manifest_path = stage_dir / "training_manifest.json"
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
        upload_file_to_s3(
            s3, manifest_path, bucket, "training/training_manifest.json"
        )

        print()
        print("=" * 60)
        if fail_count:
            print(f"Finished with {fail_count} upload failure(s).")
            sys.exit(1)
        print("All training inputs uploaded.")
        print(f"Manifest: {manifest_path}")
        print("Next:")
        print("  set TRAIN_LOCAL_MODE=false in .env")
        print("  python -m src.training.run_all_models_parallel")
        print("=" * 60)

    except Exception as error:
        print("ERROR preparing/uploading training data:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
