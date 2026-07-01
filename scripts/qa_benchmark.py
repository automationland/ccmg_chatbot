#!/usr/bin/env python3
"""
CCMG QA RAG Benchmark — 3-agent pipeline.

Usage:
    python scripts/qa_benchmark.py [--limit N] [--search-type dense|hybrid]
                                    [--top-k 1] [--output-dir notebooks/results]

Pipeline:
  1. Parser (Python)        — read CSV → QAEntry list
  2. Extracter Agent (LLM)  — clean question text
  3. Search Agent (Vector)  — embed → Qdrant qa_test → explanation + legal_ref
  4. Combiner Agent (LLM)   — infer correct choice from explanation
  5. Benchmark              — compare output vs Đáp án đúng → accuracy
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional

# ── Project bootstrap ──────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
os.chdir(PROJECT_ROOT)
sys.path.insert(0, str(PROJECT_ROOT))

from langchain_core.caches import InMemoryCache
from langchain_core.embeddings import Embeddings
from langchain_core.globals import set_llm_cache
from langchain_core.messages import HumanMessage, SystemMessage
try:
    from langchain_redis import RedisSemanticCache
    HAS_REDISEARCH = True
except Exception:
    HAS_REDISEARCH = False

from app.config.settings import get_settings
from app.services.qdrant_qa_service import QdrantQAService, get_qa_service
from app.agents.llm_provider import build_llm
from app.services.embedding_service import EmbeddingService


# ── BGE-M3 LangChain Embeddings wrapper (our model, LangChain interface) ──────

class BGE3Embeddings(Embeddings):
    """Wraps our EmbeddingService (BGE-M3, 1024-dim) into LangChain's Embeddings interface
    so RedisSemanticCache can use our local model instead of OpenAI."""

    def __init__(self):
        self._svc = EmbeddingService()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._svc.encode(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._svc.encode_single(text)


# ── Data models ────────────────────────────────────────────────────────────────

@dataclass
class QAEntry:
    """One parsed row from the CSV."""
    stt: int
    question: str
    choices: dict[str, str]
    correct_answer: str
    explanation: str
    legal_term: str
    raw_row: dict[str, str]


@dataclass
class PipelineResult:
    """Output of the full 3-agent pipeline for one question."""
    stt: int
    question: str
    clean_question: str
    correct_answer: str
    pipeline_output: str
    match: bool
    qdrant_score: float | None = None
    latency_extracter_ms: float = 0.0
    latency_search_ms: float = 0.0
    latency_combiner_ms: float = 0.0
    total_latency_ms: float = 0.0
    error: str | None = None


# ── RedisSemanticCache (LLM-level cache via set_llm_cache) ───────────────────

def init_semantic_cache(redis_url: str = "redis://localhost:6379",
                        distance_threshold: float = 0.1) -> RedisSemanticCache:
    """Build and wire RedisSemanticCache using our BGE-M3 embeddings, then
    install it as the global LangChain LLM cache so agent LLM calls are
    deduplicated automatically."""
    embeddings = BGE3Embeddings()
    sc = RedisSemanticCache(
        embeddings=embeddings,
        redis_url=redis_url,
        distance_threshold=distance_threshold,
    )
    set_llm_cache(sc)
    return sc


# ── Step 1: Parser ─────────────────────────────────────────────────────────────

def _normalize_key(s: str) -> str:
    """Strip all whitespace and normalize unicode for fuzzy key matching."""
    import unicodedata
    s = s.strip()
    s = s.replace(" ", "").replace("\n", "").replace("\r", "")
    return unicodedata.normalize("NFC", s)


def _find_key(keys: list[str], *prefixes: str) -> str | None:
    """Find first key whose normalized form starts with any normalized *prefixes."""
    norm_prefixes = [_normalize_key(p) for p in prefixes]
    for k in keys:
        if not k:
            continue
        norm_k = _normalize_key(k)
        for np in norm_prefixes:
            if norm_k.startswith(np):
                return k
    return None


PARSE_OPTIONS_RE = re.compile(r"^([A-E])[\).\s]\s*(.*)", re.MULTILINE)


def parse_choices(text: str | None) -> dict[str, str]:
    """Extract A/B/C/D → text dict from a choices string."""
    choices: dict[str, str] = {}
    if not text or not text.strip():
        return choices
    for m in PARSE_OPTIONS_RE.finditer(text):
        choices[m.group(1)] = m.group(2).strip()
    return choices


def parse_csv(path: str | Path, limit: int | None = None) -> list[QAEntry]:
    """Read CSV and return up to *limit* QAEntry objects (None = all)."""
    entries: list[QAEntry] = []

    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    keys = list(rows[0].keys()) if rows else []

    # Locate relevant columns by prefix matching (handles trailing spaces, diacritics)
    col_question = _find_key(keys, "Câu Hỏi", "Câu hỏi", "CÂU HỎI")
    col_choices = _find_key(keys, "Đáp án", "ĐÁP ÁN")
    col_correct = _find_key(keys, "Đáp án đúng", "ĐÁP ÁN ĐÚNG", "Dap an dung")
    col_explanation = _find_key(keys, "Chốt", "CHỐT")
    col_term = _find_key(keys, "Thuật ngữ", "THUẬT NGỮ", "Thuat ngu")

    if not col_question:
        print("[ERROR] Cannot find 'Câu Hỏi' column. Available keys:")
        for k in keys:
            print(f"  [{repr(k)}]")
        sys.exit(1)

    for i, row in enumerate(rows):
        if limit is not None and i >= limit:
            break

        question = (row.get(col_question) or "").strip()
        if not question:
            continue

        # Choices: try Đáp án column first, then explanation, then scan all
        choices_raw = (row.get(col_choices) or "").strip() if col_choices else ""
        choices = parse_choices(choices_raw)

        explanation = (row.get(col_explanation) or "").strip() if col_explanation else ""
        if not choices and explanation:
            choices = parse_choices(explanation)

        if not choices:
            for k in keys:
                if k in (col_question, col_correct, col_explanation, col_term):
                    continue
                choices = parse_choices(str(row.get(k, "")))
                if choices:
                    break

        correct_answer = (row.get(col_correct) or "").strip().upper() if col_correct else ""
        legal_term = (row.get(col_term) or "").strip() if col_term else ""

        entries.append(QAEntry(
            stt=int(row.get("STT", i + 1)),
            question=question,
            choices=choices,
            correct_answer=correct_answer,
            explanation=explanation,
            legal_term=legal_term,
            raw_row=dict(row),
        ))

    return entries


# ── Agent prompts ──────────────────────────────────────────────────────────────

EXTRACTER_SYSTEM_PROMPT = (
    "You are a data extractor for Vietnamese legal exam questions. "
    "Given a question and its answer choices, extract and return ONLY the cleaned question text. "
    "Remove any stray formatting, extra whitespace, or artifacts. "
    "Do NOT include the choices or any extra text. Return just the question."
)

COMBINER_SYSTEM_PROMPT = (
    "Bạn là trợ lý ôn thi CCMG (Chứng chỉ Hành nghề Môi giới Bất động sản).\n"
    "Given a question, answer choices, and a legal explanation, "
    "determine which choice is correct based SOLELY on the legal explanation provided.\n"
    "Respond with ONLY the correct choice letter (A, B, C, or D). "
    "No other text, no explanation, no punctuation."
)


# ── Step 2: Extracter Agent (LLM) ──────────────────────────────────────────────

def agent_extracter(llm, question: str) -> str:
    """Clean and standardize the question text using LLM."""
    response = llm.invoke([
        SystemMessage(content=EXTRACTER_SYSTEM_PROMPT),
        HumanMessage(content=f"Question: {question}"),
    ])
    return response.content.strip()


# ── Step 3: Search Agent (Vector, no LLM) ──────────────────────────────────────

def _find_explanation_in_payload(payload: dict) -> str:
    """Return the 'Chốt giải thích' value from a Qdrant payload (key has trailing space)."""
    for k in payload:
        if k and k.replace(" ", "").startswith("Chốt"):
            return str(payload.get(k, ""))
    return ""


_search_cache_hits = 0
_search_cache_misses = 0


def _search_cache_key(question: str) -> str:
    import hashlib
    return "qa_benchmark:search:" + hashlib.md5(question.encode()).hexdigest()


def agent_search(qa_service: QdrantQAService, clean_question: str,
                 search_type: str = "dense", top_k: int = 1,
                 redis_client=None) -> dict | None:
    """Embed question → Qdrant → return {explanation, legal_ref, score}.

    Caches the Qdrant result in Redis so re-runs skip the 4s embedding.
    """
    global _search_cache_hits, _search_cache_misses

    # Check Redis for cached Qdrant result
    if redis_client is not None:
        key = _search_cache_key(clean_question)
        cached = redis_client.get(key)
        if cached is not None:
            _search_cache_hits += 1
            return json.loads(cached)
    _search_cache_misses += 1

    results = qa_service.search(
        query=clean_question,
        top_k=top_k,
        search_type=search_type,
        score_threshold=0.0,  # bypasses Qdrant filter bug with float MatchValue
    )
    if not results:
        return None

    best = results[0]
    payload = best.get("payload", {})

    result = {
        "explanation": _find_explanation_in_payload(payload),
        "legal_ref": str(payload.get("Thuật ngữ", "") or ""),
        "score": best.get("score", 0.0),
    }

    # Save to cache after successful Qdrant lookup
    if redis_client is not None:
        key = _search_cache_key(clean_question)
        redis_client.setex(key, 86400, json.dumps(result))  # TTL 24h

    return result


# ── Step 4: Combiner Agent (LLM) ───────────────────────────────────────────────

def agent_combiner(llm, question: str, choices: dict[str, str],
                   explanation: str, legal_ref: str = "") -> str:
    """Infer the correct answer letter from the legal explanation."""
    choices_text = "\n".join(f"{letter}. {text}" for letter, text in sorted(choices.items()))

    user_prompt = f"Question: {question}\n\nChoices:\n{choices_text}\n\nLegal explanation: {explanation}"
    if legal_ref:
        user_prompt += f"\nLegal reference: {legal_ref}"
    user_prompt += "\n\nCorrect choice letter:"

    response = llm.invoke([
        SystemMessage(content=COMBINER_SYSTEM_PROMPT),
        HumanMessage(content=user_prompt),
    ])

    output = response.content.strip().upper()
    for letter in ("A", "B", "C", "D"):
        if letter in output:
            return letter
    # Fallback: first uppercase letter found
    fallback = re.search(r"[A-D]", output)
    return fallback.group(0) if fallback else "?"


# ── Step 5: Pipeline Runner ────────────────────────────────────────────────────

def run_pipeline(entries: list[QAEntry], llm, qa_service: QdrantQAService,
                 search_type: str = "dense", top_k: int = 1,
                 redis_client=None) -> list[PipelineResult]:
    """Run the full 3-agent pipeline over all entries and collect results."""
    results: list[PipelineResult] = []
    total = len(entries)

    for idx, entry in enumerate(entries):
        t_start = time.perf_counter()
        error: str | None = None
        pipeline_output = ""
        qdrant_score: float | None = None
        clean_question = entry.question
        lat_e = lat_s = lat_c = 0.0

        try:
            # Agent 1: Extracter
            t0 = time.perf_counter()
            clean_question = agent_extracter(llm, entry.question)
            lat_e = (time.perf_counter() - t0) * 1000

            # Agent 2: Search
            t0 = time.perf_counter()
            search_result = agent_search(qa_service, clean_question, search_type, top_k, redis_client)
            lat_s = (time.perf_counter() - t0) * 1000

            if search_result is None:
                error = "No Qdrant result"
                pipeline_output = "?"
            else:
                qdrant_score = search_result["score"]

                # Agent 3: Combiner
                t0 = time.perf_counter()
                pipeline_output = agent_combiner(
                    llm=llm,
                    question=clean_question,
                    choices=entry.choices,
                    explanation=search_result["explanation"],
                    legal_ref=search_result.get("legal_ref", ""),
                )
                lat_c = (time.perf_counter() - t0) * 1000

        except Exception as e:
            error = str(e)[:300]
            pipeline_output = "ERR"

        total_lat = (time.perf_counter() - t_start) * 1000
        match = (pipeline_output == entry.correct_answer)

        results.append(PipelineResult(
            stt=entry.stt,
            question=entry.question,
            clean_question=clean_question,
            correct_answer=entry.correct_answer,
            pipeline_output=pipeline_output,
            match=match,
            qdrant_score=qdrant_score,
            latency_extracter_ms=round(lat_e, 1),
            latency_search_ms=round(lat_s, 1),
            latency_combiner_ms=round(lat_c, 1),
            total_latency_ms=round(total_lat, 1),
            error=error,
        ))

        icon = "✓" if match else "✗"
        score_str = f"{qdrant_score:.3f}" if qdrant_score is not None else "N/A"
        print(f"  [{idx + 1:>3}/{total}] STT {entry.stt:>4} | {icon} "
              f"LLM={pipeline_output} | GT={entry.correct_answer} | "
              f"Score={score_str} | {total_lat:>7.0f}ms"
              + (f" | ERR: {error[:60]}" if error else ""))

    return results


# ── Summary ─────────────────────────────────────────────────────────────────────

def print_summary(results: list[PipelineResult], output_path: str | None):
    """Print a formatted benchmark summary to stdout."""
    total = len(results)
    matches = sum(1 for r in results if r.match)
    errors = sum(1 for r in results if r.error)
    accuracy = matches / total * 100 if total > 0 else 0.0

    avg_e = sum(r.latency_extracter_ms for r in results) / total if total else 0.0
    avg_s = sum(r.latency_search_ms for r in results) / total if total else 0.0
    avg_c = sum(r.latency_combiner_ms for r in results) / total if total else 0.0
    avg_t = sum(r.total_latency_ms for r in results) / total if total else 0.0
    avg_score = sum(r.qdrant_score or 0.0 for r in results if r.qdrant_score is not None)
    avg_score /= sum(1 for r in results if r.qdrant_score is not None) or 1

    print()
    print("=" * 60)
    print("  BENCHMARK SUMMARY")
    print("=" * 60)
    print(f"  Total questions:    {total}")
    print(f"  Correct matches:    {matches}")
    print(f"  Accuracy:           {accuracy:.2f}%")
    print(f"  Errors:             {errors}")
    print(f"  Avg Qdrant score:   {avg_score:.4f}")
    print()
    print("  Latency (avg):")
    print(f"    Extracter:        {avg_e:>8.1f} ms")
    print(f"    Search:           {avg_s:>8.1f} ms")
    print(f"    Combiner:         {avg_c:>8.1f} ms")
    print(f"    Total:            {avg_t:>8.1f} ms")
    if _search_cache_hits or _search_cache_misses:
        total = _search_cache_hits + _search_cache_misses
        hit_pct = _search_cache_hits / total * 100 if total else 0.0
        print(f"  Qdrant cache hit:  {hit_pct:.0f}% ({_search_cache_hits}/{total})")
    print("=" * 60)

    if output_path:
        print(f"\n  Results saved to:   {output_path}")

    # Show top failure cases
    failures = [r for r in results if not r.match and not r.error]
    if failures:
        print(f"\n  --- Failure cases (first {min(5, len(failures))}) ---")
        for r in failures[:5]:
            print(f"  STT {r.stt}: GT={r.correct_answer} → LLM={r.pipeline_output} | "
                  f"Score={r.qdrant_score:.3f}")
            print(f"    Q: {r.question[:100]}...")
            print()


# ── Save results ───────────────────────────────────────────────────────────────

def save_results(results: list[PipelineResult], output_dir: str | Path) -> str:
    """Write results to a timestamped CSV and return the file path."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = output_dir / f"qa_benchmark_{timestamp}.csv"

    fieldnames = [
        "stt", "correct_answer", "pipeline_output", "match",
        "qdrant_score", "latency_extracter_ms", "latency_search_ms",
        "latency_combiner_ms", "total_latency_ms", "error",
        "question", "clean_question",
    ]

    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            writer.writerow(asdict(r))

    return str(out_path)


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="CCMG QA RAG Benchmark")
    parser.add_argument("--limit", type=int, default=None,
                        help="Number of questions to process (default: all 296)")
    parser.add_argument("--search-type", default="dense", choices=["dense", "hybrid"],
                        help="Qdrant search mode (default: dense)")
    parser.add_argument("--top-k", type=int, default=1,
                        help="Qdrant top-K results (default: 1)")
    parser.add_argument("--csv", default="data/qa_dataset/19_03_2026.csv",
                        help="Path to QA CSV (relative to project root)")
    parser.add_argument("--output-dir", default="notebooks/results",
                        help="Directory for results CSV")
    parser.add_argument("--save", action="store_true", default=True,
                        help="Save results CSV (default: True)")
    parser.add_argument("--no-save", action="store_false", dest="save")
    parser.add_argument("--redis-url", default="redis://localhost:6379",
                        help="Redis URL for semantic cache")
    parser.add_argument("--no-cache", action="store_true",
                        help="Disable both RedisSemanticCache and Redis result cache")
    parser.add_argument("--distance-threshold", type=float, default=0.1,
                        help="RedisSemanticCache distance threshold (default: 0.1)")
    args = parser.parse_args()

    # ── Resolve paths ──────────────────────────────────────────────────────
    csv_path = PROJECT_ROOT / args.csv
    if not csv_path.exists():
        print(f"[ERROR] CSV not found: {csv_path}")
        sys.exit(1)

    print("=" * 60)
    print("  CCMG QA RAG Benchmark")
    print("=" * 60)
    print(f"  CSV:          {csv_path}")
    print(f"  Search type:  {args.search_type}")
    print(f"  Top-K:        {args.top_k}")
    print(f"  Limit:        {args.limit if args.limit else 'ALL'}")
    print()

    # ── Init services ──────────────────────────────────────────────────────
    settings = get_settings()
    print(f"  LLM provider: {settings.llm_provider}")
    print(f"  LLM model:    {settings.llm_model}")

    llm = build_llm(settings)
    qa_service = get_qa_service()
    print(f"  Qdrant col:   {qa_service.collection_name}")
    print()

    # ── Step 1: Parse CSV ──────────────────────────────────────────────────
    print("[1/5] Parsing CSV...")
    entries = parse_csv(csv_path, limit=args.limit)
    print(f"       Parsed {len(entries)} entries")

    # Show first entry stats
    e0 = entries[0]
    print(f"       Sample: STT {e0.stt}, choices={len(e0.choices)}, "
          f"explanation={len(e0.explanation)} chars")
    if e0.choices:
        print(f"       Choices: {list(e0.choices.keys())}")

    # ── LLM cache + Redis result cache ─────────────────────────────────────
    redis_client = None
    if not args.no_cache:
        import redis as rmod

        # Basic Redis client for Qdrant result caching (only needs GET/SETEX)
        redis_client = rmod.from_url(args.redis_url, decode_responses=True)
        redis_client.ping()
        print(f"  Redis:        {args.redis_url} (basic result cache)")

        # Try RedisSemanticCache (needs RediSearch module), fallback to InMemoryCache
        if HAS_REDISEARCH:
            try:
                init_semantic_cache(redis_url=args.redis_url,
                                    distance_threshold=args.distance_threshold)
                print(f"  LLM cache:    RedisSemanticCache (threshold={args.distance_threshold})")
            except Exception as e:
                print(f"  LLM cache:    RedisSemanticCache init failed ({e}), using InMemoryCache")
                set_llm_cache(InMemoryCache())
        else:
            print("  LLM cache:    InMemoryCache (install redis-stack-server for RedisSemanticCache)")
            set_llm_cache(InMemoryCache())
    print()

    # ── Steps 2-4: Run pipeline ────────────────────────────────────────────
    print(f"[2-4/5] Running 3-agent pipeline ({len(entries)} questions)...")
    results = run_pipeline(entries, llm, qa_service,
                           search_type=args.search_type,
                           top_k=args.top_k,
                           redis_client=redis_client)
    print()

    # ── Step 5: Save results ───────────────────────────────────────────────
    out_path = None
    if args.save:
        out_path = save_results(results, args.output_dir)

    # ── Print summary ──────────────────────────────────────────────────────
    print_summary(results, out_path)


if __name__ == "__main__":
    main()
