"""
Article-Level Grouping & Soft Scope Boosting Helper.
===================================================
Solves the "Denominator Bottleneck" in Legal IR:
1. Soft Scope Boosting: Gives priority to explicitly named statutes and articles without blocking cross-statute hits.
2. Article-Level Deduplication & Aggregation: Groups fine-grained chunks by (law_id, article_no),
   ranks distinct Articles by peak relevance, and returns top distinct Articles.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.documents import Document as LangchainDocument
from app.agents.helpers.patterns import _LAW_PATTERNS
from app.agents.helpers.citation_check import _law_family

logger = logging.getLogger(__name__)

DEFAULT_MAX_ARTICLES = 15
DEFAULT_MAX_CHUNKS_PER_ARTICLE = 2
DEFAULT_TARGET_K = 15


def extract_scope_hints(query: str) -> Dict[str, Any]:
    """
    Extracts law_id and article_no hints from prompt to boost matching articles softly.
    """
    hints: Dict[str, Any] = {}
    if not query:
        return hints

    # 1. Detect target statute hint
    for law_id, pattern in _LAW_PATTERNS:
        if pattern.search(query):
            hints["target_law_id"] = law_id
            break

    # 2. Detect target article number if explicitly mentioned (e.g., 'Điều 15', 'Điều 9')
    art_match = re.search(r'\b(?:điều|dieu)\s+(\d+[a-zA-Z]?)\b', query, re.IGNORECASE)
    if art_match:
        hints["target_article_no"] = art_match.group(1)

    return hints


extract_scope_filter = extract_scope_hints


def group_and_rank_by_article(
    raw_docs: List[LangchainDocument],
    query: str = "",
    target_k: int = DEFAULT_TARGET_K,
    max_articles: int = DEFAULT_MAX_ARTICLES,
    max_chunks_per_article: int = DEFAULT_MAX_CHUNKS_PER_ARTICLE,
    adaptive_drop_ratio: float = 0.25,
) -> List[LangchainDocument]:
    """
    Groups raw retrieved chunks by legal article (law_id, article_no).
    - Applies soft boosting (+0.08 / +0.20) if an article matches law/article mentioned in prompt.
    - Sorts distinct articles by boosted peak relevance score.
    - Pass 1 (Article Diversity): Selects the best chunk from each distinct article up to target_k,
      guaranteeing that top distinct articles are never squeezed out by duplicate chunks.
    - Pass 2 (Depth): If slots remain (< target_k), fills with additional chunks from top articles.
    - Never starves the candidate pool below target_k via premature cutoff.
    """
    if not raw_docs:
        return []

    hints = extract_scope_hints(query) if query else {}
    # Compare law families (year stripped): pattern ids ("LDT", "LTHUETNCN2007") differ from stored ids
    target_law = _law_family(hints.get("target_law_id"))
    target_art = hints.get("target_article_no")

    article_groups: Dict[str, List[Tuple[float, LangchainDocument]]] = {}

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

        # Soft boosting (prioritizes explicitly named statute/article)
        if target_law and _law_family(law_id) == target_law:
            score += 0.30
        if target_art and article_no == target_art:
            score += 0.30

        article_groups.setdefault(art_key, []).append((score, doc))

    # Calculate article-level ranking: peak score of each article
    ranked_articles: List[Tuple[str, float, List[Tuple[float, LangchainDocument]]]] = []
    for art_key, items in article_groups.items():
        items.sort(key=lambda x: x[0], reverse=True)
        peak_score = items[0][0]
        ranked_articles.append((art_key, peak_score, items))

    # Sort articles by peak score descending
    ranked_articles.sort(key=lambda x: x[1], reverse=True)

    if not ranked_articles:
        return []

    top1_score = ranked_articles[0][1]
    cutoff_score = top1_score * adaptive_drop_ratio if top1_score > 0 else 0.0

    final_docs: List[LangchainDocument] = []
    seen_ids = set()

    # Pass 1: Select the #1 best chunk from each distinct article (up to target_k and max_articles)
    kept_article_count = 0
    for art_key, peak_score, items in ranked_articles:
        if peak_score < cutoff_score and len(final_docs) >= target_k:
            break
        if kept_article_count >= max_articles or len(final_docs) >= target_k:
            break

        c_score, c_doc = items[0]
        cid = c_doc.metadata.get("id") or str(len(final_docs))
        c_doc.metadata["score"] = round(c_score, 4)
        final_docs.append(c_doc)
        seen_ids.add(cid)
        kept_article_count += 1

    # Pass 2: If we still need more candidates to reach target_k, fill with remaining chunks from top articles
    if len(final_docs) < target_k:
        for art_key, peak_score, items in ranked_articles:
            if len(final_docs) >= target_k:
                break
            for c_score, c_doc in items[1:max_chunks_per_article]:
                cid = c_doc.metadata.get("id") or str(len(final_docs))
                if cid not in seen_ids:
                    c_doc.metadata["score"] = round(c_score, 4)
                    final_docs.append(c_doc)
                    seen_ids.add(cid)
                    if len(final_docs) >= target_k:
                        break

    logger.info(
        f"[article_grouper] {len(raw_docs)} raw -> {len(article_groups)} articles. "
        f"Kept {len(final_docs)} chunks across {kept_article_count} articles (target_k={target_k})."
    )
    return final_docs
