# AGENTS.md — Instructions & Context for AI Coding Tools

## Project Overview
This repository is the take-home assignment for **Daily Brew** (a fictional D2C coffee brand selling cold brew, coffee beans, and instant coffee online).
It contains:
1. **Part B (Root / `kb/` / `eval/`)**: "Brew Buddy" AI customer assistant optimization (baseline vs. optimized retrieval + routing + fast-path + caching).
2. **Part C (`part_c/`)**: "Where is my order?" internal support tool backed by SQLite, built on top of `orders.csv` (~1,000 rows) and `tickets.csv`.

## Repository Structure & Conventions
- `baseline.py` (at repo root): Keeps the provided starter code structure intact (`load_kb()`, `SYSTEM_PROMPT`, `call_llm()`, `answer()`, `results_baseline.json`). Do NOT delete or rewrite the baseline logic.
- `brew_buddy.py` (at repo root): Builds on `baseline.py` without modifying its behavior, adding retrieval, order-status fast-path, model routing, and caching.
- `kb/`: Flat folder containing Daily Brew knowledge base files (`kb-001.yaml` .. `kb-018.yaml`). Do NOT place subdirectories or non-KB files inside `kb/` because `baseline.py` reads `glob.glob("kb/*")`.
- `eval/`: `questions.txt` (15 test questions) and `expected.md` (1-line acceptance criteria per question).
- `part_c/`: Self-contained internal support web tool (`generate_orders.py`, `db.py`, `app.py`, `templates/index.html`, `data/orders.csv`, `data/tickets.csv`).

## Coding Style & Rules
1. **Simplicity first**: Write clean, readable, beginner-friendly Python using standard library features wherever sensible (`sqlite3`, `csv`, `json`, `re`, `pathlib`). Avoid over-engineering or heavy frameworks.
2. **No secrets in code**: Always read `OPENAI_API_KEY` from `.env` via `python-dotenv`. Never hardcode API keys.
3. **Honest measurements**: Always record real `input_tokens`, `output_tokens`, and wall-clock `latency_s` from actual API responses. Never fabricate or estimate numbers as measured results.
4. **Preserve sample data**: In Part C, keep the 4 original sample rows in `orders.csv` (`DB10231`–`DB10234`) and the 2 original sample rows in `tickets.csv` (`T501`–`T502`) intact when generating synthetic rows.
5. **Explainability**: Add brief docstrings and concise comments explaining *why* non-obvious logic exists (e.g., Hinglish synonym mapping, SQLite indexes, order-status guardrails).

## How to Run
- Part B Baseline: `python baseline.py`
- Part B Optimized: `python brew_buddy.py`
- Part C Data Setup & Web App: `python part_c/app.py` (auto-initializes SQLite from CSVs)
