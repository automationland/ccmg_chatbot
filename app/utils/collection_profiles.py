"""Qdrant collection search profiles for chat retrieval (lookup vs MCQ vs concept)."""
from dataclasses import dataclass
from typing import Optional

LAW_MCQ_COLLECTION = "law_mcq_collection"
LAW_CONCEPT_COLLECTION = "law_concept_collection"
MCQ_CONCEPT_SPARSE_VECTOR = "bm25"


@dataclass(frozen=True)
class CollectionSearchProfile:
    """Vector names and flags for multi-stage hybrid search per collection."""

    collection_name: Optional[str]
    sparse_vector_name: Optional[str]
    use_colbert: bool
    search_type: str = "hybrid"


def get_search_profile(query_type: str) -> CollectionSearchProfile:
    """
    Resolve Qdrant target and hybrid pipeline options from classify query_type.

    - lookup: main law collection (dense + bm25 + ColBERT) — same as /search API
    - mcq / concept: dedicated collections (dense + bm25 + ColBERT, RRF then cross-encoder in graph)
    """
    if query_type == "mcq":
        return CollectionSearchProfile(
            collection_name=LAW_MCQ_COLLECTION,
            sparse_vector_name=MCQ_CONCEPT_SPARSE_VECTOR,
            use_colbert=False,
        )
    if query_type == "concept":
        return CollectionSearchProfile(
            collection_name=LAW_CONCEPT_COLLECTION,
            sparse_vector_name=MCQ_CONCEPT_SPARSE_VECTOR,
            use_colbert=False,
        )
    # lookup and any other type that hits law chunks
    return CollectionSearchProfile(
        collection_name=None,
        sparse_vector_name=None,
        use_colbert=True,
    )
