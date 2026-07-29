"""
Inventra AI — Step 12: Agent 3 — Reorder Decision Agent (DeepSeek-R1).

What this agent does (plain English):
  1) Reads Agent 2 output (forecast + risk + inventory context)
  2) Adds lead_time_days (from Step 9 reorder table when available)
  3) Asks DeepSeek-R1 (via Ollama) for a reorder decision as JSON
  4) Parses the JSON (with a safe rule-based fallback if parsing fails)
  5) Saves CSV + JSON for Agent 4 (and for humans to review)

Expected LLM JSON shape:
  {
    "reorder_quantity": 12.5,
    "urgency": "Medium",
    "explanation": "short reason a human can read"
  }

Urgency values we accept: Low / Medium / High / Urgent

If the GPU tunnel is OFF or the model is missing, we still finish the step
with the same Step 9-style math so you can keep testing locally.

How to run:
  python -m src.agents.agent3_reorder_decision
"""

import json
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from src.utils.config import load_config
from src.utils.llm_client import call_llm, is_ollama_reachable, parse_ollama_host_port

# ---------------------------------------------------------------------------
# Prompt template (tune later without rewriting the agent logic)
# ---------------------------------------------------------------------------
REORDER_PROMPT_TEMPLATE = """
You are a retail replenishment planner.

Product: {product_id}
Store: {store_id}
As-of date: {as_of_date}
Segment: {segment}
Risk color (from Agent 2): {risk_color}
Risk reason: {risk_reason}
Agent 2 explanation: {explanation}

Adjusted 7-day demand forecast: {adjusted_forecast_7day}
Average daily adjusted forecast: {avg_daily_adjusted}
Current inventory (stock): {current_inventory}
Safety stock: {safety_stock}
Supplier lead time (days): {lead_time_days}
Festival/holiday active?: {is_festival}/{is_holiday} (name: {holiday_name})
Promotion active?: {is_promotion} (discount pct: {promo_discount_pct})

Task:
Decide a reorder quantity and urgency for this product-store.
Use only the facts above. Do not invent numbers.

Reply with ONLY valid JSON (no markdown fences), exactly like:
{{
  "reorder_quantity": 0.0,
  "urgency": "Low",
  "explanation": "one or two short sentences"
}}

urgency must be one of: Low, Medium, High, Urgent
reorder_quantity must be a number >= 0
""".strip()

SYSTEM_PROMPT = (
    "You are a careful inventory reorder assistant. "
    "Always reply with a single JSON object and nothing else."
)

VALID_URGENCIES = ("Low", "Medium", "High", "Urgent")


class ReorderDecisionAgent:
    """
    Agent 3: turn forecast + risk into reorder quantity + urgency.

    Inputs (via __init__):
      config — dictionary from load_config()

    Main method:
      run() — loads Agent 2 output, decides per row, saves files, returns DataFrame
    """

    def __init__(self, config):
        """
        Store config and folder paths.

        Input:
          config — dict from load_config()
        """
        self.config = config
        self.project_root = Path(config["PROJECT_ROOT"])
        self.agent2_json = (
            self.project_root
            / "data"
            / "curated"
            / "agents"
            / "agent2_explanation_risk"
            / "agent2_explanation_risk.json"
        )
        self.reorder_csv = (
            self.project_root
            / "data"
            / "curated"
            / "inventory_logic"
            / "reorder_decisions.csv"
        )
        self.out_dir = (
            self.project_root
            / "data"
            / "curated"
            / "agents"
            / "agent3_reorder_decision"
        )

    def load_agent2_rows(self):
        """
        Load Agent 2 JSON list.

        Output:
          pandas DataFrame
        """
        print("Step 12a: loading Agent 2 explanation/risk rows ...")
        if not self.agent2_json.exists():
            raise FileNotFoundError(
                f"Missing: {self.agent2_json}\n"
                "Fix: python -m src.agents.agent2_explanation_risk"
            )
        with open(self.agent2_json, "r", encoding="utf-8") as f:
            records = json.load(f)
        df = pd.DataFrame(records)
        print(f"  Loaded {len(df)} rows from Agent 2")
        return df

    def load_lead_times(self):
        """
        Load lead_time_days from Step 9 reorder table when available.

        Output:
          DataFrame with product_id, store_id, lead_time_days
          or empty DataFrame if Step 9 file is missing
        """
        print("Step 12b: loading lead_time_days (Step 9 if present) ...")
        if not self.reorder_csv.exists():
            print("  Step 9 file missing — will default lead_time_days=7")
            return pd.DataFrame(columns=["product_id", "store_id", "lead_time_days"])

        df = pd.read_csv(self.reorder_csv)
        needed = ["product_id", "store_id", "lead_time_days"]
        for col in needed:
            if col not in df.columns:
                print(f"  WARNING: {self.reorder_csv} missing {col}")
                return pd.DataFrame(columns=needed)
        print(f"  Loaded lead times for {len(df)} product-stores")
        return df[needed]

    def rule_based_decision(self, row):
        """
        Same spirit as Step 9 math — used when LLM is down or JSON is bad.

        Input:
          row — one merged Agent 2 record (with lead_time_days)
        Output:
          dict with reorder_quantity, urgency, explanation, decision_source
        """
        inventory = float(row.get("current_inventory", 0) or 0)
        safety = float(row.get("safety_stock", 0) or 0)
        forecast_7 = float(row.get("adjusted_forecast_7day", 0) or 0)
        avg_daily = float(row.get("avg_daily_adjusted", 0) or 0)
        lead = float(row.get("lead_time_days", 7) or 7)
        risk = str(row.get("risk_color", "Green"))

        lead_time_demand = avg_daily * lead
        reorder_point = lead_time_demand + safety
        # Never order a negative quantity
        qty = max(0.0, forecast_7 + safety - inventory)

        # Urgency from risk + stock vs reorder point
        if risk == "Red" or inventory <= safety:
            urgency = "Urgent"
        elif risk == "Yellow" or inventory <= reorder_point:
            if qty > 0:
                urgency = "High"
            else:
                urgency = "Medium"
        elif qty > 0:
            urgency = "Medium"
        else:
            urgency = "Low"

        explanation = (
            f"Rule-based: lead-time demand={lead_time_demand:.2f}, "
            f"reorder_point={reorder_point:.2f}, "
            f"qty=max(0, forecast7+safety-inventory)={qty:.2f}, "
            f"risk={risk}."
        )
        return {
            "reorder_quantity": round(qty, 4),
            "urgency": urgency,
            "decision_explanation": explanation,
            "decision_source": "rule_based_fallback",
            "lead_time_demand": round(lead_time_demand, 4),
            "reorder_point": round(reorder_point, 4),
        }

    def extract_json_object(self, text):
        """
        Pull the first {...} JSON object out of an LLM reply.

        Input:
          text — raw model string (may include thinking text)
        Output:
          dict or None
        """
        if text is None:
            return None
        raw = str(text).strip()
        # Fast path: whole reply is already JSON
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass

        # Slow path: find the first brace block
        match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            return None
        return None

    def normalize_llm_decision(self, data, fallback):
        """
        Validate LLM JSON fields; fill gaps from rule-based fallback.

        Inputs:
          data     — parsed dict from the model (or None)
          fallback — rule_based_decision() dict
        Output:
          cleaned decision dict
        """
        if not isinstance(data, dict):
            return fallback

        out = dict(fallback)
        out["decision_source"] = "deepseek_ollama"

        # reorder_quantity
        try:
            qty = float(data.get("reorder_quantity", fallback["reorder_quantity"]))
            if qty < 0:
                qty = 0.0
            out["reorder_quantity"] = round(qty, 4)
        except (TypeError, ValueError):
            pass

        # urgency
        urgency = str(data.get("urgency", fallback["urgency"])).strip().title()
        # Map common variants
        if urgency.lower() == "urgent":
            urgency = "Urgent"
        if urgency not in VALID_URGENCIES:
            urgency = fallback["urgency"]
        out["urgency"] = urgency

        # explanation (keep model's words for human review)
        expl = data.get("explanation") or data.get("decision_explanation")
        if expl and str(expl).strip():
            out["decision_explanation"] = str(expl).strip()
        else:
            out["decision_explanation"] = fallback["decision_explanation"]
            out["decision_source"] = "deepseek_ollama_partial"

        # Keep raw LLM text separately when provided by caller
        return out

    def decide_one_row(self, row, use_llm=True):
        """
        Build prompt, call DeepSeek when possible, always return a decision.

        Inputs:
          row     — one Agent 2 record (+ lead_time_days)
          use_llm — False skips Ollama
        Output:
          dict ready for Agent 4
        """
        fallback = self.rule_based_decision(row)

        prompt = REORDER_PROMPT_TEMPLATE.format(
            product_id=row.get("product_id", ""),
            store_id=row.get("store_id", ""),
            as_of_date=row.get("as_of_date", ""),
            segment=row.get("segment", ""),
            risk_color=row.get("risk_color", ""),
            risk_reason=row.get("risk_reason", ""),
            explanation=row.get("explanation", ""),
            adjusted_forecast_7day=row.get("adjusted_forecast_7day", 0),
            avg_daily_adjusted=row.get("avg_daily_adjusted", 0),
            current_inventory=row.get("current_inventory", 0),
            safety_stock=row.get("safety_stock", 0),
            lead_time_days=row.get("lead_time_days", 7),
            is_festival=row.get("is_festival", 0),
            is_holiday=row.get("is_holiday", 0),
            holiday_name=row.get("holiday_name", "") or "none",
            is_promotion=row.get("is_promotion", 0),
            promo_discount_pct=row.get("promo_discount_pct", 0),
        )

        llm_text = None
        if use_llm:
            llm_text = call_llm(
                prompt,
                model_name=self.config["DEEPSEEK_MODEL_NAME"],
                system_prompt=SYSTEM_PROMPT,
                config=self.config,
            )

        parsed = self.extract_json_object(llm_text)
        decision = self.normalize_llm_decision(parsed, fallback)
        if llm_text and not parsed:
            # Model replied but JSON was unusable — keep raw text for debugging
            decision["decision_source"] = "rule_based_fallback"
            decision["llm_raw_response"] = str(llm_text)[:2000]
        else:
            decision["llm_raw_response"] = (
                str(llm_text)[:2000] if llm_text else ""
            )

        out = dict(row)
        out["purchase_order_date"] = date.today().isoformat()
        out["reorder_quantity"] = decision["reorder_quantity"]
        out["urgency"] = decision["urgency"]
        out["decision_explanation"] = decision["decision_explanation"]
        out["decision_source"] = decision["decision_source"]
        out["lead_time_demand"] = decision.get("lead_time_demand", 0)
        out["reorder_point"] = decision.get("reorder_point", 0)
        out["llm_raw_response"] = decision.get("llm_raw_response", "")
        return out

    def save_outputs(self, result_df):
        """
        Save CSV + JSON for Agent 4.

        Output:
          (csv_path, json_path)
        """
        print("Step 12d: saving Agent 3 outputs ...")
        self.out_dir.mkdir(parents=True, exist_ok=True)

        csv_path = self.out_dir / "agent3_reorder_decision.csv"
        json_path = self.out_dir / "agent3_reorder_decision.json"

        result_df.to_csv(csv_path, index=False)
        print(f"  Saved CSV:  {csv_path}")

        records = result_df.to_dict(orient="records")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2)
        print(f"  Saved JSON: {json_path}")
        return csv_path, json_path

    def run(self):
        """
        Full Agent 3 pipeline.

        Output:
          pandas DataFrame of reorder decisions
        """
        print("=" * 60)
        print("Inventra AI - Step 12: Agent 3 Reorder Decision")
        print("=" * 60)

        agent2_df = self.load_agent2_rows()
        lead_df = self.load_lead_times()

        print("Step 12c: merging lead times onto Agent 2 rows ...")
        if len(lead_df) > 0:
            merged = agent2_df.merge(
                lead_df,
                on=["product_id", "store_id"],
                how="left",
            )
        else:
            merged = agent2_df.copy()
            merged["lead_time_days"] = 7.0

        # Fill missing lead times with a beginner default
        merged["lead_time_days"] = merged["lead_time_days"].fillna(7.0)
        print(f"  Rows ready for decisions: {len(merged)}")

        host, port = parse_ollama_host_port(self.config["OLLAMA_BASE_URL"])
        use_llm = is_ollama_reachable(host=host, port=port)
        if not use_llm:
            print(
                f"Can't reach the GPU server on port {port} — "
                "open MobaXterm and click 'Start all tunnels', then try again."
            )
            print("  Continuing with rule-based reorder decisions for this run.")

        results = []
        total = len(merged)
        for i, (_, row) in enumerate(merged.iterrows(), start=1):
            print(
                f"  [{i}/{total}] {row['product_id']} / {row['store_id']} ..."
            )
            results.append(self.decide_one_row(row, use_llm=use_llm))

        result_df = pd.DataFrame(results)
        csv_path, json_path = self.save_outputs(result_df)

        print("\nUrgency counts:")
        print(result_df["urgency"].value_counts().to_string())

        print("\nPreview (first 5 rows):")
        preview_cols = [
            "product_id",
            "store_id",
            "risk_color",
            "reorder_quantity",
            "urgency",
            "decision_source",
        ]
        print(result_df[preview_cols].head(5).to_string(index=False))

        print("\nStep 12 complete.")
        print(f"Agent 4 can read: {json_path}")
        return result_df


def main():
    """
    Script entry point.

    Output:
      Exit code 0 on success, 1 on failure
    """
    try:
        config = load_config()
        agent = ReorderDecisionAgent(config)
        agent.run()
        return 0
    except Exception as error:
        print("ERROR in Agent 3:", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
