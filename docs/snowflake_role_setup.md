# Inventra AI — Snowflake role & access setup (beginner guide)

This guide shows how to create the **Snowflake role**, warehouse, database,
and schemas Inventra AI needs for **Step 2 ETL (cloud mode)**.

Never commit `.env` to git. Only commit `.env.example` (placeholders).

When you are ready for cloud ETL, set:

```env
ETL_LOCAL_MODE=false
```

Until then, keep `ETL_LOCAL_MODE=true` so the pipeline uses local CSVs/Parquet.

---

## What Inventra needs in `.env`

| `.env` key | Meaning | Example |
|------------|---------|---------|
| `SNOWFLAKE_ACCOUNT` | Account identifier | `YJSZSOQ-XS23818` or `xy12345.ap-south-1` |
| `SNOWFLAKE_USER` | Login user name | `VAIBHAVCHAVAN7` |
| `SNOWFLAKE_PASSWORD` | User password | *(only in `.env`, never in chat/git)* |
| `SNOWFLAKE_WAREHOUSE` | Compute warehouse name | `INVENTRA_WH` |
| `SNOWFLAKE_DATABASE` | Database name | `INVENTRA_AI` |
| `SNOWFLAKE_SCHEMA_RAW` | Raw landing schema | `RAW` |
| `SNOWFLAKE_SCHEMA_CURATED` | Cleaned join schema | `CURATED` |
| `SNOWFLAKE_ROLE` | **Role the app uses** | `INVENTRA_ETL_ROLE` |

`SNOWFLAKE_ROLE` is required for Spark → Snowflake (`sfRole` in code).
If it is blank, cloud ETL will fail or use an unexpected default role.

---

## What a Snowflake “role” is (plain English)

In Snowflake, a **role** is a permission backpack.

- Your **user** logs in.
- The user **wears a role**.
- The role is allowed to use a warehouse, see a database, and create tables.

Inventra should use a dedicated role (not `ACCOUNTADMIN` for daily ETL).

Recommended name: **`INVENTRA_ETL_ROLE`**

---

## Step 1 — Sign in to Snowflake

1. Open [https://app.snowflake.com/](https://app.snowflake.com/)
2. Sign in with your user
3. Open a **SQL Worksheet**

In the worksheet top bar, note which role you are currently using.
For setup SQL below, you usually need **`ACCOUNTADMIN`** (or another admin role).

Check:

```sql
SELECT CURRENT_USER(), CURRENT_ROLE(), CURRENT_ACCOUNT();
```

If you are not admin, ask the account owner to run Steps 2–5 for you.

---

## Step 2 — Create the warehouse (compute)

A warehouse is the “engine” that runs SQL.

```sql
CREATE WAREHOUSE IF NOT EXISTS INVENTRA_WH
  WITH
    WAREHOUSE_SIZE = 'XSMALL'
    AUTO_SUSPEND = 60
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = TRUE
    COMMENT = 'Inventra AI ETL warehouse';
```

Put this name in `.env`:

```env
SNOWFLAKE_WAREHOUSE=INVENTRA_WH
```

If you already have a warehouse named `WAREHOUSE`, you can keep using that
name — just make sure the Inventra role is allowed to use it (Step 5).

---

## Step 3 — Create the database + schemas

```sql
CREATE DATABASE IF NOT EXISTS INVENTRA_AI
  COMMENT = 'Inventra AI demand + inventory project';

CREATE SCHEMA IF NOT EXISTS INVENTRA_AI.RAW
  COMMENT = 'One-to-one copies of raw CSV tables';

CREATE SCHEMA IF NOT EXISTS INVENTRA_AI.CURATED
  COMMENT = 'Cleaned and joined fact tables';
```

Match `.env`:

```env
SNOWFLAKE_DATABASE=INVENTRA_AI
SNOWFLAKE_SCHEMA_RAW=RAW
SNOWFLAKE_SCHEMA_CURATED=CURATED
```

---

## Step 4 — Create the Inventra ETL role

```sql
CREATE ROLE IF NOT EXISTS INVENTRA_ETL_ROLE
  COMMENT = 'Role used by Inventra AI Python / Spark ETL';
```

Grant this role to your login user (replace with your real username):

```sql
GRANT ROLE INVENTRA_ETL_ROLE TO USER VAIBHAVCHAVAN7;
```

Also grant it to yourself as admin if you want to test in the UI:

```sql
GRANT ROLE INVENTRA_ETL_ROLE TO ROLE SYSADMIN;
```

Put this in `.env`:

```env
SNOWFLAKE_ROLE=INVENTRA_ETL_ROLE
```

---

## Step 5 — Give the role the minimum permissions

Still as `ACCOUNTADMIN` / admin, run:

```sql
-- Use the warehouse
GRANT USAGE ON WAREHOUSE INVENTRA_WH TO ROLE INVENTRA_ETL_ROLE;
GRANT OPERATE ON WAREHOUSE INVENTRA_WH TO ROLE INVENTRA_ETL_ROLE;

-- See the database
GRANT USAGE ON DATABASE INVENTRA_AI TO ROLE INVENTRA_ETL_ROLE;

-- RAW schema: read + write tables (Step 2 loads CSVs here)
GRANT USAGE ON SCHEMA INVENTRA_AI.RAW TO ROLE INVENTRA_ETL_ROLE;
GRANT CREATE TABLE ON SCHEMA INVENTRA_AI.RAW TO ROLE INVENTRA_ETL_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA INVENTRA_AI.RAW
  TO ROLE INVENTRA_ETL_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON FUTURE TABLES IN SCHEMA INVENTRA_AI.RAW
  TO ROLE INVENTRA_ETL_ROLE;

-- CURATED schema: write cleaned fact table
GRANT USAGE ON SCHEMA INVENTRA_AI.CURATED TO ROLE INVENTRA_ETL_ROLE;
GRANT CREATE TABLE ON SCHEMA INVENTRA_AI.CURATED TO ROLE INVENTRA_ETL_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA INVENTRA_AI.CURATED
  TO ROLE INVENTRA_ETL_ROLE;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON FUTURE TABLES IN SCHEMA INVENTRA_AI.CURATED
  TO ROLE INVENTRA_ETL_ROLE;
```

If your warehouse is named `WAREHOUSE` instead of `INVENTRA_WH`:

```sql
GRANT USAGE ON WAREHOUSE WAREHOUSE TO ROLE INVENTRA_ETL_ROLE;
GRANT OPERATE ON WAREHOUSE WAREHOUSE TO ROLE INVENTRA_ETL_ROLE;
```

---

## Step 6 — Make the role easy to use in the Snowflake UI

In the worksheet, switch role:

```sql
USE ROLE INVENTRA_ETL_ROLE;
USE WAREHOUSE INVENTRA_WH;
USE DATABASE INVENTRA_AI;
USE SCHEMA RAW;
```

Sanity checks:

```sql
SHOW GRANTS TO ROLE INVENTRA_ETL_ROLE;
SHOW SCHEMAS IN DATABASE INVENTRA_AI;
SELECT CURRENT_ROLE(), CURRENT_WAREHOUSE(), CURRENT_DATABASE(), CURRENT_SCHEMA();
```

You should see `INVENTRA_ETL_ROLE`, your warehouse, and `INVENTRA_AI`.

---

## Step 7 — Fill `.env` on your laptop

Example (use **your** values; do not copy passwords into chat):

```env
SNOWFLAKE_ACCOUNT=YOUR_ACCOUNT_ID
SNOWFLAKE_USER=YOUR_USERNAME
SNOWFLAKE_PASSWORD=YOUR_PASSWORD
SNOWFLAKE_WAREHOUSE=INVENTRA_WH
SNOWFLAKE_DATABASE=INVENTRA_AI
SNOWFLAKE_SCHEMA_RAW=RAW
SNOWFLAKE_SCHEMA_CURATED=CURATED
SNOWFLAKE_ROLE=INVENTRA_ETL_ROLE
```

### How to find `SNOWFLAKE_ACCOUNT`

In Snowflake UI: click your username (bottom-left) → **Account** → copy the
**account identifier**.

Common formats:

- `ORGNAME-ACCOUNTNAME` (example style: `YJSZSOQ-XS23818`)
- `xy12345.ap-south-1`

Inventra builds the URL as:

```text
{SNOWFLAKE_ACCOUNT}.snowflakecomputing.com
```

So if the UI shows a full host already, paste only the account part
(without `https://` and without `.snowflakecomputing.com`).

---

## Step 8 — Quick Python connectivity test (optional)

With venv active:

```powershell
cd "C:\Users\91741\Downloads\Demand forcasting\inventra-ai"
.\venv\Scripts\Activate.ps1
python -c "import snowflake.connector; from src.utils.config import load_config; c=load_config(); conn=snowflake.connector.connect(account=c['SNOWFLAKE_ACCOUNT'], user=c['SNOWFLAKE_USER'], password=c['SNOWFLAKE_PASSWORD'], warehouse=c['SNOWFLAKE_WAREHOUSE'], database=c['SNOWFLAKE_DATABASE'], schema=c['SNOWFLAKE_SCHEMA_RAW'], role=c['SNOWFLAKE_ROLE']); cur=conn.cursor(); cur.execute('select current_role(), current_warehouse(), current_database()'); print(cur.fetchone()); conn.close(); print('Snowflake OK')"
```

Expect something like:

```text
('INVENTRA_ETL_ROLE', 'INVENTRA_WH', 'INVENTRA_AI')
Snowflake OK
```

---

## Step 9 — Run Inventra ETL in cloud mode

Only after the test above works:

1. In `.env` set `ETL_LOCAL_MODE=false`
2. Confirm AWS raw bucket credentials still work (Step 1)
3. Run:

```powershell
python -m src.etl.run_etl_pipeline
```

Cloud path will:

- read raw CSVs from S3
- write into `INVENTRA_AI.RAW.*`
- write curated result into `INVENTRA_AI.CURATED.FACT_DEMAND_CURATED`

---

## Common errors (and fixes)

| Error / symptom | Likely cause | Fix |
|-----------------|--------------|-----|
| `SNOWFLAKE_ROLE` empty / role errors | Role not set in `.env` | Set `SNOWFLAKE_ROLE=INVENTRA_ETL_ROLE` |
| `Role 'X' specified does not exist` | Typo or role not created | Re-run `CREATE ROLE` / check spelling |
| `Warehouse does not exist` | Wrong warehouse name | Match `.env` to `SHOW WAREHOUSES;` |
| `Insufficient privileges` | Grants missing | Re-run Step 5 grants as admin |
| `Incorrect username or password` | Bad login | Reset password in Snowflake UI |
| Account URL / 404 style failures | Bad `SNOWFLAKE_ACCOUNT` | Copy account identifier again from UI |
| Works in UI, fails in Python | Python using different role | Force `SNOWFLAKE_ROLE` in `.env` |

---

## Security rules

- Prefer a dedicated ETL role, not daily use of `ACCOUNTADMIN`
- Never commit `.env`
- Never paste passwords into GitHub, Discord, or chat
- If a password was exposed, **change it** in Snowflake → user preferences / admin reset
- For production later, prefer key-pair auth instead of password (advanced)

---

## Minimal checklist

- [ ] Warehouse exists and auto-resumes
- [ ] Database `INVENTRA_AI` exists
- [ ] Schemas `RAW` and `CURATED` exist
- [ ] Role `INVENTRA_ETL_ROLE` exists
- [ ] Role granted to your user
- [ ] Role has USAGE on warehouse + database + schemas
- [ ] Role can CREATE TABLE in `RAW` and `CURATED`
- [ ] `.env` has `SNOWFLAKE_ROLE=INVENTRA_ETL_ROLE`
- [ ] Python connectivity test prints the expected role
- [ ] Only then set `ETL_LOCAL_MODE=false`
