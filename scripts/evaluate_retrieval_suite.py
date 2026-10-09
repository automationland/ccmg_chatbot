"""
Comprehensive Retrieval Benchmark Suite for CCMG RAG Pipeline.
Evaluates Hit Rate, Recall, Precision across multiple Top-K values (3, 5, 10, 15) and MRR.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

# Reconfigure stdout/stderr for Windows UTF-8
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agents.nodes.retrieve import CustomSearchServiceRetriever
from app.services.search_service import SearchService
from tests.ir_metrics import evaluate_retrieval_and_citation, extract_primary_articles


def run_benchmark(cases_path: str = "data/eval_100_cases.json", max_cases: int = 100):
    with open(cases_path, "r", encoding="utf-8") as f:
        cases = json.load(f)[:max_cases]

    print("=" * 70)
    print(f"  CCMG RAG RETRIEVAL BENCHMARK — {len(cases)} TEST CASES")
    print(f"  Collection: ccmg (768-dim) | Dense: Gemini API | Hybrid: BM25 + ColBERT")
    print("=" * 70 + "\n")

    retriever = CustomSearchServiceRetriever(
        search_service=SearchService(),
        query_type="lookup",
        search_params={},
    )

    k_values = [3, 5, 10, 15]
    metrics_by_k: Dict[int, Dict[str, List[float]]] = {
        k: {"hit_rate": [], "recall": [], "precision": []} for k in k_values
    }
    mrr_list: List[float] = []

    t0 = time.time()
    for i, case in enumerate(cases):
        cid = case["id"]
        q = case["question"]
        gt_text = (
            case.get("gt_reasoning", "")
            + " "
            + case.get("gt_term_label", "")
            + " "
            + case.get("gt_term_content", "")
        )
        gt_articles = extract_primary_articles(gt_text)

        # 1 retrieval call per case (limit 15)
        docs = retriever._hybrid_query_points(q, limit=15)
        sources = [{"content": d.page_content, "metadata": d.metadata} for d in docs]

        # Calculate MRR (Mean Reciprocal Rank of first relevant chunk)
        rank_first_hit = None
        for r_idx, doc in enumerate(docs):
            doc_text = " ".join([
                str(doc.metadata.get("exact_citation", "")),
                str(doc.metadata.get("law_title", "")),
                f"điều {doc.metadata.get('article_no', '')}",
                doc.page_content,
            ])
            doc_articles = extract_primary_articles(doc_text)
            if gt_articles and bool(doc_articles & gt_articles):
                rank_first_hit = r_idx + 1
                break

        mrr_list.append(1.0 / rank_first_hit if rank_first_hit else 0.0)

        for k in k_values:
            res = evaluate_retrieval_and_citation(
                gt_text=gt_text,
                cb_answer="",
                sources=sources,
                top_k=k,
            )
            if res["retrieval_hit_rate"] is not None:
                metrics_by_k[k]["hit_rate"].append(res["retrieval_hit_rate"])
                metrics_by_k[k]["recall"].append(res["retrieval_recall"])
                metrics_by_k[k]["precision"].append(res["retrieval_precision"])

        res15 = evaluate_retrieval_and_citation(
            gt_text=gt_text,
            cb_answer="",
            sources=sources,
            top_k=15,
        )
        h15 = res15.get("retrieval_hit_rate", 0.0)
        r15 = res15.get("retrieval_recall", 0.0)
        p15 = res15.get("retrieval_precision", 0.0)
        hit_str = f"Rank #{rank_first_hit}" if rank_first_hit else "MISS"
        print(f"[{i+1:>2}/{len(cases)}] {cid:<8} | Hit@15={h15} ({hit_str:<8}) | Recall@15={r15*100:>5.1f}% | Prec@15={p15*100:>5.1f}% | GT: {', '.join(sorted(list(gt_articles)))[:30]}")

    elapsed = time.time() - t0

    print("\n" + "=" * 70)
    print("                     KẾT QUẢ ĐÁNH GIÁ CHI TIẾT")
    print("=" * 70)
    print(f"Số lượng cases: {len(cases)} | Thời gian: {elapsed:.1f}s ({elapsed/len(cases):.2f}s/câu)")
    print(f"Mean Reciprocal Rank (MRR): {sum(mrr_list)/len(mrr_list):.4f}")
    print("-" * 70)
    print(f"{'Top-K':<8} | {'Hit Rate (%)':<15} | {'Retrieval Recall (%)':<22} | {'Retrieval Precision (%)'}")
    print("-" * 70)

    summary_table = {}
    for k in k_values:
        hrs = metrics_by_k[k]["hit_rate"]
        rcs = metrics_by_k[k]["recall"]
        prs = metrics_by_k[k]["precision"]
        avg_hr = round(sum(hrs) / len(hrs) * 100, 2) if hrs else 0.0
        avg_rc = round(sum(rcs) / len(rcs) * 100, 2) if rcs else 0.0
        avg_pr = round(sum(prs) / len(prs) * 100, 2) if prs else 0.0
        summary_table[k] = {"hit_rate": avg_hr, "recall": avg_rc, "precision": avg_pr}
        print(f"Top-{k:<4} | {avg_hr:<15.2f} | {avg_rc:<22.2f} | {avg_pr:<.2f}%")
    print("=" * 70)

    # Save summary report to JSON
    report = {
        "total_cases": len(cases),
        "elapsed_seconds": round(elapsed, 1),
        "mrr": round(sum(mrr_list) / len(mrr_list), 4),
        "metrics_by_k": summary_table,
    }
    out_path = Path("data/eval_results/retrieval_benchmark_latest.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"\nBáo cáo đã lưu: {out_path}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--max", type=int, default=20, help="Số câu đánh giá (mặc định 20)")
    parser.add_argument("--cases", type=str, default="data/eval_100_cases.json")
    args = parser.parse_args()

    run_benchmark(cases_path=args.cases, max_cases=args.max)
