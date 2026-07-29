"""
Inventra AI — Step 13: Agent 4 — Inventory Update & Feedback Agent.

What this agent does (plain English):
  1) Reads Agent 3 reorder decisions (qty, PO date, lead time)
  2) Computes inventory_arrival_date = purchase_order_date + lead_time_days
  3) When arrival is due (or simulated), builds a new inventory row:
       new_inventory = actual_stock_on_arrival_date + reorder_quantity
  4) Saves the feedback CSV locally AND uploads it to the S3 Raw Bucket
     under the same fact_inventory prefix Step 1 uses

Why this closes the loop (important):
  Today's reorder decisions become new inventory fact rows in the raw bucket.
  The next ETL / training cycle will read those rows like any other history,
  so the models learn from what the agents actually ordered. That is the
  feedback loop: decisions → raw data → features → models → new decisions.

Fact_Inventory columns we match (from your CSV header):
  Date, Store_ID, Product_ID, Opening_Stock, Received_Stock, Sold, Damaged, Closing_Stock

Beginner note about "actual stock on arrival":
  We do not have a crystal ball for future stock. We use Agent 3's
  current_inventory as the best available estimate of stock just before
  the receipt lands. Received_Stock = reorder_quantity.

Simulation flag:
  AGENT4_SIMULATE_ARRIVAL=true  → apply receipts now (good for demos)
  AGENT4_SIMULATE_ARRIVAL=false → only apply if today >= arrival_date

How to run:
  python -m src.agents.agent4_inventory_update
"""

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import boto3
import pandas as pd
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from src.utils.config import load_config


class InventoryUpdateAgent:
    """
    Agent 4: turn Agent 3 orders into inventory feedback rows (+ S3 upload).

    Inputs (via __init__):
      config — dictionary from load_config()

    Main method:
      run() — builds feedback rows, saves locally, uploads to S3 when possible
    """

    def __init__(self, config):
        """
        Store config and folder paths.

        Input:
          config — dict from load_config()
        """
        self.config = config
        self.project_root = Path(config["PROJECT_ROOT"])
        self.agent3_json = (
            self.project_root
            / "data"
            / "curated"
            / "agents"
            / "agent3_reorder_decision"
            / "agent3_reorder_decision.json"
        )
        self.out_dir = (
            self.project_root
            / "data"
            / "curated"
            / "agents"
            / "agent4_inventory_update"
        )
        # Local mirror under raw/ so beginners can see the feedback file
        self.local_raw_feedback_dir = (
            self.project_root / "data" / "raw_feedback" / "fact_inventory"
        )
        simulate = str(config.get("AGENT4_SIMULATE_ARRIVAL", "true")).lower()
        self.simulate_arrival = simulate in ("1", "true", "yes", "y")

    def load_agent3_decisions(self):
        """
        Load Agent 3 JSON list.

        Output:
          pandas DataFrame
        """
        print("Step 13a: loading Agent 3 reorder decisions ...")
        if not self.agent3_json.exists():
            raise FileNotFoundError(
                f"Missing: {self.agent3_json}\n"
                "Fix: python -m src.agents.agent3_reorder_decision"
            )
        with open(self.agent3_json, "r", encoding="utf-8") as f:
            records = json.load(f)
        df = pd.DataFrame(records)
        print(f"  Loaded {len(df)} rows from Agent 3")
        return df

    def build_feedback_rows(self, decisions_df, today=None):
        """
        Compute arrival dates and inventory update rows.

        Inputs:
          decisions_df — Agent 3 output
          today        — optional date override (defaults to real today)
        Output:
          (applied_df, pending_df, skipped_df)
        """
        print("Step 13b: calculating arrival dates and inventory updates ...")
        if today is None:
            today = date.today()
        print(f"  Today = {today.isoformat()}")
        print(f"  AGENT4_SIMULATE_ARRIVAL = {self.simulate_arrival}")

        applied = []
        pending = []
        skipped = []

        for _, row in decisions_df.iterrows():
            product_id = row.get("product_id", "")
            store_id = row.get("store_id", "")
            qty = float(row.get("reorder_quantity", 0) or 0)
            lead = float(row.get("lead_time_days", 7) or 7)
            po_raw = row.get("purchase_order_date", today.isoformat())

            try:
                po_date = datetime.strptime(str(po_raw)[:10], "%Y-%m-%d").date()
            except ValueError:
                po_date = today

            arrival = po_date + timedelta(days=int(lead))
            po_ref = f"PO-{product_id}-{store_id}-{po_date.isoformat()}"

            base = {
                "product_id": product_id,
                "store_id": store_id,
                "purchase_order_date": po_date.isoformat(),
                "lead_time_days": lead,
                "inventory_arrival_date": arrival.isoformat(),
                "reorder_quantity": round(qty, 4),
                "urgency": row.get("urgency", ""),
                "po_reference": po_ref,
                "current_inventory_before_receipt": float(
                    row.get("current_inventory", 0) or 0
                ),
            }

            if qty <= 0:
                base["status"] = "skipped_zero_qty"
                base["skip_reason"] = "reorder_quantity_is_zero"
                skipped.append(base)
                continue

            due = self.simulate_arrival or (today >= arrival)
            if not due:
                base["status"] = "pending_arrival"
                base["skip_reason"] = (
                    f"waiting_until_{arrival.isoformat()}_"
                    "(set AGENT4_SIMULATE_ARRIVAL=true to apply now)"
                )
                pending.append(base)
                continue

            # Estimate stock on arrival = last known inventory from Agent 3
            stock_before = float(row.get("current_inventory", 0) or 0)
            new_inventory = stock_before + qty

            # Row shaped like Fact_Inventory.csv (original column names)
            inventory_row = {
                "Date": arrival.isoformat() if not self.simulate_arrival else today.isoformat(),
                "Store_ID": store_id,
                "Product_ID": product_id,
                "Opening_Stock": round(stock_before, 4),
                "Received_Stock": round(qty, 4),
                "Sold": 0.0,
                "Damaged": 0.0,
                "Closing_Stock": round(new_inventory, 4),
            }

            applied_row = dict(base)
            applied_row["status"] = "applied"
            applied_row["new_inventory"] = round(new_inventory, 4)
            applied_row["inventory_fact_row"] = inventory_row
            # Flat copies for easy CSV export
            applied_row.update(
                {
                    "Date": inventory_row["Date"],
                    "Store_ID": inventory_row["Store_ID"],
                    "Product_ID": inventory_row["Product_ID"],
                    "Opening_Stock": inventory_row["Opening_Stock"],
                    "Received_Stock": inventory_row["Received_Stock"],
                    "Sold": inventory_row["Sold"],
                    "Damaged": inventory_row["Damaged"],
                    "Closing_Stock": inventory_row["Closing_Stock"],
                }
            )
            applied.append(applied_row)

        applied_df = pd.DataFrame(applied)
        pending_df = pd.DataFrame(pending)
        skipped_df = pd.DataFrame(skipped)
        print(f"  Applied: {len(applied_df)} | Pending: {len(pending_df)} | Skipped: {len(skipped_df)}")
        return applied_df, pending_df, skipped_df

    def save_local_outputs(self, applied_df, pending_df, skipped_df):
        """
        Save feedback files locally (curated + raw_feedback mirror).

        Output:
          path to the Fact_Inventory-shaped CSV (may be None if nothing applied)
        """
        print("Step 13c: saving local Agent 4 outputs ...")
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.local_raw_feedback_dir.mkdir(parents=True, exist_ok=True)

        stamp = date.today().strftime("%Y%m%d")
        summary = {
            "agent": "agent4_inventory_update",
            "simulate_arrival": self.simulate_arrival,
            "n_applied": int(len(applied_df)),
            "n_pending": int(len(pending_df)),
            "n_skipped": int(len(skipped_df)),
            "note": (
                "Closes the loop: agent decisions are written back as raw "
                "inventory facts for the next training cycle."
            ),
        }
        with open(self.out_dir / "agent4_run_summary.json", "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

        if len(pending_df) > 0:
            pending_path = self.out_dir / "agent4_pending_arrivals.csv"
            pending_df.to_csv(pending_path, index=False)
            print(f"  Saved pending: {pending_path}")

        if len(skipped_df) > 0:
            skipped_path = self.out_dir / "agent4_skipped.csv"
            skipped_df.to_csv(skipped_path, index=False)
            print(f"  Saved skipped: {skipped_path}")

        if len(applied_df) == 0:
            print("  No applied inventory rows to write.")
            return None

        # Full audit CSV (extra columns OK for humans / Agent debugging)
        audit_path = self.out_dir / "agent4_inventory_update.csv"
        applied_df.to_csv(audit_path, index=False)
        print(f"  Saved audit CSV: {audit_path}")

        with open(self.out_dir / "agent4_inventory_update.json", "w", encoding="utf-8") as f:
            json.dump(applied_df.to_dict(orient="records"), f, indent=2)

        # Fact_Inventory-shaped file for the raw feedback loop
        fact_cols = [
            "Date",
            "Store_ID",
            "Product_ID",
            "Opening_Stock",
            "Received_Stock",
            "Sold",
            "Damaged",
            "Closing_Stock",
        ]
        fact_df = applied_df[fact_cols].copy()
        fact_name = f"agent4_inventory_feedback_{stamp}.csv"
        local_fact_path = self.local_raw_feedback_dir / fact_name
        fact_df.to_csv(local_fact_path, index=False)
        print(f"  Saved raw-shaped feedback CSV: {local_fact_path}")
        return local_fact_path

    def upload_feedback_to_s3(self, local_fact_path):
        """
        Upload the Fact_Inventory-shaped feedback CSV to the S3 Raw Bucket.

        Path style matches Step 1:
          s3://<S3_RAW_BUCKET>/raw/fact_inventory/<filename>

        Input:
          local_fact_path — Path to the local CSV (or None)
        Output:
          S3 URI string, or None if upload was skipped/failed
        """
        print("Step 13d: uploading feedback CSV to S3 Raw Bucket ...")
        if local_fact_path is None:
            print("  SKIP upload (no applied rows).")
            return None

        access_key = self.config.get("AWS_ACCESS_KEY_ID", "")
        if access_key in ("", "demo_access_key"):
            print("  SKIP S3 upload (placeholder AWS credentials in .env).")
            print(f"  Local file is ready: {local_fact_path}")
            return None

        bucket = self.config.get("S3_RAW_BUCKET", "")
        if not bucket:
            print("  SKIP S3 upload (S3_RAW_BUCKET is empty).")
            return None

        key = f"raw/fact_inventory/{local_fact_path.name}"
        try:
            client = boto3.client(
                "s3",
                aws_access_key_id=self.config["AWS_ACCESS_KEY_ID"],
                aws_secret_access_key=self.config["AWS_SECRET_ACCESS_KEY"],
                region_name=self.config["AWS_REGION"],
            )
            client.upload_file(str(local_fact_path), bucket, key)
            uri = f"s3://{bucket}/{key}"
            print(f"  Uploaded: {uri}")
            return uri
        except (BotoCoreError, ClientError, NoCredentialsError) as error:
            print(f"  ERROR uploading to S3: {error}")
            print("  Local file was still saved — fix credentials and re-run.")
            return None

    def run(self):
        """
        Full Agent 4 pipeline.

        Output:
          applied DataFrame (may be empty)
        """
        print("=" * 60)
        print("Inventra AI - Step 13: Agent 4 Inventory Update")
        print("=" * 60)

        decisions = self.load_agent3_decisions()
        applied_df, pending_df, skipped_df = self.build_feedback_rows(decisions)
        local_fact_path = self.save_local_outputs(applied_df, pending_df, skipped_df)
        s3_uri = self.upload_feedback_to_s3(local_fact_path)

        if len(applied_df) > 0:
            print("\nPreview applied inventory rows:")
            preview_cols = [
                "Date",
                "Store_ID",
                "Product_ID",
                "Opening_Stock",
                "Received_Stock",
                "Closing_Stock",
                "po_reference",
            ]
            print(applied_df[preview_cols].head(10).to_string(index=False))

        print("\nStep 13 complete.")
        if s3_uri:
            print(f"Feedback landed in raw bucket: {s3_uri}")
        elif local_fact_path:
            print(f"Feedback saved locally: {local_fact_path}")
        else:
            print(
                "No inventory rows applied. "
                "Check pending/skipped CSVs under data/curated/agents/agent4_inventory_update/"
            )
        return applied_df


def main():
    """
    Script entry point.

    Output:
      Exit code 0 on success, 1 on failure
    """
    try:
        config = load_config()
        agent = InventoryUpdateAgent(config)
        agent.run()
        return 0
    except Exception as error:
        print("ERROR in Agent 4:", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
