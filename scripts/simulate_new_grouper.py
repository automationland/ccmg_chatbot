import json
from qdrant_client import models
from app.agents.nodes.retrieve import _get_hybrid_search_resources
from tests.ir_metrics import extract_primary_articles
from langchain_core.documents import Document as LangchainDocument
from app.agents.helpers.article_grouper import extract_scope_hints

client, dense_model, sparse_model, colbert_model = _get_hybrid_search_resources()

with open("data/eval_100_cases.json", "r", encoding="utf-8") as f:
    cases = json.load(f)[:24]

def new_group_and_rank_by_article(
    raw_docs,
    query="",
    target_k=15,
    max_chunks_per_article=2,
    adaptive_drop_ratio=0.25,
):
    if not raw_docs:
        return []

    hints = extract_scope_hints(query) if query else {}
    target_law = hints.get("target_law_id")
    target_art = hints.get("target_article_no")

    article_groups = {}
    for doc in raw_docs:
        meta = doc.metadata or {}
        law_id = meta.get("law_id") or ""
        article_no = str(meta.get("article_no") or "")

        if law_id and article_no:
            art_key = f"{law_id}_D{article_no}"
        elif article_no:
            art_key = f"D{article_no}"
        else:
            art_key = str(meta.get("id") or meta.get("chunk_id") or len(article_groups))

        score = float(meta.get("relevance_score") or meta.get("score") or 0.0)

        # Soft boosting
        if target_law and law_id == target_law:
            score += 0.08
        if target_art and article_no == target_art:
            score += 0.20

        article_groups.setdefault(art_key, []).append((score, doc))

    # Calculate article-level ranking
    ranked_articles = []
    for art_key, items in article_groups.items():
        items.sort(key=lambda x: x[0], reverse=True)
        peak_score = items[0][0]
        ranked_articles.append((art_key, peak_score, items))

    ranked_articles.sort(key=lambda x: x[1], reverse=True)

    final_docs = []
    top1_score = ranked_articles[0][1] if ranked_articles else 0.0
    cutoff_score = top1_score * adaptive_drop_ratio

    # Pass 1: Select the single best chunk from each distinct article (up to target_k)
    for art_key, peak_score, items in ranked_articles:
        if peak_score < cutoff_score and len(final_docs) >= target_k:
            break
        best_chunk = items[0]
        best_chunk[1].metadata["score"] = round(best_chunk[0], 4)
        final_docs.append(best_chunk[1])
        if len(final_docs) >= target_k:
            break

    # Pass 2: If we still have slots left (< target_k), fill with second-best chunks from top articles
    if len(final_docs) < target_k:
        existing_ids = {d.metadata.get("id") for d in final_docs}
        for art_key, peak_score, items in ranked_articles:
            for c_score, c_doc in items[1:max_chunks_per_article]:
                cid = c_doc.metadata.get("id")
                if cid not in existing_ids:
                    c_doc.metadata["score"] = round(c_score, 4)
                    final_docs.append(c_doc)
                    existing_ids.add(cid)
                    if len(final_docs) >= target_k:
                        break
            if len(final_docs) >= target_k:
                break

    return final_docs[:target_k]


hits = 0
for i, c in enumerate(cases):
    q = c["question"]
    opts = c.get("answer_options", "")
    # For queries with MCQ, provide query context
    # If the user asks in real chat, question + options or question alone
    fq = f"{q}\n{opts}" if opts else q
    gt_text = c.get("gt_reasoning", "") + " " + c.get("gt_term_label", "") + " " + c.get("gt_term_content", "")
    gt_articles = extract_primary_articles(gt_text)

    # Use query for retrieval
    d_raw = dense_model.encode([fq])[0]
    dense_vector = d_raw.tolist() if hasattr(d_raw, "tolist") else list(d_raw)
    sparse_raw = list(sparse_model.embed([fq]))[0]
    colbert_vector = list(colbert_model.embed([fq]))[0].tolist()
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
    raw_docs = []
    for point in resp.points:
        meta = dict(point.payload or {})
        meta["id"] = meta.get("id") or str(point.id)
        meta["score"] = point.score
        content = meta.get("content") or meta.get("page_content") or ""
        raw_docs.append(LangchainDocument(page_content=content, metadata=meta))

    final_docs = new_group_and_rank_by_article(raw_docs, query=q, target_k=15)

    hit = False
    rank = None
    for r_i, d in enumerate(final_docs):
        txt = f"{d.metadata.get('exact_citation','')} {d.metadata.get('law_title','')} dieu {d.metadata.get('article_no','')} {d.page_content}"
        if extract_primary_articles(txt) & gt_articles:
            hit = True
            rank = r_i + 1
            break

    if hit:
        hits += 1
    print(f"[{i+1:>2}] {c['id']:<8} | Hit={hit} (Rank #{rank}) | docs={len(final_docs)} | GT={list(gt_articles)}")

print(f"\nFinal Hit Rate with New Grouping: {hits}/24 ({hits/24*100:.1f}%)")
