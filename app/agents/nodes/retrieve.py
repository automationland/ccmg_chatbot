import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Optional

from langchain_core.retrievers import BaseRetriever
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document as LangchainDocument
from qdrant_client import models

from app.agents.state import CCMGState
from app.agents.helpers.constants import (
    CHAT_TOP_K,
    ABSOLUTE_MIN_SCORE,
    WEB_MAX_TEXT_BLOCKS,
    WEB_MAX_BLOCK_CHARS,
)
from app.agents.helpers.models import (
    _reranker_model,
    get_reranker_model,
    _get_hybrid_search_resources,
)
from app.agents.helpers.retrieval import (
    _format_mcq_collection_content,
    _should_use_web_search,
)
from app.config.settings import get_settings
from app.services.search_service import get_search_service
from app.services.web_search_service import get_web_search_service
from app.utils.collection_profiles import get_search_profile

logger = logging.getLogger(__name__)


from app.agents.helpers.article_grouper import (
    extract_scope_filter,
    group_and_rank_by_article,
)


class CustomSearchServiceRetriever(BaseRetriever):
    search_service: Any
    query_type: str
    search_params: dict

    def _build_filter(self, query: str = "") -> Optional[models.Filter]:
        params = dict(self.search_params or {})
        # Only apply hard filter if explicitly specified in request search_params, not heuristic
        conditions = [
            models.FieldCondition(key=key, match=models.MatchValue(value=value))
            for key, value in params.items()
            if isinstance(value, (bool, int, str))
        ]
        return models.Filter(must=conditions) if conditions else None

    def _hybrid_query_points(self, query: str, limit: int = CHAT_TOP_K) -> list[LangchainDocument]:
        profile = get_search_profile(self.query_type)
        settings = get_settings()
        collection_name = profile.collection_name or settings.QDRANT_COLLECTION
        client, dense_model, sparse_model, colbert_model = _get_hybrid_search_resources()

        query_filter = self._build_filter(query)
        fetch_limit = max(limit * 4, 60)

        dense_raw = dense_model.encode([query], show_progress_bar=False)[0]
        dense_vector = dense_raw.tolist() if hasattr(dense_raw, "tolist") else list(dense_raw)
        prefetch = [models.Prefetch(
            query=dense_vector, using="dense", limit=max(settings.hybrid_dense_candidates, 60), filter=query_filter,
        )]
        if sparse_model is not None:
            sparse_raw = list(sparse_model.embed([query]))[0]
            sparse_vector = models.SparseVector(
                indices=sparse_raw.indices.tolist() if hasattr(sparse_raw.indices, "tolist") else list(sparse_raw.indices),
                values=sparse_raw.values.tolist() if hasattr(sparse_raw.values, "tolist") else list(sparse_raw.values),
            )
            prefetch.append(models.Prefetch(
                query=sparse_vector, using="bm25", limit=max(settings.hybrid_sparse_candidates, 60), filter=query_filter,
            ))
        if colbert_model is not None:
            colbert_vector = list(colbert_model.embed([query]))[0].tolist()
            prefetch.append(models.Prefetch(
                query=colbert_vector, using="colbertv2.0", limit=max(settings.hybrid_rrf_candidates, 60), filter=query_filter,
            ))

        if len(prefetch) == 1:
            # Single branch (dense): direct query keeps cosine scores, which grade_documents' threshold expects
            response = client.query_points(
                collection_name=collection_name,
                query=dense_vector,
                using="dense",
                query_filter=query_filter,
                limit=fetch_limit,
                with_payload=True,
            )
        else:
            response = client.query_points(
                collection_name=collection_name,
                prefetch=prefetch,
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                limit=fetch_limit,
                with_payload=True,
            )

        raw_docs: list[LangchainDocument] = []
        for point in response.points:
            payload = point.payload or {}
            meta = {k: v for k, v in payload.items() if k != "content"}
            meta["id"] = payload.get("id") or str(point.id)
            meta["score"] = point.score
            raw_content = str(payload.get("content") or payload.get("page_content") or "")
            content_str = _format_mcq_collection_content(raw_content, meta, self.query_type)
            raw_docs.append(LangchainDocument(page_content=content_str or raw_content, metadata=meta))

        # Article-Level Grouping with Article Diversity (Pass 1: 1 chunk/article, Pass 2: fill to target_k)
        docs = group_and_rank_by_article(
            raw_docs,
            query=query if settings.chat_law_boost else "",
            target_k=limit,
            max_articles=limit,
            max_chunks_per_article=2,
            adaptive_drop_ratio=0.25,
        )
        return docs

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun) -> list[LangchainDocument]:
        try:
            return self._hybrid_query_points(query)
        except Exception as exc:
            logger.warning(f"[retrieve:hybrid3] query_points failed, fallback to search_service: {exc}")

        profile = get_search_profile(self.query_type)
        settings = get_settings()
        enrich_cross_refs = self.query_type == "lookup"

        response = self.search_service.search(
            query=query,
            top_k=CHAT_TOP_K,
            filters=self.search_params or None,
            search_type=profile.search_type,
            collection_name=profile.collection_name,
            sparse_vector_name=profile.sparse_vector_name,
            use_colbert=profile.use_colbert,
            dense_candidates=settings.hybrid_dense_candidates,
            sparse_candidates=settings.hybrid_sparse_candidates,
            rrf_candidates=settings.hybrid_rrf_candidates,
            enrich_cross_refs=enrich_cross_refs,
        )

        if not response.results and self.query_type == "lookup" and self.search_params.get("article_no"):
            logger.info("[retrieve:lookup] search empty → scroll fallback")
            response = self.search_service.lookup_by_filter(
                filters=self.search_params,
                limit=CHAT_TOP_K,
                collection_name=profile.collection_name,
            )

        docs = []
        for chunk in response.results:
            meta = chunk.metadata or {}
            meta["id"] = chunk.id
            meta["score"] = chunk.score
            content_str = _format_mcq_collection_content(chunk.content, meta, self.query_type)
            docs.append(LangchainDocument(page_content=content_str, metadata=meta))

        return docs


def retrieve(state: CCMGState) -> dict:
    """Retrieve documents using hybrid search and direct batch reranking."""
    query = state["query"]
    query_type = state["query_type"]
    search_params = state.get("search_params", {})
    request_filters = state.get("request_filters") or {}

    search_service = get_search_service()

    merged_filters = {**request_filters, **search_params}
    if not merged_filters:
        merged_filters = None

    def _log_top(docs, n=5):
        for i, d in enumerate(docs[:n]):
            meta = d["metadata"]
            s = meta.get("relevance_score") or meta.get("score")
            score_s = f"{s:.3f}" if s is not None else "N/A"
            logger.info(
                f"  [{i+1}] score={score_s} | "
                f"{meta.get('law_id','')} {meta.get('exact_citation','')} | "
                f"content='{d['content'][:80]}...'"
            )

    logger.info(f"[retrieve] query='{query[:100]}' | query_type={query_type} | filters={merged_filters}")

    retrieval_start = datetime.now(timezone.utc)
    base_retriever = CustomSearchServiceRetriever(
        search_service=search_service,
        query_type=query_type,
        search_params=merged_filters or {}
    )

    try:
        raw_docs = base_retriever._get_relevant_documents(query, run_manager=None)
    except Exception as exc:
        logger.error(f"[retrieve] base retrieval failed: {exc}")
        raw_docs = []

    retrieve_elapsed = (datetime.now(timezone.utc) - retrieval_start).total_seconds()
    logger.info(f"[retrieve] raw retrieval docs={len(raw_docs)} time={retrieve_elapsed:.3f}s")

    reranker = get_reranker_model()
    if reranker is None or not raw_docs:
        if reranker is None:
            logger.warning("[retrieve] reranker unavailable, returning raw docs")
        docs = []
        for doc in raw_docs:
            meta = doc.metadata.copy()
            docs.append({
                "id": str(meta.get("id", "")),
                "content": doc.page_content,
                "score": meta.get("score"),
                "metadata": meta,
            })
        logger.info(f"[retrieve] finalized {len(docs)} docs without rerank")
        _log_top(docs)
        return {"retrieved_docs": docs}

    rerank_start = datetime.now(timezone.utc)
    try:
        pairs = [[query, doc.page_content] for doc in raw_docs]
        scores = reranker.predict(pairs)
        if hasattr(scores, "tolist"):
            scores = scores.tolist()
        scores = list(scores)

        reranked = []
        for doc, score in zip(raw_docs, scores):
            score_val = float(score)
            if score_val >= ABSOLUTE_MIN_SCORE:
                reranked.append((score_val, doc))

        if not reranked:
            logger.warning("[retrieve] reranker filtered everything out, returning raw docs")
            docs = []
            for doc in raw_docs:
                meta = doc.metadata.copy()
                docs.append({
                    "id": str(meta.get("id", "")),
                    "content": doc.page_content,
                    "score": meta.get("score"),
                    "metadata": meta,
                })
            _log_top(docs)
            return {"retrieved_docs": docs}

        reranked.sort(key=lambda item: item[0], reverse=True)
        docs = []
        for score_val, doc in reranked:
            meta = doc.metadata.copy()
            meta["relevance_score"] = score_val
            docs.append({
                "id": str(meta.get("id", "")),
                "content": doc.page_content,
                "score": score_val,
                "metadata": meta,
            })

        rerank_elapsed = (datetime.now(timezone.utc) - rerank_start).total_seconds()
        logger.info(f"[retrieve] rerank time={rerank_elapsed:.3f}s | kept={len(docs)}/{len(raw_docs)}")
        logger.info(f"[retrieve] finalized {len(docs)} reranked docs")
        _log_top(docs)
        return {"retrieved_docs": docs}
    except Exception as exc:
        logger.error(f"[retrieve] direct rerank failed: {exc}")
        docs = []
        for doc in raw_docs:
            meta = doc.metadata.copy()
            docs.append({
                "id": str(meta.get("id", "")),
                "content": doc.page_content,
                "score": meta.get("score"),
                "metadata": meta,
            })
        logger.info(f"[retrieve] finalized {len(docs)} docs after rerank fallback")
        _log_top(docs)
        return {"retrieved_docs": docs}


def retrieve_rag_and_web_context(state: CCMGState) -> dict:
    """Run RAG retrieval and web search in parallel, then merge outputs."""
    query = state["query"]
    web_service = get_web_search_service()

    use_web = _should_use_web_search(state)

    with ThreadPoolExecutor(max_workers=2) as executor:
        rag_future = executor.submit(retrieve, state)
        web_future = None

        if use_web:
            web_future = executor.submit(web_service.search_context, query)

        try:
            rag_payload = rag_future.result()
        except Exception as exc:
            logger.warning(f"[retrieve:rag] failed: {exc}")
            rag_payload = {"retrieved_docs": []}

        web_provider = "serpapi"
        web_blocks: list[str] = []
        web_markdown = ""
        web_references: list[dict[str, str]] = []
        if web_future is not None:
            try:
                web_payload = web_future.result() or {}
                web_provider = web_payload.get("provider", "serpapi")

                if web_provider == "tavily":
                    answer = str(web_payload.get("answer", "") or "").strip()
                    results = web_payload.get("results", [])

                    if answer:
                        web_blocks.append(answer)

                    for result in results:
                        if isinstance(result, dict) and len(web_blocks) < WEB_MAX_TEXT_BLOCKS:
                            content = str(result.get("content", "") or "").strip()
                            if content:
                                web_blocks.append(content)

                            url = str(result.get("url", "") or "").strip()
                            title = str(result.get("title", "") or "").strip()
                            if url:
                                web_references.append({
                                    "index": str(len(web_references) + 1),
                                    "title": title,
                                    "source": "web",
                                    "link": url,
                                })
                else:
                    raw_blocks = web_payload.get("text_blocks", [])
                    web_markdown = str(web_payload.get("markdown", "") or "").strip()
                    raw_refs = web_payload.get("references", [])
                    web_blocks = [
                        block.strip()[:WEB_MAX_BLOCK_CHARS]
                        for block in raw_blocks[:WEB_MAX_TEXT_BLOCKS]
                        if isinstance(block, str) and block.strip()
                    ]
                    if isinstance(raw_refs, list):
                        for ref in raw_refs[:20]:
                            if not isinstance(ref, dict):
                                continue
                            link = str(ref.get("link", "") or "").strip()
                            if not link:
                                continue
                            web_references.append({
                                "index": str(ref.get("index", "") or "").strip(),
                                "title": str(ref.get("title", "") or "").strip(),
                                "source": str(ref.get("source", "") or "").strip(),
                                "link": link,
                            })
            except Exception as exc:
                logger.warning(f"[retrieve:web] failed: {exc}")

    logger.info(
        f"[retrieve:parallel] rag_docs={len(rag_payload.get('retrieved_docs', []))} "
        f"| web_blocks={len(web_blocks)} | provider={web_provider}"
    )
    return {
        "retrieved_docs": rag_payload.get("retrieved_docs", []),
        "web_provider": web_provider,
        "web_text_blocks": web_blocks,
        "web_markdown": web_markdown,
        "web_references": web_references,
    }
