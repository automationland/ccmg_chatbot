import json
from qdrant_client import models
from app.agents.nodes.retrieve import _get_hybrid_search_resources
from tests.ir_metrics import extract_primary_articles

client, dense_model, sparse_model, colbert_model = _get_hybrid_search_resources()

# 1. Check if ND94 or dieu 1 exist in Qdrant
res_nd94, _ = client.scroll(
    collection_name="ccmg",
    scroll_filter=models.Filter(
        should=[
            models.FieldCondition(key="law_id", match=models.MatchValue(value="ND94_2024")),
            models.FieldCondition(key="law_id", match=models.MatchValue(value="ND94")),
            models.FieldCondition(key="law_id", match=models.MatchValue(value="ND942024")),
        ]
    ),
    limit=5
)
print("ND94 points in Qdrant:", len(res_nd94))

# 2. Check all distinct law_ids in Qdrant
points, _ = client.scroll(collection_name="ccmg", limit=100, with_payload=True)
law_ids = set()
for p in points:
    if p.payload and "law_id" in p.payload:
        law_ids.add(p.payload["law_id"])
print("Sample law_ids:", law_ids)

# 3. Check query for CD1_89 with options vs without options
q89 = "Chủ thể nào KHÔNG phải là đối tượng áp dụng của Luật KDBĐS 2023?"
fq89 = q89 + "\n" + "A. Doanh nghiệp môi giới BĐS. | B. Cá nhân mua nhà để ở. | C. Cơ quan nhà nước thực hiện bán tài sản công theo pháp luật về quản lý, sử dụng tài sản công. | D. Chủ đầu tư dự án khu đô thị."

d_raw = dense_model.encode([fq89])[0]
d_q89 = d_raw.tolist() if hasattr(d_raw, "tolist") else list(d_raw)
s_q89 = list(sparse_model.embed([fq89]))[0]
s_v89 = models.SparseVector(indices=s_q89.indices.tolist(), values=s_q89.values.tolist())
c_q89 = list(colbert_model.embed([fq89]))[0].tolist()

resp89 = client.query_points(
    collection_name="ccmg",
    prefetch=[
        models.Prefetch(query=d_q89, using="dense", limit=40),
        models.Prefetch(query=s_v89, using="bm25", limit=40),
        models.Prefetch(query=c_q89, using="colbertv2.0", limit=40),
    ],
    query=models.FusionQuery(fusion=models.Fusion.RRF),
    limit=40,
    with_payload=True
)

found_dieu1 = None
for idx, p in enumerate(resp89.points):
    meta = p.payload or {}
    art = str(meta.get("article_no", ""))
    law = str(meta.get("law_id", ""))
    txt = f"{meta.get('exact_citation','')} {meta.get('law_title','')} điều {art} {meta.get('content','')}"
    if "dieu 1" in extract_primary_articles(txt) and "LKDBDS" in law:
        found_dieu1 = idx + 1
        print(f"FQ89 found LKDBDS dieu 1 at Rank #{idx+1}")
        break

print(f"FQ89 Rank for LKDBDS Dieu 1: {found_dieu1}")
