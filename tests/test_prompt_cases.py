"""
Automated Prompt Test Cases for CCMG Chatbot.

Tests prompt formatting, intent classification, guardrails,
and answer extraction against predefined prompt test cases in data/prompt_test_cases.json.
"""
import json
import re
from pathlib import Path
import pytest

from tests.test_ccmg_evaluation import extract_answer_letter, extract_verdict, extract_citations

PROMPT_CASES_PATH = Path(__file__).parent.parent / "data" / "prompt_test_cases.json"


@pytest.fixture(scope="module")
def prompt_test_cases():
    assert PROMPT_CASES_PATH.exists(), f"Missing {PROMPT_CASES_PATH}"
    with open(PROMPT_CASES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


class TestPromptExtractionLogic:
    """Verifies that evaluation extraction regexes work correctly on prompt-generated answers."""

    def test_mcq_standard_format_extraction(self):
        sample_output = (
            "**Đáp án đúng: [D] : Cá nhân kinh doanh BĐS quy mô nhỏ...**\n\n"
            "**Căn cứ pháp lý**\n"
            "📌 Điều 9 - Luật Kinh doanh Bất động sản 2023\n\n"
            "**Giải thích**\n"
            "Theo quy định tại Điều 9..."
        )
        assert extract_answer_letter(sample_output) == "D"
        cites = extract_citations(sample_output)
        assert any("Điều 9" in c for c in cites)

    def test_mcq_true_false_extraction(self):
        sample_output = (
            "**Đáp án đúng: [A] : Đúng**\n\n"
            "**Căn cứ pháp lý**\n"
            "📌 Điều 502 - Bộ luật Dân sự 2015\n\n"
            "**Giải thích**\n"
            "Khẳng định trên là đúng vì..."
        )
        assert extract_answer_letter(sample_output) == "A"
        assert extract_verdict(sample_output) == "ĐÚNG"

    def test_lookup_must_not_produce_mcq_letter(self):
        sample_output = (
            "**Trả lời ngắn gọn:** Điều 91 quy định về cho thuê nhà ở xã hội.\n\n"
            "**Chi tiết phân tích:**\n"
            "1. Đối tượng được thuê...\n\n"
            "*Thông tin mang tính hỗ trợ ôn thi, không thay thế tư vấn pháp lý chuyên nghiệp.*"
        )
        # Should not falsely match an MCQ option letter
        assert extract_answer_letter(sample_output) == ""


class TestPromptCriteriaValidation:
    """Validates prompt test cases integrity."""

    def test_prompt_cases_dataset_structure(self, prompt_test_cases):
        assert len(prompt_test_cases) >= 10
        categories = {c["category"] for c in prompt_test_cases}
        assert "mcq" in categories
        assert "lookup" in categories
        assert "concept" in categories
        assert "guardrail" in categories

        for case in prompt_test_cases:
            assert "id" in case
            assert "question" in case
            assert "category" in case
            assert "prompt_criteria" in case

    def test_mcq_cases_have_valid_letters(self, prompt_test_cases):
        for case in prompt_test_cases:
            if case["category"] == "mcq":
                gt = case["correct_answer"]
                assert gt in ["A", "B", "C", "D", "E"]
                assert len(case["options"]) >= 2
