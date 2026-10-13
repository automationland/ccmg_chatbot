"""Post-generation check: every 📌 citation must point to an article present in the RAG context."""
import logging
import re

from app.agents.helpers.retrieval import _extract_law_id

logger = logging.getLogger(__name__)

_ARTICLE_REF = re.compile(r"Điều\s+(\d+)", re.IGNORECASE)
UNVERIFIED_MARK = " ⚠️ *(chưa đối chiếu được với tài liệu tra cứu — cần kiểm tra lại)*"


def _law_family(law_id: str | None) -> str | None:
    """LDT / LDT2025 → LDT; LTHUETNCN2007 / LTHUETNCN2024 → LTHUETNCN (pattern ids vs Qdrant ids)."""
    return re.sub(r"\d{4}", "", law_id) if law_id else None


def flag_unverified_citations(answer: str, context_docs: list[dict]) -> tuple[str, int]:
    """Mark 📌 lines whose (law, article) is not among the context docs. Returns (answer, n_flagged)."""
    known: set[tuple[str | None, str]] = set()
    for doc in context_docs:
        meta = doc.get("metadata", {})
        if meta.get("article_no") is not None:
            known.add((_law_family(meta.get("law_id")), str(meta.get("article_no"))))
    known_articles = {article for _, article in known}

    flagged = 0
    lines = []
    for line in answer.split("\n"):
        stripped = line.strip()
        articles = _ARTICLE_REF.findall(stripped) if stripped.startswith("📌") else []
        if articles:
            law = _law_family(_extract_law_id(stripped))
            verified = all(
                (law, article) in known if law else article in known_articles
                for article in articles
            )
            if not verified:
                line = line.rstrip() + UNVERIFIED_MARK
                flagged += 1
        lines.append(line)

    if flagged:
        logger.info(f"[citation_check] flagged {flagged} citation line(s) not found in context")
    return "\n".join(lines), flagged
