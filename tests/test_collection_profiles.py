"""Unit tests for Qdrant collection search profile resolution."""
from app.utils.collection_profiles import (
    LAW_CONCEPT_COLLECTION,
    LAW_MCQ_COLLECTION,
    MCQ_CONCEPT_SPARSE_VECTOR,
    get_search_profile,
)


def test_lookup_uses_default_law_collection_with_colbert():
    profile = get_search_profile("lookup")
    assert profile.collection_name is None
    assert profile.sparse_vector_name is None
    assert profile.use_colbert is True
    assert profile.search_type == "hybrid"


def test_mcq_uses_mcq_collection_sparse_no_colbert():
    profile = get_search_profile("mcq")
    assert profile.collection_name == LAW_MCQ_COLLECTION
    assert profile.sparse_vector_name == MCQ_CONCEPT_SPARSE_VECTOR
    assert profile.use_colbert is False


def test_concept_uses_concept_collection_sparse_no_colbert():
    profile = get_search_profile("concept")
    assert profile.collection_name == LAW_CONCEPT_COLLECTION
    assert profile.sparse_vector_name == MCQ_CONCEPT_SPARSE_VECTOR
    assert profile.use_colbert is False
