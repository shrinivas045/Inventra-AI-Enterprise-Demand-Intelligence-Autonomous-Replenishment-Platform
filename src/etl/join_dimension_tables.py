"""
Inventra AI — Step 2e: Join useful dimension columns onto the main fact table.

Rules for each join:
  - Only bring columns that are NOT already on the main fact table
  - Only bring columns that help predict demand (skip emails, display names, etc.)
  - Use LEFT joins so we never lose sales rows when a dimension key is missing

After all joins, Step 2f (in this same file) writes:
  - LOCAL mode  -> data/curated/fact_demand_curated/  (Parquet)
  - CLOUD mode  -> Snowflake CURATED.FACT_DEMAND_CURATED
"""

from pathlib import Path

from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from pyspark.sql.window import Window

from src.etl.spark_session import get_snowflake_options


def join_dimension_tables(main_fact, cleaned_tables):
    """
    Attach product, store, supplier, warehouse, calendar, holiday,
    weather, and promotion signals onto the main fact table.

    Inputs:
      main_fact      — output of join_fact_tables()
      cleaned_tables — dict from clean_all_tables()
    Output:
      Fully enriched Spark DataFrame
    """
    print("Step 2e: joining dimension tables ...")
    result = main_fact

    # ----------------------------------------------------------
    # 1) dim_product  (on product_id)
    # Keep: category, brand, prices, safety_stock, reorder_point,
    #       shelf_life, supplier_id
    # Why: safety_stock / reorder_point feed Step 9 inventory logic;
    #      category/brand help the model learn product patterns.
    # ----------------------------------------------------------
    print("  Join dim_product (kept: category, sub_category, brand, costs, safety_stock, ...)")
    product = cleaned_tables["dim_product"].select(
        "product_id",
        "category",
        "sub_category",
        "brand",
        F.col("unit_cost").alias("product_unit_cost"),
        F.col("selling_price").alias("product_list_price"),
        "safety_stock",
        F.col("reorder_point").alias("product_reorder_point"),
        "shelf_life",
        "supplier_id",
    )
    result = result.join(product, on="product_id", how="left")

    # ----------------------------------------------------------
    # 2) dim_store  (on store_id)
    # Keep: city, state, region, store_size, warehouse_id
    # Why: location and store size affect demand; city is needed
    #      to join weather next.
    # ----------------------------------------------------------
    print("  Join dim_store (kept: city, state, region, store_size, warehouse_id)")
    store = cleaned_tables["dim_store"].select(
        "store_id",
        F.col("city").alias("store_city"),
        F.col("state").alias("store_state"),
        F.col("region").alias("store_region"),
        "store_size",
        "warehouse_id",
    )
    result = result.join(store, on="store_id", how="left")

    # ----------------------------------------------------------
    # 3) dim_supplier  (on supplier_id from product)
    # Keep: lead_time_days, moq, reliability
    # Why: lead_time_days is required for reorder point in Step 9.
    # Skip: email/phone/name (already dropped in cleaning).
    # ----------------------------------------------------------
    print("  Join dim_supplier (kept: lead_time_days, moq, reliability)")
    supplier = cleaned_tables["dim_supplier"].select(
        "supplier_id",
        "lead_time_days",
        "moq",
        "reliability",
    )
    result = result.join(supplier, on="supplier_id", how="left")

    # ----------------------------------------------------------
    # 4) dim_warehouse  (on warehouse_id from store)
    # Keep: capacity_units, region (renamed to avoid clash)
    # Why: warehouse capacity can constrain replenishment later.
    # ----------------------------------------------------------
    print("  Join dim_warehouse (kept: capacity_units, warehouse region/city)")
    warehouse = cleaned_tables["dim_warehouse"].select(
        "warehouse_id",
        F.col("city").alias("warehouse_city"),
        F.col("region").alias("warehouse_region"),
        "capacity_units",
    )
    result = result.join(warehouse, on="warehouse_id", how="left")

    # ----------------------------------------------------------
    # 5) dim_date  (on date)
    # Keep: weekday, quarter, is_weekend, season
    # Why: calendar patterns (weekend / season) drive retail demand.
    # ----------------------------------------------------------
    print("  Join dim_date (kept: weekday, quarter, is_weekend, season)")
    dim_date = cleaned_tables["dim_date"].select(
        "date",
        "weekday",
        "quarter",
        "is_weekend",
        "season",
    )
    result = result.join(dim_date, on="date", how="left")

    # ----------------------------------------------------------
    # 6) holiday  (on date)
    # Keep: holiday_name, is_holiday, is_festival
    # Why: holidays/festivals spike or shift demand.
    # Per your rule: every holiday => is_festival = 1
    # ----------------------------------------------------------
    print("  Join holiday (kept: holiday_name, is_holiday, is_festival)")
    holiday = cleaned_tables["holiday"].select(
        "date",
        "holiday_name",
        "is_holiday",
        "is_festival",
    )
    result = result.join(holiday, on="date", how="left")
    # Days that are not holidays should be 0, not null
    result = result.fillna({"is_holiday": 0, "is_festival": 0})

    # ----------------------------------------------------------
    # 7) weather  (on date + store_city = city)
    # Keep: temperature, humidity, rainfall, weather_condition
    # Why: weather affects foot traffic and some product categories.
    # ----------------------------------------------------------
    print("  Join weather on (date, store_city) (kept: temp/humidity/rainfall/condition)")
    weather = cleaned_tables["weather"].select(
        "date",
        F.col("city").alias("store_city"),
        "temperature",
        "humidity",
        "rainfall",
        "weather_condition",
    )
    result = result.join(weather, on=["date", "store_city"], how="left")

    # ----------------------------------------------------------
    # 8) promotion  (range join: date between start_date and end_date)
    # Keep: discount_pct, is_promotion
    # Why: promo discounts are a strong demand driver.
    # If multiple promos overlap, we keep the max discount_pct.
    # ----------------------------------------------------------
    print("  Join promotion (date between start_date and end_date)")
    promo = cleaned_tables["promotion"].select(
        "start_date",
        "end_date",
        F.col("discount_pct").alias("promo_discount_pct"),
        "is_promotion",
    )

    # Range join: sales.date is inside the promo window
    result = result.join(
        promo,
        (result["date"] >= promo["start_date"])
        & (result["date"] <= promo["end_date"]),
        how="left",
    )

    # If two promos overlap on the same day, we may get duplicate rows.
    # Simple fix: keep the row with the highest promo_discount_pct.
    print("  If overlapping promos exist, keep the highest discount_pct row ...")
    window = Window.partitionBy("date", "store_id", "product_id").orderBy(
        F.col("promo_discount_pct").desc_nulls_last()
    )
    result = result.withColumn("_promo_rank", F.row_number().over(window))
    result = result.filter(F.col("_promo_rank") == 1)
    result = result.drop("_promo_rank", "start_date", "end_date")
    result = result.fillna({"promo_discount_pct": 0.0, "is_promotion": 0})

    row_count = result.count()
    print(f"Step 2e: dimension joins done — {row_count} rows.")
    print(f"  Final columns: {result.columns}")
    return result


def write_curated_table(df, spark, config):
    """
    Step 2f: write the fully joined curated table.

    LOCAL mode  -> one Parquet file under data/curated/fact_demand_curated/
                   (uses pandas+pyarrow so Windows does not need winutils)
    CLOUD mode  -> Snowflake CURATED.FACT_DEMAND_CURATED

    Inputs:
      df     — final curated DataFrame
      spark  — SparkSession (needed for cloud write context)
      config — load_config() dict
    """
    print("Step 2f: writing curated table ...")
    local_mode = str(config.get("ETL_LOCAL_MODE", "true")).lower() == "true"

    if local_mode:
        project_root = Path(config["PROJECT_ROOT"])
        out_dir = project_root / "data" / "curated" / "fact_demand_curated"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "fact_demand_curated.parquet"

        print(f"  LOCAL write -> {out_file}")
        print("  Converting Spark DataFrame to pandas, then writing Parquet ...")
        print("  (This avoids the Windows HADOOP_HOME / winutils requirement.)")

        try:
            pandas_df = df.toPandas()
            # engine='pyarrow' is the usual beginner-friendly Parquet writer
            pandas_df.to_parquet(out_file, index=False, engine="pyarrow")
        except Exception as error:
            print("ERROR writing local Parquet:", error)
            raise

        print(f"  SUCCESS: wrote {len(pandas_df)} rows to local Parquet.")
        return str(out_file)

    # Cloud / Snowflake path
    print("  CLOUD write -> Snowflake CURATED.FACT_DEMAND_CURATED")
    sf_options = get_snowflake_options(config)
    schema = config["SNOWFLAKE_SCHEMA_CURATED"]
    options = dict(sf_options)
    options["dbtable"] = f"{schema}.FACT_DEMAND_CURATED"

    (
        df.write
        .format("snowflake")
        .options(**options)
        .mode("overwrite")
        .save()
    )
    print("  SUCCESS: wrote Snowflake curated table FACT_DEMAND_CURATED.")
    return f"{config['SNOWFLAKE_DATABASE']}.{schema}.FACT_DEMAND_CURATED"
