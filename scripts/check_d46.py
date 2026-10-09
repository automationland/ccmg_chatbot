from qdrant_client import models
from app.agents.nodes.retrieve import _get_hybrid_search_resources

client, _, _, _ = _get_hybrid_search_resources()

res, _ = client.scroll(
    collection_name="ccmg",
    scroll_filter=models.Filter(
        must=[
            models.FieldCondition(key="law_id", match=models.MatchValue(value="LKDBDS2023")),
            models.FieldCondition(key="article_no", match=models.MatchValue(value="46")),
        ]
    ),
    limit=5,
    with_payload=True
)
print("Found LKDBDS2023 D46 chunks:", len(res))
for p in res:
    print("Citation:", p.payload.get("exact_citation"))
    print("Content preview:", str(p.payload.get("content"))[:200])
