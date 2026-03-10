"""
Integration test: filter Qdrant bằng article_no + clause_no + law_id.

Yêu cầu: Qdrant đang chạy và collection đã được ingest data.
Chạy:
    pytest tests/test_qdrant_filter.py -v -s
"""
import pytest
from qdrant_client import QdrantClient
from qdrant_client import models

from app.config.settings import get_settings


@pytest.fixture(scope="module")
def qdrant_client():
    settings = get_settings()
    client = QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key, timeout=30)
    return client


@pytest.fixture(scope="module")
def collection(qdrant_client):
    settings = get_settings()
    return settings.QDRANT_COLLECTION


def test_filter_article_26_clause_2_ldd2024(qdrant_client, collection):
    """
    Scroll filter: law_id=LDD2024, article_no=26, clause_no=2.
    Kỳ vọng: tìm được ít nhất 1 chunk.
    """
    results, _ = qdrant_client.scroll(
        collection_name=collection,
        scroll_filter=models.Filter(
            must=[
                models.FieldCondition(key="law_id",    match=models.MatchValue(value="LDD2024")),
                models.FieldCondition(key="article_no", match=models.MatchValue(value=26)),
                models.FieldCondition(key="clause_no",  match=models.MatchValue(value=2)),
            ]
        ),
        with_payload=True,
        limit=20,
    )

    print(f"\n--- Filter: LDD2024 / Dieu 26 / Khoan 2 ---")
    print(f"Chunks found: {len(results)}")
    for point in results:
        print(f"\n  point_id : {point.id}")
        print(f"  chunk_id : {point.payload.get('chunk_id')}")
        print(f"  citation : {point.payload.get('exact_citation', '').encode('ascii', 'replace').decode()}")
        print(f"  content  : {point.payload.get('content', '')[:200].encode('ascii', 'replace').decode()}")

    assert len(results) > 0, (
        "No chunks found for LDD2024 / article_no=26 / clause_no=2. "
        "Check: (1) data ingested, (2) payload indexes exist, (3) law_id is exactly 'LDD2024'."
    )


def test_payload_indexes_exist(qdrant_client, collection):
    """
    Kiểm tra các payload index đã được tạo trên collection.
    """
    info = qdrant_client.get_collection(collection)
    schema = info.payload_schema or {}

    print(f"\n--- Payload indexes on collection '{collection}' ---")
    if schema:
        for field, meta in schema.items():
            print(f"  {field}: {meta}")
    else:
        print("  (no indexes found)")

    expected_indexed = ["law_id", "article_no", "clause_no"]
    missing = [f for f in expected_indexed if f not in schema]

    assert not missing, (
        f"Các field sau chưa được đánh index: {missing}. "
        "Chạy ingest lại hoặc gọi _create_law_payload_indexes() thủ công."
    )
