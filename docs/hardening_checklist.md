# Inventra AI — hardening checklist (what to fix next)

Use this after the demo pipeline already runs. Check items off in order.

---

## 1) Honest model metrics (code partially fixed)

Done in code:
- [x] Block leaky XGBoost features: `revenue`, `closing_stock`, `cv`, `zero_ratio_12w`
      (see `src/training/data_utils.py` → `LEAKY_FEATURE_COLS`)
- [x] Add `time_based_train_val_test_split()` helper for true train/val/test

Still for you to run:
- [ ] Re-train XGBoost locally after the leaky-column fix:
      ```powershell
      python -m src.training.hyperparameter_tuning
      python -m src.training.dynamic_weighted_ensemble
      python -m src.training.evaluate
      ```
- [ ] Later: wire trainers to the 3-way split so **test** is never used for weights

---

## 2) Ollama models (Agents 2 & 3)

On the GPU server (`student22@EntParamShavak`):

```bash
# Check disk / quota first
df -h ~
du -sh ~/.ollama 2>/dev/null

# Prefer SMALL models if quota is tight
ollama pull llama3.2:1b
# or: ollama pull llama3.2:3b
ollama pull deepseek-r1:1.5b

ollama list
curl http://127.0.0.1:11434/api/tags
```

On your laptop `.env`, match exact names from `ollama list`:

```env
OLLAMA_BASE_URL=http://127.0.0.1:11434
LLAMA3_MODEL_NAME=llama3.2:1b
DEEPSEEK_MODEL_NAME=deepseek-r1:1.5b
```

MobaXterm tunnel: **local 11434 → remote 127.0.0.1:11434**

Then:

```powershell
python -m src.utils.llm_client
python -m src.agents.agent2_explanation_risk
python -m src.agents.agent3_reorder_decision
python -m scripts.sync_frontend_data
```

---

## 3) SageMaker training quota

AWS Console → **Service Quotas** → **Amazon SageMaker** → request increase for:

- `ml.m5.xlarge for training job usage` (or your `SAGEMAKER_INSTANCE_TYPE`)

Until approved, keep using local HPO / existing forecast CSVs.

---

## 4) Snowflake cloud ETL

Snowflake login test already works. Next:

1. Confirm grants for `INVENTRA_ETL_ROLE` (see `docs/snowflake_role_setup.md`)
2. In `.env` temporarily set:
   ```env
   ETL_LOCAL_MODE=false
   ```
3. Run:
   ```powershell
   python -m src.etl.run_etl_pipeline
   ```
4. In Snowflake, check:
   ```sql
   USE ROLE INVENTRA_ETL_ROLE;
   SHOW TABLES IN SCHEMA INVENTRA_AI.RAW;
   SHOW TABLES IN SCHEMA INVENTRA_AI.CURATED;
   ```
5. Set `ETL_LOCAL_MODE=true` again for fast laptop demos if you want.

---

## 5) Frontend freshness

After any agent/eval re-run:

```powershell
python -m scripts.sync_frontend_data
```

Then refresh http://127.0.0.1:5173

---

## 6) Security

- [ ] Rotate Snowflake password if it was ever pasted/shared
- [ ] Never commit `.env`
- [ ] Prefer not using `ACCOUNTADMIN` for daily ETL
