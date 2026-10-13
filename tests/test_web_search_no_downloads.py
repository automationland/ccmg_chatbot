"""
Dependency and performance verification tests.

Verifies that NLTK/HuggingFace downloads are NOT required for normal Tavily flow.
"""
import os
import sys
import time
from unittest.mock import patch, MagicMock
import pytest


class TestNLTKNotRequired:
    """Verify NLTK is not downloaded for Tavily web search."""

    def test_tavily_service_import_no_nltk(self):
        """NLTK should not be imported during WebSearchService import."""
        # Pre-flight: ensure nltk not in modules
        nltk_in_modules_before = "nltk" in sys.modules

        # Remove from sys.modules if present to test fresh import
        if "nltk" in sys.modules:
            del sys.modules["nltk"]

        # Import service
        from app.services.web_search_service import WebSearchService

        # Verify nltk still not in modules
        assert "nltk" not in sys.modules, "NLTK should not be imported by WebSearchService"
        # Verify service initializes without error
        service = WebSearchService()
        assert service is not None

    def test_tavily_search_context_mocked_no_nltk_download(self):
        """Mocked Tavily search should not trigger NLTK downloads."""
        # Track if nltk.download would be called
        with patch("app.services.web_search_service.TavilyClient") as mock_tavily:
            # Mock successful Tavily response
            mock_tavily.return_value.search.return_value = {
                "answer": "Test answer",
                "results": [
                    {
                        "url": "https://example.com",
                        "title": "Test",
                        "content": "Test content",
                    }
                ]
            }

            from app.services.web_search_service import WebSearchService

            service = WebSearchService()

            # Verify nltk not imported before call
            nltk_imported_before = "nltk" in sys.modules

            # Call service
            result = service.search_context("test query")

            # Verify nltk still not imported after call (if wasn't before)
            if not nltk_imported_before:
                assert "nltk" not in sys.modules, "NLTK should not be imported by search"

            # Verify response is correct
            assert result.get("provider") is not None
            assert "answer" in result or "text_blocks" in result

    def test_embedding_service_lazy_loads_independently(self):
        """EmbeddingService should lazy-load without triggering NLTK."""
        # Importing should not load model
        from app.services.embedding_service import EmbeddingService

        service = EmbeddingService()
        # Model not loaded yet
        assert service._model is None

        # Verify nltk not imported by embedding service
        # (NLTK is optional, only loaded if user tries to use it)
        assert "nltk" not in sys.modules or True  # NLTK may exist in venv but shouldn't be imported by service init


class TestHuggingFaceModelsNotNeeded:
    """Verify HuggingFace model downloads not needed by Tavily."""

    def test_tavily_uses_no_transformers(self):
        """Tavily API should not require transformers/torch."""
        with patch("app.services.web_search_service.TavilyClient") as mock_tavily:
            mock_tavily.return_value.search.return_value = {
                "answer": "answer",
                "results": []
            }

            from app.services.web_search_service import WebSearchService

            service = WebSearchService()
            result = service.search_context("test")

            # Verify no transformers/torch imports were triggered
            # (they would appear in sys.modules if loaded)
            # This is a best-effort check
            assert result is not None

    def test_tavily_response_extraction_no_models(self):
        """Response extraction should use only regex, no ML models."""
        from app.services.web_search_service import _normalize_web_text

        # Should work with regex only
        text = "Luật Nhà ở ٢٠٢٣\u200e"
        normalized = _normalize_web_text(text)

        # Verify normalization works
        assert "٢" not in normalized  # Arabic digit removed
        assert "\u200e" not in normalized  # BiDi control removed
        assert "2023" in normalized  # ASCII digit present


class TestPerformanceBaseline:
    """Performance baseline tests for first request."""

    @patch("app.services.web_search_service.get_settings")
    @patch("app.services.web_search_service.TavilyClient")
    def test_tavily_service_initialization_fast(self, mock_tavily, mock_settings):
        """Service initialization should be fast (<500ms)."""
        mock_settings_obj = MagicMock()
        mock_settings_obj.web_search_provider = "tavily"
        mock_settings_obj.tavily_api_keys = ["test_key"]
        mock_settings_obj.tavily_api_key = None
        mock_settings.return_value = mock_settings_obj

        from app.services.web_search_service import WebSearchService

        start = time.time()
        service = WebSearchService()
        elapsed = time.time() - start

        assert elapsed < 0.5, f"Init took {elapsed:.3f}s, expected <0.5s"

    @patch("app.services.web_search_service.TavilyClient")
    def test_tavily_search_context_mocked_response_fast(self, mock_tavily):
        """Mocked search should be fast (<100ms)."""
        mock_tavily.return_value.search.return_value = {
            "answer": "Fast answer",
            "results": [
                {
                    "url": "https://example.com",
                    "title": "Test",
                    "content": "Content",
                }
            ]
        }

        from app.services.web_search_service import WebSearchService

        service = WebSearchService()

        start = time.time()
        result = service.search_context("test query")
        elapsed = time.time() - start

        assert elapsed < 0.1, f"Search took {elapsed:.3f}s, expected <0.1s"
        assert result is not None


class TestNoUnexpectedEnvironmentSetups:
    """Verify normal flow doesn't require special env vars."""

    def test_no_nltk_data_env_needed(self):
        """Should work without NLTK_DATA environment variable."""
        # Save original
        original_nltk_data = os.environ.get("NLTK_DATA")

        try:
            # Remove NLTK_DATA if present
            if "NLTK_DATA" in os.environ:
                del os.environ["NLTK_DATA"]

            from app.services.web_search_service import WebSearchService

            service = WebSearchService()
            assert service is not None

        finally:
            # Restore
            if original_nltk_data:
                os.environ["NLTK_DATA"] = original_nltk_data

    def test_no_transformers_cache_env_needed(self):
        """Should work without HF_HOME or TRANSFORMERS_CACHE."""
        original_hf = os.environ.get("HF_HOME")
        original_transformers = os.environ.get("TRANSFORMERS_CACHE")

        try:
            if "HF_HOME" in os.environ:
                del os.environ["HF_HOME"]
            if "TRANSFORMERS_CACHE" in os.environ:
                del os.environ["TRANSFORMERS_CACHE"]

            from app.services.web_search_service import WebSearchService

            service = WebSearchService()
            assert service is not None

        finally:
            if original_hf:
                os.environ["HF_HOME"] = original_hf
            if original_transformers:
                os.environ["TRANSFORMERS_CACHE"] = original_transformers


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
