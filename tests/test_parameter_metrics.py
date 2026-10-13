"""
Bộ Test Case & Benchmark Suite Đo Lường Lại Các Tham Số (Parameters & Metrics).
=============================================================================

Mục tiêu:
1. Đo lường định lượng các tham số truy xuất (Retrieval Parameters & Metrics):
   - Hit Rate@K (với K in [3, 5, 10, 15]): Tỷ lệ câu hỏi tìm thấy ít nhất 1 căn cứ luật đúng.
   - Retrieval Recall@K (với K in [3, 5, 10, 15]): Tỷ lệ các điều luật Ground Truth xuất hiện trong Top-K.
   - Retrieval Precision@K (với K in [3, 5, 10, 15]): Mật độ chunks liên quan thực tế trong Top-K.
   - Mean Reciprocal Rank (MRR): Vị trí xuất hiện đầu tiên của chunk chính xác (1/Rank).

2. Đo lường các tham số sinh & trích dẫn (Generation & Citation Parameters & Metrics):
   - Answer Accuracy (%): Tỷ lệ chọn đúng phương án trắc nghiệm A/B/C/D/E hoặc Đúng/Sai.
   - Reasoning Quality Score (%): Độ tương đồng lập luận với Ground Truth.
   - Citation Precision, Citation Recall, Citation F1: Đo lường mức độ viện dẫn chuẩn xác căn cứ pháp lý.
   - Term / Legal Grounding Score (%): Đo lường độ phủ thuật ngữ pháp lý.

3. Đo lường tham số vận hành (Operational & Latency):
   - Thời gian truy xuất trung bình (Retrieval Latency).
   - Số lượng chunk context tinh gọn đưa vào LLM.

Cách chạy:
- Chạy unit tests đo lường (nhanh, kiểm tra công thức tính):
    pytest tests/test_parameter_metrics.py -k "test_unit" -v
- Chạy benchmark đo lại các tham số trên tập dữ liệu thực tế (10 câu hỏi mẫu):
    pytest tests/test_parameter_metrics.py -k "test_benchmark" -v -s
- Chạy trực tiếp qua CLI Runner:
    python -m tests.test_parameter_metrics --max 10
    python -m tests.test_parameter_metrics --max 20 --eval-generation
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import pytest

# Cấu hình môi trường Windows UTF-8
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Đưa root project vào sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tests.ir_metrics import (
    evaluate_retrieval_and_citation,
    extract_legal_keys,
    extract_primary_articles,
    normalize_law_key,
)
from tests.test_ccmg_evaluation import (
    compare_answers,
    extract_answer_letter,
    extract_citations,
    extract_verdict,
    score_reasoning,
    score_term_citation,
)

DEFAULT_GOLDEN_CASES = PROJECT_ROOT / "data" / "eval_100_cases.json"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "eval_results"


# ════════════════════════════════════════════════════════════════════════════════
# 1. CORE MEASUREMENT ENGINE
# ════════════════════════════════════════════════════════════════════════════════

def load_benchmark_dataset(file_path: Optional[Path] = None, max_cases: Optional[int] = None) -> List[Dict[str, Any]]:
    """Tải tập dữ liệu test cases chuẩn hóa."""
    path = file_path or DEFAULT_GOLDEN_CASES
    if not path.exists():
        # Fallback qua prompt_test_cases.json nếu chưa có eval_100_cases.json
        alt_path = PROJECT_ROOT / "data" / "prompt_test_cases.json"
        if alt_path.exists():
            path = alt_path
        else:
            raise FileNotFoundError(f"Không tìm thấy tập dữ liệu test cases tại {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Chuẩn hóa cấu trúc bản ghi
    cases: List[Dict[str, Any]] = []
    for i, item in enumerate(data):
        q = item.get("question", "")
        if not q:
            continue

        cid = item.get("id") or f"TC_{i+1}"
        opts = item.get("answer_options") or item.get("options", "")
        if isinstance(opts, dict):
            opts_str = " | ".join(f"{k}. {v}" for k, v in opts.items())
        else:
            opts_str = str(opts or "")

        gt_ans = item.get("gt_correct_answer") or item.get("correct_answer", "")
        gt_letter = item.get("gt_letter") or extract_answer_letter(gt_ans)
        gt_reason = item.get("gt_reasoning") or item.get("expected_citation", "")
        gt_term = item.get("gt_term_label") or ", ".join(item.get("key_terms", []))
        gt_term_content = item.get("gt_term_content") or item.get("expected_citation", "")

        gt_articles = item.get("gt_primary_articles")
        if not gt_articles:
            combined_gt = f"{gt_reason} {gt_term} {gt_term_content}"
            gt_articles = list(extract_primary_articles(combined_gt))

        cases.append({
            "id": cid,
            "question": q.strip(),
            "answer_options": opts_str.strip(),
            "gt_correct_answer": gt_ans,
            "gt_letter": gt_letter,
            "gt_reasoning": gt_reason,
            "gt_term_label": gt_term,
            "gt_term_content": gt_term_content,
            "gt_primary_articles": gt_articles,
            "raw_item": item,
        })

    if max_cases is not None and max_cases > 0:
        cases = cases[:max_cases]

    return cases


def measure_single_retrieval_case(
    case: Dict[str, Any],
    retrieved_docs: List[Any],
    k_list: List[int] = [3, 5, 10, 15],
) -> Dict[str, Any]:
    """
    Đo lường toàn bộ các tham số truy xuất cho 1 câu hỏi cụ thể.
    """
    gt_articles = set(case.get("gt_primary_articles") or [])
    if not gt_articles:
        combined_gt = f"{case.get('gt_reasoning', '')} {case.get('gt_term_label', '')} {case.get('gt_term_content', '')}"
        gt_articles = extract_primary_articles(combined_gt)

    sources = [{"content": getattr(d, "page_content", str(d)), "metadata": getattr(d, "metadata", {})} for d in retrieved_docs]

    # Tìm vị trí chunk đầu tiên khớp (Rank of First Hit & MRR)
    rank_first_hit: Optional[int] = None
    for r_idx, doc in enumerate(retrieved_docs):
        meta = getattr(doc, "metadata", {})
        doc_text = " ".join([
            str(meta.get("exact_citation", "")),
            str(meta.get("law_title", "")),
            f"điều {meta.get('article_no', '')}",
            getattr(doc, "page_content", ""),
        ])
        doc_articles = extract_primary_articles(doc_text)
        if gt_articles and bool(doc_articles & gt_articles):
            rank_first_hit = r_idx + 1
            break

    reciprocal_rank = 1.0 / rank_first_hit if rank_first_hit else 0.0

    # Đo lường Hit Rate, Recall, Precision cho từng K
    metrics_by_k: Dict[int, Dict[str, float]] = {}
    combined_gt_text = f"{case.get('gt_reasoning', '')} {case.get('gt_term_label', '')} {case.get('gt_term_content', '')}"

    for k in k_list:
        res = evaluate_retrieval_and_citation(
            gt_text=combined_gt_text,
            cb_answer="",
            sources=sources,
            top_k=k,
        )
        metrics_by_k[k] = {
            "hit_rate": res["retrieval_hit_rate"] if res["retrieval_hit_rate"] is not None else (1.0 if rank_first_hit and rank_first_hit <= k else 0.0),
            "recall": res["retrieval_recall"] if res["retrieval_recall"] is not None else 0.0,
            "precision": res["retrieval_precision"] if res["retrieval_precision"] is not None else 0.0,
        }

    return {
        "id": case["id"],
        "gt_articles": sorted(list(gt_articles)),
        "rank_first_hit": rank_first_hit,
        "reciprocal_rank": reciprocal_rank,
        "metrics_by_k": metrics_by_k,
        "sources_count": len(sources),
    }


async def run_parameter_measurement_suite(
    cases_path: Optional[Path] = None,
    max_cases: int = 10,
    k_list: List[int] = [3, 5, 10, 15],
    eval_generation: bool = False,
    output_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Hàm thực thi đo lường toàn diện các tham số RAG & Generation.
    """
    out_dir = output_dir or DEFAULT_OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    cases = load_benchmark_dataset(cases_path, max_cases=max_cases)
    print("\n" + "=" * 75)
    print(f"  CCMG PARAMETER MEASUREMENT SUITE - {len(cases)} TEST CASES")
    print(f"  Tham số đánh giá: Top-K = {k_list} | Đo lường Generation: {eval_generation}")
    print("=" * 75 + "\n")

    # Khởi tạo Retriever
    from app.agents.nodes.retrieve import CustomSearchServiceRetriever
    from app.services.search_service import SearchService

    search_svc = SearchService()
    retriever = CustomSearchServiceRetriever(
        search_service=search_svc,
        query_type="lookup",
        search_params={},
    )

    # Khởi tạo LegalAgent nếu cần đo cả Generation
    agent = None
    if eval_generation:
        from app.agents.legal_agent import LegalAgent
        from app.agents.llm_provider import build_llm
        agent = LegalAgent(llm=build_llm())

    results: List[Dict[str, Any]] = []
    mrr_list: List[float] = []
    latencies: List[float] = []
    gen_latencies: List[float] = []

    k_metrics_acc: Dict[int, Dict[str, List[float]]] = {
        k: {"hit_rate": [], "recall": [], "precision": []} for k in k_list
    }

    answer_matches: List[bool] = []
    reasoning_scores: List[float] = []
    term_scores: List[float] = []
    citation_f1_list: List[float] = []

    t_suite_start = time.perf_counter()

    for i, case in enumerate(cases):
        cid = case["id"]
        q = case["question"]
        opts = case["answer_options"]

        # 1. Đo lường thời gian truy xuất (Retrieval Latency)
        t_ret_start = time.perf_counter()
        docs = retriever._hybrid_query_points(q, limit=max(k_list))
        ret_latency = time.perf_counter() - t_ret_start
        latencies.append(ret_latency)

        # 2. Đo lường các chỉ số truy xuất
        ret_result = measure_single_retrieval_case(case, docs, k_list=k_list)
        mrr_list.append(ret_result["reciprocal_rank"])

        for k in k_list:
            k_metrics_acc[k]["hit_rate"].append(ret_result["metrics_by_k"][k]["hit_rate"])
            k_metrics_acc[k]["recall"].append(ret_result["metrics_by_k"][k]["recall"])
            k_metrics_acc[k]["precision"].append(ret_result["metrics_by_k"][k]["precision"])

        first_rank_str = f"Rank #{ret_result['rank_first_hit']}" if ret_result["rank_first_hit"] else "MISS"
        max_k = max(k_list)
        h_max = ret_result["metrics_by_k"][max_k]["hit_rate"]
        r_max = ret_result["metrics_by_k"][max_k]["recall"]
        p_max = ret_result["metrics_by_k"][max_k]["precision"]

        case_entry = {
            "id": cid,
            "question": q,
            "gt_articles": ret_result["gt_articles"],
            "rank_first_hit": ret_result["rank_first_hit"],
            "reciprocal_rank": ret_result["reciprocal_rank"],
            "retrieval_latency_ms": round(ret_latency * 1000, 1),
            "metrics_by_k": ret_result["metrics_by_k"],
        }

        # 3. Đo lường Generation nếu được bật
        if eval_generation and agent is not None:
            from app.schemas.chat import ChatRequest
            full_prompt = f"{q}\n{opts}" if opts else q
            req = ChatRequest(query=full_prompt, session_id=f"bench_{i:04d}", top_k=max_k)

            t_gen_start = time.perf_counter()
            try:
                gen_resp = await agent.process_message(req)
                gen_latency = time.perf_counter() - t_gen_start
                gen_latencies.append(gen_latency)

                cb_ans = gen_resp.get("answer", "")
                cb_letter = extract_answer_letter(cb_ans)
                gt_letter = case["gt_letter"]
                cmp_res = compare_answers(gt_letter, cb_letter, cb_ans)

                r_score_dict = score_reasoning(cb_ans, case["gt_reasoning"])
                t_score_dict = score_term_citation(
                    case["gt_term_label"], case["gt_term_content"], cb_ans,
                    [{"content": getattr(d, "page_content", ""), "metadata": getattr(d, "metadata", {})} for d in docs]
                )

                combined_gt_text = f"{case['gt_reasoning']} {case['gt_term_label']} {case['gt_term_content']}"
                cite_eval = evaluate_retrieval_and_citation(
                    gt_text=combined_gt_text,
                    cb_answer=cb_ans,
                    sources=[{"content": getattr(d, "page_content", ""), "metadata": getattr(d, "metadata", {})} for d in docs],
                    top_k=max_k,
                )

                answer_matches.append(cmp_res["match"])
                if r_score_dict["score"] is not None:
                    reasoning_scores.append(r_score_dict["score"])
                if t_score_dict["score"] is not None:
                    term_scores.append(t_score_dict["score"])
                if cite_eval["citation_f1"] is not None:
                    citation_f1_list.append(cite_eval["citation_f1"])

                case_entry.update({
                    "chatbot_answer": cb_ans,
                    "cb_letter": cb_letter,
                    "answer_match": cmp_res["match"],
                    "reasoning_score": r_score_dict["score"],
                    "term_score": t_score_dict["score"],
                    "citation_precision": cite_eval["citation_precision"],
                    "citation_recall": cite_eval["citation_recall"],
                    "citation_f1": cite_eval["citation_f1"],
                    "gen_latency_s": round(gen_latency, 2),
                })
            except Exception as gen_err:
                case_entry["generation_error"] = str(gen_err)

        results.append(case_entry)
        print(f"[{i+1:>2}/{len(cases)}] {cid:<8} | Hit@{max_k}={h_max:.0f} ({first_rank_str:<8}) | Recall@{max_k}={r_max*100:>5.1f}% | Prec@{max_k}={p_max*100:>5.1f}% | Latency={ret_latency*1000:>5.1f}ms")

    elapsed_total = time.perf_counter() - t_suite_start

    # Tổng hợp bảng tham số trung bình
    summary_by_k: Dict[int, Dict[str, float]] = {}
    for k in k_list:
        hrs = k_metrics_acc[k]["hit_rate"]
        rcs = k_metrics_acc[k]["recall"]
        prs = k_metrics_acc[k]["precision"]
        summary_by_k[k] = {
            "hit_rate_pct": round(sum(hrs) / len(hrs) * 100, 2) if hrs else 0.0,
            "recall_pct": round(sum(rcs) / len(rcs) * 100, 2) if rcs else 0.0,
            "precision_pct": round(sum(prs) / len(prs) * 100, 2) if prs else 0.0,
        }

    avg_mrr = round(sum(mrr_list) / len(mrr_list), 4) if mrr_list else 0.0
    avg_ret_latency_ms = round(sum(latencies) / len(latencies) * 1000, 1) if latencies else 0.0

    summary: Dict[str, Any] = {
        "timestamp": datetime.now().isoformat(),
        "total_cases": len(cases),
        "elapsed_total_seconds": round(elapsed_total, 2),
        "mean_reciprocal_rank": avg_mrr,
        "avg_retrieval_latency_ms": avg_ret_latency_ms,
        "metrics_by_k": summary_by_k,
    }

    if eval_generation and answer_matches:
        summary.update({
            "answer_accuracy_pct": round(sum(answer_matches) / len(answer_matches) * 100, 2),
            "avg_reasoning_score_pct": round(sum(reasoning_scores) / len(reasoning_scores), 2) if reasoning_scores else 0.0,
            "avg_term_score_pct": round(sum(term_scores) / len(term_scores), 2) if term_scores else 0.0,
            "avg_citation_f1_pct": round(sum(citation_f1_list) / len(citation_f1_list) * 100, 2) if citation_f1_list else 0.0,
            "avg_generation_latency_s": round(sum(gen_latencies) / len(gen_latencies), 2) if gen_latencies else 0.0,
        })

    # In kết quả dạng bảng Console
    print("\n" + "=" * 75)
    print("                 BẢNG ĐO LƯỜNG THAM SỐ CHI TIẾT (PARAMETER SUMMARY)")
    print("=" * 75)
    print(f"Tổng số test case: {len(cases)} | Thời gian: {elapsed_total:.1f}s | Latency TB: {avg_ret_latency_ms} ms/câu")
    print(f"Mean Reciprocal Rank (MRR): {avg_mrr:.4f}")
    print("-" * 75)
    print(f"{'Tham số Top-K':<15} | {'Hit Rate (%)':<16} | {'Retrieval Recall (%)':<24} | {'Retrieval Precision (%)'}")
    print("-" * 75)
    for k in k_list:
        sb = summary_by_k[k]
        print(f"Top-{k:<11} | {sb['hit_rate_pct']:<16.2f} | {sb['recall_pct']:<24.2f} | {sb['precision_pct']:<.2f}%")
    print("=" * 75)

    if eval_generation and answer_matches:
        print("\n--- THAM SỐ CHẤT LƯỢNG SINH & TRÍCH DẪN (GENERATION PARAMETERS) ---")
        print(f"  * Answer Accuracy:       {summary.get('answer_accuracy_pct')}%")
        print(f"  * Reasoning Score TB:    {summary.get('avg_reasoning_score_pct')}%")
        print(f"  * Term Score TB:         {summary.get('avg_term_score_pct')}%")
        print(f"  * Citation F1-Score:     {summary.get('avg_citation_f1_pct')}%")
        print(f"  * Gen Latency TB:        {summary.get('avg_generation_latency_s')}s")
        print("=" * 75)

    # Lưu kết quả ra JSON và Markdown
    ts_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = out_dir / f"parameter_measurement_{ts_str}.json"
    md_path = out_dir / f"parameter_measurement_{ts_str}.md"

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "results": results}, f, ensure_ascii=False, indent=2)

    # Tạo báo cáo Markdown
    md_lines = [
        "# Báo Cáo Đo Lường Tham Số Hệ Thống (Parameter & Metric Measurement)",
        f"\n**Thời gian:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  ",
        f"**Số lượng test cases:** {len(cases)}  ",
        f"**Thời gian đo:** {elapsed_total:.1f}s ({avg_ret_latency_ms} ms/truy xuất)  ",
        f"**Mean Reciprocal Rank (MRR):** {avg_mrr:.4f}  \n",
        "## 1. Tham Số Truy Xuất (Retrieval Metrics Across Top-K)\n",
        "| Top-K | Hit Rate (%) | Retrieval Recall (%) | Retrieval Precision (%) |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for k in k_list:
        sb = summary_by_k[k]
        md_lines.append(f"| **Top-{k}** | {sb['hit_rate_pct']}% | {sb['recall_pct']}% | {sb['precision_pct']}% |")

    if eval_generation and answer_matches:
        md_lines.extend([
            "\n## 2. Tham Số Sinh & Trích Dẫn (Generation & Citation Metrics)\n",
            "| Chỉ số | Kết quả đo lường | Mục tiêu chuẩn | Trạng thái |",
            "| :--- | :--- | :--- | :--- |",
            f"| **Answer Accuracy** | {summary.get('answer_accuracy_pct')}% | >= 75.0% | {'DAT' if (summary.get('answer_accuracy_pct') or 0) >= 75 else 'CAN_CAI_THIEN'} |",
            f"| **Reasoning Score TB** | {summary.get('avg_reasoning_score_pct')}% | >= 70.0% | {'DAT' if (summary.get('avg_reasoning_score_pct') or 0) >= 70 else 'CAN_CAI_THIEN'} |",
            f"| **Term Citation Score** | {summary.get('avg_term_score_pct')}% | >= 70.0% | {'DAT' if (summary.get('avg_term_score_pct') or 0) >= 70 else 'CAN_CAI_THIEN'} |",
            f"| **Citation F1-Score** | {summary.get('avg_citation_f1_pct')}% | >= 65.0% | {'DAT' if (summary.get('avg_citation_f1_pct') or 0) >= 65 else 'CAN_CAI_THIEN'} |",
            f"| **Thời gian sinh TB** | {summary.get('avg_generation_latency_s')}s | <= 5.0s | {'DAT' if (summary.get('avg_generation_latency_s') or 0) <= 5.0 else 'CAN_CAI_THIEN'} |",
        ])

    md_lines.extend([
        "\n## 3. Bảng Chi Tiết Từng Câu Hỏi\n",
        "| Case ID | Điều Luật Chuẩn (GT) | Thứ Hạng Đầu (Rank) | Hit@15 | Recall@15 | Precision@15 | Latency (ms) |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ])
    for r in results:
        max_k = max(k_list)
        rk_str = f"#{r['rank_first_hit']}" if r["rank_first_hit"] else "MISS"
        gt_s = ", ".join(r["gt_articles"]) if r["gt_articles"] else "-"
        m_k = r["metrics_by_k"][max_k]
        md_lines.append(
            f"| `{r['id']}` | {gt_s} | {rk_str} | {m_k['hit_rate']:.0f} | {m_k['recall']*100:.1f}% | {m_k['precision']*100:.1f}% | {r['retrieval_latency_ms']} |"
        )

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines))

    print(f"\n[Artifact] Báo cáo JSON: {json_path}")
    print(f"[Artifact] Báo cáo Markdown: {md_path}")

    return {"summary": summary, "results": results, "json_path": str(json_path), "md_path": str(md_path)}


# ════════════════════════════════════════════════════════════════════════════════
# 2. PYTEST UNIT TEST CASES (FAST & DETERMINISTIC)
# ════════════════════════════════════════════════════════════════════════════════

class TestUnitParameterMetricCalculations:
    """Kiểm thử tính toán chính xác tuyệt đối của các công thức đo tham số."""

    def test_unit_perfect_hit_metrics(self):
        """Kịch bản hoàn hảo: tìm đúng 100% điều luật trong top chunk."""
        gt_text = "khoản 2 Điều 9 Luật Kinh doanh bất động sản 2023"
        cb_answer = "**Đáp án đúng: C**\n**Căn cứ pháp lý:** Điều 9 Luật Kinh doanh bất động sản"
        sources = [
            {"content": "Điều 9 quy định...", "metadata": {"article_no": "9"}},
            {"content": "Điều 10 quy định...", "metadata": {"article_no": "10"}},
        ]

        res = evaluate_retrieval_and_citation(gt_text, cb_answer, sources, top_k=2)
        assert res["retrieval_hit_rate"] == 1.0
        assert res["retrieval_recall"] == 1.0
        assert res["retrieval_precision"] == 0.5  # 1/2 chunk khớp
        assert res["citation_precision"] == 1.0
        assert res["citation_recall"] == 1.0
        assert res["citation_f1"] == 1.0

    def test_unit_complete_miss_metrics(self):
        """Kịch bản trượt hoàn toàn: không tìm thấy điều luật nào."""
        gt_text = "Điều 15 Luật Đất đai 2024"
        cb_answer = "Đáp án theo Điều 99"
        sources = [
            {"content": "Điều 1 quy định...", "metadata": {"article_no": "1"}},
            {"content": "Điều 2 quy định...", "metadata": {"article_no": "2"}},
        ]

        res = evaluate_retrieval_and_citation(gt_text, cb_answer, sources, top_k=2)
        assert res["retrieval_hit_rate"] == 0.0
        assert res["retrieval_recall"] == 0.0
        assert res["retrieval_precision"] == 0.0
        assert res["citation_precision"] == 0.0
        assert res["citation_recall"] == 0.0
        assert res["citation_f1"] == 0.0

    def test_unit_hallucinated_citation_penalty(self):
        """Kịch bản ảo giác: trích dẫn đúng 1 điều nhưng bịa thêm 1 điều sai."""
        gt_text = "Điều 9 Luật Kinh doanh bất động sản"
        # Chatbot viện dẫn đúng Điều 9 nhưng viện dẫn sai thêm Điều 99
        cb_answer = "Căn cứ theo Điều 9 và Điều 99 Luật Kinh doanh bất động sản"
        sources = [{"content": "Điều 9", "metadata": {"article_no": "9"}}]

        res = evaluate_retrieval_and_citation(gt_text, cb_answer, sources, top_k=1)
        assert res["retrieval_hit_rate"] == 1.0
        assert res["citation_recall"] == 1.0     # Tìm đủ điều 9 của GT
        assert res["citation_precision"] == 0.5  # 1 đúng / 2 viện dẫn -> 50%
        # Harmonic mean: 2 * (1.0 * 0.5) / (1.0 + 0.5) = 1.0 / 1.5 = 0.6667
        assert res["citation_f1"] == 0.6667

    def test_unit_multi_k_monotonicity(self):
        """Kiểm tra tính chất toán học: Hit Rate và Recall không được giảm khi tăng K."""
        case = {
            "id": "UNIT_1",
            "gt_primary_articles": ["dieu 9"],
            "gt_reasoning": "Điều 9",
        }
        # Chunk khớp nằm ở vị trí thứ 4
        mock_docs = [
            type("MockDoc", (), {"page_content": "Điều 1", "metadata": {"article_no": "1"}})(),
            type("MockDoc", (), {"page_content": "Điều 2", "metadata": {"article_no": "2"}})(),
            type("MockDoc", (), {"page_content": "Điều 3", "metadata": {"article_no": "3"}})(),
            type("MockDoc", (), {"page_content": "Điều 9", "metadata": {"article_no": "9"}})(),
            type("MockDoc", (), {"page_content": "Điều 10", "metadata": {"article_no": "10"}})(),
        ]

        m = measure_single_retrieval_case(case, mock_docs, k_list=[3, 5])
        assert m["rank_first_hit"] == 4
        assert m["reciprocal_rank"] == 0.25
        # Tại K=3 chưa chạm tới chunk số 4 -> Hit Rate = 0
        assert m["metrics_by_k"][3]["hit_rate"] == 0.0
        # Tại K=5 đã chạm tới chunk số 4 -> Hit Rate = 1
        assert m["metrics_by_k"][5]["hit_rate"] == 1.0
        assert m["metrics_by_k"][5]["recall"] == 1.0

    def test_unit_answer_comparison_letters(self):
        """Kiểm tra đối chiếu đáp án A/B/C/D và Đúng/Sai."""
        # MCQ
        assert compare_answers("C", "C", "Đáp án C")["match"] is True
        assert compare_answers("C", "D", "Đáp án D")["match"] is False
        # True/False
        assert compare_answers("ĐÚNG", "A", "Khẳng định trên là đúng")["match"] is True
        assert compare_answers("SAI", "B", "Khẳng định trên là sai")["match"] is True


# ════════════════════════════════════════════════════════════════════════════════
# 3. PYTEST INTEGRATION BENCHMARK (REAL DATA RETRIEVAL)
# ════════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_benchmark_measure_retrieval_parameters():
    """
    Test case chạy kiểm thử thực tế 5 câu hỏi đầu tiên, đo lại các tham số
    truy xuất và đảm bảo các ngưỡng chất lượng (Quality Gates).
    """
    cases = load_benchmark_dataset(max_cases=5)
    assert len(cases) >= 3, "Cần tối thiểu 3 test cases để benchmark."

    from app.agents.nodes.retrieve import CustomSearchServiceRetriever
    from app.services.search_service import SearchService

    search_svc = SearchService()
    retriever = CustomSearchServiceRetriever(
        search_service=search_svc,
        query_type="lookup",
        search_params={},
    )

    k_list = [3, 5, 10, 15]
    hit_rates_15 = []
    recalls_15 = []
    mrrs = []

    for case in cases:
        q = case["question"]
        docs = retriever._hybrid_query_points(q, limit=15)
        res = measure_single_retrieval_case(case, docs, k_list=k_list)

        hit_rates_15.append(res["metrics_by_k"][15]["hit_rate"])
        recalls_15.append(res["metrics_by_k"][15]["recall"])
        mrrs.append(res["reciprocal_rank"])

    avg_hit_15 = sum(hit_rates_15) / len(hit_rates_15)
    avg_recall_15 = sum(recalls_15) / len(recalls_15)
    avg_mrr = sum(mrrs) / len(mrrs)

    print(f"\n[Pytest Benchmark] Hit Rate@15: {avg_hit_15*100:.1f}% | Recall@15: {avg_recall_15*100:.1f}% | MRR: {avg_mrr:.4f}")

    # Quality Gate Thresholds
    assert avg_hit_15 >= 0.60, f"Hit Rate@15 ({avg_hit_15*100:.1f}%) không đạt ngưỡng tối thiểu 60%."
    assert avg_mrr >= 0.50, f"MRR ({avg_mrr:.4f}) không đạt ngưỡng tối thiểu 0.50."


# ════════════════════════════════════════════════════════════════════════════════
# 4. CLI RUNNER INTERFACE
# ════════════════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="CCMG Parameter Measurement & Benchmark Runner")
    parser.add_argument("--cases", "-c", type=str, default=None, help="Đường dẫn file dataset (.json)")
    parser.add_argument("--max", "-m", type=int, default=10, help="Số câu test case cần đo (mặc định 10)")
    parser.add_argument("--k", nargs="+", type=int, default=[3, 5, 10, 15], help="Danh sách Top-K cần đo")
    parser.add_argument("--eval-generation", action="store_true", default=False, help="Đo cả Answer Accuracy & Citation F1 qua LLM")
    args = parser.parse_args()

    cases_path = Path(args.cases) if args.cases else None
    asyncio.run(
        run_parameter_measurement_suite(
            cases_path=cases_path,
            max_cases=args.max,
            k_list=args.k,
            eval_generation=args.eval_generation,
        )
    )


if __name__ == "__main__":
    main()
