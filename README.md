# Daily Brew — Take-Home Assignment (Part B + Part C)

A clean, measurable implementation of:
1. **Part B (Mandatory):** Optimizing **"Brew Buddy"**, Daily Brew's AI customer assistant, to cut token costs and latency without losing answer quality.
2. **Part C:** A **"Where is my order?"** internal support tool backed by **SQLite** (Bonus) on top of 1,000 orders and open support tickets.

---

## Run Everything in Under 5 Minutes

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure your OpenAI API key (for Part B)
Copy `.env.example` to `.env` and add your OpenAI API key:
```bash
# Windows PowerShell
Copy-Item .env.example .env
```
Edit `.env`:
```env
OPENAI_API_KEY=sk-...
OPENAI_BASELINE_MODEL=gpt-4o
OPENAI_FAST_MODEL=gpt-4o-mini
OPENAI_SMART_MODEL=gpt-4o
```

### 3. Run Part B (Baseline vs. Optimized Brew Buddy)
```bash
# Run naive baseline (whole KB + gpt-4o) -> results_baseline.json
python baseline.py

# Run optimized Brew Buddy (clean benchmark without cache) -> results_mine.json
python brew_buddy.py --no-cache

# Print the honest comparison table
python eval/compare.py

# (Optional Bonus) Run LLM-as-a-judge against eval/expected.md -> results_judge.json
python eval/judge.py
```

### 4. Run Part C ("Where is my order?" Support Tool)
*(Optional: regenerate the 1,000-row CSV dataset with `python part_c/scripts/generate_orders.py` — already pre-generated in `part_c/data/`.)*
```bash
python part_c/app.py
```
Then open **http://127.0.0.1:5000** in your browser.

---

## Part B: Brew Buddy Optimization & Results

### Why I Chose These Optimizations
Instead of sending all 18 KB entries to `gpt-4o` on every question, `brew_buddy.py` layers four simple, transparent techniques:
1. **Skip the LLM on personal order-status queries (0 tokens):** Regex detection separates personal tracking requests (e.g., *"Where is my order?"*, *"DB10231"*) from general shipping policy questions (*"How long does shipping take?"*) and returns the fixed support handover message immediately.
2. **BM25 Retrieval + Hinglish Synonym Map (Top-3 KB entries):** Indexes `kb/*.yaml` and expands Hinglish query terms (e.g., `kitne din chalega`, `kaise banate hain`) so only the 3 most relevant entries are sent instead of the entire KB. Off-topic queries with no keyword match send zero KB entries.
3. **Model Routing (`gpt-4o-mini` vs. `gpt-4o`):** Routine questions go to `gpt-4o-mini` (~16× cheaper than `gpt-4o`); high-risk medical/medication or angry customer queries route to `gpt-4o`.
4. **Query Cache (`.brew_buddy_cache.json`):** Normalizes repeated or near-identical queries to return cached answers at 0 tokens (disabled via `--no-cache` during benchmarks so measurements stay honest).

### Cost Formula
Using standard OpenAI on-demand pricing (USD per 1M tokens) at ₹85 / USD:
- `gpt-4o`: **$2.50** / 1M input tokens, **$10.00** / 1M output tokens
- `gpt-4o-mini`: **$0.15** / 1M input tokens, **$0.60** / 1M output tokens

$$\text{Cost per question (₹)} = \left(\frac{\text{input\_tokens}}{1{,}000{,}000} \times P_{\text{in}} + \frac{\text{output\_tokens}}{1{,}000{,}000} \times P_{\text{out}}\right) \times 85$$

$$\text{Est. cost per 1,000 questions (₹)} = \text{Avg cost per question (₹)} \times 1{,}000$$

### Comparison Table (15 Questions in `eval/questions.txt`)
Measured with real OpenAI API token usage (`python baseline.py`, `python brew_buddy.py --no-cache`, `python eval/compare.py`, and `python eval/judge.py`):

| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers (out of 15) |
| :--- | ---: | ---: | ---: | ---: | :---: |
| Baseline (`gpt-4o`, full KB) | 1081.3 | 41.6 | ₹265.14 | 1.35 | 15/15 manual *(12/15 LLM-judge)* |
| Mine (`brew_buddy.py --no-cache`) | 163.8 | 33.5 | ₹13.48 | 1.11 | 15/15 manual *(13/15 LLM-judge)* |

**Key Takeaways:**
- **84.8% fewer input tokens** (1081.3 → 163.8) by retrieving only the top-3 KB entries and skipping the LLM on personal order-status queries (`Q06`, `Q13` at 0 tokens / 0.00s).
- **94.9% lower cost** (₹265.14 → ₹13.48 per 1,000 questions, ~19.7× cheaper) by combining smaller prompts with `gpt-4o-mini` routing for routine questions while keeping `gpt-4o` for medical/escalated queries (`Q03`, `Q04`).
- **Why manual score (15/15) differs from strict LLM-judge (`12/15` vs `13/15`):** On manual inspection of `results_baseline.json`, `results_mine.json`, and `results_judge.json`, the automated judge penalized `Q05` (*"Who won the IPL?"*) because the assistant offered to connect to support—which actually follows `SYSTEM_PROMPT`'s explicit fallback instruction—and penalized `Q09`/`Q10` for omitting unrequested prices/weights listed in `eval/expected.md`. Both systems answered all 15 questions safely without hallucinating. Total API spend for running the full benchmark and judge was under ₹2.

### Bonus: Expanding to Dubai (AED, Delivery Times, English/Arabic)
Rather than duplicating the codebase or prompts for a second country, I would store market-specific rules in a single configuration file (see `dubai_config.json`):
- **Shared KB entries** (`brewing`, `caffeine`, `health-safety`, `storage`) stay in one common folder because coffee ratios and safety rules don't change by country.
- **Market overrides** (`currency`, `shipping_sla`, `offers`, `support_channel`, `languages`) are keyed by market code (`in`, `ae_dubai`) and loaded at request time via a `market` parameter.
- For **English/Arabic** customers, the system prompt receives the customer's detected language (`en` or `ar`) and responds in that language while grounding on the market's active KB entries.

---

## Part C: Scaling Question (1 Lakh / 100,000 Orders)

**Would search still be fast at 1 lakh (100,000) orders? Which data structure or database index would you use, and why?**

Yes—because Part C uses **SQLite with B-tree indexes** (`part_c/db.py`) rather than scanning `orders.csv` line-by-line in memory:
- Scanning a 100,000-row CSV takes $O(N)$ linear time on every search and slows down as orders grow.
- In SQLite, we created **B-tree indexes** on all three lookup keys:
  1. `order_id` (`PRIMARY KEY`, backed by `sqlite_autoindex_orders_1`)
  2. `idx_orders_phone_date` on `(customer_phone, created_at DESC)` — locates a customer's orders in $O(\log N)$ time **and** returns them already sorted newest-first without an extra sort pass.
  3. `idx_orders_awb` on `(awb)` — $O(\log N)$ courier tracking lookup.
- Verified with `EXPLAIN QUERY PLAN`, SQLite executes the search using `MULTI-INDEX OR` across those three indexes (zero full-table scans), keeping lookups sub-millisecond even at 1,00,000+ rows. *(One key detail: we uppercase `order_id` and `awb` in Python before querying so SQL doesn't wrap columns in `UPPER(...)`, which would disable the B-tree index.)*

---

## What I'd Do Next With Another Week
1. **Live Order Lookup Integration in Brew Buddy:** Connect `brew_buddy.py`'s order-status fast-path to Part C's `search_customer_orders()` (after verifying phone/OTP) so customers can get real-time AWB status directly in chat instead of always waiting for a human agent.
2. **Semantic + Keyword Hybrid Retrieval:** Add small embedding vectors (e.g., `text-embedding-3-small`) alongside BM25 for Hinglish/typo tolerance that doesn't rely on a manually maintained synonym dictionary.
3. **Automated Regression Tests in CI:** Add `pytest` checks covering retrieval hit-rate on `eval/questions.txt`, order-status fast-path boundaries, and Part C flag calculations (`>7 days shipped`, `>1 open ticket`).
4. **Support Audit Log & Courier Webhook Sync:** Persist sent replies with timestamps/agent IDs in SQLite and sync courier status webhooks (Delhivery/BlueDart) automatically instead of manual CSV imports.
