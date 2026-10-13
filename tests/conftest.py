"""Test configuration."""
import pytest
import sys
import os

# Add project root to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# Import fixtures to make them available to all tests
try:
    from tests.fixtures.tavily_responses import (  # noqa: F401
        TAVILY_MCQ_RESPONSE,
        TAVILY_LOOKUP_RESPONSE,
        TAVILY_CONCEPT_RESPONSE,
        SERPAPI_MCQ_RESPONSE,
        make_rag_doc,
        make_rag_docs,
        make_tavily_response,
        make_serpapi_response,
        make_state,
    )
except ImportError:
    # Fallback for running from different contexts
    try:
        from fixtures.tavily_responses import (  # noqa: F401
            TAVILY_MCQ_RESPONSE,
            TAVILY_LOOKUP_RESPONSE,
            TAVILY_CONCEPT_RESPONSE,
            SERPAPI_MCQ_RESPONSE,
            make_rag_doc,
            make_rag_docs,
            make_tavily_response,
            make_serpapi_response,
            make_state,
        )
    except ImportError:
        pass  # Fixtures will be imported directly in tests if needed


@pytest.fixture(autouse=True)
def _no_article_expansion(monkeypatch):
    """Unit tests must not hit Qdrant: disable full-article context expansion in generate.

    Tests of the expansion itself call expand_top_articles directly with a mocked search service.
    """
    from app.config.settings import get_settings
    monkeypatch.setattr(get_settings(), "expand_top_articles", 0)
