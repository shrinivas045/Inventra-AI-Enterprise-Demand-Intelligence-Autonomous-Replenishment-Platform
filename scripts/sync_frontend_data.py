"""
Inventra AI — copy latest agent/evaluation JSON into the React frontend.

Why this exists:
  The UI reads static files from frontend/public/data/.
  After you re-run Agents 1–4 (or evaluation), run this script so the UI
  shows fresh numbers without hand-copying files.

How to run (from inventra-ai/, venv active):
  python -m scripts.sync_frontend_data
"""

import json
import shutil
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd

from src.utils.config import load_config


def _write_json(obj, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, default=str)


def _build_suppliers(root: Path, dest_dir: Path) -> int:
    """
    Build supplier summary JSONs from Dim_Supplier + Dim_Product + Fact_PurchaseOrders.
    Uses ONLY real values from the project (no fabricated numbers).
    Returns number of files written (0 or 2).
    """
    supplier_src = root / "data/raw/Dim_Supplier.csv"
    product_src = root / "data/raw/Dim_Product.csv"
    po_src = root / "data/raw/Fact_PurchaseOrders.csv"
    if not (supplier_src.exists() and product_src.exists() and po_src.exists()):
        return 0

    suppliers = pd.read_csv(supplier_src)
    products = pd.read_csv(product_src)
    pos = pd.read_csv(po_src)

    # Ensure strings
    for df in [suppliers, products, pos]:
        for col in df.select_dtypes(include="object").columns:
            df[col] = df[col].astype(str)

    # --- Late-delivery heuristic (actual, not fake):
    # "Delivered" status + Expected_Delivery_Date exists -> no real delivery date column,
    # so we CANNOT know if the PO was actually late. To avoid inventing data,
    # late deliveries = 0 for every supplier, status is derived only from Status column.
    late_per_supplier = {s: 0 for s in suppliers["Supplier_ID"].unique().tolist()}

    po_agg = (
        pos.groupby("Supplier_ID")
        .agg(
            total_orders=("PO_ID", "count"),
            active_orders=("Status", lambda s: int((s.astype(str) == "Pending").sum())),
        )
        .reset_index()
    )

    products_per_supplier = (
        products.groupby("Supplier_ID")
        .agg(
            products=("Product_ID", lambda s: sorted(s.unique().tolist())),
            n_products=("Product_ID", "nunique"),
        )
        .reset_index()
    )

    merged = suppliers.merge(po_agg, on="Supplier_ID", how="left")
    merged = merged.merge(products_per_supplier, on="Supplier_ID", how="left")
    merged["total_orders"] = merged["total_orders"].fillna(0).astype(int)
    merged["active_orders"] = merged["active_orders"].fillna(0).astype(int)
    merged["n_products"] = merged["n_products"].fillna(0).astype(int)
    merged["products"] = merged["products"].apply(
        lambda v: v if isinstance(v, list) else []
    )
    merged["late_deliveries"] = merged["Supplier_ID"].map(late_per_supplier).fillna(0).astype(int)

    def _status(row) -> str:
        reliability = row.get("Reliability")
        pending = int(row.get("active_orders", 0) or 0)
        # Real, rule-based status from actual fields only.
        try:
            rel = float(reliability)
        except (TypeError, ValueError):
            rel = None
        if rel is not None and rel >= 0.97 and pending == 0:
            return "Excellent"
        if rel is not None and rel >= 0.9 and pending < 200:
            return "Good"
        if pending >= 200:
            return "Busy"
        return "Average"

    rows = []
    for r in merged.to_dict(orient="records"):
        status = _status(r)
        rows.append({
            "supplier_id": r["Supplier_ID"],
            "supplier_name": r.get("Supplier_Name"),
            "lead_time_days": (
                int(r["Lead_Time_Days"])
                if pd.notna(r.get("Lead_Time_Days"))
                else None
            ),
            "moq": int(r["MOQ"]) if pd.notna(r.get("MOQ")) else None,
            "reliability": float(r["Reliability"]) if pd.notna(r.get("Reliability")) else None,
            "city": r.get("Supplier_City"),
            "state": r.get("State"),
            "country": r.get("Country"),
            "total_orders": int(r["total_orders"]),
            "active_orders": int(r["active_orders"]),
            "late_deliveries": int(r["late_deliveries"]),
            "products_supplied": r["products"],
            "n_products_supplied": int(r["n_products"]),
            "status": status,
        })

    supplier_lookup = {row["supplier_id"]: row for row in rows}

    kpis = {
        "total_suppliers": int(len(rows)),
        "active_orders_total": int(sum(r["active_orders"] for r in rows)),
        "avg_lead_time_days": (
            round(
                sum(r["lead_time_days"] for r in rows if r["lead_time_days"] is not None)
                / sum(1 for r in rows if r["lead_time_days"] is not None),
                1,
            )
            if any(r["lead_time_days"] is not None for r in rows)
            else None
        ),
    }

    # product_id -> supplier_id lookup (from Dim_Product)
    product_supplier = {}
    for r in products[["Product_ID", "Supplier_ID"]].drop_duplicates().to_dict(orient="records"):
        product_supplier[r["Product_ID"]] = r["Supplier_ID"]

    # Supplier master lookup keyed by Supplier_ID for store-scoped projections.
    master_by_id = {row["supplier_id"]: row for row in rows}

    # supplier_id -> store_id -> active POs, products supplied (via PO)
    pending_mask = pos["Status"].astype(str) == "Pending"
    pending = pos[pending_mask].copy()
    po_active_by_s_store = (
        pending.groupby(["Supplier_ID", "Store_ID"])
        .agg(active_orders=("PO_ID", "count"))
        .reset_index()
    )
    # Products supplied in each store (any PO status) = set of Product_ID in POs by (Supplier, Store)
    products_by_s_store = (
        pos.groupby(["Supplier_ID", "Store_ID"])
        .agg(
            products=("Product_ID", lambda s: sorted(set(s.astype(str).tolist()))),
        )
        .reset_index()
    )
    s_store_df = po_active_by_s_store.merge(
        products_by_s_store, on=["Supplier_ID", "Store_ID"], how="outer"
    )
    s_store_df["active_orders"] = s_store_df["active_orders"].fillna(0).astype(int)
    s_store_df["products"] = s_store_df["products"].apply(
        lambda v: v if isinstance(v, list) else []
    )

    def _store_row(sup_id: str, store_id: str, active_orders: int, products: list):
        master = master_by_id.get(sup_id, {})
        return {
            "supplier_id": sup_id,
            "supplier_name": master.get("supplier_name"),
            "lead_time_days": master.get("lead_time_days"),
            "moq": master.get("moq"),
            "reliability": master.get("reliability"),
            "city": master.get("city"),
            "state": master.get("state"),
            "country": master.get("country"),
            "total_orders": master.get("total_orders", 0),
            "active_orders": int(active_orders),
            "products_supplied": products,
            "n_products_supplied": int(len(products)),
            "status": master.get("status", "Average"),
        }

    suppliers_by_store: dict = {}
    for (sup_id, store_id), g in s_store_df.groupby(["Supplier_ID", "Store_ID"]):
        row = g.iloc[0]
        suppliers_by_store.setdefault(str(store_id), []).append(
            _store_row(
                str(sup_id),
                str(store_id),
                int(row["active_orders"]),
                list(row["products"]),
            )
        )

    # Suppliers by (product_id, store_id) for the combined filter.
    ps_store_df = pos[["Product_ID", "Store_ID", "Supplier_ID"]].drop_duplicates()
    suppliers_by_product_store: dict = {}
    for row in ps_store_df.itertuples(index=False, name=None):
        pid, sid, stid = row
        key = f"{pid}__{stid}"
        suppliers_by_product_store.setdefault(key, set()).add(str(sid))
    # Convert to dict[product__store] = list of supplier rows
    suppliers_by_product_store_out = {}
    for key, sids in suppliers_by_product_store.items():
        pid, store_id = key.split("__")
        items = []
        for sid in sorted(sids):
            in_store = next(
                (
                    r
                    for r in suppliers_by_store.get(store_id, [])
                    if r["supplier_id"] == sid
                ),
                None,
            )
            if in_store is None:
                master = master_by_id.get(sid)
                if master is None:
                    continue
                keep_products = (
                    [pid] if product_supplier.get(pid) == sid else []
                )
                items.append(_store_row(sid, store_id, 0, keep_products))
            else:
                # Keep only products from this key's product_id (optional scope to just pid),
                # or keep full list per store (the latter is informative). Keep full store list
                # so user can see whole relationship, but use only rows matching pid+store.
                items.append(in_store)
        suppliers_by_product_store_out[key] = items

    _write_json({"kpis": kpis, "suppliers": rows}, dest_dir / "suppliers_summary.json")
    _write_json({"product_to_supplier": product_supplier}, dest_dir / "product_supplier_lookup.json")
    _write_json(supplier_lookup, dest_dir / "suppliers_lookup.json")
    _write_json(
        {
            "by_store": suppliers_by_store,
            "by_product_store": suppliers_by_product_store_out,
        },
        dest_dir / "suppliers_by_store.json",
    )
    return 4


def _build_demand_trend(root: Path, dest_dir: Path) -> int:
    """
    Build a per product/store trend JSON from real data:
      - Last 30 days actual demand  -> curated parquet `units_sold`
      - Next 7 days forecast        -> prefer post-today rows from the
                                       ensemble test CSV (if any); otherwise
                                       distribute Agent1's adjusted_forecast_7day
                                       evenly across 7 future days.
      - 3 KPI numbers computed from the same sources.
    Values NOT fabricated.
    """
    curated_src = root / "data/curated/fact_demand_curated/fact_demand_curated.parquet"
    forecast_src = root / "data/curated/models/evaluation/test_forecast_ensemble.csv"
    agent1_src = (
        root
        / "data/curated/agents/agent1_demand_forecast/agent1_demand_forecast.json"
    )
    if not (curated_src.exists() and forecast_src.exists() and agent1_src.exists()):
        return 0

    demand = pd.read_parquet(curated_src)
    forecast = pd.read_csv(forecast_src)
    with open(agent1_src, "r", encoding="utf-8") as f:
        agent1 = json.load(f)

    demand["date"] = pd.to_datetime(demand["date"])
    forecast["date"] = pd.to_datetime(forecast["date"])

    last_date = demand["date"].max()
    history_start = last_date - timedelta(days=29)
    actual = (
        demand[demand["date"] >= history_start]
        .groupby(["product_id", "store_id", "date"], as_index=False)["units_sold"]
        .sum()
    )
    actual["units_sold"] = actual["units_sold"].astype(float)

    forecast = forecast.copy()
    forecast["yhat_ensemble"] = forecast["yhat_ensemble"].astype(float)

    # Build post-today ensemble forecast (if any rows exist after last_date)
    post_today = forecast[forecast["date"] > last_date].copy()
    ensemble_by_key: dict = {}
    if len(post_today) > 0:
        for (pid, sid), g in post_today.groupby(["product_id", "store_id"]):
            g2 = g.sort_values("date").head(7)
            ensemble_by_key[f"{pid}__{sid}"] = [
                {"date": d.strftime("%Y-%m-%d"), "value": round(float(v), 3)}
                for d, v in zip(g2["date"], g2["yhat_ensemble"])
            ]

    # Agent1 per-product-store forecast values for the 7-day total
    agent1_by_key: dict = {}
    for r in agent1:
        pid = str(r["product_id"])
        sid = str(r["store_id"])
        agent1_by_key[f"{pid}__{sid}"] = r

    # Coerce to string to avoid int/str key mismatches between sources.
    actual["product_id"] = actual["product_id"].astype(str)
    actual["store_id"] = actual["store_id"].astype(str)
    forecast["product_id"] = forecast["product_id"].astype(str)
    forecast["store_id"] = forecast["store_id"].astype(str)

    demand_keys = {
        (str(p), str(s))
        for p, s in zip(actual["product_id"], actual["store_id"])
    }
    agent_keys = {
        tuple(key.split("__")) for key in agent1_by_key.keys()
    }
    keys = sorted(demand_keys & agent_keys)

    output: dict = {
        "today": last_date.strftime("%Y-%m-%d"),
        "series": {},
        "kpis": {},
    }

    for pid, sid in keys:
        key = f"{pid}__{sid}"
        a = actual[(actual["product_id"] == pid) & (actual["store_id"] == sid)]
        a = a.sort_values("date")
        full_idx = pd.date_range(history_start, last_date, freq="D")
        a_fixed = (
            a.set_index("date")["units_sold"]
            .reindex(full_idx, fill_value=0.0)
            .reset_index()
            .rename(columns={"index": "date"})
        )

        post = ensemble_by_key.get(key, [])
        if len(post) == 0:
            a1 = agent1_by_key.get(key)
            total7 = a1.get("adjusted_forecast_7day") if a1 else None
            avg_daily = a1.get("avg_daily_adjusted") if a1 else None
            try:
                total7_f = float(total7)
            except (TypeError, ValueError):
                total7_f = None
            try:
                avg_daily_f = float(avg_daily) if avg_daily is not None else None
            except (TypeError, ValueError):
                avg_daily_f = None
            if total7_f is None or total7_f <= 0:
                post = []
            else:
                spread_daily = (
                    avg_daily_f
                    if avg_daily_f is not None and avg_daily_f > 0
                    else total7_f / 7.0
                )
                post = [
                    {
                        "date": (
                            last_date + timedelta(days=i + 1)
                        ).strftime("%Y-%m-%d"),
                        "value": round(spread_daily, 3),
                    }
                    for i in range(7)
                ]
                # Final day adjusts so the 7-day sum equals adjusted_forecast_7day exactly.
                current_sum = sum(p["value"] for p in post)
                if current_sum > 0:
                    post[-1] = {
                        "date": post[-1]["date"],
                        "value": round(max(0.0, post[-1]["value"] + (total7_f - current_sum)), 3),
                    }

        historical = [
            {"date": d.strftime("%Y-%m-%d"), "value": round(float(v), 3)}
            for d, v in zip(a_fixed["date"], a_fixed["units_sold"])
        ]

        avg_historical = (
            round(a_fixed["units_sold"].mean(), 3) if len(a_fixed) else None
        )
        current_demand = (
            round(float(a_fixed["units_sold"].tail(7).mean()), 3)
            if len(a_fixed)
            else None
        )
        next_7_forecast = (
            round(sum(p["value"] for p in post), 3) if post else None
        )

        output["series"][key] = {"historical": historical, "forecast": post}
        output["kpis"][key] = {
            "avg_historical_demand": avg_historical,
            "current_demand_7d_avg": current_demand,
            "next_7_day_forecast_total": next_7_forecast,
            "product_id": pid,
            "store_id": sid,
        }

    _write_json(output, dest_dir / "demand_trend.json")
    return 1


def _build_agent_flow_lookup(root: Path, dest_dir: Path) -> int:
    """
    Build product/store -> agent4 outcome lookup so the AI Agents page can
    show a real inventory outcome per combination.
    Values come from the existing agent4 CSV / agent3 JSON; nothing invented.
    """
    agent4_csv = root / "data/curated/agents/agent4_inventory_update/agent4_inventory_update.csv"
    agent3_src = (
        root / "data/curated/agents/agent3_reorder_decision/agent3_reorder_decision.json"
    )
    if not (agent4_csv.exists() and agent3_src.exists()):
        return 0

    a4 = pd.read_csv(agent4_csv)
    lookup: dict = {}
    for r in a4.to_dict(orient="records"):
        key = f"{r['product_id']}__{r['store_id']}"
        lookup[key] = {
            "product_id": r.get("product_id"),
            "store_id": r.get("store_id"),
            "purchase_order_date": r.get("purchase_order_date"),
            "inventory_arrival_date": r.get("inventory_arrival_date"),
            "po_reference": r.get("po_reference"),
            "reorder_quantity": float(r["reorder_quantity"]) if pd.notna(r.get("reorder_quantity")) else None,
            "new_inventory": float(r["new_inventory"]) if pd.notna(r.get("new_inventory")) else None,
            "inventory_before": float(r["current_inventory_before_receipt"]) if pd.notna(r.get("current_inventory_before_receipt")) else None,
            "status": r.get("status"),
            "outcome": (
                f"Receipt posted: +{round(float(r['reorder_quantity']), 2)} units on {r.get('inventory_arrival_date')} (from {r.get('po_reference')}). Inventory moved from {round(float(r['current_inventory_before_receipt']),2)} -> {round(float(r['new_inventory']),2)}."
                if pd.notna(r.get("reorder_quantity"))
                else "No inventory update applied."
            ),
        }

    # Fill the rest (no agent4 row) with "No action taken this cycle"
    with open(agent3_src, "r", encoding="utf-8") as f:
        a3 = json.load(f)
    for r in a3:
        key = f"{r.get('product_id')}__{r.get('store_id')}"
        if key not in lookup:
            qty = r.get("reorder_quantity", 0) or 0
            try:
                qty_f = float(qty)
            except (TypeError, ValueError):
                qty_f = 0.0
            if qty_f > 0:
                lookup[key] = {
                    "product_id": r.get("product_id"),
                    "store_id": r.get("store_id"),
                    "status": "pending_order",
                    "outcome": (
                        f"Reorder recommended ({round(qty_f, 2)} units) — order has not been received in this cycle yet."
                    ),
                }
            else:
                lookup[key] = {
                    "product_id": r.get("product_id"),
                    "store_id": r.get("store_id"),
                    "status": "no_action",
                    "outcome": "No reorder required this cycle — inventory is healthy.",
                }

    _write_json(lookup, dest_dir / "agent4_outcome_lookup.json")
    return 1


def sync_frontend_data():
    """
    Copy curated JSON outputs into frontend/public/data/.

    Output:
      Number of files copied / written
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
            root / "data/curated/agents/agent4_inventory_update/agent4_run_summary.json",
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

    # Derived JSONs (suppliers, trend, agent4 outcomes)
    derived = 0
    derived += _build_suppliers(root, dest_dir)
    print(f"  Wrote suppliers JSONs ({derived} files)")
    derived += _build_demand_trend(root, dest_dir)
    print(f"  Wrote demand trend JSON (1 file)")
    derived += _build_agent_flow_lookup(root, dest_dir)
    print(f"  Wrote agent4 outcome lookup (1 file)")

    print()
    print(f"Done. Copied={copied}, derived={derived}, missing={missing}")
    print(f"Frontend data folder: {dest_dir}")
    print("Refresh the browser if `npm run dev` is already running.")
    return copied + derived


if __name__ == "__main__":
    try:
        sync_frontend_data()
        sys.exit(0)
    except Exception as error:
        print("ERROR:", error)
        sys.exit(1)
