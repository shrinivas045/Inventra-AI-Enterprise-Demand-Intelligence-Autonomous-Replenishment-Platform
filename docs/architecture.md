# Inventra AI — Final Architecture

## Diagram files (high resolution)

| File | Use |
|------|-----|
| [`inventra-ai-architecture.svg`](./inventra-ai-architecture.svg) | **Best quality** — vector, sharp at any zoom/print size |
| [`inventra-ai-architecture.png`](./inventra-ai-architecture.png) | Presentation / slides raster |

Open the **SVG** in a browser or Figma/Illustrator for posters and reports.

## Flow (plain English)

```text
11 Raw CSVs
   → S3 Raw (+ optional Snowflake RAW)
   → PySpark ETL (clean + join)
   → Features + Volatility Segmentation
   → S3 Curated (+ optional Snowflake CURATED)
   → XGBoost + Prophet + DeepAR
   → Dynamic Weighted Ensemble + Evaluation
   → Reorder Point / Quantity (Step 9)
   → Agent 1 Demand Forecast
   → Agent 2 Risk Explanation (Llama 3 / Ollama via MobaXterm :11434)
   → Agent 3 Reorder Decision (DeepSeek-R1 / Ollama)
   → Agent 4 Inventory Feedback → S3 Raw  (closes the loop)
   → React Planner UI (Today / Outlook / Why)
```

## Mermaid (editable in GitHub / Notion)

```mermaid
flowchart TB
  subgraph DATA["1 · Data"]
    CSV["11 Raw CSVs"]
    S3R["S3 Raw Bucket"]
    SFR["Snowflake RAW"]
    CSV --> S3R
    CSV --> SFR
  end

  subgraph ETL["2 · ETL and Features"]
    SP["PySpark ETL"]
    FE["Feature Engineering"]
    SEG["Volatility Segmentation"]
    S3C["S3 Curated + Snowflake CURATED"]
    S3R --> SP
    SFR --> SP
    SP --> FE --> SEG --> S3C
  end

  subgraph ML["3 · Models"]
    XGB["XGBoost"]
    PRO["Prophet"]
    DAR["DeepAR"]
    ENS["Weighted Ensemble"]
    EV["Evaluation sMAPE WAPE MAE"]
    ROP["Reorder Logic"]
    S3C --> XGB & PRO & DAR
    XGB & PRO & DAR --> ENS --> EV --> ROP
  end

  subgraph AG["4 · Agents"]
    A1["Agent 1 Demand Forecast"]
    A2["Agent 2 Explanation and Risk"]
    A3["Agent 3 Reorder Decision"]
    A4["Agent 4 Inventory Update"]
    GPU["Ollama on GPU via MobaXterm 11434"]
    ROP --> A1 --> A2 --> A3 --> A4
    GPU -.-> A2
    GPU -.-> A3
  end

  subgraph UX["5 · Experience and Loop"]
    UI["React Tailwind Planner UI"]
    A1 --> UI
    A2 --> UI
    A3 --> UI
    A4 -->|feedback CSV| S3R
  end
```
