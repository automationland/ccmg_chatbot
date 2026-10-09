"""
Unit tests for IR & RAG citation metrics (Hit Rate, Recall, Precision, Citation F1).
"""

import pytest
from tests.ir_metrics import (
    extract_primary_articles,
    extract_legal_keys,
    evaluate_retrieval_and_citation,
)


def test_extract_primary_articles():
    text = "Căn cứ theo Điều 9 và Điều 64 Luật Kinh doanh bất động sản 2023..."
    articles = extract_primary_articles(text)
    assert "dieu 9" in articles
    assert "dieu 64" in articles
    assert len(articles) == 2


def test_evaluate_retrieval_perfect_hit():
    gt_text = "khoản 2 Điều 9 Luật Kinh doanh bất động sản 2023"
    cb_answer = "**Đáp án đúng: A**\n**Căn cứ pháp lý:** 📌 Điều 9 - Luật KDBĐS 2023"
    sources = [
        {"content": "Điều 9 quy định về điều kiện tổ chức cá nhân...", "metadata": {"article_no": "9"}},
        {"content": "Điều 10 quy định về...", "metadata": {"article_no": "10"}},
    ]

    res = evaluate_retrieval_and_citation(gt_text, cb_answer, sources, top_k=2)

    assert res["retrieval_hit_rate"] == 1.0
    assert res["retrieval_recall"] == 1.0
    assert res["retrieval_precision"] == 0.5  # 1 out of 2 chunks matches
    assert res["citation_precision"] == 1.0  # cb cited only dieu 9, which matches gt
    assert res["citation_recall"] == 1.0
    assert res["citation_f1"] == 1.0


def test_evaluate_retrieval_miss():
    gt_text = "Điều 123 Luật Đất đai 2024"
    cb_answer = "Căn cứ Điều 10 Luật Đất đai 2024"
    sources = [
        {"content": "Điều 50 quy định...", "metadata": {"article_no": "50"}},
        {"content": "Điều 60 quy định...", "metadata": {"article_no": "60"}},
    ]

    res = evaluate_retrieval_and_citation(gt_text, cb_answer, sources, top_k=2)

    assert res["retrieval_hit_rate"] == 0.0
    assert res["retrieval_recall"] == 0.0
    assert res["retrieval_precision"] == 0.0
    assert res["citation_precision"] == 0.0
    assert res["citation_recall"] == 0.0
    assert res["citation_f1"] == 0.0


def test_evaluate_citation_partial_and_hallucination():
    # GT requires Dieu 9 and Dieu 10
    gt_text = "Điều 9 và Điều 10 Luật Nhà ở 2023"
    # Chatbot cited Dieu 9 and hallucinated Dieu 99
    cb_answer = "Căn cứ Điều 9 và Điều 99 Luật Nhà ở"
    sources = [
        {"content": "Nội dung Điều 9", "metadata": {"article_no": "9"}},
    ]

    res = evaluate_retrieval_and_citation(gt_text, cb_answer, sources, top_k=1)

    assert res["retrieval_hit_rate"] == 1.0
    assert res["retrieval_recall"] == 0.5  # 1 of 2 GT articles retrieved
    assert res["citation_precision"] == 0.5  # 1 correct out of 2 cited
    assert res["citation_recall"] == 0.5     # 1 correct out of 2 required
    assert res["citation_f1"] == 0.5


def test_empty_ground_truth():
    res = evaluate_retrieval_and_citation("", "Đáp án A", [], top_k=5)
    assert res["retrieval_hit_rate"] is None
    assert res["citation_f1"] is None
