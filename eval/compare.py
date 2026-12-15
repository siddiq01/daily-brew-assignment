"""
eval/compare.py: Compute honest token, latency, and ₹ cost metrics for Baseline vs. Mine.
"""

import json
import os

# Standard OpenAI on-demand pricing (USD per 1M tokens) and conversion rate used
USD_TO_INR = 85.0
PRICING_USD_PER_1M = {
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gpt-4.1": {"input": 2.00, "output": 8.00},
    "gpt-4.1-mini": {"input": 0.40, "output": 1.60},
    "gpt-4.1-nano": {"input": 0.10, "output": 0.40},
    "none": {"input": 0.0, "output": 0.0},
}


def row_cost_usd(row, default_model="gpt-4o"):
    model = row.get("model", default_model)
    rates = PRICING_USD_PER_1M.get(model, PRICING_USD_PER_1M[default_model])
    return (
        (row["input_tokens"] / 1_000_000) * rates["input"]
        + (row["output_tokens"] / 1_000_000) * rates["output"]
    )


def summarize(path, default_model):
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    n = len(rows)
    avg_in = sum(r["input_tokens"] for r in rows) / n
    avg_out = sum(r["output_tokens"] for r in rows) / n
    avg_lat = sum(r["latency_s"] for r in rows) / n
    total_cost_usd = sum(row_cost_usd(r, default_model=default_model) for r in rows)
    cost_per_1k_inr = (total_cost_usd / n) * 1000 * USD_TO_INR
    return {
        "count": n,
        "avg_in": round(avg_in, 1),
        "avg_out": round(avg_out, 1),
        "cost_per_1k_inr": round(cost_per_1k_inr, 2),
        "avg_lat": round(avg_lat, 2),
    }


if __name__ == "__main__":
    if not os.path.exists("results_baseline.json") or not os.path.exists("results_mine.json"):
        print("Run `python baseline.py` and `python brew_buddy.py` first.")
        raise SystemExit(1)

    baseline_model = os.getenv("OPENAI_BASELINE_MODEL", "gpt-4o")
    b = summarize("results_baseline.json", default_model=baseline_model)
    m = summarize("results_mine.json", default_model="gpt-4o-mini")

    print("| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers (out of 15) |")
    print("| :--- | ---: | ---: | ---: | ---: | :---: |")
    print(f"| Baseline | {b['avg_in']} | {b['avg_out']} | ₹{b['cost_per_1k_inr']} | {b['avg_lat']} | _score manually or run judge.py_ |")
    print(f"| Mine | {m['avg_in']} | {m['avg_out']} | ₹{m['cost_per_1k_inr']} | {m['avg_lat']} | _score manually or run judge.py_ |")
