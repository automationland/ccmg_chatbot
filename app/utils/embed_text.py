"""Text that is embedded for a law chunk (dense / BM25 / ColBERT). Shared by indexing and consistency checks."""


def law_chunk_embed_text(content: str, law_title: str | None) -> str:
    """Prefix the law title so chunks are distinguishable by statute (e.g. 'Điều 9' of different laws)."""
    title = str(law_title or "").strip()
    return f"{title}\n{content}" if title else content
