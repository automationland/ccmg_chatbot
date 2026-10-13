"""
Information Retrieval (IR) & Generation Citation Metrics.

Đo lường định lượng theo chuẩn đánh giá RAG:
1. Retrieval Hit Rate@K: Tỷ lệ câu hỏi tìm thấy ít nhất 1 căn cứ luật đúng trong Top-K chunks.
2. Retrieval Recall@K: Tỷ lệ căn cứ Ground Truth được tìm thấy trong Top-K chunks.
3. Retrieval Precision@K: Tỷ lệ các chunks trong Top-K thực sự chứa căn cứ pháp lý liên quan.
4. Citation Precision: Tỷ lệ các điều khoản luật AI trích dẫn đúng theo Ground Truth.
5. Citation Recall: Tỷ lệ căn cứ luật Ground Truth được AI viện dẫn thành công trong câu trả lời.
6. Citation F1: Điểm F1 hài hòa giữa Citation Precision và Citation Recall.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Set, Tuple


def normalize_law_key(text: str) -> str:
    """Chuẩn hóa chuỗi văn bản điều khoản thành khóa đại diện để so khớp."""
    if not text:
        return ""
    t = text.lower().strip()
    t = re.sub(r"[,\.\:\;\-\_\(\)\[\]\"']", " ", t)
    t = re.sub(r"\s+", " ", t)
    return t


def extract_legal_keys(text: str) -> Set[str]:
    """
    Trích xuất tập hợp các định danh điều luật từ văn bản.
    Ví dụ:
      'khoản 2 Điều 9 Luật Kinh doanh bất động sản 2023'
      -> {'dieu 9', 'khoan 2 dieu 9', 'luat kinh doanh bat dong san 2023'}
    """
    if not text:
        return set()

    t = normalize_law_key(text)
    keys: Set[str] = set()

    # Tìm các Điều
    for m in re.finditer(r"điều\s+(\d+[a-z]*)", t):
        dieu_num = m.group(1)
        keys.add(f"dieu {dieu_num}")

        # Tìm Khoản đi kèm trước hoặc sau
        start = max(0, m.start() - 25)
        end = min(len(t), m.end() + 25)
        window = t[start:end]

        km = re.search(r"khoản\s+(\d+)", window)
        if km:
            keys.add(f"khoan {km.group(1)} dieu {dieu_num}")

        dm = re.search(r"điểm\s+([a-zđ]+)", window)
        if dm and km:
            keys.add(f"diem {dm.group(1)} khoan {km.group(1)} dieu {dieu_num}")

    # Tìm tên Luật cơ bản
    if "kinh doanh bất động sản" in t or "kdbds" in t:
        keys.add("law:kdbds")
    if "đất đai" in t or "dat dai" in t:
        keys.add("law:datdai")
    if "nhà ở" in t or "nha o" in t:
        keys.add("law:nhao")
    if "dân sự" in t or "dan su" in t:
        keys.add("law:dansu")
    if "xây dựng" in t or "xay dung" in t:
        keys.add("law:xaydung")
    if "rửa tiền" in t:
        keys.add("law:ruatien")

    return keys


def extract_primary_articles(text: str) -> Set[str]:
    """
    Trích xuất tập hợp các số Điều duy nhất: {'dieu 9', 'dieu 64'}.
    Hỗ trợ các dạng:
      - Điều 9, Điều 9a, Điều 123
      - Điều 9 - 10, Điều 9-10, Điều 9 đến 10
      - các Điều 9, 10 và 11
    """
    if not text:
        return set()
    t = normalize_law_key(text)
    articles: Set[str] = set()

    # 1. Bắt các dạng Điều <số> đơn lẻ hoặc bắt đầu dãy
    for m in re.finditer(r"điều\s+(\d+[a-z]*)", t):
        articles.add(f"dieu {m.group(1)}")

    # 2. Bắt khoảng "điều <x> đến <y>" hoặc "điều <x> - <y>"
    for m in re.finditer(r"điều\s+(\d+)\s*(?:đến|-|–)\s*(\d+)", t):
        start_n = int(m.group(1))
        end_n = int(m.group(2))
        if 0 < end_n - start_n <= 20:
            for n in range(start_n, end_n + 1):
                articles.add(f"dieu {n}")

    # 3. Bắt liệt kê "các điều 9, 10, 11 và 12"
    for m in re.finditer(r"(?:các\s+)?điều\s+((?:\d+[a-z]*\s*(?:,|và|hoặc)\s*)+\d+[a-z]*)", t):
        list_str = m.group(1)
        sub_nums = re.findall(r"\d+[a-z]*", list_str)
        for num in sub_nums:
            articles.add(f"dieu {num}")

    return articles


def evaluate_retrieval_and_citation(
    gt_text: str,
    cb_answer: str,
    sources: List[Dict[str, Any]],
    top_k: int = 15,
) -> Dict[str, Any]:
    """
    Tính toán toàn diện Hit Rate@K, Recall@K, Precision@K, Citation Precision/Recall/F1.

    Args:
        gt_text: Chuỗi căn cứ luật ground truth (từ gt_reasoning, gt_term_label, expected_citation).
        cb_answer: Câu trả lời do chatbot sinh ra.
        sources: Danh sách các chunks tài liệu RAG tìm về.
        top_k: Ngưỡng K cần đánh giá (mặc định 15).
    """
    gt_articles = extract_primary_articles(gt_text)
    gt_keys = extract_legal_keys(gt_text)

    # Nếu ground truth không có số điều luật cụ thể
    if not gt_articles and not gt_keys:
        return {
            "retrieval_hit_rate": None,
            "retrieval_recall": None,
            "retrieval_precision": None,
            "citation_precision": None,
            "citation_recall": None,
            "citation_f1": None,
            "gt_articles_count": 0,
            "cb_articles_count": 0,
        }

    # Giới hạn top_k sources
    eval_sources = sources[:top_k] if sources else []

    # 1. Trích xuất điều luật có trong từng chunk RAG
    chunks_with_target: int = 0
    retrieved_articles: Set[str] = set()

    for src in eval_sources:
        meta = src.get("metadata") or src.get("payload") or {}
        article_no = meta.get("article_no") or ""
        exact_cite = meta.get("exact_citation") or ""
        law_title = meta.get("law_title") or meta.get("law_id") or ""
        content = src.get("content") or src.get("page_content") or ""

        chunk_text = " ".join([
            str(exact_cite),
            str(law_title),
            f"điều {article_no}" if article_no else "",
            str(content),
        ])
        chunk_articles = extract_primary_articles(chunk_text)
        retrieved_articles.update(chunk_articles)

        # Kiểm tra xem chunk này có chứa ít nhất 1 điều đúng không
        if gt_articles and bool(chunk_articles & gt_articles):
            chunks_with_target += 1
        elif not gt_articles and bool(extract_legal_keys(chunk_text) & gt_keys):
            chunks_with_target += 1

    # Thang đo 1: Hit Rate@K (1 nếu tìm thấy ít nhất 1 căn cứ, ngược lại 0)
    hit_rate = 1.0 if chunks_with_target > 0 else 0.0

    # Thang đo 2: Retrieval Recall@K (Bao nhiêu % điều luật ground truth xuất hiện trong top-k)
    matched_gt_in_retrieval = len(gt_articles & retrieved_articles) if gt_articles else (1 if hit_rate else 0)
    denom_gt = len(gt_articles) if gt_articles else 1
    retrieval_recall = round(matched_gt_in_retrieval / denom_gt, 4)

    # Thang đo 3: Retrieval Precision@K (Mật độ chunks hữu ích trong top-k)
    retrieval_precision = round(chunks_with_target / len(eval_sources), 4) if eval_sources else 0.0

    # 2. Đánh giá phần trích dẫn của Chatbot Answer (Generation Citation Metrics)
    cb_articles = extract_primary_articles(cb_answer)
    matched_citation = len(gt_articles & cb_articles) if gt_articles else (1 if hit_rate and cb_articles else 0)

    # Citation Precision: Số điều AI trích dẫn đúng / Tổng số điều AI đã trích dẫn
    if cb_articles:
        citation_precision = round(matched_citation / len(cb_articles), 4)
    else:
        citation_precision = 0.0

    # Citation Recall: Số điều AI trích dẫn đúng / Tổng số điều Ground Truth
    citation_recall = round(matched_citation / denom_gt, 4)

    # Citation F1
    if (citation_precision + citation_recall) > 0:
        citation_f1 = round(2 * (citation_precision * citation_recall) / (citation_precision + citation_recall), 4)
    else:
        citation_f1 = 0.0

    return {
        "retrieval_hit_rate": hit_rate,
        "retrieval_recall": retrieval_recall,
        "retrieval_precision": retrieval_precision,
        "citation_precision": citation_precision,
        "citation_recall": citation_recall,
        "citation_f1": citation_f1,
        "gt_articles_count": len(gt_articles),
        "cb_articles_count": len(cb_articles),
        "retrieved_articles_count": len(retrieved_articles),
    }
