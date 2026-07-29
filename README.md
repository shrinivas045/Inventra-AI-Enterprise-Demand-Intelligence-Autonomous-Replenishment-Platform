<<<<<<< HEAD
# Inventra AI

**Enterprise Demand Intelligence & Autonomous Replenishment Platform**

Inventra AI helps a retail business answer two questions:

1. **How much of each product will each store need soon?** (demand forecast)
2. **When and how much should we reorder?** (inventory / replenishment)

This project is built **one small step at a time**, with beginner-friendly Python.

**Architecture (high-res):** see [`docs/architecture.md`](docs/architecture.md)  
- Vector: [`docs/inventra-ai-architecture.svg`](docs/inventra-ai-architecture.svg)  
- PNG: [`docs/inventra-ai-architecture.png`](docs/inventra-ai-architecture.png)

---

## Folder structure (simple map)

```
inventra-ai/
├── venv/                 # Your private Python environment (do not commit)
├── data/
│   ├── raw/              # Your 11 CSV files (local testing)
│   └── curated/          # Cleaned / feature outputs (later steps)
├── src/
│   ├── ingestion/        # Step 1 — upload raw CSVs to S3
│   ├── etl/              # Step 2 — Snowflake + PySpark clean & join
│   ├── features/         # Step 3 — lag / rolling / calendar features
│   ├── segmentation/     # Step 5 — stable / volatile / zero-heavy SKUs
│   ├── training/         # Steps 6–8 — SageMaker models + evaluation
│   ├── inventory_logic/  # Step 9 — reorder point & quantity
│   ├── agents/           # Steps 10–13 — 4 decision agents
│   └── utils/            # Shared helpers (config, logger, LLM client)
├── infra/terraform/      # Cloud infrastructure as code (later)
├── notebooks/            # Optional exploration notebooks
├── tests/                # Simple beginner-friendly tests
├── .env.example          # Template for secrets (safe to commit)
├── .env                  # YOUR real secrets (never commit)
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Your raw datasets (confirmed)

We use **11 CSV files** with these real names:

| File | Role |
|------|------|
| `Fact_Sales.csv` | Daily sales (keys: `Date`, `Store_ID`, `Product_ID`) |
| `Fact_Inventory.csv` | Daily inventory |
| `Fact_PurchaseOrders.csv` | Purchase orders |
| `Dim_Product.csv` | Product master (safety stock, etc.) |
| `Dim_Store.csv` | Store master |
| `Dim_Supplier.csv` | Supplier master (**includes `Lead_Time_Days`**) |
| `Dim_Warehouse.csv` | Warehouse master |
| `Dim_Date.csv` | Calendar attributes |
| `Holiday.csv` | Holidays (every holiday counts as a festival later) |
| `Promotion.csv` | Promotion windows |
| `Weather.csv` | Weather by city/date |

---

## First-time setup (do this once)

### 1) Create and activate a virtual environment

**Windows (PowerShell):**

```powershell
cd "C:\Users\91741\Downloads\Demand forcasting\inventra-ai"
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**Mac / Linux:**

```bash
cd inventra-ai
python -m venv venv
source venv/bin/activate
```

### 2) Install base packages

```powershell
pip install -r requirements.txt
```

### 3) Create your `.env` file

```powershell
copy .env.example .env
```

Then open `.env` and later replace the `demo_...` placeholders with real AWS / Snowflake values when you have them.

### 4) Put the CSV files in `data/raw/`

Your 11 CSVs already live in the parent folder. On this machine we linked them with a Windows junction:

`inventra-ai\data\raw\` → `Demand forcasting\data\raw\`

So you do **not** need to copy the huge `Fact_Sales.csv` again. If the link is missing on another PC, copy the 11 CSVs into `inventra-ai\data\raw\` yourself.

---

## How to run each step (in order)

We only run **one step at a time**. Do not skip ahead.

### Step 0 — Project setup

```powershell
# With venv active:
python -m src.utils.config
```

**Expect:** prints `config loaded successfully` and a few settings.

### Step 1 — Upload raw CSVs to S3

```powershell
python -m src.ingestion.upload_to_s3
```

**Expect:**
- Lists each CSV
- Tries to upload to `s3://<S3_RAW_BUCKET>/raw/<table_name>/<filename>`
- With placeholder credentials: clear FAILURE messages (that is OK until you add real keys)
- With real credentials: SUCCESS for each file

### Step 2 — Clean + join with PySpark (ETL)

Step 2 is split into small files under `src/etl/`:

| File | Job |
|------|-----|
| `spark_session.py` | Create Spark |
| `load_raw_from_s3.py` | Load 11 raw tables |
| `clean_tables.py` | Clean / rename / drop unused columns |
| `join_fact_tables.py` | Join sales + inventory + POs |
| `join_dimension_tables.py` | Join dims + write curated output |
| `run_etl_pipeline.py` | Runs 2a→2f in order |

**Default for beginners:** `ETL_LOCAL_MODE=true` and `ETL_SAMPLE_ROWS=50000` in `.env`.
This reads local CSVs and writes Parquet to `data/curated/fact_demand_curated/` — no AWS/Snowflake needed yet.

```powershell
# Optional quick check that Spark starts:
python -m src.etl.spark_session

# Full Step 2 pipeline:
python -m src.etl.run_etl_pipeline
```

**Expect:**
- Prints each sub-step (2a…2f)
- Ends with `Step 2 complete` and a 5-row preview
- Creates folder `data/curated/fact_demand_curated/` with Parquet files

**Need Java:** PySpark needs **JDK 17** (Java 26 is too new and crashes).
We installed Microsoft OpenJDK 17 and set `JAVA_HOME` in `.env`.

When AWS + Snowflake are ready later, set:
`ETL_LOCAL_MODE=false` and real Snowflake/AWS values in `.env`.

### Steps 3–13

Built later, one step at a time. Each step will get its own test command in this README.

### Step 3 — Feature engineering

Builds lag / rolling / calendar / pricing / event features on top of
`fact_demand_curated` (pandas — simpler to read than Spark windows).

```powershell
python -m src.features.build_features
```

**Expect:**
- Prints steps 3a…3f
- Creates `data/curated/fact_demand_features/fact_demand_features.parquet`
- Preview shows new columns like `sales_lag_1`, `sales_rolling_mean_7`, `discount_ratio`
- Early rows may show `NaN` for lags — that is expected

### Steps 4–13

Built later, one step at a time.

### Step 4 — Upload curated features to S3

Partitions the Step 3 feature table by `year_month` and uploads to:
`s3://<S3_CURATED_BUCKET>/curated/fact_demand_features/`

```powershell
python -m src.etl.upload_curated_to_s3
```

**Expect:**
- Creates local folder `data/curated/fact_demand_features_partitioned/`
- Tries to upload each partition to S3
- With placeholder credentials: clear failure + early stop (local files still OK)
- With real credentials: `Success` for each partition

### Steps 5–13

Built later, one step at a time.

### Step 5 — Volatility segmentation

For each `product_id` + `store_id`, compute trailing-12-week CV and
`zero_ratio_12w`, then assign Stable / General / Volatile / Zero-heavy.

```powershell
python -m src.segmentation.volatility_segmentation
```

**Expect:**
- Prints segment counts
- Creates `data/curated/sku_segment/sku_segment.parquet` (+ CSV + summary JSON)
- Also creates `fact_demand_features_with_segment.parquet` (for Step 6 training)
- S3 upload is skipped while AWS keys are still placeholders

Thresholds live in `SEGMENT_CONFIG` at the top of
`src/segmentation/volatility_segmentation.py` — easy to tune later.

### Step 6 — Model training on SageMaker

This stage uses **Amazon SageMaker** (cloud training jobs).

| Script | Job |
|--------|-----|
| `prepare_and_upload_training_data.py` | Build CSVs/JSONL and upload to S3 |
| `train_xgboost.py` | SageMaker XGBoost (Tweedie, script mode) |
| `train_prophet.py` | SageMaker custom Prophet script |
| `train_deepar.py` | SageMaker built-in DeepAR + Batch Transform |
| `run_all_models_parallel.py` | Launch all 3 jobs, then poll |
| `collect_sagemaker_artifacts.py` | Download forecasts after parallel jobs |
| `dynamic_weighted_ensemble.py` | Inverse-error weighted ensemble |
| `metrics.py` | MAPE / RMSE / MAE / WAPE / sMAPE |

**Before you start, put REAL values in `.env`:**
- `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` / `AWS_REGION`
- `S3_CURATED_BUCKET` (bucket must already exist)
- `SAGEMAKER_ROLE_ARN` (IAM role that can train + read/write that bucket)
- `TRAIN_LOCAL_MODE=false`
- `SAGEMAKER_WAIT=true` (simplest path)

```powershell
# 1) Upload training data to S3
python -m src.training.prepare_and_upload_training_data

# 2a) Simple path — one model at a time (waits for each job):
python -m src.training.train_xgboost
python -m src.training.train_prophet
python -m src.training.train_deepar

# 2b) OR parallel path:
python -m src.training.run_all_models_parallel
python -m src.training.collect_sagemaker_artifacts

# 3) Ensemble weights
python -m src.training.dynamic_weighted_ensemble
```

**Expect:**
- Training jobs visible in the AWS SageMaker console
- Forecast CSVs under `data/curated/models/xgboost|prophet|deepar/`
- `data/curated/models/ensemble/latest_weights.json`

### Steps 7–13

Built later, one step at a time.

### Step 7 — Hyperparameter tuning (GridSearchCV)

Uses **scikit-learn `GridSearchCV`** for XGBoost with **`TimeSeriesSplit`**
(so folds respect time order and avoid future leakage).

| Model | How we tune |
|-------|-------------|
| XGBoost | `GridSearchCV` + `TimeSeriesSplit` (minimize WAPE) |
| Prophet | Manual nested grid (Prophet is not a sklearn estimator) |
| DeepAR | Skipped here — needs SageMaker HPO + instance quota |

```powershell
python -m src.training.hyperparameter_tuning
```

**Expect:**
- GridSearchCV progress printed in the terminal
- Best params + held-out metrics
- Files under `data/curated/models/hpo/`
- Tuned XGBoost also copied to `data/curated/models/xgboost/`

### Steps 8–13

Built later, one step at a time.

### Step 8 — Evaluation

Scores the weighted ensemble on the held-out window and reports
**sMAPE, WAPE, MAE** (required metrics) in a simple table + CSV.

```powershell
# Recommended after Step 7 (refresh weights with new XGBoost forecasts):
python -m src.training.dynamic_weighted_ensemble
python -m src.training.evaluate
```

**Expect:**
- A printed table with xgboost / prophet / deepar / ensemble
- `data/curated/models/evaluation/evaluation_report.csv`
- Ensemble sMAPE, WAPE, MAE printed at the end

### Steps 9–13

Built later, one step at a time.

### Step 9 — Reorder point / reorder quantity

For each product-store, compute:
lead-time demand, reorder point, needs_reorder flag, and reorder quantity.

```powershell
python -m src.inventory_logic.reorder_calculator
```

**Expect:**
- Preview table with `needs_reorder` / `reorder_quantity`
- `data/curated/inventory_logic/reorder_decisions.csv`
- `data/curated/inventory_logic/reorder_decisions.json` (for agents)

### Step 10 — Agent 1: Demand Forecasting Agent

Loads Step 6e ensemble weights + forecasts, joins current inventory /
segment / promo / festival context, then applies simple uplift rules
to produce an **adjusted 7-day demand forecast** per product-store.

```powershell
python -m src.agents.agent1_demand_forecast
```

**Expect:**
- Preview table with `base_forecast_7day` / `adjusted_forecast_7day`
- `data/curated/agents/agent1_demand_forecast/agent1_demand_forecast.csv`
- `data/curated/agents/agent1_demand_forecast/agent1_demand_forecast.json` (for Agent 2)

### Step 11 — Agent 2: Explanation & Risk (Llama 3)

Reads Agent 1 JSON, asks Llama 3 (via Ollama) for a plain-English demand
explanation, and assigns **Green / Yellow / Red** risk.

**Before a real LLM run:** open MobaXterm → Tunneling → **Start all tunnels**.
If the tunnel is off, the script still finishes with a rule-based fallback.

```powershell
python -m src.utils.llm_client
python -m src.agents.agent2_explanation_risk
```

**Expect:**
- Risk counts printed (Green / Yellow / Red)
- `data/curated/agents/agent2_explanation_risk/agent2_explanation_risk.csv`
- `data/curated/agents/agent2_explanation_risk/agent2_explanation_risk.json` (for Agent 3)

### Step 12 — Agent 3: Reorder Decision (DeepSeek-R1)

Reads Agent 2 JSON + lead times, asks DeepSeek-R1 for
**reorder_quantity** + **urgency** (Low/Medium/High/Urgent) as JSON.
Falls back to Step 9-style math if the tunnel/model is unavailable.

**MobaXterm tip:** local + remote ports should both be **11434** (Ollama default).

```powershell
python -m src.agents.agent3_reorder_decision
```

**Expect:**
- Urgency counts printed
- `data/curated/agents/agent3_reorder_decision/agent3_reorder_decision.csv`
- `data/curated/agents/agent3_reorder_decision/agent3_reorder_decision.json` (for Agent 4)

### Step 13 — Agent 4: Inventory Update & Feedback

Reads Agent 3 decisions, computes arrival date
(`purchase_order_date + lead_time_days`), builds Fact_Inventory-shaped
rows, saves them locally, and uploads to the **S3 Raw Bucket** so the
next training cycle can learn from today’s orders.

```powershell
python -m src.agents.agent4_inventory_update
```

**Expect:**
- Applied / pending / skipped counts
- `data/raw_feedback/fact_inventory/agent4_inventory_feedback_YYYYMMDD.csv`
- Upload to `s3://<S3_RAW_BUCKET>/raw/fact_inventory/...` (needs real AWS keys)
- Set `AGENT4_SIMULATE_ARRIVAL=false` if you only want real calendar arrivals

### Terraform — cloud infrastructure (optional)

Creates S3 raw/curated buckets, a SageMaker IAM role, and an optional notebook.
Full beginner guide: [`infra/terraform/README.md`](infra/terraform/README.md)

```powershell
cd infra\terraform
copy terraform.tfvars.example terraform.tfvars
# edit bucket names so they are globally unique
terraform init
terraform plan
terraform apply
```

**Never commit** `terraform.tfvars` or `.terraform/` state files.

### Frontend (React + Tailwind)

Planner UI focused on **what to reorder**, **outlook**, and **why** —
not a technology showcase.

```powershell
cd frontend
npm install
npm run dev
```

Open the URL Vite prints (usually `http://localhost:5173`).

After re-running agents, refresh the JSON copies:

```powershell
python -m scripts.sync_frontend_data
```

Hardening checklist (leakage, Ollama, SageMaker quota, Snowflake cloud ETL):
[`docs/hardening_checklist.md`](docs/hardening_checklist.md)

---

## Important beginner rules

- Always activate `venv` before running any script.
- Never put real passwords in code — only in `.env`.
- Never commit `.env` or `venv/`.
- For LLM agents later: start the MobaXterm SSH tunnel yourself first. Our code will **not** open SSH tunnels.

---

## Status

| Step | Status |
|------|--------|
| 0 — Project setup | Done |
| 1 — Upload to S3 | Done (ready to test) |
| 2 — ETL clean + join | Done (ready to test locally) |
| 3 — Feature engineering | Done (ready to test) |
| 4 — Upload features to S3 | Done (ready to test) |
| 5 — Volatility segmentation | Done (ready to test) |
| 6 — Model training + ensemble | Done (SageMaker path ready — needs real AWS) |
| 7 — Hyperparameter tuning | Done (GridSearchCV for XGBoost) |
| 8 — Evaluation | Done (ready to test) |
| 9 — Reorder calculator | Done (ready to test) |
| 10 — Agent 1 demand forecast | Done (ready to test) |
| 11 — Agent 2 explanation/risk | Done (ready to test) |
| 12 — Agent 3 reorder decision | Done (ready to test) |
| 13 — Agent 4 inventory feedback | Done (ready to test) |
| Terraform (S3 / IAM / SageMaker) | Done (ready to apply when you want) |
| Frontend (React planner UI) | Done (run `npm run dev` in `frontend/`) |
=======
# Inventra-AI-
Enterprise Demand Intelligence &amp; Autonomous Replenishment Platform
>>>>>>> 96139080454dafb220f42b7942a2ec8e336cb47d
