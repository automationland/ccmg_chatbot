import json
from qdrant_client import models
from app.agents.nodes.retrieve import CustomSearchServiceRetriever, _get_hybrid_search_resources
from app.services.search_service import SearchService
from tests.ir_metrics import extract_primary_articles

retriever = CustomSearchServiceRetriever(search_service=SearchService(), query_type="lookup", search_params={})

with open("data/eval_100_cases.json", "r", encoding="utf-8") as f:
    cases = json.load(f)[:24]

client, dense_model, sparse_model, colbert_model = _get_hybrid_search_resources()

hit_raw_15 = 0
hit_raw_40 = 0

for i, c in enumerate(cases):
    q = c["question"]
    gt_text = c.get("gt_reasoning", "") + " " + c.get("gt_term_label", "") + " " + c.get("gt_term_content", "")
    gt_articles = extract_primary_articles(gt_text)
    
    dense_raw = dense_model.encode([q], show_progress_bar=False)[0]
    dense_vector = dense_raw.tolist() if hasattr(dense_raw, "tolist") else list(dense_raw)
    sparse_raw = list(sparse_model.embed([q]))[0]
    colbert_vector = list(colbert_model.embed([q]))[0].tolist()
    sparse_vector = models.SparseVector(
        indices=sparse_raw.indices.tolist() if hasattr(sparse_raw.indices, "tolist") else list(sparse_raw.indices),
        values=sparse_raw.values.tolist() if hasattr(sparse_raw.values, "tolist") else list(sparse_raw.values),
    )
    resp = client.query_points(
        collection_name="ccmg",
        prefetch=[
            models.Prefetch(query=dense_vector, using="dense", limit=40),
            models.Prefetch(query=sparse_vector, using="bm25", limit=40),
            models.Prefetch(query=colbert_vector, using="colbertv2.0", limit=40),
        ],
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        limit=40,
        with_payload=True
    )
    
    # Check hit in raw top 15
    h15 = False
    for p in resp.points[:15]:
        meta = p.payload or {}
        txt = f"{meta.get('exact_citation','')} {meta.get('law_title','')} điều {meta.get('article_no','')} {meta.get('content','')}"
        if extract_primary_articles(txt) & gt_articles:
            h15 = True
            break
            
    # Check hit in raw top 40
    h40 = False
    rank_hit = None
    for r_i, p in enumerate(resp.points[:40]):
        meta = p.payload or {}
        txt = f"{meta.get('exact_citation','')} {meta.get('law_title','')} điều {meta.get('article_no','')} {meta.get('content','')}"
        if extract_primary_articles(txt) & gt_articles:
            h40 = True
            if rank_hit is None:
                rank_hit = r_i + 1
            
    if h15: hit_raw_15 += 1
    if h40: hit_raw_40 += 1
    print(f"[{i+1:>2}] {c['id']:<8} | Raw@15={h15} | Raw@40={h40} (Rank #{rank_hit}) | GT={list(gt_articles)}")

print(f"\nHit Rate Raw@15: {hit_raw_15}/24 ({hit_raw_15/24*100:.1f}%)")
print(f"Hit Rate Raw@40: {hit_raw_40}/24 ({hit_raw_40/24*100:.1f}%)")
