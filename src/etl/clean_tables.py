"""
Inventra AI — Step 2c: Clean each raw table with simple PySpark rules.

What this script does for every table:
  1. Rename columns to lowercase_with_underscores
  2. Drop duplicate rows
  3. Handle nulls with a simple, explained strategy
  4. Drop columns that are not useful for demand prediction
  5. Cast key columns to the right types (dates, numbers)

How to use:
  from src.etl.clean_tables import clean_all_tables
  cleaned = clean_all_tables(raw_tables)
"""

from pyspark.sql import DataFrame
from pyspark.sql import functions as F


def standardize_column_names(df):
    """
    Make every column name lowercase with underscores.

    Example: Store_ID -> store_id, Units_Sold -> units_sold

    Input:  Spark DataFrame
    Output: Spark DataFrame with renamed columns
    """
    new_columns = []
    for col_name in df.columns:
        # Replace spaces with underscores, then lowercase
        clean_name = col_name.strip().replace(" ", "_").lower()
        new_columns.append(clean_name)

    # zip pairs old names with new names: ("Store_ID", "store_id"), ...
    for old_name, new_name in zip(df.columns, new_columns):
        if old_name != new_name:
            df = df.withColumnRenamed(old_name, new_name)
    return df


def drop_duplicates_simple(df):
    """
    Remove exact duplicate rows.

    Input:  Spark DataFrame
    Output: Spark DataFrame with duplicates removed
    """
    before = df.count()
    df = df.dropDuplicates()
    after = df.count()
    print(f"    Dropped {before - after} duplicate row(s).")
    return df


def clean_fact_sales(df):
    """
    Clean the sales fact table.

    Columns we DROP and why:
      - inventory_level : already exists properly in fact_inventory (closing_stock)
      - units_ordered   : unclear / overlaps with purchase-order quantity; we use PO table
      - promotion       : free-text / empty flag; real promo % comes from promotion table
      - holiday         : free-text name; we rebuild is_holiday / is_festival from holiday table
      - weather         : free-text; we rebuild from weather table via store city + date
      - temperature, humidity, rainfall : same reason — come from weather table

    Columns we KEEP (useful for demand prediction):
      date, store_id, product_id, units_sold, price, discount,
      competitor_price, revenue
    """
    print("  Cleaning fact_sales ...")
    df = standardize_column_names(df)

    drop_cols = [
        "inventory_level",
        "units_ordered",
        "promotion",
        "holiday",
        "weather",
        "temperature",
        "humidity",
        "rainfall",
    ]
    existing_drop = [c for c in drop_cols if c in df.columns]
    df = df.drop(*existing_drop)
    print(f"    Dropped columns: {existing_drop}")

    # Key columns cannot be null — if missing, the row is useless for forecasting
    df = df.dropna(subset=["date", "store_id", "product_id"])

    # Numeric nulls: fill with 0 (simplest safe default for sales/price fields)
    for col_name in ["units_sold", "price", "discount", "competitor_price", "revenue"]:
        if col_name in df.columns:
            df = df.withColumn(col_name, F.col(col_name).cast("double"))
            df = df.fillna({col_name: 0.0})

    df = df.withColumn("date", F.to_date(F.col("date")))
    df = drop_duplicates_simple(df)
    print("  fact_sales cleaned.")
    return df


def clean_fact_inventory(df):
    """
    Clean the inventory fact table.

    Columns we DROP and why:
      - sold : duplicates units_sold from fact_sales (same business meaning)

    Columns we KEEP:
      date, store_id, product_id, opening_stock, received_stock,
      damaged, closing_stock
    """
    print("  Cleaning fact_inventory ...")
    df = standardize_column_names(df)

    if "sold" in df.columns:
        df = df.drop("sold")
        print("    Dropped columns: ['sold']")

    df = df.dropna(subset=["date", "store_id", "product_id"])

    for col_name in ["opening_stock", "received_stock", "damaged", "closing_stock"]:
        if col_name in df.columns:
            df = df.withColumn(col_name, F.col(col_name).cast("double"))
            df = df.fillna({col_name: 0.0})

    df = df.withColumn("date", F.to_date(F.col("date")))
    df = drop_duplicates_simple(df)
    print("  fact_inventory cleaned.")
    return df


def clean_fact_purchaseorders(df):
    """
    Clean the purchase-orders fact table.

    Columns we DROP and why:
      - po_id : internal system ID; not useful for predicting demand itself
                (we still aggregate quantities by date/store/product)

    Columns we KEEP:
      supplier_id, store_id, product_id, order_date,
      expected_delivery_date, quantity, status
    """
    print("  Cleaning fact_purchaseorders ...")
    df = standardize_column_names(df)

    if "po_id" in df.columns:
        df = df.drop("po_id")
        print("    Dropped columns: ['po_id']")

    df = df.dropna(subset=["store_id", "product_id", "order_date"])

    if "quantity" in df.columns:
        df = df.withColumn("quantity", F.col("quantity").cast("double"))
        df = df.fillna({"quantity": 0.0})

    df = df.withColumn("order_date", F.to_date(F.col("order_date")))
    if "expected_delivery_date" in df.columns:
        df = df.withColumn(
            "expected_delivery_date",
            F.to_date(F.col("expected_delivery_date")),
        )

    df = drop_duplicates_simple(df)
    print("  fact_purchaseorders cleaned.")
    return df


def clean_dim_product(df):
    """
    Clean the product dimension.

    Columns we DROP and why:
      - product_name, base_product_name : long free-text labels; category/brand are enough
      - weight, volume                  : physical attributes; not used for demand forecast here

    Columns we KEEP:
      product_id, category, sub_category, brand, unit_cost, selling_price,
      safety_stock, reorder_point, shelf_life, supplier_id
    """
    print("  Cleaning dim_product ...")
    df = standardize_column_names(df)

    drop_cols = ["product_name", "base_product_name", "weight", "volume"]
    existing_drop = [c for c in drop_cols if c in df.columns]
    df = df.drop(*existing_drop)
    print(f"    Dropped columns: {existing_drop}")

    df = df.dropna(subset=["product_id"])

    for col_name in ["unit_cost", "selling_price", "safety_stock", "reorder_point", "shelf_life"]:
        if col_name in df.columns:
            df = df.withColumn(col_name, F.col(col_name).cast("double"))

    df = drop_duplicates_simple(df)
    print("  dim_product cleaned.")
    return df


def clean_dim_store(df):
    """
    Clean the store dimension.

    Columns we DROP and why:
      - store_name : display label only; city/region/size are enough for modeling

    Columns we KEEP:
      store_id, city, state, region, store_size, warehouse_id
    """
    print("  Cleaning dim_store ...")
    df = standardize_column_names(df)

    if "store_name" in df.columns:
        df = df.drop("store_name")
        print("    Dropped columns: ['store_name']")

    df = df.dropna(subset=["store_id"])
    df = drop_duplicates_simple(df)
    print("  dim_store cleaned.")
    return df


def clean_dim_supplier(df):
    """
    Clean the supplier dimension.

    Columns we DROP and why:
      - email, phone           : contact info; not useful for demand prediction
      - supplier_name          : display label
      - supplier_city, state, country : geography of supplier; weak demand signal vs lead time

    Columns we KEEP:
      supplier_id, lead_time_days, moq, reliability
    """
    print("  Cleaning dim_supplier ...")
    df = standardize_column_names(df)

    drop_cols = [
        "supplier_name",
        "email",
        "phone",
        "supplier_city",
        "state",
        "country",
    ]
    existing_drop = [c for c in drop_cols if c in df.columns]
    df = df.drop(*existing_drop)
    print(f"    Dropped columns: {existing_drop}")

    df = df.dropna(subset=["supplier_id"])

    for col_name in ["lead_time_days", "moq", "reliability"]:
        if col_name in df.columns:
            df = df.withColumn(col_name, F.col(col_name).cast("double"))

    # If lead time is missing, fill with a simple default of 7 days
    if "lead_time_days" in df.columns:
        df = df.fillna({"lead_time_days": 7.0})

    df = drop_duplicates_simple(df)
    print("  dim_supplier cleaned.")
    return df


def clean_dim_warehouse(df):
    """
    Clean the warehouse dimension.

    Columns we DROP and why:
      - warehouse_name : display label only

    Columns we KEEP:
      warehouse_id, city, state, region, capacity_units
    """
    print("  Cleaning dim_warehouse ...")
    df = standardize_column_names(df)

    if "warehouse_name" in df.columns:
        df = df.drop("warehouse_name")
        print("    Dropped columns: ['warehouse_name']")

    df = df.dropna(subset=["warehouse_id"])

    if "capacity_units" in df.columns:
        df = df.withColumn("capacity_units", F.col("capacity_units").cast("double"))

    df = drop_duplicates_simple(df)
    print("  dim_warehouse cleaned.")
    return df


def clean_dim_date(df):
    """
    Clean the date dimension.

    Columns we DROP and why:
      - year, month, day : can be rebuilt from date if needed; weekday/season are enough
        (we keep weekday, quarter, isweekend, season)

    Columns we KEEP:
      date, weekday, quarter, isweekend, season
    """
    print("  Cleaning dim_date ...")
    df = standardize_column_names(df)

    drop_cols = ["year", "month", "day"]
    existing_drop = [c for c in drop_cols if c in df.columns]
    df = df.drop(*existing_drop)
    print(f"    Dropped columns: {existing_drop}")

    df = df.dropna(subset=["date"])
    df = df.withColumn("date", F.to_date(F.col("date")))

    # Normalize boolean-like isweekend to 0/1 integer for models
    if "isweekend" in df.columns:
        df = df.withColumn(
            "is_weekend",
            F.when(
                F.lower(F.col("isweekend").cast("string")).isin("true", "1", "yes"),
                F.lit(1),
            ).otherwise(F.lit(0)),
        )
        df = df.drop("isweekend")

    df = drop_duplicates_simple(df)
    print("  dim_date cleaned.")
    return df


def clean_holiday(df):
    """
    Clean the holiday lookup.

    Columns we KEEP:
      date, holiday_name

    We also add:
      is_holiday = 1
      is_festival = 1
        (per your decision: every holiday counts as a festival)
    """
    print("  Cleaning holiday ...")
    df = standardize_column_names(df)
    df = df.dropna(subset=["date"])
    df = df.withColumn("date", F.to_date(F.col("date")))
    df = df.withColumn("is_holiday", F.lit(1))
    df = df.withColumn("is_festival", F.lit(1))
    df = drop_duplicates_simple(df)
    print("  holiday cleaned.")
    return df


def clean_promotion(df):
    """
    Clean the promotion lookup.

    Columns we DROP and why:
      - promotion_id   : internal ID
      - promotion_name : display label; discount_pct is the useful signal

    Columns we KEEP:
      start_date, end_date, discount_pct
    """
    print("  Cleaning promotion ...")
    df = standardize_column_names(df)

    drop_cols = ["promotion_id", "promotion_name"]
    existing_drop = [c for c in drop_cols if c in df.columns]
    df = df.drop(*existing_drop)
    print(f"    Dropped columns: {existing_drop}")

    df = df.dropna(subset=["start_date", "end_date"])
    df = df.withColumn("start_date", F.to_date(F.col("start_date")))
    df = df.withColumn("end_date", F.to_date(F.col("end_date")))

    if "discount_pct" in df.columns:
        df = df.withColumn("discount_pct", F.col("discount_pct").cast("double"))
        df = df.fillna({"discount_pct": 0.0})

    # Flag used later: is_promotion = 1 for any matching promo window
    df = df.withColumn("is_promotion", F.lit(1))
    df = drop_duplicates_simple(df)
    print("  promotion cleaned.")
    return df


def clean_weather(df):
    """
    Clean the weather lookup.

    Columns we KEEP (all useful for demand):
      date, city, temperature, humidity, rainfall, weather

    Null strategy:
      - drop row if date or city is null (cannot join without them)
      - fill numeric weather measures with 0
    """
    print("  Cleaning weather ...")
    df = standardize_column_names(df)
    df = df.dropna(subset=["date", "city"])
    df = df.withColumn("date", F.to_date(F.col("date")))

    for col_name in ["temperature", "humidity", "rainfall"]:
        if col_name in df.columns:
            df = df.withColumn(col_name, F.col(col_name).cast("double"))
            df = df.fillna({col_name: 0.0})

    if "weather" in df.columns:
        df = df.withColumnRenamed("weather", "weather_condition")

    df = drop_duplicates_simple(df)
    print("  weather cleaned.")
    return df


# Map table name -> cleaning function
CLEANERS = {
    "fact_sales": clean_fact_sales,
    "fact_inventory": clean_fact_inventory,
    "fact_purchaseorders": clean_fact_purchaseorders,
    "dim_product": clean_dim_product,
    "dim_store": clean_dim_store,
    "dim_supplier": clean_dim_supplier,
    "dim_warehouse": clean_dim_warehouse,
    "dim_date": clean_dim_date,
    "holiday": clean_holiday,
    "promotion": clean_promotion,
    "weather": clean_weather,
}


def clean_all_tables(raw_tables):
    """
    Clean every table in the raw_tables dictionary.

    Input:
      raw_tables — dict of {table_name: Spark DataFrame}
    Output:
      dict of {table_name: cleaned Spark DataFrame}
    """
    print("Step 2c: cleaning all tables ...")
    cleaned = {}

    for table_name, df in raw_tables.items():
        cleaner = CLEANERS.get(table_name)
        if cleaner is None:
            print(f"  WARNING: no cleaner for {table_name} — keeping as-is after rename.")
            cleaned[table_name] = standardize_column_names(df)
            continue
        cleaned[table_name] = cleaner(df)

    print("Step 2c: all tables cleaned.")
    return cleaned
