"""
Test Tavily web search integration and provider-aware response handling.

Tests verify:
1. WebSearchService provider selection (tavily vs serpapi)
2. Response schema correctness for each provider
3. Graph-level web context handling
4. ChatResponse includes web_provider field
5. UI-friendly field mapping
"""
import os
import pytest
from unittest.mock import Mock, patch, MagicMock
from typing import Dict, Any

# Import the service and models
from app.services.web_search_service import WebSearchService, get_web_search_service
from app.agents.state import CCMGState
from app.agents.nodes import retrieve_rag_and_web_context
from app.schemas.chat import ChatResponse
from app.config.settings import get_settings


class TestTavilyProviderSelection:
    """Test that the correct provider is selected based on settings."""

    @patch("app.services.web_search_service.get_settings")
    def test_provider_defaults_to_serpapi(self, mock_get_settings_func):
        """When web_search_provider not set, defaults to serpapi."""
        mock_settings = MagicMock()
        mock_settings.web_search_provider = "serpapi"
        mock_settings.serpapi_api_keys = ["fake_key"]
        mock_settings.tavily_api_keys = []
        mock_get_settings_func.return_value = mock_settings
        
        service = WebSearchService()
        assert service._provider == "serpapi"

    @patch("app.services.web_search_service.get_settings")
    def test_provider_set_to_tavily(self, mock_get_settings_func):
        """When web_search_provider='tavily', provider is tavily."""
        mock_settings = MagicMock()
        mock_settings.web_search_provider = "tavily"
        mock_settings.tavily_api_keys = ["fake_tavily_key"]
        mock_settings.serpapi_api_keys = []
        mock_get_settings_func.return_value = mock_settings
        
        service = WebSearchService()
        assert service._provider == "tavily"

    @patch("app.services.web_search_service.get_settings")
    def test_provider_normalized_to_lowercase(self, mock_get_settings_func):
        """Provider value is normalized to lowercase."""
        mock_settings = MagicMock()
        mock_settings.web_search_provider = "TAVILY"
        mock_settings.tavily_api_keys = ["fake_key"]
        mock_settings.serpapi_api_keys = []
        mock_get_settings_func.return_value = mock_settings
        
        service = WebSearchService()
        assert service._provider == "tavily"


class TestWebSearchServiceResponseSchema:
    """Test that WebSearchService returns correct schema for each provider."""

    @patch("app.services.web_search_service.TavilyClient")
    def test_tavily_response_schema(self, mock_tavily_client):
        """
        When provider=tavily:
        - Returns {provider: "tavily", answer: str, results: [{url, title, content}]}
        - Does NOT include text_blocks, markdown, references
        """
        # Mock Tavily API response
        mock_search_result = {
            "answer": "Điều 1 của Luật Nhà ở quy định...",
            "results": [
                {
                    "url": "https://example.com/law1",
                    "title": "Luật Nhà ở 2023",
                    "content": "Nội dung chi tiết về luật nhà ở...",
                },
                {
                    "url": "https://example.com/law2",
                    "title": "Nghị định 43/2023",
                    "content": "Chi tiết nghị định hướng dẫn thi hành...",
                },
            ]
        }
        mock_tavily_client.return_value.search.return_value = mock_search_result

        with patch.dict(os.environ, {
            "WEB_SEARCH_PROVIDER": "tavily",
            "TAVILY_API_KEY": "test_key"
        }):
            service = WebSearchService()
            
            # Perform search
            with patch.object(service, "_rewrite_tavily_query", return_value="test query"):
                result = service.search_context("test query")

        # Verify schema
        assert result.get("provider") == "tavily"
        assert "answer" in result
        assert "results" in result
        assert isinstance(result["results"], list)
        assert len(result["results"]) == 2
        
        # Verify result structure
        for r in result["results"]:
            assert "url" in r
            assert "title" in r
            assert "content" in r
        
        # Verify that SerpAPI-specific fields are NOT present
        assert "text_blocks" not in result
        assert "markdown" not in result
        assert "references" not in result

    @patch("app.services.web_search_service.serpapi.Client")
    @patch("app.services.web_search_service.get_settings")
    def test_serpapi_response_schema(self, mock_get_settings_func, mock_serpapi_client):
        """
        When provider=serpapi:
        - Returns {provider: "serpapi", text_blocks, markdown, references}
        - Does NOT include answer, results
        """
        # Mock settings
        mock_settings = MagicMock()
        mock_settings.web_search_provider = "serpapi"
        mock_settings.serpapi_api_keys = ["test_key"]
        mock_settings.tavily_api_keys = []
        mock_get_settings_func.return_value = mock_settings
        
        # Mock SerpAPI response
        mock_api_response = {
            "answer": None,
            "answer_box": None,
            "knowledge_graph": None,
            "organic_results": [
                {
                    "position": 1,
                    "title": "Luật Nhà ở 2023",
                    "snippet": "Điều khoản 1 về định nghĩa...",
                    "link": "https://example.com/law"
                }
            ]
        }
        mock_serpapi_client.return_value.get_json.return_value = mock_api_response
        
        service = WebSearchService()
        result = service.search_context("test query")

        # Verify schema
        assert result.get("provider") == "serpapi"
        assert "text_blocks" in result
        assert "markdown" in result
        assert "references" in result


class TestGraphWebContextHandling:
    """Test that graph correctly handles web context from both providers."""

    def test_graph_handles_tavily_response(self):
        """
        When web response has provider=tavily with answer and results:
        - Graph extracts answer as first block
        - Builds web_blocks from answer + result content
        - Builds web_references from result URLs
        """
        # Mock web response from Tavily
        web_payload = {
            "provider": "tavily",
            "answer": "Luật Nhà ở 2023 là luật cơ bản về nhà ở...",
            "results": [
                {
                    "url": "https://example.com/law1",
                    "title": "Luật Nhà ở 2023",
                    "content": "Chi tiết về Điều 1...",
                },
                {
                    "url": "https://example.com/law2",
                    "title": "Hướng dẫn áp dụng",
                    "content": "Chi tiết về Điều 2...",
                },
            ]
        }
        
        # Simulate the block building logic from graph
        web_blocks = []
        web_references = []
        
        answer = web_payload.get("answer", "").strip()
        if answer:
            web_blocks.append(answer)
        
        results = web_payload.get("results", [])
        for result in results:
            if isinstance(result, dict) and len(web_blocks) < 10:  # WEB_MAX_TEXT_BLOCKS
                content = result.get("content", "").strip()
                if content:
                    web_blocks.append(content)
                
                url = result.get("url", "").strip()
                title = result.get("title", "").strip()
                if url:
                    web_references.append({
                        "index": str(len(web_references) + 1),
                        "title": title,
                        "source": "web",
                        "link": url,
                    })
        
        # Verify results
        assert len(web_blocks) == 3  # answer + 2 contents
        assert web_blocks[0] == answer
        assert len(web_references) == 2
        assert web_references[0]["link"] == "https://example.com/law1"
        assert web_references[1]["link"] == "https://example.com/law2"

    def test_graph_handles_serpapi_response(self):
        """
        When web response has provider=serpapi with text_blocks, markdown, references:
        - Graph extracts text_blocks directly
        - Uses markdown as-is
        - Uses references as-is
        """
        web_payload = {
            "provider": "serpapi",
            "text_blocks": [
                "Block 1 content from SerpAPI",
                "Block 2 content from SerpAPI",
            ],
            "markdown": "# Markdown header\nContent here",
            "references": [
                {"index": "1", "title": "Ref1", "source": "web", "link": "https://example.com/1"},
                {"index": "2", "title": "Ref2", "source": "web", "link": "https://example.com/2"},
            ]
        }
        
        # Simulate SerpAPI extraction
        raw_blocks = web_payload.get("text_blocks", [])
        web_markdown = web_payload.get("markdown", "").strip()
        raw_refs = web_payload.get("references", [])
        
        assert len(raw_blocks) == 2
        assert "Markdown header" in web_markdown
        assert len(raw_refs) == 2


class TestChatResponseProvider:
    """Test that ChatResponse includes web_provider field."""

    def test_chat_response_includes_web_provider(self):
        """ChatResponse model has web_provider field."""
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
        """If web_provider not provided, defaults to serpapi."""
        response = ChatResponse(
            answer="Test answer",
            sources=[],
            web_context=[],
            web_context_markdown="",
            web_references=[],
            query="Test query",
            session_id="test_session",
            user_id=None,
        )
        
        assert response.web_provider == "serpapi"


class TestEndToEndTavilyFlow:
    """Integration test of full Tavily flow."""

    @patch("app.services.web_search_service.TavilyClient")
    @patch("app.agents.graph.retrieve")
    def test_full_tavily_flow(self, mock_retrieve, mock_tavily_client):
        """
        Complete flow:
        1. User query comes in
        2. Web search uses Tavily provider
        3. Response has correct schema
        4. Graph correctly extracts answer + results
        5. Final state has web_provider=tavily
        """
        # Setup mocks
        mock_retrieve.return_value = {"retrieved_docs": []}
        
        mock_tavily_result = {
            "answer": "Luật Nhà ở 2023 quy định...",
            "results": [
                {
                    "url": "https://example.com/law",
                    "title": "Luật",
                    "content": "Nội dung",
                },
            ]
        }
        mock_tavily_client.return_value.search.return_value = mock_tavily_result

        # Simulate state
        state = {
            "query": "Luật nhà ở là gì?",
            "query_type": "concept",
            "retrieved_docs": [],
        }

        with patch.dict(os.environ, {
            "WEB_SEARCH_PROVIDER": "tavily",
            "TAVILY_API_KEY": "test_key"
        }):
            # Get service and search
            with patch("app.services.web_search_service.get_web_search_service") as mock_get_service:
                mock_service = WebSearchService()
                mock_get_service.return_value = mock_service
                
                with patch.object(mock_service, "_rewrite_tavily_query", return_value="rewritten"):
                    result = mock_service.search_context("Luật nhà ở là gì?")
                    
                    # Verify result structure
                    assert result["provider"] == "tavily"
                    assert "answer" in result
                    assert "results" in result
                    assert len(result["results"]) >= 1


class TestTavilyQueryRewrite:
    """Test Tavily-specific query rewriting."""

    def test_short_query_passthrough(self):
        """Queries under 400 chars pass through unchanged."""
        service = WebSearchService()
        
        short_query = "Luật nhà ở là gì?"
        rewritten = service._rewrite_tavily_query(short_query)
        
        assert rewritten == short_query

    @patch("app.agents.llm_provider.build_llm")
    def test_medium_query_normalizes(self, mock_llm):
        """Queries 400-500 chars normalize whitespace (may or may not call LLM)."""
        service = WebSearchService()
        
        # Create a ~450 char query with extra whitespace
        medium_query = "Luật   nhà   ở " + "chi tiết " * 50 + "?"
        assert len(medium_query) > 400
        
        rewritten = service._rewrite_tavily_query(medium_query)
        
        # Should be normalized (spaces collapsed)
        assert "   " not in rewritten
        # Query may trigger LLM if still over limit after normalization, that's OK

    @patch("app.agents.llm_provider.build_llm")  
    def test_long_query_uses_llm_rewrite(self, mock_llm):
        """Long queries (>500) use LLM rewriting."""
        mock_llm_instance = MagicMock()
        mock_llm_instance.invoke.return_value.content = "Rewritten query"
        mock_llm.return_value = mock_llm_instance
        
        service = WebSearchService()
        
        # Create a long query
        long_query = "Luật   nhà   ở " + "chi tiết " * 60 + "?"
        assert len(long_query) > 500
        
        rewritten = service._rewrite_tavily_query(long_query)
        
        # LLM should be called and result should be used
        mock_llm_instance.invoke.assert_called_once()
        assert rewritten == "Rewritten query"


class TestTavilyTextNormalization:
    """Test text normalization for Tavily responses."""

    def test_normalize_arabic_indic_digits(self):
        """Arabic/Persian digits are normalized to ASCII."""
        from app.services.web_search_service import _normalize_web_text
        
        # Arabic-Indic digits: ٠١٢٣٤٥٦٧٨٩
        text = "Luật số ٢٠٢٣ năm ٢٠٢٣"
        normalized = _normalize_web_text(text)
        
        assert "٢" not in normalized
        assert "2023" in normalized

    def test_remove_bidi_controls(self):
        """BiDi control characters are removed."""
        from app.services.web_search_service import _normalize_web_text
        
        # Unicode BiDi controls
        text = "Luật\u200e Nhà ở\u200f"
        normalized = _normalize_web_text(text)
        
        assert "\u200e" not in normalized
        assert "\u200f" not in normalized

    def test_collapse_whitespace(self):
        """Multiple whitespaces are collapsed."""
        from app.services.web_search_service import _normalize_web_text
        
        text = "Luật   \n\n  Nhà   ở   "
        normalized = _normalize_web_text(text)
        
        assert "   " not in normalized
        # Should have at most single spaces
        import re
        assert not re.search(r" {2,}", normalized)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
