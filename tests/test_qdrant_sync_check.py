"""
Kiểm tra chi tiết chunks bị thiếu giữa file JSON và Qdrant.
Xác định xem cần re-index hay re-chunk từ .docx.
"""
import json
import sys
from pathlib import Path
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).parent.parent))
from app.config.settings import get_settings
from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue

DATA_CHUNKS_DIR = Path(__file__).parent.parent / "data" / "law_chunks"
DATA_RAW_DIR = Path(__file__).parent.parent / "data" / "raw"


# Map law_id → (docx filename pattern, law_title trong docx)
LAW_TO_DOCX: dict[str, tuple[str, str]] = {
    "LTHUETNDN":   ("Luật thuế thu nhập doanh nghiệp 2025",  "LTHUETNDN2025"),
    "LCRT2022":    ("Luật phòng chống rửa tiền 2022",         "LCRT2022"),
    "LDD2024":     ("Luật đất đai 2024",                     "LDD2024"),
    "LDS2015":     ("Luật dân sự 2015",                       "LDS2015"),
    "LDT2025":     ("luật đầu tư 2025",                       "LDT2025"),
    "LKDBDS2023":  ("Luật Kinh doanh bất động sản 2023",      "LKDBDS2023"),
    "LNO2023":     ("Luật nhà ở 2023",                        "LNO2023"),
    "LTHUEGTGT2024": ("Luật thuế giá trị gia tăng",           "LTHUEGTGT2024"),
    "LTHUETNCN":   ("Luật thuế thu nhập cá nhân 2024",       "LTHUETNCN2024"),
}


def _find_docx(raw_dir: Path, law_id: str, law_title: str) -> Path | None:
    """Tìm file .docx tương ứng với law_id."""
    hint, fallback = LAW_TO_DOCX.get(law_id, ("", ""))
    for keyword in [hint, law_title.split()[0], fallback]:
        if not keyword:
            continue
        matches = list(raw_dir.glob(f"*{keyword}*.docx"))
        if matches:
            return matches[0]
    return None


def load_local_chunks():
    """Load all chunks from data/law_chunks/."""
    by_law: dict[str, dict] = {}
    for f in sorted(DATA_CHUNKS_DIR.glob("*.json")):
        with open(f, encoding="utf-8") as fh:
            chunks = json.load(fh)
        if not chunks:
            continue
        first = chunks[0].get("metadata", {})
        law_id = first.get("law_id") or f.stem.replace("_chunks", "")
        ids = [c["id"] for c in chunks]
        by_law[law_id] = {
            "file": f.name,
            "law_title": first.get("law_title", ""),
            "law_no": first.get("law_no", ""),
            "total_entries": len(chunks),
            "unique_ids": set(ids),
            "entries": {c["id"]: c for c in chunks},
        }
    return by_law


def load_qdrant_chunks(client, collection):
    """Load all chunks from Qdrant grouped by law_id."""
    by_law: dict[str, dict] = {}
    offset = None
    while True:
        recs, next_off = client.scroll(
            collection_name=collection,
            scroll_filter=None,
            limit=1000,
            with_payload=["law_id", "chunk_id", "content"],
            with_vectors=False,
            offset=offset,
        )
        for r in recs:
            p = r.payload or {}
            lid = p.get("law_id", "?")
            cid = p.get("chunk_id", "")
            if lid not in by_law:
                by_law[lid] = {
                    "law_title": p.get("law_title", ""),
                    "count": 0,
                    "unique_ids": set(),
                    "ids_with_content": {},
                }
            by_law[lid]["count"] += 1
            if cid:
                by_law[lid]["unique_ids"].add(cid)
                by_law[lid]["ids_with_content"][cid] = p.get("content", "")[:100]
        if next_off is None:
            break
        offset = next_off
    return by_law


def main():
    settings = get_settings()
    client = QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key)
    col = settings.QDRANT_COLLECTION

    print(f"Qdrant collection: {col}")
    print(f"Chunks dir: {DATA_CHUNKS_DIR}")
    print(f"Raw dir: {DATA_RAW_DIR}\n")

    local = load_local_chunks()
    qdrant = load_qdrant_chunks(client, col)

    # 1. Tổng hợp
    all_law_ids = sorted(set(local.keys()) | set(qdrant.keys()))

    issues = []

    for lid in all_law_ids:
        linfo = local.get(lid, {})
        qinfo = qdrant.get(lid, {})

        local_uniq = len(linfo.get("unique_ids", set())) if linfo else 0
        qdrant_uniq = len(qinfo.get("unique_ids", set())) if qinfo else 0
        local_entries = linfo.get("total_entries", 0) if linfo else 0
        qdrant_entries = qinfo.get("count", 0) if qinfo else 0

        # Các trường hợp
        if lid not in qdrant:
            # File có nhưng chưa index
            source = DATA_RAW_DIR / f"{linfo['file'].replace('_chunks.json', '.docx')}" if linfo else None
            issues.append({
                "type": "NOT_INDEXED",
                "law_id": lid,
                "law_title": linfo.get("law_title", ""),
                "file": linfo.get("file", ""),
                "local_entries": local_entries,
                "local_uniq": local_uniq,
                "qdrant_uniq": 0,
                "missing_chunks": linfo.get("unique_ids", set()),
                "has_source_docx": bool(source and source.exists()) if source else False,
            })
        elif lid not in local:
            # Đã index nhưng file gốc không còn
            issues.append({
                "type": "NO_LOCAL_FILE",
                "law_id": lid,
                "law_title": qinfo.get("law_title", ""),
                "qdrant_uniq": qdrant_uniq,
            })
        elif local_uniq < qdrant_uniq:
            # File có ít unique hơn Qdrant → cần re-chunk từ .docx
            missing_ids = qinfo["unique_ids"] - linfo.get("unique_ids", set())
            issues.append({
                "type": "RECHUNK_NEEDED",
                "law_id": lid,
                "law_title": linfo.get("law_title", ""),
                "file": linfo.get("file", ""),
                "local_entries": local_entries,
                "local_uniq": local_uniq,
                "qdrant_uniq": qdrant_uniq,
                "missing_ids": missing_ids,
                "missing_count": len(missing_ids),
            })
        elif local_uniq == qdrant_uniq:
            # OK
            pass
        else:
            # File nhiều hơn Qdrant → có thể cần index thêm
            extra_ids = linfo["unique_ids"] - qinfo["unique_ids"]
            if extra_ids:
                issues.append({
                    "type": "REINDEX_NEEDED",
                    "law_id": lid,
                    "law_title": linfo.get("law_title", ""),
                    "file": linfo.get("file", ""),
                    "local_entries": local_entries,
                    "local_uniq": local_uniq,
                    "qdrant_uniq": qdrant_uniq,
                    "extra_ids": extra_ids,
                    "extra_count": len(extra_ids),
                })

    # Phân loại
    not_indexed = [i for i in issues if i["type"] == "NOT_INDEXED"]
    no_local_file = [i for i in issues if i["type"] == "NO_LOCAL_FILE"]
    rechunk_needed = [i for i in issues if i["type"] == "RECHUNK_NEEDED"]
    reindex_needed = [i for i in issues if i["type"] == "REINDEX_NEEDED"]

    print("=" * 70)
    print("BÁO CÁO KIỂM TRA ĐỒNG BỘ CHUNKS")
    print("=" * 70)

    if not_indexed:
        print(f"\n📦 CHƯA INDEX ({len(not_indexed)} luật) — cần ingest file chunk:")
        for i in not_indexed:
            print(f"  [{i['law_id']}] {i['law_title']}")
            print(f"    File: {i['file']} ({i['local_entries']} entries, {i['local_uniq']} unique)")

    if no_local_file:
        print(f"\n⚠️  FILE GỐC KHÔNG CÒN ({len(no_local_file)} luật) — chunks đang trong Qdrant:")
        for i in no_local_file:
            print(f"  [{i['law_id']}] {i['law_title']}")
            print(f"    Qdrant: {i['qdrant_uniq']} unique chunks")
            print(f"    → Cần giữ nguyên, KHÔNG re-index từ file chunk")

    if rechunk_needed:
        print(f"\n🔄 RECHUNK TỪ .DOCX ({len(rechunk_needed)} luật) — file chunk không đủ chunks:")
        for i in rechunk_needed:
            print(f"  [{i['law_id']}] {i['law_title']}")
            print(f"    File hiện tại: {i['file']} ({i['local_entries']} entries, {i['local_uniq']} unique)")
            print(f"    Qdrant: {i['qdrant_uniq']} unique chunks")
            print(f"    ⚠️  Thiếu: {i['missing_count']} chunks")
            docx_path = _find_docx(DATA_RAW_DIR, i["law_id"], i["law_title"])
            if docx_path:
                print(f"    → Nguồn .docx: {docx_path.name}")
            else:
                print(f"    → Nguồn .docx: KHÔNG TÌM THẤY")

    if reindex_needed:
        print(f"\n📤 RE-INDEX FILE ({len(reindex_needed)} luật) — cần upload thêm chunks:")
        for i in reindex_needed:
            print(f"  [{i['law_id']}] {i['law_title']}")
            print(f"    File: {i['file']} ({i['local_entries']} entries, {i['local_uniq']} unique)")
            print(f"    Qdrant: {i['qdrant_uniq']} unique chunks")
            print(f"    Thừa trong file: {i['extra_count']} chunks")
            # Đề xuất chunks cần thêm
            for eid in sorted(i['extra_ids'])[:5]:
                print(f"      + {eid}")
            if len(i['extra_ids']) > 5:
                print(f"      ... và {len(i['extra_ids']) - 5} chunks khác")

    if not issues:
        print("\n✅ Tất cả chunks đã đồng bộ giữa file và Qdrant!")

    # In ra chunks đề xuất cần re-index (danh sách đầy đủ)
    print("\n" + "=" * 70)
    print("HƯỚNG XỬ LÝ")
    print("=" * 70)

    to_index = [i for i in issues if i["type"] in ("NOT_INDEXED", "REINDEX_NEEDED")]
    if to_index:
        print("\n1. Cần RE-INDEX (upload lại chunks từ file):")
        for i in to_index:
            print(f"   POST /data/ingest-chunks-file → {i['file']}")

    if rechunk_needed:
        print("\n2. Cần RE-CHUNK từ .docx rồi INDEX:")
        for i in rechunk_needed:
            print(f"   [{i['law_id']}] {i['law_title']}")
            docx_path = _find_docx(DATA_RAW_DIR, i["law_id"], i["law_title"])
            print(f"   → Upload: {docx_path.name if docx_path else 'KHÔNG TÌM THẤY'}")

    # Tóm tắt
    total_missing = sum(i.get("missing_count", 0) for i in rechunk_needed)
    total_to_index = sum(i.get("local_uniq", 0) for i in to_index)
    print(f"\n--- Tóm tắt ---")
    print(f"  Cần re-index: {len(to_index)} luật, ~{total_to_index} chunks")
    print(f"  Cần re-chunk: {len(rechunk_needed)} luật, ~{total_missing} chunks thiếu")
    print(f"  File còn nguyên: {len(no_local_file)} luật (giữ nguyên)")


if __name__ == "__main__":
    main()
