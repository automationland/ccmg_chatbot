"""Tests for law_no extraction from user queries."""

from app.utils.query_retrieval_filters import extract_law_no_from_query


def test_extract_law_no_luat_so_format():
    q = (
        "Theo Luật số: 31/2024/QH15 – Luật Đất đai, đối với dự án thuộc danh mục "
        "cần thu hồi đất do Thủ tướng Chính phủ chấp thuận chủ trương đầu tư"
    )
    assert extract_law_no_from_query(q) == "31/2024/QH15"


def test_extract_law_no_normalizes_qh_case():
    assert extract_law_no_from_query("Luật 52/2014/qh13") == "52/2014/QH13"


def test_extract_law_no_none_when_absent():
    assert extract_law_no_from_query("Điều kiện cấp chứng chỉ môi giới") is None


def test_extract_law_no_empty_string():
    assert extract_law_no_from_query("") is None
    assert extract_law_no_from_query("   ") is None
