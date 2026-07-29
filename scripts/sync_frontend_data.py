"""
Inventra AI — copy latest agent/evaluation JSON into the React frontend.

Why this exists:
  The UI reads static files from frontend/public/data/.
  After you re-run Agents 1–4 (or evaluation), run this script so the UI
  shows fresh numbers without hand-copying files.

How to run (from inventra-ai/, venv active):
  python -m scripts.sync_frontend_data
"""

import shutil
import sys
from pathlib import Path

from src.utils.config import load_config


def sync_frontend_data():
    """
    Copy curated JSON outputs into frontend/public/data/.

    Output:
      Number of files copied
    """
    print("=" * 60)
    print("Inventra AI — sync frontend data")
    print("=" * 60)

    config = load_config()
    root = Path(config["PROJECT_ROOT"])
    dest_dir = root / "frontend" / "public" / "data"
    dest_dir.mkdir(parents=True, exist_ok=True)

    # source → destination filename
    mapping = [
        (
            root
            / "data/curated/agents/agent1_demand_forecast/agent1_demand_forecast.json",
            "agent1.json",
        ),
        (
            root
            / "data/curated/agents/agent2_explanation_risk/agent2_explanation_risk.json",
            "agent2.json",
        ),
        (
            root
            / "data/curated/agents/agent3_reorder_decision/agent3_reorder_decision.json",
            "agent3.json",
        ),
        (
            root
            / "data/curated/agents/agent4_inventory_update/agent4_run_summary.json",
            "agent4_summary.json",
        ),
        (
            root / "data/curated/inventory_logic/reorder_decisions.json",
            "reorder_decisions.json",
        ),
        (
            root / "data/curated/models/evaluation/evaluation_summary.json",
            "evaluation_summary.json",
        ),
    ]

    copied = 0
    missing = 0
    for src, dest_name in mapping:
        dest = dest_dir / dest_name
        if not src.exists():
            print(f"  MISSING: {src}")
            missing += 1
            continue
        shutil.copy2(src, dest)
        print(f"  Copied -> {dest_name}")
        copied += 1

    print()
    print(f"Done. Copied={copied}, missing={missing}")
    print(f"Frontend data folder: {dest_dir}")
    print("Refresh the browser if `npm run dev` is already running.")
    return copied


if __name__ == "__main__":
    try:
        sync_frontend_data()
        sys.exit(0)
    except Exception as error:
        print("ERROR:", error)
        sys.exit(1)
