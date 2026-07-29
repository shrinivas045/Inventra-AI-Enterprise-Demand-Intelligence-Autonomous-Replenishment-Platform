"""
Inventra AI — Step 2d: Join the three fact tables into one main fact table.

Join plan (beginner explanation):
  1. Start from fact_sales  (one row per date + store + product with units_sold)
  2. LEFT JOIN fact_inventory
       on date, store_id, product_id
       Why LEFT? We want every sales day even if inventory is missing that day.
  3. LEFT JOIN aggregated purchase orders
       on date = order_date, store_id, product_id
       Why aggregate first? Many POs can exist for the same day/store/product.
       Why LEFT? Most days have no purchase order — that is normal, not an error.

How to use:
  from src.etl.join_fact_tables import join_fact_tables
  main_fact = join_fact_tables(cleaned_tables)
"""

from pyspark.sql import DataFrame
from pyspark.sql import functions as F


def aggregate_purchase_orders(po_df):
    """
    Collapse purchase orders to one row per order_date + store + product.

    Input:
      po_df — cleaned fact_purchaseorders DataFrame
    Output:
      DataFrame with:
        date, store_id, product_id,
        po_quantity (sum of quantity),
        po_order_count (how many POs that day)
    """
    print("  Aggregating purchase orders by date/store/product ...")

    grouped = (
        po_df.groupBy("order_date", "store_id", "product_id")
        .agg(
            F.sum("quantity").alias("po_quantity"),
            F.count(F.lit(1)).alias("po_order_count"),
        )
        .withColumnRenamed("order_date", "date")
    )
    return grouped


def join_fact_tables(cleaned_tables):
    """
    Join sales + inventory + purchase orders into one main fact table.

    Input:
      cleaned_tables — dict from clean_all_tables()
    Output:
      One Spark DataFrame: main fact table
    """
    print("Step 2d: joining fact tables ...")

    sales = cleaned_tables["fact_sales"]
    inventory = cleaned_tables["fact_inventory"]
    purchase_orders = cleaned_tables["fact_purchaseorders"]

    # --- Join 1: sales LEFT JOIN inventory ---
    print("  Join 1: sales LEFT JOIN inventory on (date, store_id, product_id)")
    print("  Why LEFT: keep all sales rows; inventory fields become null if missing.")

    # Rename inventory columns that might clash (none expected after cleaning,
    # but we alias clearly anyway)
    inv = inventory.select(
        "date",
        "store_id",
        "product_id",
        F.col("opening_stock").alias("opening_stock"),
        F.col("received_stock").alias("received_stock"),
        F.col("damaged").alias("damaged_stock"),
        F.col("closing_stock").alias("closing_stock"),
    )

    main_fact = sales.join(
        inv,
        on=["date", "store_id", "product_id"],
        how="left",
    )

    # --- Join 2: main_fact LEFT JOIN aggregated POs ---
    print("  Join 2: main_fact LEFT JOIN purchase_orders (aggregated)")
    print("  Why LEFT: most days have no PO; we still want those sales rows.")

    po_agg = aggregate_purchase_orders(purchase_orders)
    main_fact = main_fact.join(
        po_agg,
        on=["date", "store_id", "product_id"],
        how="left",
    )

    # Fill PO nulls with 0 (no order that day)
    main_fact = main_fact.fillna({"po_quantity": 0.0, "po_order_count": 0})

    # Fill inventory nulls with 0 when inventory row was missing
    main_fact = main_fact.fillna(
        {
            "opening_stock": 0.0,
            "received_stock": 0.0,
            "damaged_stock": 0.0,
            "closing_stock": 0.0,
        }
    )

    row_count = main_fact.count()
    print(f"Step 2d: main fact table ready — {row_count} rows.")
    print(f"  Columns: {main_fact.columns}")
    return main_fact
