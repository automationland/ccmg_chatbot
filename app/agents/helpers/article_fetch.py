"""Fetch the full text of a law article (all clauses/points) by exact payload lookup — no vector search."""
import logging
from concurrent.futures import ThreadPoolExecutor

from app.services.search_service import get_search_service

logger = logging.getLogger(__name__)

_POINT_ORDER = "aăâbcdđeêghiklmnoôơpqrstuưvxy"


def _chunk_order(chunk) -> tuple[int, int, str]:
    meta = chunk.metadata or {}
    try:
        clause = int(meta.get("clause_no") or 0)
    except (TypeError, ValueError):
        clause = 0
    letter = str(meta.get("point_letter") or "").strip().lower()[:1]
    point = _POINT_ORDER.index(letter) + 1 if letter and letter in _POINT_ORDER else 0
    return clause, point, str(chunk.id)


def fetch_full_article(
    law_id: str,
    article_no: int,
    *,
    max_chars: int,
    must_include: set[str] | None = None,
) -> tuple[str, dict] | None:
    """Return (text, metadata of the first chunk) for one article, clauses in legal order.

    Text starts with a single "Điều N. Tiêu đề" header. When the article exceeds `max_chars`, parts are
    taken in order until the budget is used, but chunks whose chunk_id is in `must_include` (the
    retrieved ones) are always kept.
    """
    try:
        chunks = get_search_service().lookup_by_filter(
            {"law_id": law_id, "article_no": int(article_no)}, limit=200,
        ).results
    except Exception as exc:
        logger.warning(f"[article_fetch] lookup failed {law_id} Điều {article_no}: {exc}")
        return None
    if not chunks:
        return None

    chunks.sort(key=_chunk_order)
    meta = dict(chunks[0].metadata or {})
    header = f"Điều {article_no}. {str(meta.get('article_title') or '').strip()}".strip()

    parts: list[tuple[str, bool]] = []
    for chunk in chunks:
        text = chunk.content.strip()
        forced = bool(must_include) and (chunk.metadata or {}).get("chunk_id") in must_include
        if text.startswith(header):
            text = text[len(header):].strip()
        if text:
            parts.append((text, forced))

    budget = max_chars - len(header) - 1 - sum(len(t) + 1 for t, forced in parts if forced)
    kept = []
    for text, forced in parts:
        if forced:
            kept.append(text)
        elif len(text) + 1 <= budget:
            kept.append(text)
            budget -= len(text) + 1
    return header + "\n" + "\n".join(kept), meta


def expand_top_articles(docs: list[dict], n_articles: int, max_chars: int) -> list[dict]:
    """Replace the chunks of the first `n_articles` distinct articles (rank order) by their full text.

    Retrieval returns single clauses; an answer often needs the rest of the article (exceptions,
    conditions in other clauses). Other docs are kept unchanged.
    """
    if n_articles <= 0 or not docs:
        return docs

    top_keys: list[tuple[str, int]] = []
    for doc in docs:
        meta = doc.get("metadata", {})
        key = (meta.get("law_id"), meta.get("article_no"))
        if key[0] and key[1] is not None and key not in top_keys:
            top_keys.append(key)
        if len(top_keys) >= n_articles:
            break
    if not top_keys:
        return docs

    retrieved_ids = {
        key: {d.get("metadata", {}).get("chunk_id") for d in docs
              if (d.get("metadata", {}).get("law_id"), d.get("metadata", {}).get("article_no")) == key}
        for key in top_keys
    }
    with ThreadPoolExecutor(max_workers=len(top_keys)) as executor:
        fetched = dict(zip(top_keys, executor.map(
            lambda k: fetch_full_article(k[0], k[1], max_chars=max_chars, must_include=retrieved_ids[k]),
            top_keys,
        )))

    out: list[dict] = []
    done: set = set()
    for doc in docs:
        meta = doc.get("metadata", {})
        key = (meta.get("law_id"), meta.get("article_no"))
        if key not in fetched or fetched[key] is None:
            out.append(doc)
            continue
        if key in done:
            continue  # other clauses of an expanded article are already in its full text
        text, _ = fetched[key]
        out.append({**doc, "content": text,
                    "metadata": {**meta, "clause_no": None, "point_letter": None,
                                 "exact_citation": f"Điều {key[1]}", "expanded": True}})
        done.add(key)

    logger.info(f"[article_fetch] expanded {len(done)}/{len(top_keys)} top articles: {sorted(done, key=str)}")
    return out
