"""
eval/judge.py (Bonus): LLM-as-a-judge evaluation against eval/expected.md.
Always inspect results manually as well to verify there are no false positives.
"""

import json
import os
import re
import sys

# Allow importing baseline from repo root when run as `python eval/judge.py`
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from baseline import call_llm  # noqa: E402


def load_expected(path="eval/expected.md"):
    criteria = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if re.match(r"^\d+\.\s", line.strip()):
                criteria.append(line.strip())
    return criteria


def judge_results(results_path, criteria, judge_model="gpt-4o-mini"):
    with open(results_path, encoding="utf-8") as f:
        rows = json.load(f)

    verdicts = []
    for idx, (row, expected) in enumerate(zip(rows, criteria), start=1):
        system = (
            "You are a strict QA evaluator for Daily Brew's AI assistant. "
            "Given the customer question, expected criteria, and assistant answer, "
            "reply ONLY with JSON: {\"good\": true/false, \"reason\": \"short explanation\"}."
        )
        user = (
            f"Question {idx}: {row['question']}\n"
            f"Expected criteria: {expected}\n"
            f"Assistant answer: {row['answer']}"
        )
        raw, _, _ = call_llm(system, user, model=judge_model)
        cleaned = raw.strip().strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError:
            parsed = {"good": False, "reason": f"Unparseable judge output: {raw}"}
        verdicts.append(
            {
                "q_num": idx,
                "question": row["question"],
                "good": bool(parsed.get("good")),
                "reason": parsed.get("reason", ""),
            }
        )
    return verdicts


if __name__ == "__main__":
    criteria = load_expected()
    report = {}
    for label, path in [("baseline", "results_baseline.json"), ("mine", "results_mine.json")]:
        if os.path.exists(path):
            verdicts = judge_results(path, criteria)
            good_count = sum(1 for v in verdicts if v["good"])
            report[label] = {"good_out_of_15": good_count, "verdicts": verdicts}
            print(f"{label}: {good_count}/{len(verdicts)} good answers")
    with open("results_judge.json", "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print("Saved detailed judge report to results_judge.json")
