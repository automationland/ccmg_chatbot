import json
from app.agents.nodes.retrieve import _get_hybrid_search_resources
from tests.ir_metrics import extract_primary_articles
from qdrant_client import models

client, dense_model, sparse_model, colbert_model = _get_hybrid_search_resources()

with open('data/eval_100_cases.json', 'r', encoding='utf-8') as f:
    cases = json.load(f)[:24]

c = cases[22] # CD2_36
q = c['question']
gt_text = c.get('gt_reasoning', '') + ' ' + c.get('gt_term_label', '') + ' ' + c.get('gt_term_content', '')
gt_articles = extract_primary_articles(gt_text)

d_raw = dense_model.encode([q])[0]
dense_vector = d_raw.tolist() if hasattr(d_raw, 'tolist') else list(d_raw)
sparse_raw = list(sparse_model.embed([q]))[0]
colbert_vector = list(colbert_model.embed([q]))[0].tolist()
sparse_vector = models.SparseVector(
    indices=sparse_raw.indices.tolist() if hasattr(sparse_raw.indices, 'tolist') else list(sparse_raw.indices),
    values=sparse_raw.values.tolist() if hasattr(sparse_raw.values, 'tolist') else list(sparse_raw.values),
)
resp = client.query_points(
    collection_name='ccmg',
    prefetch=[
        models.Prefetch(query=dense_vector, using='dense', limit=40),
        models.Prefetch(query=sparse_vector, using='bm25', limit=40),
        models.Prefetch(query=colbert_vector, using='colbertv2.0', limit=40),
    ],
    query=models.FusionQuery(fusion=models.Fusion.RRF),
    limit=40,
    with_payload=True
)

for idx, p in enumerate(resp.points[:25]):
    meta = p.payload or {}
    art = meta.get('article_no')
    law = meta.get('law_id')
    txt = f"{meta.get('exact_citation','')} {meta.get('law_title','')} điều {art} {meta.get('content','')}"
    is_hit = bool(extract_primary_articles(txt) & gt_articles)
    print(f"Rank {idx+1:>2}: law={law}, art={art}, hit={is_hit}, score={p.score:.4f}")
