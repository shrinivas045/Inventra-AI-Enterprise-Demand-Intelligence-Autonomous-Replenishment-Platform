"""
Inventra AI — Step 11: Agent 2 — Demand-Shift Explanation & Risk Classification.

What this agent does (plain English):
  1) Reads Agent 1's adjusted forecasts (JSON)
  2) For each product-store, builds a short business prompt
  3) Asks Llama 3 (via Ollama + MobaXterm tunnel) for a plain-English explanation
  4) Classifies risk as Green / Yellow / Red
  5) Saves CSV + JSON for Agent 3

Risk colors (beginner definitions):
  Green  = forecast looks stable AND inventory looks healthy
  Yellow = moderate uncertainty OR borderline stock
  Red    = high stockout risk (or severe demand swing with thin stock)

If the GPU tunnel is OFF, we still finish the step with a rule-based
explanation + risk score so you can keep testing the pipeline locally.
Start MobaXterm → "Start all tunnels" when you want real Llama 3 text.

How to run:
  python -m src.agents.agent2_explanation_risk
"""

import json
import sys
from pathlib import Path

import pandas as pd

from src.utils.config import load_config
from src.utils.llm_client import call_llm, is_ollama_reachable, parse_ollama_host_port

# ---------------------------------------------------------------------------
# Prompt template (tune this wording later without rewriting the agent logic)
# Placeholders use Python .format(...) keys.
# ---------------------------------------------------------------------------
EXPLANATION_PROMPT_TEMPLATE = """
You are helping a retail inventory planner.

Product: {product_id}
Store: {store_id}
As-of date: {as_of_date}
Segment: {segment}

Recent avg daily sales (last 7 days): {recent_avg_daily_sales}
Prior avg daily sales (7 days before that): {prior_avg_daily_sales}
Sales % change (recent vs prior): {sales_pct_change_recent_vs_prior}%

Adjusted 7-day demand forecast: {adjusted_forecast_7day}
Average daily adjusted forecast: {avg_daily_adjusted}
Current inventory: {current_inventory}
Safety stock: {safety_stock}

Promotion active?: {is_promotion} (discount pct: {promo_discount_pct})
Festival/holiday active?: {is_festival}/{is_holiday} (name: {holiday_name})
Forecast adjustment reasons from Agent 1: {adjustment_reasons}

Task:
Write 2-4 short sentences in simple business English explaining whether demand
is rising, falling, or stable — and WHY (promo, festival, segment, recent trend).
Do NOT invent facts that are not listed above. Do not use bullet points.
""".strip()

SYSTEM_PROMPT = (
    "You are a helpful retail inventory assistant. "
    "Explain demand changes in plain English for store managers."
)


class ExplanationRiskAgent:
    """
    Agent 2: explain demand shifts and assign Green/Yellow/Red risk.

    Inputs (via __init__):
      config — dictionary from load_config()

    Main method:
      run() — loads Agent 1 output, scores each row, saves files, returns DataFrame
    """

    def __init__(self, config):
        """
        Store config and folder paths.

        Input:
          config — dict from load_config()
        """
        self.config = config
        self.project_root = Path(config["PROJECT_ROOT"])
        self.agent1_json = (
            self.project_root
            / "data"
            / "curated"
            / "agents"
            / "agent1_demand_forecast"
            / "agent1_demand_forecast.json"
        )
        self.out_dir = (
            self.project_root
            / "data"
            / "curated"
            / "agents"
            / "agent2_explanation_risk"
        )

    def load_agent1_forecasts(self):
        """
        Load Agent 1 JSON list.

        Output:
          pandas DataFrame
        """
        print("Step 11a: loading Agent 1 forecasts ...")
        if not self.agent1_json.exists():
            raise FileNotFoundError(
                f"Missing: {self.agent1_json}\n"
                "Fix: python -m src.agents.agent1_demand_forecast"
            )
        with open(self.agent1_json, "r", encoding="utf-8") as f:
            records = json.load(f)
        df = pd.DataFrame(records)
        print(f"  Loaded {len(df)} product-store rows from Agent 1")
        return df

    def rule_based_risk(self, row):
        """
        Simple inventory + demand-swing rules for Green / Yellow / Red.

        Input:
          row — one Agent 1 record (Series or dict-like)
        Output:
          (risk_color, risk_reason) where risk_color is Green/Yellow/Red
        """
        inventory = float(row.get("current_inventory", 0) or 0)
        safety = float(row.get("safety_stock", 0) or 0)
        avg_daily = float(row.get("avg_daily_adjusted", 0) or 0)
        pct = float(row.get("sales_pct_change_recent_vs_prior", 0) or 0)
        segment = str(row.get("segment", "General"))
        is_promo = int(row.get("is_promotion", 0) or 0)
        is_fest = int(row.get("is_festival", 0) or 0) or int(row.get("is_holiday", 0) or 0)

        # Days of cover = how many days current stock lasts at forecast pace
        if avg_daily > 0:
            days_cover = inventory / avg_daily
        else:
            days_cover = 999.0

        # Red: stockout danger
        if inventory <= safety:
            return "Red", "current_inventory_at_or_below_safety_stock"
        if days_cover < 3:
            return "Red", f"only_{days_cover:.1f}_days_of_cover"
        if abs(pct) >= 40 and days_cover < 10:
            return "Red", "large_demand_swing_with_thin_cover"

        # Yellow: watch list
        yellow_reasons = []
        if days_cover < 7:
            yellow_reasons.append(f"borderline_cover_{days_cover:.1f}_days")
        if abs(pct) >= 20:
            yellow_reasons.append("moderate_demand_swing")
        if segment.lower() == "volatile":
            yellow_reasons.append("volatile_segment")
        if is_promo == 1:
            yellow_reasons.append("active_promotion")
        if is_fest == 1:
            yellow_reasons.append("festival_or_holiday")

        if yellow_reasons:
            return "Yellow", ";".join(yellow_reasons)

        return "Green", "stable_forecast_and_healthy_inventory"

    def rule_based_explanation(self, row, risk_color, risk_reason):
        """
        Fallback explanation when Llama 3 is unreachable.

        Inputs:
          row / risk_color / risk_reason
        Output:
          plain English string
        """
        pct = float(row.get("sales_pct_change_recent_vs_prior", 0) or 0)
        if pct > 5:
            trend = f"rising about {pct:.1f}% vs the prior week"
        elif pct < -5:
            trend = f"falling about {abs(pct):.1f}% vs the prior week"
        else:
            trend = "roughly stable vs the prior week"

        bits = [
            (
                f"Demand for product {row['product_id']} at store {row['store_id']} "
                f"looks {trend}."
            ),
            (
                f"The adjusted 7-day forecast is {row['adjusted_forecast_7day']} units "
                f"with current inventory {row['current_inventory']}."
            ),
        ]
        if int(row.get("is_promotion", 0) or 0) == 1:
            bits.append(
                f"A promotion is active (discount {row.get('promo_discount_pct', 0)}%)."
            )
        if int(row.get("is_festival", 0) or 0) == 1 or int(row.get("is_holiday", 0) or 0) == 1:
            name = row.get("holiday_name", "") or "a holiday/festival"
            bits.append(f"Calendar context includes {name}.")
        bits.append(f"Risk rating is {risk_color} ({risk_reason}).")
        return " ".join(bits)

    def explain_one_row(self, row, use_llm=True):
        """
        Build prompt, call Llama 3 when possible, always attach risk.

        Inputs:
          row     — one Agent 1 record
          use_llm — False skips Ollama (tunnel already known down)
        Output:
          dict with explanation + risk fields for Agent 3
        """
        risk_color, risk_reason = self.rule_based_risk(row)

        prompt = EXPLANATION_PROMPT_TEMPLATE.format(
            product_id=row.get("product_id", ""),
            store_id=row.get("store_id", ""),
            as_of_date=row.get("as_of_date", ""),
            segment=row.get("segment", ""),
            recent_avg_daily_sales=row.get("recent_avg_daily_sales", 0),
            prior_avg_daily_sales=row.get("prior_avg_daily_sales", 0),
            sales_pct_change_recent_vs_prior=row.get(
                "sales_pct_change_recent_vs_prior", 0
            ),
            adjusted_forecast_7day=row.get("adjusted_forecast_7day", 0),
            avg_daily_adjusted=row.get("avg_daily_adjusted", 0),
            current_inventory=row.get("current_inventory", 0),
            safety_stock=row.get("safety_stock", 0),
            is_promotion=row.get("is_promotion", 0),
            promo_discount_pct=row.get("promo_discount_pct", 0),
            is_festival=row.get("is_festival", 0),
            is_holiday=row.get("is_holiday", 0),
            holiday_name=row.get("holiday_name", "") or "none",
            adjustment_reasons=row.get("adjustment_reasons", "none"),
        )

        llm_text = None
        if use_llm:
            llm_text = call_llm(
                prompt,
                model_name=self.config["LLAMA3_MODEL_NAME"],
                system_prompt=SYSTEM_PROMPT,
                config=self.config,
            )

        if llm_text and str(llm_text).strip():
            explanation = str(llm_text).strip()
            explanation_source = "llama3_ollama"
        else:
            explanation = self.rule_based_explanation(row, risk_color, risk_reason)
            explanation_source = "rule_based_fallback"

        # Carry forward Agent 1 fields Agent 3 will need
        out = dict(row)
        out["risk_color"] = risk_color
        out["risk_reason"] = risk_reason
        out["explanation"] = explanation
        out["explanation_source"] = explanation_source
        return out

    def save_outputs(self, result_df):
        """
        Save CSV + JSON for Agent 3.

        Output:
          (csv_path, json_path)
        """
        print("Step 11c: saving Agent 2 outputs ...")
        self.out_dir.mkdir(parents=True, exist_ok=True)

        csv_path = self.out_dir / "agent2_explanation_risk.csv"
        json_path = self.out_dir / "agent2_explanation_risk.json"

        result_df.to_csv(csv_path, index=False)
        print(f"  Saved CSV:  {csv_path}")

        records = result_df.to_dict(orient="records")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2)
        print(f"  Saved JSON: {json_path}")
        return csv_path, json_path

    def run(self):
        """
        Full Agent 2 pipeline.

        Output:
          pandas DataFrame with explanations + risk colors
        """
        print("=" * 60)
        print("Inventra AI - Step 11: Agent 2 Explanation & Risk")
        print("=" * 60)

        agent1_df = self.load_agent1_forecasts()

        # One tunnel check up front (avoids repeating the same warning 10 times)
        host, port = parse_ollama_host_port(self.config["OLLAMA_BASE_URL"])
        use_llm = is_ollama_reachable(host=host, port=port)
        if not use_llm:
            print(
                f"Can't reach the GPU server on port {port} — "
                "open MobaXterm and click 'Start all tunnels', then try again."
            )
            print("  Continuing with rule-based explanations for this run.")

        print("Step 11b: explaining each product-store (Llama 3 when available) ...")
        results = []
        total = len(agent1_df)
        for i, (_, row) in enumerate(agent1_df.iterrows(), start=1):
            print(
                f"  [{i}/{total}] {row['product_id']} / {row['store_id']} ..."
            )
            results.append(self.explain_one_row(row, use_llm=use_llm))

        result_df = pd.DataFrame(results)
        csv_path, json_path = self.save_outputs(result_df)

        print("\nRisk counts:")
        print(result_df["risk_color"].value_counts().to_string())

        print("\nPreview (first 5 rows):")
        preview_cols = [
            "product_id",
            "store_id",
            "risk_color",
            "risk_reason",
            "explanation_source",
        ]
        print(result_df[preview_cols].head(5).to_string(index=False))

        print("\nStep 11 complete.")
        print(f"Agent 3 can read: {json_path}")
        return result_df


def main():
    """
    Script entry point.

    Output:
      Exit code 0 on success, 1 on failure
    """
    try:
        config = load_config()
        agent = ExplanationRiskAgent(config)
        agent.run()
        return 0
    except Exception as error:
        print("ERROR in Agent 2:", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
