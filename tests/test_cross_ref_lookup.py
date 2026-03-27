"""
Test: Cross-Reference Lookup
Kiểm tra:
  1. fetch_by_chunk_ids() — MatchAny filter trên indexed chunk_id
  2. search()             — vector search + auto cross-ref enrichment
"""
import sys
import os
import io

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services.qdrant_service import QdrantManager
from app.services.search_service import SearchService

SEP = "-" * 65

def eprint(*args, **kwargs):
    with open("tests/clean_test_output.txt", "a", encoding="utf-8") as f:
        print(*args, file=f, **kwargs)


def test_fetch_by_chunk_ids():
    """Test 1: Fetch trực tiếp theo chunk_id (không cần vector search)."""
    eprint(f"\n{SEP}")
    eprint("TEST 1 — fetch_by_chunk_ids()")
    eprint(SEP)

    qdrant = QdrantManager()

    # Lấy các chunk_id có trong LXD2025 (đã upload chưa? nếu chưa sẽ trả về rỗng)
    ids_to_test = [
        "LCC2024-D2-K1",     # khoản 1 Điều 2
        "LCC2024-D8",        # Điều 8
        "LCC2024-D2",        # Điều 2
        "NONEXISTENT-D99",   # ID không tồn tại — nên bị bỏ qua
    ]

    eprint(f"Fetching {len(ids_to_test)} chunk_ids: {ids_to_test}")
    result = qdrant.fetch_by_chunk_ids(ids_to_test)

    eprint(f"\n[OK] Found {len(result)} / {len(ids_to_test) - 1} valid chunks\n")
    for cid, doc in result.items():
        citation = doc["metadata"].get("exact_citation", cid)
        content_preview = doc["content"][:100].replace("\n", " ")
        eprint(f"  [{citation}]")
        eprint(f"    -> {content_preview}...")
        eprint()

    # Kiểm tra kết quả
    assert "NONEXISTENT-D99" not in result, "Non-existent ID should not be in result"
    if result:
        eprint("[OK] Test 1 PASS — MatchAny filter hoat dong dung")
    else:
        eprint("[WARN] Test 1: Khong tim thay chunk nao — co the LCC2024 chua duoc upload")
        eprint("   -> Hay chay: python tests/ingest_law_chunks_via_api.py truoc")


def test_search_with_cross_refs():
    """Test 2: search() + cross-reference enrichment."""
    eprint(f"\n{SEP}")
    eprint("TEST 2 — search() + cross-reference enrichment")
    eprint(SEP)

    svc = SearchService()

    query = "co quan dai dien ngoai giao duoc cong chung giao dich"
    eprint(f"Query: '{query}'")
    eprint(f"Filters: law_id=LCC2024")
    eprint()

    response = svc.search(
        query=query,
        top_k=3,
        filters={"law_id": "LCC2024"},
        search_type="dense",
        enrich_cross_refs=True,
    )

    eprint(f"TIME: {response.execution_time}s")
    eprint(f"CHUNKS: {len(response.results)}")

    total_refs = sum(len(c.references or []) for c in response.results)
    eprint(f"REFS: Total cross-references fetched: {total_refs}\n")

    for i, chunk in enumerate(response.results, 1):
        eprint(f"  [{i}] {chunk.metadata.get('exact_citation', chunk.id)} (score={chunk.score:.4f})")
        eprint(f"       {chunk.content[:120].replace(chr(10), ' ')}...")

        if chunk.references:
            eprint(f"       -> Cross-refs ({len(chunk.references)}):")
            for ref in chunk.references:
                eprint(f"         - [{ref.citation}] {ref.content[:80].replace(chr(10), ' ')}...")
        eprint()

    eprint(f"[OK] Test 2 PASS — search hoan thanh")


def test_search_no_cross_refs():
    """Test 3: search() với enrich_cross_refs=False (mode thuần vector)."""
    eprint(f"\n{SEP}")
    eprint("TEST 3 — search() với enrich_cross_refs=False")
    eprint(SEP)

    svc = SearchService()
    response = svc.search(
        query="nguoi yeu cau cong chung",
        top_k=2,
        filters={"law_id": "LCC2024"},
        search_type="dense",
        enrich_cross_refs=False,
    )

    for chunk in response.results:
        assert chunk.references is None or chunk.references == [], \
            f"Expected no cross-refs when enrich_cross_refs=False, got {chunk.references}"

    eprint(f"[OK] Test 3 PASS")
    eprint(f"   {len(response.results)} chunks tra ve, khong co cross-ref nao")


if __name__ == "__main__":
    eprint("=" * 65)
    eprint("  CROSS-REFERENCE LOOKUP TEST SUITE")
    eprint("=" * 65)

    try:
        test_fetch_by_chunk_ids()
    except Exception as e:
        eprint(f"[ERROR] Test 1: {e}")

    try:
        test_search_with_cross_refs()
    except Exception as e:
        eprint(f"[ERROR] Test 2: {e}")

    try:
        test_search_no_cross_refs()
    except Exception as e:
        eprint(f"[ERROR] Test 3: {e}")

    eprint(f"\n{'=' * 65}")
    eprint("  DONE")
    eprint("=" * 65)
