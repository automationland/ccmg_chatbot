"""So sánh chunk IDs trong file JSON gốc vs Qdrant để tìm chunks bị thiếu."""
import json
import sys
from pathlib import Path
from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue

sys.path.insert(0, str(Path(__file__).parent.parent))
from app.config.settings import get_settings


DATA_FILE = Path(__file__).parent.parent / "data" / "law_chunks" / "LDD2024_chunks.json"
OUTPUT_FILE = Path(__file__).parent / "ldd2024_missing_chunks.json"


def main():
    settings = get_settings()

    # 1. Load local chunks
    with open(DATA_FILE, encoding="utf-8") as f:
        local_chunks = json.load(f)

    total_entries = len(local_chunks)
    id_to_chunk = {c["id"]: c for c in local_chunks}
    local_ids = set(id_to_chunk.keys())

    # 2. Phát hiện duplicate trong file gốc
    seen: dict[str, list[int]] = {}
    for idx, c in enumerate(local_chunks):
        seen.setdefault(c["id"], []).append(idx)

    duplicates = {cid: idxs for cid, idxs in seen.items() if len(idxs) > 1}

    print(f"File entries: {total_entries}")
    print(f"Unique chunk IDs: {len(local_ids)}")
    print(f"Duplicate chunk IDs: {len(duplicates)} (tổng {total_entries - len(local_ids)} entries trùng)")
    print()

    # 3. Query Qdrant
    client = QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key,
    )
    col = settings.QDRANT_COLLECTION

    qdrant_ids: set[str] = set()
    offset = None

    while True:
        records, next_offset = client.scroll(
            collection_name=col,
            scroll_filter=Filter(
                must=[FieldCondition(key="law_id", match=MatchValue(value="LDD2024"))]
            ),
            limit=1000,
            with_payload=["chunk_id"],
            with_vectors=False,
            offset=offset,
        )
        for rec in records:
            cid = rec.payload.get("chunk_id", "")
            if cid:
                qdrant_ids.add(cid)

        if next_offset is None:
            break
        offset = next_offset

    print(f"Qdrant unique chunk IDs: {len(qdrant_ids)}")

    # 4. So sánh
    missing_ids = local_ids - qdrant_ids
    extra_ids = qdrant_ids - local_ids

    print(f"\nThiếu trong Qdrant (unique): {len(missing_ids)}")
    print(f"Thừa trong Qdrant (unique): {len(extra_ids)}")

    # 5. Ghi kết quả
    dupes_detail = []
    for cid in sorted(duplicates.keys(),
                      key=lambda x: int(x.split("-D")[1].split("-")[0])):
        idxs = duplicates[cid]
        m = id_to_chunk[cid]["metadata"]
        # So sánh nội dung giữa các bản sao
        contents = [local_chunks[i]["content"] for i in idxs]
        dupes_detail.append({
            "chunk_id": cid,
            "copies": len(idxs),
            "line_indices": idxs,
            "article_no": m.get("article_no"),
            "exact_citation": m.get("exact_citation"),
            "article_title": m.get("article_title"),
            "contents_differ": len(set(contents)) > 1,
            "content_preview": contents[0][:300],
        })

    missing_detail = []
    for cid in sorted(missing_ids):
        m = id_to_chunk[cid]["metadata"]
        missing_detail.append({
            "chunk_id": cid,
            "content": id_to_chunk[cid]["content"],
            "article_no": m.get("article_no"),
            "exact_citation": m.get("exact_citation"),
            "article_title": m.get("article_title"),
            "chapter": m.get("chapter"),
        })

    result = {
        "summary": {
            "file_entries": total_entries,
            "unique_chunk_ids_in_file": len(local_ids),
            "qdrant_chunk_count": len(qdrant_ids),
            "duplicate_count_in_file": total_entries - len(local_ids),
            "missing_count": len(missing_ids),
            "extra_count": len(extra_ids),
            "in_sync": len(missing_ids) == 0 and len(extra_ids) == 0,
        },
        "duplicates_in_file": dupes_detail,
        "missing_chunks": missing_detail,
        "extra_in_qdrant": sorted(extra_ids),
    }

    OUTPUT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDa ghi: {OUTPUT_FILE}")

    # 6. In summary
    print("\n--- Duplicate chunks trong file JSON ---")
    for d in dupes_detail:
        diff_tag = " ⚠ NỘI DUNG KHÁC NHAU" if d["contents_differ"] else ""
        print(f"  [{d['chunk_id']}] x{d['copies']} — Điều {d['article_no']} | {d['exact_citation']}{diff_tag}")
        print(f"    Preview: {d['content_preview'][:150]}...")

    if missing_ids:
        print("\n--- Missing in Qdrant ---")
        for m in missing_detail:
            print(f"  [{m['chunk_id']}] Điều {m['article_no']} | {m['exact_citation']}")
    else:
        print("\n✓ Khong co chunk nao thieu trong Qdrant.")


if __name__ == "__main__":
    main()
