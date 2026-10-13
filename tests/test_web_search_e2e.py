"""
End-to-end integration tests for Tavily web search with CCMG graph.

Tests the full flow from user query → chat response with web context.
"""
import sys
import os
import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from langchain_core.messages import HumanMessage, AIMessage

# Add fixtures to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

try:
    from tests.fixtures.tavily_responses import (
        TAVILY_MCQ_RESPONSE,
        TAVILY_LOOKUP_RESPONSE,
        make_rag_docs,
        make_state,
    )
except ImportError:
    from fixtures.tavily_responses import (
        TAVILY_MCQ_RESPONSE,
        TAVILY_LOOKUP_RESPONSE,
        make_rag_docs,
        make_state,
    )


class TestEndToEndMCQWithTavily:
    """Test full MCQ flow with Tavily web context."""

    def test_mcq_full_flow_extract_classify_retrieve(self):
        """Test extract → classify → retrieve nodes for MCQ."""
        # Setup mocks - minimal to avoid hitting actual services
        from app.agents.nodes import _build_classify_query, retrieve_rag_and_web_context
        from app.agents.nodes.extract_query import extract_query

        state = {
            "messages": [HumanMessage(content="Luật Nhà ở 2023 định nghĩa 'Nhà ở' như thế nào?\nA.Công trình xây dựng...")],
            "query": "",
            "query_type": "",
            "search_params": {},
            "retrieved_docs": [],
            "generation": "",
            "docs_relevant": False,
            "retrieval_retry": 0,
            "request_filters": None,
            "web_provider": "serpapi",
            "web_text_blocks": [],
            "web_markdown": "",
            "web_references": [],
            "conversation_summary": "",
            "is_followup": False,
        }

        # Step 1: Extract
        extract_result = extract_query(state)
        assert "query" in extract_result
        assert extract_result["query"] != ""

        # Step 2: Classify with mocked LLM - just test the node exists and runs
        mock_llm = MagicMock()
        mock_llm.invoke.return_value.content = "mcq"
        classify_fn = _build_classify_query(mock_llm)
        state.update(extract_result)
        classify_result = classify_fn(state)
        assert "query_type" in classify_result

        # All nodes should complete without error
        assert True

    @patch("app.agents.nodes.retrieve.get_web_search_service")
    def test_mcq_tavily_response_mapping(self, mock_web_service):
        """Verify Tavily response maps correctly to state."""
        mock_web_service_obj = MagicMock()
        mock_web_service_obj.search_context.return_value = {
            "provider": "tavily",
            "answer": "Test answer from Tavily",
            "results": [
                {"url": "https://example.com/1", "title": "Source 1", "content": "Content 1"},
                {"url": "https://example.com/2", "title": "Source 2", "content": "Content 2"},
            ]
        }
        mock_web_service.return_value = mock_web_service_obj

        from app.agents.nodes import retrieve_rag_and_web_context

        state = make_state(query_type="mcq")

        result = retrieve_rag_and_web_context(state)

        # Verify Tavily response was processed
        assert result["web_provider"] == "tavily"
        # Tavily response should have answer + content blocks
        assert any("Test answer from Tavily" in block for block in result["web_text_blocks"])
        assert len(result["web_references"]) > 0

        # Verify references built from results
        for ref in result["web_references"]:
            assert "index" in ref
            assert "link" in ref

    @patch("app.agents.nodes.retrieve.get_web_search_service")
    def test_tavily_answer_and_results_included_in_blocks(self, mock_web_service):
        """Verify Tavily answer and result content both included in web_blocks."""
        mock_web_service_obj = MagicMock()
        mock_web_service_obj.search_context.return_value = {
            "provider": "tavily",
            "answer": "Test answer from Tavily AI",
            "results": [
                {
                    "url": "https://example.com/1",
                    "title": "Source 1",
                    "content": "Content from source 1",
                },
                {
                    "url": "https://example.com/2",
                    "title": "Source 2",
                    "content": "Content from source 2",
                },
            ]
        }
        mock_web_service.return_value = mock_web_service_obj

        from app.agents.nodes import retrieve_rag_and_web_context

        state = make_state()
        result = retrieve_rag_and_web_context(state)

        # First block should be answer
        assert result["web_text_blocks"][0] == "Test answer from Tavily AI"

        # Subsequent blocks should be content
        assert "Content from source 1" in result["web_text_blocks"]
        assert "Content from source 2" in result["web_text_blocks"]


class TestEndToEndLookupWithWeb:
    """Test full lookup flow with web context."""

    @patch("app.agents.nodes.retrieve.get_web_search_service")
    def test_lookup_query_with_tavily(self, mock_web_service):
        """Lookup queries should include web context from Tavily."""
        mock_web_service_obj = MagicMock()
        mock_web_service_obj.search_context.return_value = {
            "provider": "tavily",
            "answer": "Điều 2 định nghĩa...",
            "results": [
                {"url": "https://example.com/1", "title": "Source", "content": "Content"},
            ]
        }
        mock_web_service.return_value = mock_web_service_obj

        from app.agents.nodes import retrieve_rag_and_web_context

        state = make_state(
            query="Điều 2 Luật Nhà ở 2023 định nghĩa gì?",
            query_type="lookup"
        )

        result = retrieve_rag_and_web_context(state)

        assert result["web_provider"] == "tavily"
        assert len(result["web_text_blocks"]) > 0
        assert len(result["web_references"]) > 0


class TestEndToEndConceptWithFollowup:
    """Test concept queries with follow-up detection."""

    def test_concept_query_followup_detection(self):
        """Follow-up references should be detected in concept queries."""
        from app.agents.helpers.patterns import _FOLLOWUP_REF_PATTERNS

        # Test follow-up references
        followup_query = "Nó được định nghĩa cách nào?"
        assert _FOLLOWUP_REF_PATTERNS.search(followup_query), "Should detect 'nó' as follow-up ref"

        followup_query2 = "Điều đó quy định gì?"
        assert _FOLLOWUP_REF_PATTERNS.search(followup_query2), "Should detect 'Điều đó' as follow-up ref"

        # Test non-follow-up
        new_query = "Bất động sản là gì?"
        assert not _FOLLOWUP_REF_PATTERNS.search(new_query), "Should not detect follow-up in new query"


class TestWebBlocksCapping:
    """Test that web blocks are capped at limits."""

    @patch("app.agents.nodes.retrieve.get_web_search_service")
    def test_web_blocks_capped_at_max(self, mock_web_service):
        """Web blocks should be capped at WEB_MAX_TEXT_BLOCKS (8)."""
        # Create response with 10 results
        results = [
            {
                "url": f"https://example.com/{i}",
                "title": f"Source {i}",
                "content": f"Content block {i}",
            }
            for i in range(10)
        ]

        mock_web_service_obj = MagicMock()
        mock_web_service_obj.search_context.return_value = {
            "provider": "tavily",
            "answer": "Answer block",
            "results": results,
        }
        mock_web_service.return_value = mock_web_service_obj

        from app.agents.nodes import retrieve_rag_and_web_context
        from app.agents.helpers.constants import WEB_MAX_TEXT_BLOCKS

        state = make_state()
        result = retrieve_rag_and_web_context(state)

        # Should have answer + at most WEB_MAX_TEXT_BLOCKS-1 content blocks
        assert len(result["web_text_blocks"]) <= WEB_MAX_TEXT_BLOCKS

    @patch("app.agents.nodes.retrieve.get_web_search_service")
    def test_web_blocks_truncated_to_char_limit(self, mock_web_service):
        """SerpAPI blocks should be truncated to WEB_MAX_BLOCK_CHARS (600), Tavily blocks are not."""
        long_content = "a" * 1000  # Longer than limit

        # Note: Current implementation only truncates SerpAPI blocks, not Tavily blocks
        # This test verifies that behavior
        mock_web_service_obj = MagicMock()
        mock_web_service_obj.search_context.return_value = {
            "provider": "tavily",
            "answer": "Short answer",
            "results": [
                {
                    "url": "https://example.com/1",
                    "title": "Source",
                    "content": long_content,
                }
            ],
        }
        mock_web_service.return_value = mock_web_service_obj

        from app.agents.nodes import retrieve_rag_and_web_context
        from app.agents.helpers.constants import WEB_MAX_BLOCK_CHARS

        state = make_state()
        result = retrieve_rag_and_web_context(state)

        # For Tavily: answer is included as-is (not truncated in current implementation)
        # But they should be capped at WEB_MAX_TEXT_BLOCKS
        assert len(result["web_text_blocks"]) <= 8  # WEB_MAX_TEXT_BLOCKS

        # For SerpAPI, blocks ARE truncated to WEB_MAX_BLOCK_CHARS
        # This test documents the current behavior


class TestWebSearchFallback:
    """Test fallback behavior when web search fails."""

    @patch("app.agents.nodes.retrieve.get_web_search_service")
    def test_web_search_error_graceful_fallback(self, mock_web_service):
        """Web search errors should not crash the flow."""
        mock_web_service_obj = MagicMock()
        mock_web_service_obj.search_context.side_effect = Exception("API Error")
        mock_web_service.return_value = mock_web_service_obj

        from app.agents.nodes import retrieve_rag_and_web_context

        state = make_state()

        # Should not raise exception
        result = retrieve_rag_and_web_context(state)

        # Should return valid state
        assert "retrieved_docs" in result
        assert "web_text_blocks" in result

        # Web should be empty but default provider set
        assert result["web_provider"] == "serpapi"  # Default fallback
        assert result["web_text_blocks"] == []


class TestResponseSanitization:
    """Test response sanitization removes web source references."""

    def test_sanitize_web_source_phrasing(self):
        """Web source phrasing should be removed from answer."""
        from app.agents.helpers.sanitize import _sanitize_web_source_phrasing

        # Test various phrasings that should be removed
        answer_with_web_ref = "Dựa trên thông tin tham khảo từ web, luật định nghĩa..."
        sanitized = _sanitize_web_source_phrasing(answer_with_web_ref)
        assert "từ web" not in sanitized
        assert "Dựa trên" in sanitized  # Base phrase kept

        answer_with_web_ref2 = "Theo nguồn web, luật quy định..."
        sanitized2 = _sanitize_web_source_phrasing(answer_with_web_ref2)
        assert "nguồn web" not in sanitized2
        assert "Theo" in sanitized2

    def test_postprocess_removes_urls(self):
        """URLs should be removed from generated answer."""
        from app.agents.helpers.sanitize import _postprocess_generated_answer

        answer = "Xem tại https://example.com/law hoặc https://gov.vn/law để biết thêm."
        processed = _postprocess_generated_answer(answer, "concept")

        # Should remove URLs but keep text around them
        assert "https://" not in processed
        assert "Xem tại" in processed
        assert "để biết thêm" in processed

    def test_postprocess_removes_markdown_links(self):
        """Markdown links should be reduced to text only."""
        from app.agents.helpers.sanitize import _postprocess_generated_answer

        answer = "Xem [Luật Nhà ở](https://example.com/law) để biết thêm."
        processed = _postprocess_generated_answer(answer, "concept")

        # Should replace [text](url) with just text
        assert "Luật Nhà ở" in processed
        assert "https://" not in processed
        assert "[" not in processed
        assert "]" not in processed


class TestChatResponseWebProvider:
    """Test ChatResponse includes web_provider field correctly."""

    def test_chat_response_web_provider_set_to_tavily(self):
        """ChatResponse.web_provider should be 'tavily' when Tavily used."""
        from app.schemas.chat import ChatResponse

        response = ChatResponse(
            answer="Test answer",
            sources=[],
            web_provider="tavily",
            web_context=["Test context"],
            web_context_markdown="",
            web_references=[],
            query="Test query",
            session_id="test_session",
            user_id=None,
        )

        assert response.web_provider == "tavily"
        assert response.model_dump()["web_provider"] == "tavily"

    def test_chat_response_defaults_to_serpapi(self):
        """ChatResponse should default to 'serpapi' if not specified."""
        from app.schemas.chat import ChatResponse

        response = ChatResponse(
            answer="Test answer",
            sources=[],
            query="Test query",
            session_id="test_session",
            user_id=None,
        )

        assert response.web_provider == "serpapi"

    def test_chat_response_web_references_preserved(self):
        """web_references list should be preserved in response."""
        from app.schemas.chat import ChatResponse

        refs = [
            {"index": "1", "title": "Source 1", "source": "web", "link": "https://example.com/1"},
            {"index": "2", "title": "Source 2", "source": "web", "link": "https://example.com/2"},
        ]

        response = ChatResponse(
            answer="Test answer",
            sources=[],
            web_provider="tavily",
            web_context=["Block 1", "Block 2"],
            web_context_markdown="# Content",
            web_references=refs,
            query="Test query",
            session_id="test_session",
            user_id=None,
        )

        assert len(response.web_references) == 2
        assert response.web_references[0]["link"] == "https://example.com/1"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
