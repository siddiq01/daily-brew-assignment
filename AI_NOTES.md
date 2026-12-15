# AI_NOTES.md — Checking & Directing the AI Coding Tool

## 3 Places Where the AI Got Something Wrong or Sub-Optimal (Caught & Fixed)

### 1. BM25 Retrieval Matched Filler Words & Diluted Shipping Matches (`brew_buddy.py`)
- **What went wrong:** In the first version of `KBRetriever`, `tokenize()` did not filter common English stopwords (`"the"`, `"is"`, `"who"`, `"how"`) and applied `SYNONYM_MAP` expansion to **both** the KB corpus and the query.
- **How it was caught:** Running an offline diagnostic across all 15 questions in `eval/questions.txt` showed two real failures:
  1. Off-topic `Q05` (*"Who won the IPL?"*) matched `kb-004`, `kb-002`, and `kb-003` solely on the word `"the"`.
  2. `Q12` (*"How long does shipping usually take and what is your return policy?"*) missed `kb-004` (which says *"ship"* and *"delivery"*) in the top 3 because expanding `"shipping"` inside `kb-014` and `kb-016` gave them double weight.
- **How it was fixed:** Added a `STOPWORDS` set and changed `tokenize(text, expand_synonyms=False)` so KB documents are indexed on their exact words while synonyms expand only on the user's query. Re-running the check made `Q05` return `[]` and brought `kb-004` into `Q12`'s top 3.

### 2. SQLite `UPPER(col)` Bypassed Indexes & Unclosed Connections Locked Windows Files (`part_c/db.py`)
- **What went wrong:**
  1. The initial SQL search used `UPPER(order_id) = UPPER(?) OR UPPER(awb) = UPPER(?)`, which prevents SQLite from using standard B-tree indexes.
  2. `init_db(force_rebuild=True)` called `os.remove(db_path)` after using `with sqlite3.connect(db_path) as conn:`, which commits transactions in Python but does **not** close the connection handle—causing `PermissionError: [WinError 32]` on Windows.
- **How it was caught:** Running `EXPLAIN QUERY PLAN` and an integration test hitting `POST /api/reset-demo` immediately surfaced the `WinError 32` crash.
- **How it was fixed:** Replaced `get_connection()` with a `@contextmanager` that explicitly calls `conn.close()` in `finally`, switched `force_rebuild` to `DROP TABLE IF EXISTS` instead of deleting the `.db` file, and normalized `order_id`/`awb` inputs to uppercase in Python (`EXPLAIN QUERY PLAN` then confirmed `MULTI-INDEX OR` using all 3 B-tree indexes).

### 3. Windows `cp1252` Encoding Crash on `results_baseline.json` (`baseline.py`)
- **What went wrong:** The starter code used `open("results_baseline.json", "w")` without `encoding="utf-8"` alongside `ensure_ascii=False`. On Windows, Python defaults to `cp1252`, which throws `UnicodeEncodeError` whenever an LLM reply contains `₹` or `–`.
- **How it was caught:** Reviewing file I/O paths for Windows compatibility before running the evaluation suite.
- **How it was fixed:** Explicitly passed `encoding="utf-8"` on every read/write `open()` call and guarded `glob.glob("kb/*")` with `os.path.isfile(path)` in `brew_buddy.py`.

---

## 1 Decision I Made Myself Against the AI's Suggestion (and Why)

- **Decision:** Chose **OpenAI (`gpt-4o` + `gpt-4o-mini`)** instead of the AI's initial suggestion to use a **free-tier provider (Google Gemini or Groq)** for Part B.
- **Why:** Even though Gemini/Groq free tiers cost ₹0, OpenAI's standard per-token pricing (`$2.50/$10.00` for `gpt-4o` vs. `$0.15/$0.60` for `gpt-4o-mini`) makes the baseline-vs-optimized cost comparison realistic for a production D2C assistant, and running all 15 questions still cost under ₹2 (well below the ₹200 budget).
