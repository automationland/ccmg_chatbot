import json
from app.agents.nodes.retrieve import _get_hybrid_search_resources
from tests.ir_metrics import extract_primary_articles
from qdrant_client import models

client, dense_model, sparse_model, colbert_model = _get_hybrid_search_resources()

with open('data/eval_100_cases.json', 'r', encoding='utf-8') as f:
    cases = json.load(f)[:24]

c = cases[11] # CD1_122
q = c['question']
opts = c.get('answer_options', '')
fq = f"{q}\n{opts}"
gt_text = c.get('gt_reasoning', '') + ' ' + c.get('gt_term_label', '') + ' ' + c.get('gt_term_content', '')
gt_articles = extract_primary_articles(gt_text)

d_raw = dense_model.encode([fq])[0]
dense_vector = d_raw.tolist() if hasattr(d_raw, 'tolist') else list(d_raw)
sparse_raw = list(sparse_model.embed([fq]))[0]
colbert_vector = list(colbert_model.embed([fq]))[0].tolist()
sparse_vector = models.SparseVector(
    indices=sparse_raw.indices.tolist() if hasattr(sparse_raw.indices, 'tolist') else list(sparse_raw.indices),
    values=sparse_raw.values.tolist() if hasattr(sparse_raw.values, 'tolist') else list(sparse_raw.values),
)
resp = client.query_points(
    collection_name='ccmg',
    prefetch=[
        models.Prefetch(query=dense_vector, using='dense', limit=50),
        models.Prefetch(query=sparse_vector, using='bm25', limit=50),
        models.Prefetch(query=colbert_vector, using='colbertv2.0', limit=50),
    ],
    query=models.FusionQuery(fusion=models.Fusion.RRF),
    limit=50,
    with_payload=True
)

found_rank = None
for idx, p in enumerate(resp.points):
    meta = p.payload or {}
    art = meta.get('article_no')
    law = meta.get('law_id')
    txt = f"{meta.get('exact_citation','')} {meta.get('law_title','')} điều {art} {meta.get('content','')}"
    if bool(extract_primary_articles(txt) & gt_articles) and "LKDBDS" in str(law):
        found_rank = idx + 1
        print(f"CD1_122 found LKDBDS D46 at Rank #{idx+1}: {meta.get('exact_citation')}")
        break

print(f"CD1_122 with options Rank: {found_rank}")
