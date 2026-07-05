#!/usr/bin/env python3
"""
CCMG QA RAG Benchmark — 3-agent pipeline.

Usage:
    python scripts/qa_benchmark.py [--limit N] [--search-type dense|hybrid]
                                  [--top-k 1] [--output-dir notebooks/results]
                                  [--redis-url redis://localhost:6379]
                                  [--distance-threshold 0.1] [--no-cache]

Pipeline:
  1. Parser (Python)        — read CSV → QAEntry list
  2. Extracter Agent (LLM)  — clean question text
  3. Search Agent (Vector)  — embed → Qdrant qa_test → explanation + legal_ref
  4. Combiner Agent (LLM)   — infer correct choice from explanation
  5. Benchmark              — compare output vs Đáp án đúng → accuracy

Two caching layers:
  - Redis result cache  → skips embedding+Qdrant on re-run (24h TTL)
  - set_llm_cache()      → deduplicates LLM calls (RedisSemanticCache or InMemoryCache)
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from dataclasses import dataclass, asdict, field
from datetime import datetime
from pathlib import Path
from typing import Optional

# ── Project bootstrap ──────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
os.chdir(PROJECT_ROOT)
sys.path.insert(0, str(PROJECT_ROOT))

from langchain_core.caches import BaseCache, InMemoryCache
from langchain_core.embeddings import Embeddings
from langchain_core.globals import set_llm_cache
from langchain_core.messages import HumanMessage, SystemMessage

try:
    from langchain_redis import RedisSemanticCache
    HAS_REDISEARCH = True
except Exception:
    HAS_REDISEARCH = False

from app.config.settings import get_settings
from app.agents.llm_provider import build_llm
from app.services.embedding_service import EmbeddingService
from app.services.qdrant_qa_service import QdrantQAService, get_qa_service


# ═════════════════════════════════════════════════════════════════════════════
# Config
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class Config:
    """All benchmark knobs in one place. Defaults match project norms."""

    # Data
    csv_path: Path = PROJECT_ROOT / "data" / "qa_dataset" / "19_03_2026.csv"
    limit: int | None = 10          # None = all rows
    start: int | None = 1            # STT to start from (inclusive)
    end: int | None = 10              # STT to end at (inclusive)

    # Search
    search_type: str = "dense"          # dense | hybrid
    top_k: int = 1

    # Caching
    redis_url: str | None = "redis://localhost:6379"  # None = no Redis
    distance_threshold: float = 0.1      # RedisSemanticCache threshold
    qdrant_cache_ttl_s: int = 86400     # 24h

    # Output
    output_dir: Path = PROJECT_ROOT / "notebooks" / "results"
    save_results: bool = True

    @classmethod
    def from_cli(cls) -> Config:
        p = argparse.ArgumentParser(description="CCMG QA RAG Benchmark")
        p.add_argument("--limit", type=int, default=None,
                       help="Questions to process (default: all)")
        p.add_argument("--start", type=int, default=None,
                       help="Starting STT (inclusive)")
        p.add_argument("--end", type=int, default=None,
                       help="Ending STT (inclusive, default: last)")
        p.add_argument("--search-type", default="dense", choices=["dense", "hybrid"])
        p.add_argument("--top-k", type=int, default=1)
        p.add_argument("--csv", default=str(cls.csv_path),
                       help="Path to QA CSV")
        p.add_argument("--output-dir", default=str(cls.output_dir))
        p.add_argument("--save", action="store_true", default=True)
        p.add_argument("--no-save", action="store_false", dest="save")
        p.add_argument("--redis-url", default=cls.redis_url,
                       help="Redis URL for caching (None to disable)")
        p.add_argument("--no-cache", action="store_true",
                       help="Disable all caching")
        p.add_argument("--distance-threshold", type=float, default=cls.distance_threshold)

        args = p.parse_args()

        # Parse all entries, filter by STT range after
        return cls(
            csv_path=PROJECT_ROOT / args.csv,
            limit=args.limit,
            start=args.start,
            end=args.end,
            search_type=args.search_type,
            top_k=args.top_k,
            redis_url=None if args.no_cache else args.redis_url,
            distance_threshold=args.distance_threshold,
            output_dir=PROJECT_ROOT / args.output_dir,
            save_results=args.save,
        )

    def banner(self) -> str:
        lines = [
            "=" * 60,
            "  CCMG QA RAG Benchmark",
            "=" * 60,
            f"  CSV:              {self.csv_path}",
        ]
        if self.start or self.end:
            lo = self.start or 1
            hi = self.end or "last"
            lines.append(f"  QA range:         STT {lo} → {hi}")
        elif self.limit:
            lines.append(f"  QA range:         first {self.limit}")
        else:
            lines.append(f"  QA range:         ALL")
        lines += [
            f"  Search:           {self.search_type}, top_k={self.top_k}",
            f"  Redis:            {self.redis_url or 'disabled'}",
            f"  Output:           {self.output_dir}",
        ]
        return "\n".join(lines)


# ═════════════════════════════════════════════════════════════════════════════
# Models
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class QAEntry:
    stt: int
    question: str
    choices: dict[str, str]
    correct_answer: str
    explanation: str
    legal_term: str


@dataclass
class PipelineResult:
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


# ═════════════════════════════════════════════════════════════════════════════
# BGE-M3 LangChain Embeddings wrapper
# ═════════════════════════════════════════════════════════════════════════════

class BGE3Embeddings(Embeddings):
    """Wraps our EmbeddingService into LangChain's Embeddings interface."""

    def __init__(self):
        self._svc = EmbeddingService()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._svc.encode(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._svc.encode_single(text)


# ═════════════════════════════════════════════════════════════════════════════
# Caching helpers
# ═════════════════════════════════════════════════════════════════════════════

class NullRedis:
    """Stand-in when Redis is disabled — every call is a miss."""
    def get(self, _k): return None
    def setex(self, _k, _ttl, _v): pass


def setup_llm_cache(cfg: Config) -> BaseCache:
    """Install LLM cache (global set_llm_cache) and return it."""
    if cfg.redis_url is None:
        cache = InMemoryCache()
        set_llm_cache(cache)
        return cache

    if HAS_REDISEARCH:
        try:
            cache = RedisSemanticCache(
                embeddings=BGE3Embeddings(),
                redis_url=cfg.redis_url,
                distance_threshold=cfg.distance_threshold,
            )
            set_llm_cache(cache)
            return cache
        except Exception as e:
            print(f"  [!] RedisSemanticCache failed ({e}), fallback InMemoryCache")

    cache = InMemoryCache()
    set_llm_cache(cache)
    return cache


def connect_redis(cfg: Config):
    """Return a Redis-like object for Qdrant result caching."""
    if cfg.redis_url is None:
        return NullRedis()

    import redis
    client = redis.from_url(cfg.redis_url, decode_responses=True)
    client.ping()
    return client


# ═════════════════════════════════════════════════════════════════════════════
# Step 1 — CSV Parser
# ═════════════════════════════════════════════════════════════════════════════

def _normalize(s: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFC", s.strip().replace(" ", "").replace("\n", "").replace("\r", ""))


def _find_col(keys: list[str], *prefixes: str) -> str | None:
    norm_prefixes = [_normalize(p) for p in prefixes]
    for k in keys:
        if k and any(_normalize(k).startswith(np) for np in norm_prefixes):
            return k
    return None


_CHOICE_RE = re.compile(r"^([A-E])[\).\s]\s*(.*)", re.MULTILINE)


def _parse_choices(text: str | None) -> dict[str, str]:
    if not text or not text.strip():
        return {}
    return {m.group(1): m.group(2).strip() for m in _CHOICE_RE.finditer(text)}


def parse_csv(cfg: Config) -> list[QAEntry]:
    with open(cfg.csv_path, "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    keys = list(rows[0]) if rows else []
    q_col = _find_col(keys, "Câu Hỏi", "CÂU HỎI")
    if not q_col:
        print(f"[ERROR] Column 'Câu Hỏi' not found in {cfg.csv_path}")
        print(f"  Available: {keys}")
        sys.exit(1)

    a_col = _find_col(keys, "Đáp án", "ĐÁP ÁN")
    c_col = _find_col(keys, "Đáp án đúng", "ĐÁP ÁN ĐÚNG")
    e_col = _find_col(keys, "Chốt", "CHỐT")
    t_col = _find_col(keys, "Thuật ngữ", "THUẬT NGỮ")

    all_entries: list[QAEntry] = []
    for i, row in enumerate(rows):
        question = (row.get(q_col) or "").strip()
        if not question:
            continue

        choices = _parse_choices((row.get(a_col) or "").strip() if a_col else None)
        explanation = (row.get(e_col) or "").strip() if e_col else ""

        if not choices and explanation:
            choices = _parse_choices(explanation)
        if not choices:
            skip = {q_col, c_col, e_col, t_col}
            for k in keys:
                if k in skip:
                    continue
                choices = _parse_choices(str(row.get(k, "")))
                if choices:
                    break

        correct = (row.get(c_col) or "").strip().upper() if c_col else ""
        legal_term = (row.get(t_col) or "").strip() if t_col else ""

        all_entries.append(QAEntry(
            stt=int(row.get("STT", i + 1)),
            question=question,
            choices=choices,
            correct_answer=correct,
            explanation=explanation,
            legal_term=legal_term,
        ))

    # Filter by STT range
    filtered = all_entries
    if cfg.start is not None:
        filtered = [e for e in filtered if e.stt >= cfg.start]
    if cfg.end is not None:
        filtered = [e for e in filtered if e.stt <= cfg.end]

    # Then limit
    if cfg.limit is not None:
        filtered = filtered[:cfg.limit]

    return filtered


# ═════════════════════════════════════════════════════════════════════════════
# Step 2–4 — Agents
# ═════════════════════════════════════════════════════════════════════════════

EXTRACTER_PROMPT = (
    "You are a data extractor for Vietnamese legal exam questions. "
    "Given a question and its answer choices, extract and return ONLY the cleaned question text. "
    "Remove any stray formatting, extra whitespace, or artifacts. "
    "Do NOT include the choices or any extra text. Return just the question."
)

COMBINER_PROMPT = (
    "Bạn là trợ lý ôn thi CCMG (Chứng chỉ Hành nghề Môi giới Bất động sản).\n"
    "Given a question, answer choices, and a legal explanation, "
    "determine which choice is correct based SOLELY on the legal explanation provided.\n"
    "Respond with ONLY the correct choice letter (A, B, C, or D). "
    "No other text, no explanation, no punctuation."
)


def _search_cache_key(question: str) -> str:
    return "qa_benchmark:search:" + hashlib.md5(question.encode()).hexdigest()


def _find_explanation_in_payload(payload: dict) -> str:
    for k in payload:
        if k and k.replace(" ", "").startswith("Chốt"):
            return str(payload.get(k, ""))
    return ""


def run_pipeline(entries: list[QAEntry], cache_redis, llm, qa_service: QdrantQAService,
                 cfg: Config) -> list[PipelineResult]:
    """Run the full 3-agent pipeline over all entries."""

    cache_hits = 0
    cache_misses = 0
    results: list[PipelineResult] = []
    total = len(entries)

    for idx, entry in enumerate(entries):
        t_start = time.perf_counter()
        error = None
        pipeline_output = ""
        qdrant_score = None
        clean_question = entry.question
        lat_e = lat_s = lat_c = 0.0

        try:
            # Agent 1 — Extracter (LLM)
            t0 = time.perf_counter()
            resp = llm.invoke([
                SystemMessage(content=EXTRACTER_PROMPT),
                HumanMessage(content=f"Question: {entry.question}"),
            ])
            clean_question = resp.content.strip()
            lat_e = (time.perf_counter() - t0) * 1000

            # Agent 2 — Search (Vector)
            t0 = time.perf_counter()
            cache_key = _search_cache_key(clean_question)
            cached = cache_redis.get(cache_key)
            if cached is not None:
                cache_hits += 1
                search_result = json.loads(cached)
            else:
                cache_misses += 1
                qdrant_results = qa_service.search(
                    query=clean_question,
                    top_k=cfg.top_k,
                    search_type=cfg.search_type,
                    score_threshold=0.0,
                )
                if qdrant_results:
                    payload = qdrant_results[0].get("payload", {})
                    search_result = {
                        "explanation": _find_explanation_in_payload(payload),
                        "legal_ref": str(payload.get("Thuật ngữ", "") or ""),
                        "score": qdrant_results[0].get("score", 0.0),
                    }
                    cache_redis.setex(cache_key, cfg.qdrant_cache_ttl_s, json.dumps(search_result))
                else:
                    search_result = None
            lat_s = (time.perf_counter() - t0) * 1000

            if search_result is None:
                error = "No Qdrant result"
                pipeline_output = "?"
            else:
                qdrant_score = search_result["score"]

                # Agent 3 — Combiner (LLM)
                t0 = time.perf_counter()
                choices_text = "\n".join(f"{l}. {t}" for l, t in sorted(entry.choices.items()))
                prompt = (
                    f"Question: {clean_question}\n\n"
                    f"Choices:\n{choices_text}\n\n"
                    f"Legal explanation: {search_result['explanation']}"
                )
                if search_result.get("legal_ref"):
                    prompt += f"\nLegal reference: {search_result['legal_ref']}"
                prompt += "\n\nCorrect choice letter:"

                resp = llm.invoke([
                    SystemMessage(content=COMBINER_PROMPT),
                    HumanMessage(content=prompt),
                ])

                output = resp.content.strip().upper()
                for letter in ("A", "B", "C", "D"):
                    if letter in output:
                        pipeline_output = letter
                        break
                else:
                    m = re.search(r"[A-D]", output)
                    pipeline_output = m.group(0) if m else "?"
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
        score_s = f"{qdrant_score:.3f}" if qdrant_score is not None else "N/A"
        print(f"  [{idx + 1:>3}/{total}] STT {entry.stt:>4} | {icon}  "
              f"LLM={pipeline_output}  GT={entry.correct_answer}  "
              f"Score={score_s}  {total_lat:>7.0f}ms"
              + (f"  ERR: {error[:60]}" if error else ""))

    return results, cache_hits, cache_misses


# ═════════════════════════════════════════════════════════════════════════════
# Reporting
# ═════════════════════════════════════════════════════════════════════════════

def print_summary(results: list[PipelineResult], cache_hits: int, cache_misses: int,
                  out_path: str | None):
    total = len(results)
    matches = sum(1 for r in results if r.match)
    errors = sum(1 for r in results if r.error)
    accuracy = matches / total * 100 if total > 0 else 0.0

    avg = lambda key: sum(getattr(r, key) for r in results) / total if total else 0.0
    avg_score = sum(r.qdrant_score or 0.0 for r in results if r.qdrant_score is not None)
    avg_score /= max(sum(1 for r in results if r.qdrant_score is not None), 1)

    cache_total = cache_hits + cache_misses
    cache_pct = cache_hits / cache_total * 100 if cache_total else 0.0

    print()
    print("=" * 60)
    print("  BENCHMARK SUMMARY")
    print("=" * 60)
    print(f"  Total:           {total}")
    print(f"  Correct:         {matches}")
    print(f"  Accuracy:        {accuracy:.2f}%")
    print(f"  Errors:          {errors}")
    print(f"  Avg score:       {avg_score:.4f}")
    print(f"  Cache hit:       {cache_pct:.0f}% ({cache_hits}/{cache_total})" if cache_total else "")
    print()
    print("  Latency (avg):")
    print(f"    Extracter:     {avg('latency_extracter_ms'):>8.1f} ms")
    print(f"    Search:        {avg('latency_search_ms'):>8.1f} ms")
    print(f"    Combiner:      {avg('latency_combiner_ms'):>8.1f} ms")
    print(f"    Total:         {avg('total_latency_ms'):>8.1f} ms")
    print("=" * 60)

    if out_path:
        print(f"\n  Results → {out_path}")

    failures = [r for r in results if not r.match and not r.error]
    if failures:
        print(f"\n  --- Top failures ({min(5, len(failures))}/{len(failures)}) ---")
        for r in failures[:5]:
            print(f"  STT {r.stt}: GT={r.correct_answer} → LLM={r.pipeline_output}  "
                  f"Score={r.qdrant_score:.3f}")
            print(f"    Q: {r.question[:100]}...")


def save_results(results: list[PipelineResult], output_dir: Path) -> str:
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = output_dir / f"qa_benchmark_{ts}.csv"

    fieldnames = [
        "stt", "correct_answer", "pipeline_output", "match",
        "qdrant_score", "latency_extracter_ms", "latency_search_ms",
        "latency_combiner_ms", "total_latency_ms", "error",
        "question", "clean_question",
    ]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in results:
            w.writerow(asdict(r))
    return str(path)


# ═════════════════════════════════════════════════════════════════════════════
# Main
# ═════════════════════════════════════════════════════════════════════════════

def main():
    cfg = Config.from_cli()
    print(cfg.banner())

    # Init services
    settings = get_settings()
    print(f"  LLM:            {settings.llm_provider}/{settings.llm_model}")
    llm = build_llm(settings)
    qa_service = get_qa_service()
    print()

    # Parse CSV
    print("[1] Parsing CSV...")
    entries = parse_csv(cfg)
    print(f"    {len(entries)} entries loaded")

    e0 = entries[0]
    print(f"    Sample: STT {e0.stt}, choices={len(e0.choices)}, "
          f"explanation={len(e0.explanation)} chars")
    print()

    # Init caches
    print("[Cache]")
    llm_cache = setup_llm_cache(cfg)
    cache_name = type(llm_cache).__name__
    print(f"    LLM cache:      {cache_name}")

    cache_redis = connect_redis(cfg)
    from redis import Redis as _Redis
    qcache_name = "Redis (result)" if isinstance(cache_redis, _Redis) else "InMemory"
    print(f"    Qdrant cache:   {qcache_name}")
    print()

    # Run pipeline
    print(f"[2] Running pipeline ({len(entries)} questions)…")
    results, cache_hits, cache_misses = run_pipeline(entries, cache_redis, llm, qa_service, cfg)
    print()

    # Save
    out_path = None
    if cfg.save_results:
        out_path = save_results(results, cfg.output_dir)

    # Summary
    print_summary(results, cache_hits, cache_misses, out_path)


if __name__ == "__main__":
    main()
