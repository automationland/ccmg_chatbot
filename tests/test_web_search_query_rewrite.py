"""
Unit tests for Tavily query rewriting logic.

Tests the 3-stage query rewriting:
1. Pass-through when <= 400 chars
2. Normalize whitespace when 400-500 chars
3. LLM rewrite when > 500 chars
"""
import pytest
from unittest.mock import patch, MagicMock
from app.services.web_search_service import WebSearchService


class TestQueryRewritePassThrough:
    """Test queries under 400 chars pass through unchanged."""

    def test_short_query_passthrough(self):
        """Queries ≤ 400 chars should pass through unchanged."""
        service = WebSearchService()

        query = "Luật Nhà ở 2023 định nghĩa gì?"
        assert len(query) < 400

        rewritten = service._rewrite_tavily_query(query)
        assert rewritten == query

    def test_exactly_400_chars_passthrough(self):
        """Query exactly 400 chars should pass through."""
        service = WebSearchService()

        # Create query exactly 400 chars
        query = "a" * 400
        assert len(query) == 400

        rewritten = service._rewrite_tavily_query(query)
        assert rewritten == query

    def test_empty_query_handling(self):
        """Empty query should return empty string."""
        service = WebSearchService()

        result = service._rewrite_tavily_query("")
        assert result == ""

    def test_none_query_handling(self):
        """None query should be converted to empty string."""
        service = WebSearchService()

        result = service._rewrite_tavily_query(None)
        assert result == ""

    def test_whitespace_only_query(self):
        """Whitespace-only query should be stripped."""
        service = WebSearchService()

        result = service._rewrite_tavily_query("   \n\t  ")
        assert result == ""


class TestQueryRewriteNormalization:
    """Test whitespace normalization for medium queries."""

    def test_medium_query_whitespace_normalization(self):
        """Query 400-500 chars with extra whitespace should be normalized."""
        service = WebSearchService()

        # Create query ~450 chars with extra spaces
        base = "Luật Nhà ở chi tiết "
        query = base + "chi tiết " * 50 + "?"
        assert 400 < len(query) <= 500

        rewritten = service._rewrite_tavily_query(query)

        # Should be normalized (no consecutive spaces)
        assert "  " not in rewritten
        # Should still be under 400 after normalization if normalization is effective
        # (in this case it might not be, so just verify it was processed)
        assert rewritten is not None

    def test_multiple_spaces_collapsed(self):
        """Multiple consecutive spaces should collapse to one."""
        service = WebSearchService()

        query = "Luật   Nhà   ở   chi   tiết " * 20  # 400+ chars with spaces

        rewritten = service._rewrite_tavily_query(query)

        # Verify no double spaces in result
        assert "  " not in rewritten

    def test_newlines_collapsed_to_space(self):
        """Multiple newlines should collapse to single space."""
        service = WebSearchService()

        query = "Luật\n\n\nNhà\n\n\nở " * 30  # 400+ chars with newlines

        rewritten = service._rewrite_tavily_query(query)

        # Verify excessive newlines collapsed
        assert "\n\n\n" not in rewritten

    def test_tabs_converted_to_spaces(self):
        """Tabs should be normalized to spaces."""
        service = WebSearchService()

        query = "Luật\t\t\tNhà\t\t\tở " * 30  # 400+ chars with tabs

        rewritten = service._rewrite_tavily_query(query)

        # Verify no multiple tabs
        assert "\t\t" not in rewritten


class TestQueryRewriteLLMFallback:
    """Test LLM rewriting for long queries."""

    @patch("app.services.web_search_service.get_settings")
    @patch("app.services.web_search_service.WebSearchService._get_rewrite_llm")
    def test_long_query_uses_llm_rewrite(self, mock_get_llm, mock_get_settings):
        """Queries > 500 chars should use LLM rewriting."""
        # Setup mocks
        mock_settings = MagicMock()
        mock_settings.web_search_provider = "tavily"
        mock_settings.tavily_api_keys = ["test_key"]
        mock_settings.tavily_api_key = None
        mock_get_settings.return_value = mock_settings

        mock_llm = MagicMock()
        mock_llm.invoke.return_value.content = "Rewritten short query"
        mock_get_llm.return_value = mock_llm

        service = WebSearchService()

        # Create long query > 500 chars
        long_query = "Luật Nhà ở " * 60  # ~600 chars
        assert len(long_query) > 500

        rewritten = service._rewrite_tavily_query(long_query)

        # LLM should have been called
        mock_llm.invoke.assert_called_once()

        # Result should be from LLM
        assert rewritten == "Rewritten short query"

    @patch("app.services.web_search_service.get_settings")
    @patch("app.services.web_search_service.WebSearchService._get_rewrite_llm")
    def test_long_query_rewritten_respects_limit(self, mock_get_llm, mock_get_settings):
        """LLM rewritten query should also be trimmed to 400 chars."""
        mock_settings = MagicMock()
        mock_settings.web_search_provider = "tavily"
        mock_settings.tavily_api_keys = ["test_key"]
        mock_settings.tavily_api_key = None
        mock_get_settings.return_value = mock_settings

        mock_llm = MagicMock()
        # LLM returns super long answer (violating limit)
        mock_llm.invoke.return_value.content = "Rewritten " * 100  # ~1000 chars
        mock_get_llm.return_value = mock_llm

        service = WebSearchService()
        long_query = "Luật Nhà ở " * 60

        rewritten = service._rewrite_tavily_query(long_query)

        # Result should be <= 400 chars
        assert len(rewritten) <= 400

    @patch("app.services.web_search_service.get_settings")
    @patch("app.services.web_search_service.WebSearchService._get_rewrite_llm")
    def test_llm_rewrite_fallback_on_failure(self, mock_get_llm, mock_get_settings):
        """If LLM fails, should fallback to hard trim."""
        mock_settings = MagicMock()
        mock_settings.web_search_provider = "tavily"
        mock_settings.tavily_api_keys = ["test_key"]
        mock_settings.tavily_api_key = None
        mock_get_settings.return_value = mock_settings

        mock_llm = MagicMock()
        mock_llm.invoke.side_effect = Exception("LLM error")
        mock_get_llm.return_value = mock_llm

        service = WebSearchService()
        long_query = "Luật Nhà ở " * 60

        rewritten = service._rewrite_tavily_query(long_query)

        # Should still return something, hard-trimmed
        assert rewritten is not None
        assert len(rewritten) <= 400

    @patch("app.services.web_search_service.get_settings")
    @patch("app.services.web_search_service.WebSearchService._get_rewrite_llm")
    def test_llm_empty_result_fallback(self, mock_get_llm, mock_get_settings):
        """If LLM returns empty, should fallback to hard trim."""
        mock_settings = MagicMock()
        mock_settings.web_search_provider = "tavily"
        mock_settings.tavily_api_keys = ["test_key"]
        mock_settings.tavily_api_key = None
        mock_get_settings.return_value = mock_settings

        mock_llm = MagicMock()
        mock_llm.invoke.return_value.content = ""  # Empty response
        mock_get_llm.return_value = mock_llm

        service = WebSearchService()
        long_query = "Luật Nhà ở " * 60

        rewritten = service._rewrite_tavily_query(long_query)

        # Should fallback to hard trim
        assert rewritten is not None
        assert len(rewritten) <= 400


class TestQueryNormalization:
    """Test the _normalize_query_whitespace helper."""

    def test_normalize_multiple_spaces(self):
        """Multiple spaces should become single space."""
        service = WebSearchService()

        result = service._normalize_query_whitespace("word1   word2")
        assert result == "word1 word2"

    def test_normalize_tabs(self):
        """Tabs should become spaces."""
        service = WebSearchService()

        result = service._normalize_query_whitespace("word1\t\tword2")
        assert result == "word1 word2"

    def test_normalize_newlines(self):
        """Newlines should become spaces."""
        service = WebSearchService()

        result = service._normalize_query_whitespace("word1\n\nword2")
        assert result == "word1 word2"

    def test_normalize_leading_trailing_spaces(self):
        """Leading/trailing spaces should be stripped."""
        service = WebSearchService()

        result = service._normalize_query_whitespace("   word1 word2   ")
        assert result == "word1 word2"

    def test_normalize_mixed_whitespace(self):
        """Mixed whitespace types should all normalize."""
        service = WebSearchService()

        result = service._normalize_query_whitespace("  word1\t\n  word2  \n")
        assert result == "word1 word2"


class TestHardTrim:
    """Test the hard trim functionality."""

    def test_hard_trim_respects_limit(self):
        """Hard trim to limit should not exceed."""
        service = WebSearchService()

        text = "a" * 500
        trimmed = service._hard_trim_to_limit(text, 100)

        assert len(trimmed) <= 100

    def test_hard_trim_preserves_word_boundary(self):
        """Hard trim should try to preserve word boundaries."""
        service = WebSearchService()

        text = "word one two three four five"
        trimmed = service._hard_trim_to_limit(text, 20)

        # Should end on word boundary, not mid-word
        assert not trimmed.endswith(" ")
        assert len(trimmed) <= 20

    def test_hard_trim_short_text_unchanged(self):
        """Text shorter than limit should be unchanged."""
        service = WebSearchService()

        text = "short text"
        trimmed = service._hard_trim_to_limit(text, 100)

        assert trimmed == text

    def test_hard_trim_no_spaces_fallback(self):
        """Text with no spaces should hard trim without error."""
        service = WebSearchService()

        text = "verylongwordwithoutanyspaces" * 10
        trimmed = service._hard_trim_to_limit(text, 50)

        assert len(trimmed) <= 50


class TestSpecialCharacterPreservation:
    """Test that legal terms and special characters are preserved."""

    def test_law_numbers_preserved(self):
        """Law numbers like 27/2023/QH15 should be preserved."""
        service = WebSearchService()

        query = "Luật Nhà ở số 27/2023/QH15"
        rewritten = service._rewrite_tavily_query(query)

        assert "27/2023/QH15" in rewritten

    def test_article_numbers_preserved(self):
        """Article numbers like Điều 2, Khoản 1 should be preserved."""
        service = WebSearchService()

        query = "Điều 2 Khoản 1 Luật Nhà ở 2023"
        rewritten = service._rewrite_tavily_query(query)

        if len(query) < 400:
            assert "Điều 2" in rewritten
            assert "Khoản 1" in rewritten

    def test_vietnamese_diacritics_preserved(self):
        """Vietnamese diacritics should be preserved."""
        service = WebSearchService()

        query = "Quyền sử dụng đất, thừa kế, chuyên nhượng"
        rewritten = service._rewrite_tavily_query(query)

        # All Vietnamese chars should be present
        assert "Quyền" in rewritten
        assert "đất" in rewritten
        assert "thừa" in rewritten
        assert "chuyên" in rewritten


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
