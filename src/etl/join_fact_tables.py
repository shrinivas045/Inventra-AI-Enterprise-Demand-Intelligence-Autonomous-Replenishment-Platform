"""
Inventra AI — Step 2d: Join the three fact tables into one main fact table.

Updated feedback-loop version.

Join plan:
  1. Start from fact_sales
  2. Load normal fact_inventory
  3. Load Agent 4 inventory feedback
  4. Merge normal inventory + Agent 4 feedback
  5. Resolve duplicate inventory keys
  6. LEFT JOIN fact_inventory to sales
  7. Aggregate and LEFT JOIN purchase orders

Agent 4 feedback location:

    data/raw_feedback/fact_inventory/

Example:

    agent4_inventory_feedback_20260817.csv

Important:
    Agent 4 feedback has higher priority than historical inventory
    when the same date + store_id + product_id exists.
"""

from pathlib import Path

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F


# ============================================================
# 1. PURCHASE ORDER AGGREGATION
# ============================================================

def aggregate_purchase_orders(po_df: DataFrame) -> DataFrame:
    """
    Collapse purchase orders to one row per date + store + product.

    Output columns:
        date
        store_id
        product_id
        po_quantity
        po_order_count
    """

    print("  Aggregating purchase orders by date/store/product ...")

    grouped = (
        po_df
        .groupBy(
            "order_date",
            "store_id",
            "product_id",
        )
        .agg(
            F.sum("quantity").alias("po_quantity"),
            F.count(F.lit(1)).alias("po_order_count"),
        )
        .withColumnRenamed(
            "order_date",
            "date",
        )
    )

    return grouped


# ============================================================
# 2. LOAD AGENT 4 INVENTORY FEEDBACK
# ============================================================

def load_agent4_inventory_feedback(spark, config):
    """
    Load Agent 4 inventory feedback CSV files.

    Location:
        data/raw_feedback/fact_inventory/

    Expected columns:
        Date
        Store_ID
        Product_ID
        Opening_Stock
        Received_Stock
        Sold
        Damaged
        Closing_Stock

    Returns:
        Spark DataFrame or None if no feedback exists.
    """

    project_root = Path(config["PROJECT_ROOT"])

    feedback_dir = (
        project_root
        / "data"
        / "raw_feedback"
        / "fact_inventory"
    )

    print("Step 2d-feedback: checking Agent 4 inventory feedback ...")
    print(f"  Feedback directory: {feedback_dir}")

    # --------------------------------------------------------
    # Check directory
    # --------------------------------------------------------

    if not feedback_dir.exists():
        print("  No feedback directory found.")
        return None

    # --------------------------------------------------------
    # Find CSV files
    # --------------------------------------------------------

    feedback_files = sorted(
        feedback_dir.glob("*.csv")
    )

    if not feedback_files:
        print("  No Agent 4 feedback CSV files found.")
        return None

    print(
        f"  Found {len(feedback_files)} feedback file(s)."
    )

    for file in feedback_files:
        print(f"    - {file.name}")

    feedback_paths = [
        str(path)
        for path in feedback_files
    ]

    # --------------------------------------------------------
    # Read feedback
    # --------------------------------------------------------

    feedback = (
        spark.read
        .option("header", True)
        .option("inferSchema", True)
        .csv(feedback_paths)
    )

    # --------------------------------------------------------
    # Standardize column names
    # --------------------------------------------------------

    rename_mapping = {
        "Date": "date",
        "Store_ID": "store_id",
        "Product_ID": "product_id",
        "Opening_Stock": "opening_stock",
        "Received_Stock": "received_stock",
        "Sold": "sold",
        "Damaged": "damaged",
        "Closing_Stock": "closing_stock",
    }

    for old_name, new_name in rename_mapping.items():

        if old_name in feedback.columns:

            feedback = feedback.withColumnRenamed(
                old_name,
                new_name,
            )

    # --------------------------------------------------------
    # Validate required columns
    # --------------------------------------------------------

    required_columns = [
        "date",
        "store_id",
        "product_id",
        "opening_stock",
        "received_stock",
        "damaged",
        "closing_stock",
    ]

    missing_columns = [
        col
        for col in required_columns
        if col not in feedback.columns
    ]

    if missing_columns:
        raise ValueError(
            "Agent 4 feedback is missing columns: "
            + ", ".join(missing_columns)
        )

    # --------------------------------------------------------
    # Cast columns
    # --------------------------------------------------------

    feedback = (
        feedback
        .withColumn(
            "date",
            F.to_date("date"),
        )
        .withColumn(
            "opening_stock",
            F.col("opening_stock").cast("double"),
        )
        .withColumn(
            "received_stock",
            F.col("received_stock").cast("double"),
        )
        .withColumn(
            "damaged",
            F.col("damaged").cast("double"),
        )
        .withColumn(
            "closing_stock",
            F.col("closing_stock").cast("double"),
        )
    )

    # Agent 4's Sold is intentionally NOT used.
    #
    # units_sold comes from fact_sales.

    feedback = feedback.select(
        "date",
        "store_id",
        "product_id",
        "opening_stock",
        "received_stock",
        "damaged",
        "closing_stock",
    )

    # --------------------------------------------------------
    # Remove invalid keys
    # --------------------------------------------------------

    feedback = feedback.dropna(
        subset=[
            "date",
            "store_id",
            "product_id",
        ]
    )

    # --------------------------------------------------------
    # Give Agent 4 feedback higher priority
    # --------------------------------------------------------

    feedback = feedback.withColumn(
        "_inventory_source_priority",
        F.lit(1),
    )

    feedback_count = feedback.count()

    print(
        f"  Agent 4 feedback rows loaded: "
        f"{feedback_count}"
    )

    return feedback


# ============================================================
# 3. MERGE INVENTORY + AGENT 4 FEEDBACK
# ============================================================

def merge_inventory_with_feedback(
    inventory_df: DataFrame,
    feedback_df: DataFrame | None,
) -> DataFrame:
    """
    Merge normal inventory with Agent 4 feedback.

    Priority:

        Agent 4 feedback = 1
        Historical inventory = 0

    If the same date/store/product exists in both,
    Agent 4 feedback wins.
    """

    print(
        "Step 2d-feedback: merging inventory sources ..."
    )

    # --------------------------------------------------------
    # Historical inventory gets priority 0
    # --------------------------------------------------------

    inventory = inventory_df.withColumn(
        "_inventory_source_priority",
        F.lit(0),
    )

    # --------------------------------------------------------
    # No feedback
    # --------------------------------------------------------

    if feedback_df is None:

        print(
            "  No Agent 4 feedback to merge."
        )

        return inventory.drop(
            "_inventory_source_priority"
        )

    # --------------------------------------------------------
    # Ensure identical schema
    # --------------------------------------------------------

    inventory = inventory.select(
        "date",
        "store_id",
        "product_id",
        "opening_stock",
        "received_stock",
        "damaged",
        "closing_stock",
        "_inventory_source_priority",
    )

    feedback_df = feedback_df.select(
        "date",
        "store_id",
        "product_id",
        "opening_stock",
        "received_stock",
        "damaged",
        "closing_stock",
        "_inventory_source_priority",
    )

    # --------------------------------------------------------
    # Combine inventory sources
    # --------------------------------------------------------

    combined = inventory.unionByName(
        feedback_df,
        allowMissingColumns=True,
    )

    # --------------------------------------------------------
    # Resolve duplicates
    #
    # Same date + store + product:
    #
    # Agent 4 = priority 1
    # Historical = priority 0
    #
    # Therefore Agent 4 wins.
    # --------------------------------------------------------

    window = (
        Window
        .partitionBy(
            "date",
            "store_id",
            "product_id",
        )
        .orderBy(
            F.col(
                "_inventory_source_priority"
            ).desc()
        )
    )

    merged = (
        combined
        .withColumn(
            "_row_number",
            F.row_number().over(window),
        )
        .filter(
            F.col("_row_number") == 1
        )
        .drop(
            "_row_number",
            "_inventory_source_priority",
        )
    )

    merged_count = merged.count()

    print(
        f"  Inventory rows after feedback merge: "
        f"{merged_count}"
    )

    return merged


# ============================================================
# 4. MAIN FACT JOIN
# ============================================================

def join_fact_tables(
    cleaned_tables,
    spark=None,
    config=None,
):
    """
    Join sales + inventory + purchase orders.

    Also integrates Agent 4 inventory feedback.

    Inputs:
        cleaned_tables:
            Dictionary returned by clean_all_tables()

        spark:
            SparkSession required for Agent 4 feedback.

        config:
            Inventra AI configuration dictionary.

    Output:
        Main Spark DataFrame.
    """

    print("Step 2d: joining fact tables ...")

    # --------------------------------------------------------
    # Load cleaned tables
    # --------------------------------------------------------

    sales = cleaned_tables["fact_sales"]

    inventory = cleaned_tables["fact_inventory"]

    purchase_orders = cleaned_tables[
        "fact_purchaseorders"
    ]

    # ========================================================
    # Agent 4 feedback
    # ========================================================

    feedback = None

    if spark is not None and config is not None:

        feedback = load_agent4_inventory_feedback(
            spark,
            config,
        )

        inventory = merge_inventory_with_feedback(
            inventory,
            feedback,
        )

    else:

        print(
            "  WARNING: Spark/config not provided. "
            "Agent 4 feedback will not be loaded."
        )

    # ========================================================
    # JOIN 1: SALES LEFT JOIN INVENTORY
    # ========================================================

    print(
        "  Join 1: sales LEFT JOIN inventory "
        "on (date, store_id, product_id)"
    )

    print(
        "  Why LEFT: keep all sales rows; "
        "inventory fields become null if missing."
    )

    inv = inventory.select(
        "date",
        "store_id",
        "product_id",
        F.col(
            "opening_stock"
        ).alias("opening_stock"),
        F.col(
            "received_stock"
        ).alias("received_stock"),
        F.col(
            "damaged"
        ).alias("damaged_stock"),
        F.col(
            "closing_stock"
        ).alias("closing_stock"),
    )

    main_fact = sales.join(
        inv,
        on=[
            "date",
            "store_id",
            "product_id",
        ],
        how="left",
    )

    # ========================================================
    # JOIN 2: PURCHASE ORDERS
    # ========================================================

    print(
        "  Join 2: main_fact LEFT JOIN "
        "purchase_orders (aggregated)"
    )

    print(
        "  Why LEFT: most days have no PO; "
        "we still want those sales rows."
    )

    po_agg = aggregate_purchase_orders(
        purchase_orders
    )

    main_fact = main_fact.join(
        po_agg,
        on=[
            "date",
            "store_id",
            "product_id",
        ],
        how="left",
    )

    # ========================================================
    # FILL MISSING VALUES
    # ========================================================

    main_fact = main_fact.fillna(
        {
            "po_quantity": 0.0,
            "po_order_count": 0,
            "opening_stock": 0.0,
            "received_stock": 0.0,
            "damaged_stock": 0.0,
            "closing_stock": 0.0,
        }
    )

    # ========================================================
    # FINAL INFORMATION
    # ========================================================

    row_count = main_fact.count()

    print(
        f"Step 2d: main fact table ready — "
        f"{row_count} rows."
    )

    print(
        f"  Columns: {main_fact.columns}"
    )

    return main_fact