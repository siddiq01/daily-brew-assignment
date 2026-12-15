"""
brew_buddy.py: Optimized version of Daily Brew's AI assistant.

Builds on baseline.py with four cost & latency optimizations:
1. Skip the LLM for personal order-status queries (fixed support handover, 0 tokens).
2. Exact/normalized query caching (0 tokens on repeated questions).
3. BM25 retrieval + Hinglish synonym expansion (sends top 3 KB entries instead of all 18).
4. Model routing (gpt-4o-mini by default; gpt-4o only for medical/angry escalations).
"""

import argparse
import glob
import json
import os
import re
import time
from dotenv import load_dotenv
from rank_bm25 import BM25Okapi

from baseline import call_llm

load_dotenv()

CACHE_PATH = ".brew_buddy_cache.json"

# Common English stopwords filtered out so off-topic queries don't match filler words like "the".
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "have", "how", "i", "if", "in", "is", "it", "my", "of",
    "on", "or", "our", "should", "take", "that", "the", "there", "this",
    "to", "was", "what", "when", "where", "which", "who", "will", "with",
    "you", "your",
}

# Lightweight Hinglish/domain synonym map so Hinglish queries match English KB entries.
SYNONYM_MAP = {
    "kitne": ["how", "many", "long"],
    "kitna": ["how", "much"],
    "din": ["days", "day", "weeks"],
    "chalega": ["last", "fresh", "expiry", "within", "storage"],
    "chalta": ["last", "fresh", "storage"],
    "rakhe": ["store", "storage", "refrigerated", "fridge"],
    "rakhna": ["store", "storage", "refrigerated"],
    "mein": ["in"],
    "hota": ["has", "have", "contains"],
    "hai": ["is"],
    "aur": ["and"],
    "kaise": ["how"],
    "banate": ["make", "brew", "dissolve", "prepare"],
    "banao": ["make", "brew", "prepare"],
    "hain": ["are"],
    "garbhvati": ["pregnancy", "pregnant", "doctor"],
    "dil": ["heart", "doctor"],
    "dawai": ["medication", "doctor"],
    "discount": ["offer", "code", "brew15", "bundle"],
    "flavour": ["flavours", "flavor", "flavors"],
    "flavor": ["flavours", "flavour", "flavors"],
    "cost": ["price", "mrp", "fee", "charge"],
    "shipping": ["ship", "delivery", "business", "days"],
    "return": ["returned", "refund", "replacement", "damaged"],
    "cafe": ["store", "shop", "location"],
}

# Tighter system prompt (same safety & grounding rules as baseline, fewer boilerplate tokens).
COMPACT_SYSTEM_PROMPT = """You are Brew Buddy, Daily Brew's friendly coffee assistant.
Answer concisely ONLY using the KB entries below. If the answer isn't there, say you're not sure and offer to connect to support. Never give medical advice.

KB:
{kb}"""

ORDER_ID_PATTERN = re.compile(r"\bDB\d{4,}\b", re.IGNORECASE)

PERSONAL_ORDER_PATTERNS = [
    re.compile(r"\bwhere\s+is\s+my\s+order\b", re.IGNORECASE),
    re.compile(r"\bmy\s+order\b.*\b(status|track|arrived|arrive|delayed|late|missing|stuck)\b", re.IGNORECASE),
    re.compile(r"\b(check|track|status\s+of)\b.*\border\b", re.IGNORECASE),
    re.compile(r"\border\b.*\bhasn'?t\s+arrived\b", re.IGNORECASE),
    re.compile(r"\bmera\s+order\b", re.IGNORECASE),
]

HIGH_RISK_PATTERNS = re.compile(
    r"\b(pregnan\w*|heart|medication|medicine|bp|blood\s+pressure|doctor|allergy|ridiculous|worst|scam|angry|furious|unacceptable)\b",
    re.IGNORECASE,
)


def parse_kb_entries(kb_dir="kb"):
    """Load each file in kb/ into structured {id, topic, text, raw} dicts."""
    entries = []
    for path in sorted(glob.glob(f"{kb_dir}/*")):
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as f:
            raw = f.read().strip()
        entry_id = os.path.splitext(os.path.basename(path))[0]
        topic = ""
        text = raw
        for line in raw.splitlines():
            stripped = line.strip()
            if stripped.startswith("- id:"):
                entry_id = stripped.split(":", 1)[1].strip()
            elif stripped.startswith("topic:"):
                topic = stripped.split(":", 1)[1].strip()
            elif stripped.startswith("text:"):
                text = stripped.split(":", 1)[1].strip()
        entries.append({"id": entry_id, "topic": topic, "text": text, "raw": raw})
    return entries


def tokenize(text, expand_synonyms=False):
    """Lowercase alphanumeric tokenizer with stopword removal and optional query synonym expansion."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    tokens = []
    for w in words:
        if w in STOPWORDS:
            continue
        tokens.append(w)
        if expand_synonyms and w in SYNONYM_MAP:
            tokens.extend(t for t in SYNONYM_MAP[w] if t not in STOPWORDS)
    return tokens


class KBRetriever:
    """BM25 retriever over the Daily Brew knowledge base."""

    def __init__(self, entries):
        self.entries = entries
        corpus = [tokenize(f"{e['topic']} {e['text']}", expand_synonyms=False) for e in entries]
        self.bm25 = BM25Okapi(corpus)

    def retrieve(self, query, top_k=3):
        query_tokens = tokenize(query, expand_synonyms=True)
        if not query_tokens or not self.entries:
            return []
        scores = self.bm25.get_scores(query_tokens)
        ranked = sorted(
            zip(scores, self.entries), key=lambda pair: pair[0], reverse=True
        )
        # Keep only entries with a positive match score (up to top_k)
        return [entry for score, entry in ranked[:top_k] if score > 0]


def is_personal_order_query(question):
    """
    Detect queries asking about a specific/personal order status.
    General policy questions (e.g., 'how long does shipping take') return False
    so they still get answered from the KB.
    """
    if ORDER_ID_PATTERN.search(question):
        return True
    return any(p.search(question) for p in PERSONAL_ORDER_PATTERNS)


def build_order_handover_reply(question):
    """Fixed zero-token reply for personal order tracking queries."""
    match = ORDER_ID_PATTERN.search(question)
    if match:
        order_id = match.group(0).upper()
        return (
            f"I'm sorry for the wait! I don't have live order tracking access here, "
            f"so I am handing over order {order_id} to our support team right away "
            f"to check the latest courier status for you."
        )
    return (
        "I'm sorry for the delay with your order! Please share your order number "
        "(for example, DB10231), and I will connect you straight to our support "
        "team so they can check the live tracking status for you."
    )


def normalize_question(question):
    """Normalize whitespace and punctuation for cache key matching."""
    return re.sub(r"[^a-z0-9\s]", "", question.lower()).strip()


def load_cache(cache_path=CACHE_PATH):
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_cache(cache, cache_path=CACHE_PATH):
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, ensure_ascii=False)


def choose_model(question):
    """Route sensitive/escalated queries to smart model; routine ones to fast mini model."""
    fast_model = os.getenv("OPENAI_FAST_MODEL", "gpt-4o-mini")
    smart_model = os.getenv("OPENAI_SMART_MODEL", "gpt-4o")
    if HIGH_RISK_PATTERNS.search(question):
        return smart_model
    return fast_model


def answer(question, retriever, cache=None, use_cache=True):
    start = time.time()

    # 1. Fast-path: personal order status queries skip the LLM entirely
    if is_personal_order_query(question):
        return {
            "question": question,
            "answer": build_order_handover_reply(question),
            "input_tokens": 0,
            "output_tokens": 0,
            "latency_s": round(time.time() - start, 4),
            "route": "skip_llm_order_handover",
            "model": "none",
            "retrieved_ids": [],
        }

    # 2. Cache check for repeated/near-identical questions
    cache_key = normalize_question(question)
    if use_cache and cache is not None and cache_key in cache:
        cached = cache[cache_key]
        return {
            "question": question,
            "answer": cached["answer"],
            "input_tokens": 0,
            "output_tokens": 0,
            "latency_s": round(time.time() - start, 4),
            "route": "cache_hit",
            "model": cached["model"],
            "retrieved_ids": cached.get("retrieved_ids", []),
        }

    # 3. Retrieve top-3 relevant KB entries
    top_entries = retriever.retrieve(question, top_k=3)
    if top_entries:
        kb_context = "\n".join(f"[{e['id']}] {e['text']}" for e in top_entries)
    else:
        kb_context = "(No matching knowledge base entries found.)"

    # 4. Route to small vs. large model
    model = choose_model(question)
    system_prompt = COMPACT_SYSTEM_PROMPT.format(kb=kb_context)
    text, tok_in, tok_out = call_llm(system_prompt, question, model=model)

    retrieved_ids = [e["id"] for e in top_entries]
    if use_cache and cache is not None:
        cache[cache_key] = {
            "answer": text,
            "model": model,
            "retrieved_ids": retrieved_ids,
        }

    return {
        "question": question,
        "answer": text,
        "input_tokens": tok_in,
        "output_tokens": tok_out,
        "latency_s": round(time.time() - start, 2),
        "route": f"retrieval+{model}",
        "model": model,
        "retrieved_ids": retrieved_ids,
    }


def main():
    parser = argparse.ArgumentParser(description="Run optimized Brew Buddy eval or a single question.")
    parser.add_argument(
        "-q",
        "--question",
        help="Ask a single live question instead of running the full 15-question eval.",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable reading/writing the query cache for a clean benchmark run.",
    )
    parser.add_argument(
        "--output",
        default="results_mine.json",
        help="Output JSON path (default: results_mine.json).",
    )
    args = parser.parse_args()

    entries = parse_kb_entries("kb")
    retriever = KBRetriever(entries)
    cache = None if args.no_cache else load_cache()

    if args.question:
        result = answer(args.question, retriever, cache=cache, use_cache=not args.no_cache)
        if not args.no_cache and cache is not None:
            save_cache(cache)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return

    with open("eval/questions.txt", encoding="utf-8") as f:
        questions = [q.strip() for q in f if q.strip()]

    results = [
        answer(q, retriever, cache=cache, use_cache=not args.no_cache)
        for q in questions
    ]

    if not args.no_cache and cache is not None:
        save_cache(cache)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print("done:", len(results), "questions ->", args.output)


if __name__ == "__main__":
    main()
