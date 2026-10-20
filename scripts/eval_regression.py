#!/usr/bin/env python3
"""
End-to-end regression check before a deploy.

Runs data/eval_100_cases.json (90 MCQ + 10 true/false, each with its correct letter and the
articles it rests on) through the real graph — in-process, so the API answer cache cannot
answer for it — and scores:
  - accuracy: the answer picks the ground-truth letter
  - citation: the answer cites the ground-truth article(s) ("Điều N")
Exits 1 when a score falls under its threshold, so CI can block the deploy.

Usage (inside the backend container, which has the .env keys):
    docker exec ccmg-backend python scripts/eval_regression.py --limit 30
    docker exec ccmg-backend python scripts/eval_regression.py --min-accuracy 0.85 --out /tmp/eval.json
"""
import argparse
import json
import re
import statistics
import sys
import time
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langgraph.checkpoint.memory import MemorySaver

from app.agents.graph import build_ccmg_graph
from app.agents.llm_provider import build_llm

CASES_PATH = Path(__file__).resolve().parent.parent / "data" / "eval_100_cases.json"

_LETTER = re.compile(
    r"đáp\s*án\s*(?:đúng)?\s*(?:là)?\s*[:\.]?\s*\[?\s*([A-E])\s*\]?(?=[\s\.\)\]:,]|$)",
    re.IGNORECASE,
)


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text or "")
    return "".join(c for c in text if unicodedata.category(c) != "Mn").replace("đ", "d").replace("Đ", "D").lower()


def extract_letter(answer: str) -> str:
    match = _LETTER.search((answer or "").replace("*", ""))
    return match.group(1).upper() if match else ""


def cites(answer: str, articles: list[str]) -> bool:
    """Every ground-truth article ("dieu 9") appears as "Điều 9" in the answer."""
    folded = _fold(answer)
    return all(re.search(rf"\b{re.escape(_fold(a))}\b", folded) for a in articles)


def build_query(case: dict) -> str:
    options = "\n".join(o.strip() for o in str(case.get("answer_options", "")).split("|") if o.strip())
    return f"{case['question']}\n{options}" if options else case["question"]


def run_case(graph, case: dict) -> dict:
    started = time.time()
    try:
        state = graph.invoke(
            {"messages": [{"role": "user", "content": build_query(case)}], "request_filters": {}},
            {"configurable": {"thread_id": str(uuid.uuid4())}},
        )
        answer, error = state.get("generation") or "", None
        query_type = state.get("query_type")
    except Exception as exc:  # one failing case must not stop the run
        answer, error, query_type = "", f"{type(exc).__name__}: {exc}", None
    got = extract_letter(answer)
    return {
        "id": case["id"],
        "expected": case["gt_letter"],
        "got": got,
        "correct": got == case["gt_letter"],
        "cited": bool(case.get("gt_primary_articles")) and cites(answer, case["gt_primary_articles"]),
        "has_articles": bool(case.get("gt_primary_articles")),
        "query_type": query_type,
        "seconds": round(time.time() - started, 2),
        "error": error,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=0, help="only the first N cases (0 = all)")
    parser.add_argument("--workers", type=int, default=1, help="parallel cases (mind the LLM quota)")
    parser.add_argument(
        "--per-minute", type=float, default=6,
        help="max cases started per minute (a case makes up to ~2 LLM calls; the free tier allows "
             "15 calls/min and prod shares the key) — 0 = no pacing",
    )
    parser.add_argument("--min-accuracy", type=float, default=0.0, help="fail under this share of correct letters")
    parser.add_argument("--min-citation", type=float, default=0.0, help="fail under this share of correct citations")
    parser.add_argument("--out", type=Path, help="write the per-case report as JSON")
    args = parser.parse_args()

    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    if args.limit:
        cases = cases[: args.limit]

    graph = build_ccmg_graph(llm=build_llm(), checkpointer=MemorySaver())
    gap = 60 / args.per_minute if args.per_minute else 0
    started_at = time.monotonic()

    def paced(indexed):
        i, case = indexed
        wait = started_at + i * gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        return run_case(graph, case)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(paced, enumerate(cases)))

    accuracy = sum(r["correct"] for r in results) / len(results)
    with_articles = [r for r in results if r["has_articles"]]
    citation = sum(r["cited"] for r in with_articles) / len(with_articles) if with_articles else 1.0
    times = sorted(r["seconds"] for r in results)
    p90 = times[min(len(times) - 1, int(len(times) * 0.9))]

    print(f"cases: {len(results)} | errors: {sum(1 for r in results if r['error'])}")
    print(f"accuracy: {accuracy:.1%} | citation: {citation:.1%} (over {len(with_articles)} cases with articles)")
    print(f"latency: median {statistics.median(times):.1f}s | p90 {p90:.1f}s")
    for r in results:
        if not r["correct"] or r["error"]:
            print(f"  WRONG {r['id']}: expected {r['expected']}, got {r['got'] or '-'}"
                  f" ({r['query_type']}){' ERROR ' + r['error'] if r['error'] else ''}")

    if args.out:
        args.out.write_text(json.dumps(
            {"accuracy": accuracy, "citation": citation, "results": results}, ensure_ascii=False, indent=1,
        ), encoding="utf-8")

    failed = accuracy < args.min_accuracy or citation < args.min_citation
    if failed:
        print(f"FAIL: below threshold (accuracy >= {args.min_accuracy:.0%}, citation >= {args.min_citation:.0%})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
