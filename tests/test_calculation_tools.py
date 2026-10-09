"""Unit tests for financial_tools, material_tools and calculation node."""

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.agents.nodes.calculation_tools import execute_calculation_tool
from app.agents.nodes import _build_classify_query
from app.agents.state import CCMGState
from app.agents.tools.financial_tools import calculate_bank_interest
from app.agents.tools.material_tools import estimate_materials


def _make_state(query: str) -> CCMGState:
    return {"messages": [{"role": "user", "content": query}], "query": query, "retrieval_retry": 0}


class TestCalculateBankInterest:
    def test_remaining_balance_with_bank_lookup(self):
        result = calculate_bank_interest.invoke({
            "loan_amount": 1_000_000_000,
            "duration_months": 60,
            "interest_rate_annual": 8.5,
            "bank_name": "vietcombank",
            "interest_calc_method": "remaining_balance",
            "principal_payment_freq": "monthly",
        })
        assert "VIETCOMBANK" in result
        assert "7.5%/năm" in result
        assert "6,250,000" in result

    def test_mbbank_not_matched_as_vietcombank(self):
        result = calculate_bank_interest.invoke({
            "loan_amount": 500_000_000,
            "duration_months": 36,
            "interest_rate_annual": 8.5,
            "bank_name": "mbbank",
            "interest_calc_method": "remaining_balance",
            "principal_payment_freq": "monthly",
        })
        assert "VIETCOMBANK" not in result
        assert "MBBANK" in result
        assert "8.5%/năm" in result

    def test_explicit_rate_overrides_bank_default(self):
        result = calculate_bank_interest.invoke({
            "loan_amount": 500_000_000,
            "duration_months": 36,
            "interest_rate_annual": 9.0,
            "bank_name": "mbbank",
            "interest_calc_method": "remaining_balance",
            "principal_payment_freq": "monthly",
        })
        assert "MBBANK" in result
        assert "9.0%/năm" in result
        assert "8.5%/năm" not in result

    def test_initial_balance_method(self):
        result = calculate_bank_interest.invoke({
            "loan_amount": 1_000_000_000,
            "duration_months": 12,
            "interest_rate_annual": 8.0,
            "bank_name": "",
            "interest_calc_method": "initial_balance",
            "principal_payment_freq": "monthly",
        })
        assert "Trả lãi chia đều" in result
        assert "6,666,667" in result

    def test_quarterly_duration_too_short(self):
        result = calculate_bank_interest.invoke({
            "loan_amount": 500_000_000,
            "duration_months": 2,
            "interest_rate_annual": 8.5,
            "bank_name": "",
            "interest_calc_method": "remaining_balance",
            "principal_payment_freq": "quarterly",
        })
        assert "quá ngắn" in result


class TestEstimateMaterials:
    def test_tile_and_paint_estimation(self):
        result = estimate_materials.invoke({
            "width": 4.0,
            "length": 5.0,
            "height": 3.0,
            "tile_width_cm": 40.0,
            "tile_length_cm": 40.0,
            "door_area_m2": 3.0,
            "window_area_m2": 0.0,
        })
        # diện tích sàn 20m² xuất hiện dưới dạng m²
        assert "20.00 m²" in result
        assert "viên gạch" in result
        assert "kg sơn nước" in result

    def test_full_report_sections_present(self):
        result = estimate_materials.invoke({
            "width": 10.0,
            "length": 10.0,
            "height": 4.0,
            "tile_width_cm": 40.0,
            "tile_length_cm": 40.0,
            "door_area_m2": 4.0,
            "window_area_m2": 2.0,
        })
        assert "TRÁT TRẦN" in result
        assert "LÁNG SÀN" in result
        assert "TRÁT TƯỜNG" in result
        assert "LÁT SÀN" in result
        assert "SƠN BẢ" in result
        assert "kg bột bả matit" in result


class TestExecuteCalculationTool:
    def test_financial_query_parses_vietnamese_amount_and_bank(self):
        state = {
            "query": "Vay 500 triệu MB 3 năm lãi suất 9%",
            "search_params": {"tool": "calculate_bank_interest"},
        }
        result = execute_calculation_tool(state)
        generation = result["generation"]
        assert "MBBANK" in generation
        assert "9.0%/năm" in generation
        assert "VIETCOMBANK" not in generation

    def test_material_query_parses_dimensions_and_tile_size(self):
        state = {
            "query": "Dự trù vật tư phòng 4x5x3m lót gạch 60x60",
            "search_params": {"tool": "estimate_materials"},
        }
        result = execute_calculation_tool(state)
        generation = result["generation"]
        assert "20.00 m²" in generation
        assert "viên gạch" in generation
        assert "60×60" in generation


class TestClassifyCalculationQueries:
    def test_material_query_routes_to_estimate_materials(self):
        llm = MagicMock()
        fn = _build_classify_query(llm)
        result = fn(_make_state("Dự trù vật tư phòng 4x5 lót gạch 60x60"))
        assert result["query_type"] == "calculation"
        assert result["search_params"]["tool"] == "estimate_materials"
        llm.invoke.assert_not_called()

    def test_financial_query_routes_to_calculate_bank_interest(self):
        llm = MagicMock()
        fn = _build_classify_query(llm)
        result = fn(_make_state("Tính lãi vay 1 tỷ Vietcombank 5 năm"))
        assert result["query_type"] == "calculation"
        assert result["search_params"]["tool"] == "calculate_bank_interest"
        llm.invoke.assert_not_called()

    def test_mcq_with_bare_option_letters_routes_to_qa(self):
        query = (
            "Việc phải kê khai nộp thuế theo quy định của pháp luật có áp dụng đối với "
            "cá nhân kinh doanh BĐS quy mô nhỏ không?\n\nA\n\nCó, mặc dù không phải lập "
            "doanh nghiệp nhưng vẫn phải kê khai và nộp thuế.\n\nB\n\nKhông.\n\nC\n\n"
            "Không, vì được miễn thành lập doanh nghiệp.\n\nD\n\n"
            "Chỉ áp dụng nếu có lãi trên 100 triệu đồng/năm."
        )
        result = execute_and_classify(query)
        assert result["query_type"] == "qa"

    def test_money_amount_alone_is_not_loan_calculation(self):
        result = execute_and_classify(
            "Nếu một cá nhân chỉ bán duy nhất 01 căn nhà giá 3 tỷ thì có phải nộp thuế không?"
        )
        assert result["query_type"] != "calculation"


def execute_and_classify(raw_query: str) -> dict:
    """Run sanitize (as extract_query does) then the classifier."""
    from app.agents.helpers.sanitize import _sanitize_query
    return _build_classify_query(_fake_llm_concept())(_make_state(_sanitize_query(raw_query)))


def _fake_llm_concept():
    llm = MagicMock()
    llm.invoke.return_value.content = "concept"
    llm.invoke.return_value.usage_metadata = None
    return llm


class TestHistoryRecall:
    @pytest.mark.parametrize("query", [
        "Nãy tôi hỏi gì",
        "Ủa tôi vừa mới hỏi gì",
        "câu trước đó tôi hỏi gì",
    ])
    def test_recall_queries_route_to_history_recall(self, query):
        llm = MagicMock()
        result = _build_classify_query(llm)(_make_state(query))
        assert result["query_type"] == "history_recall"
        llm.invoke.assert_not_called()

    def test_legal_question_is_not_recall(self):
        result = execute_and_classify("Câu hỏi thi về điều kiện cấp chứng chỉ môi giới là gì?")
        assert result["query_type"] != "history_recall"

    def test_answer_lists_previous_user_questions(self):
        from app.agents.nodes import answer_history_recall
        state = {
            "query": "Nãy tôi hỏi gì",
            "messages": [
                {"role": "user", "content": "Quyền và nghĩa vụ của người môi giới BĐS?"},
                {"role": "assistant", "content": "..."},
                {"role": "user", "content": "Nãy tôi hỏi gì"},
            ],
        }
        answer = answer_history_recall(state)["generation"]
        assert "Quyền và nghĩa vụ của người môi giới BĐS?" in answer
        assert "Nãy tôi hỏi gì" not in answer

    def test_answer_skips_earlier_recall_questions(self):
        from app.agents.nodes import answer_history_recall
        state = {
            "query": "Ủa tôi vừa mới hỏi gì",
            "messages": [
                {"role": "user", "content": "Quyền và nghĩa vụ của người môi giới BĐS?"},
                {"role": "assistant", "content": "..."},
                {"role": "user", "content": "Nãy tôi hỏi gì"},
                {"role": "assistant", "content": "..."},
                {"role": "user", "content": "Ủa tôi vừa mới hỏi gì"},
            ],
        }
        answer = answer_history_recall(state)["generation"]
        assert "Quyền và nghĩa vụ của người môi giới BĐS?" in answer
        assert "Nãy tôi hỏi gì" not in answer


class TestFollowupContext:
    _HISTORY = [
        {"role": "user", "content": "Người môi giới bất động sản có những quyền gì?"},
        {"role": "assistant", "content": "Có 6 quyền: 1. ... 2. Yêu cầu cung cấp hồ sơ ..."},
    ]

    @pytest.mark.parametrize("query", ["Còn nghĩa vụ thì sao?", "Giải thích rõ hơn ý thứ 2"])
    def test_followup_with_history_is_concept_followup(self, query):
        llm = MagicMock()
        messages = self._HISTORY + [{"role": "user", "content": query}]
        result = _build_classify_query(llm)({**_make_state(query), "messages": messages})
        assert result["query_type"] == "concept"
        assert result["is_followup"] is True
        llm.invoke.assert_not_called()

    def test_previous_turn_only_for_followups(self):
        from app.agents.nodes.generate import _previous_turn_block
        messages = self._HISTORY + [{"role": "user", "content": "Giải thích rõ hơn ý thứ 2"}]
        block = _previous_turn_block({"is_followup": True, "messages": messages})
        assert "Người môi giới bất động sản có những quyền gì?" in block
        assert "Yêu cầu cung cấp hồ sơ" in block
        assert "Giải thích rõ hơn ý thứ 2" not in block
        assert _previous_turn_block({"is_followup": False, "messages": messages}) == ""
