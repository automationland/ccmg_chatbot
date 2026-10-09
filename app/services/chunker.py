"""
Hierarchical Two-Tier (Parent-Child) Law Chunker Service.
=========================================================

Handles:
1. ParentChunk: Entire Law Article (Điều) or Clause (Khoản) providing full context.
2. ChildChunk: Fine-grained Point (Điểm) or Sliding Context Window (300-500 words) for high-precision retrieval.
3. Parent-Child contextual expansion for RAG generation and evaluation.
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List, Optional, Tuple


CHILD_SIZE = 350
CHILD_OVERLAP = 50


class ParentChunk:
    """Represents a high-level parent unit (e.g. an entire law article or main clause)."""

    def __init__(
        self,
        raw_text: str,
        law_id: str,
        article_no: str,
        article_title: str = "",
        chapter_title: str = "",
        law_title: str = "",
    ):
        self.id = f"{law_id}-D{article_no}" if law_id and article_no else str(uuid.uuid4())
        self.raw = raw_text
        self.law_id = law_id
        self.article_no = str(article_no)
        self.article_title = article_title
        self.chapter_title = chapter_title
        self.law_title = law_title
        self.children: List["ChildChunk"] = []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "law_id": self.law_id,
            "law_title": self.law_title,
            "article_no": self.article_no,
            "article_title": self.article_title,
            "chapter_title": self.chapter_title,
            "text": self.raw,
            "children_ids": [c.id for c in self.children],
        }


class ChildChunk:
    """Fine-grained child chunk indexed for vector + BM25 + ColBERT hybrid retrieval."""

    def __init__(
        self,
        parent: ParentChunk,
        content: str,
        index: int,
        clause_no: Optional[str] = None,
        point_letter: Optional[str] = None,
        exact_citation: str = "",
    ):
        suffix = f"-K{clause_no}" if clause_no else f"-P{index}"
        if point_letter:
            suffix += f"-{point_letter}"
        self.id = f"{parent.id}{suffix}"
        self.parent_id = parent.id
        self.law_id = parent.law_id
        self.law_title = parent.law_title
        self.article_no = parent.article_no
        self.clause_no = str(clause_no) if clause_no else None
        self.point_letter = point_letter
        self.index = index
        self.content = content
        self.exact_citation = exact_citation or f"Điều {parent.article_no}"

    def to_qdrant_payload(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "content": self.content,
            "payload": {
                "chunk_id": self.id,
                "law_id": self.law_id,
                "law_title": self.law_title,
                "article_no": self.article_no,
                "clause_no": self.clause_no,
                "point_letter": self.point_letter,
                "exact_citation": self.exact_citation,
                "parent_id": self.parent_id,
                "section_index": self.index,
                "chunk_type": "child",
                "content": self.content,
            },
        }


def split_article_into_parent_children(
    raw_article_text: str,
    law_id: str,
    article_no: str,
    article_title: str = "",
    chapter_title: str = "",
    law_title: str = "",
) -> ParentChunk:
    """
    Split a raw legal article into a ParentChunk and structured ChildChunks.
    Supports splitting by clauses (Khoản 1, 2...) or points (a, b...) or overlapping windows.
    """
    parent = ParentChunk(
        raw_text=raw_article_text,
        law_id=law_id,
        article_no=article_no,
        article_title=article_title,
        chapter_title=chapter_title,
        law_title=law_title,
    )

    # Heuristic split by Clause: '1. ', '2. ', ...
    clause_splits = re.split(r"(?m)^\s*(\d+)\.\s+", raw_article_text)

    if len(clause_splits) > 2:
        # Preamble before first clause
        preamble = clause_splits[0].strip()
        idx = 0
        if preamble:
            c = ChildChunk(
                parent=parent,
                content=f"Điều {article_no}. {article_title}\n{preamble}".strip(),
                index=idx,
                exact_citation=f"Điều {article_no}",
            )
            parent.children.append(c)
            idx += 1

        # Iterating (number, body) pairs
        for i in range(1, len(clause_splits), 2):
            c_num = clause_splits[i]
            c_body = clause_splits[i + 1].strip() if i + 1 < len(clause_splits) else ""
            exact = f"Điều {article_no} khoản {c_num}"
            content = f"Điều {article_no} khoản {c_num}. {c_body}".strip()
            child = ChildChunk(
                parent=parent,
                content=content,
                index=idx,
                clause_no=c_num,
                exact_citation=exact,
            )
            parent.children.append(child)
            idx += 1
    else:
        # Window sliding fallback if no explicit clauses
        tokens = raw_article_text.split()
        start = 0
        idx = 0
        while start < len(tokens):
            end = min(start + CHILD_SIZE, len(tokens))
            chunk_tokens = tokens[start:end]
            content = f"Điều {article_no}. {article_title}\n" + " ".join(chunk_tokens)
            child = ChildChunk(
                parent=parent,
                content=content.strip(),
                index=idx,
                exact_citation=f"Điều {article_no}",
            )
            parent.children.append(child)
            idx += 1
            if end >= len(tokens):
                break
            start = end - CHILD_OVERLAP

    return parent


def expand_parent_context(
    retrieved_chunks: List[Dict[str, Any]],
    parent_map: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """
    Expands retrieved child chunks by attaching parent context if available.
    Ensures that downstream answering and citation evaluation have full article scope.
    """
    if not parent_map:
        return retrieved_chunks

    enriched: List[Dict[str, Any]] = []
    seen_parents = set()

    for chunk in retrieved_chunks:
        meta = chunk.get("metadata", {})
        pid = meta.get("parent_id")
        item = dict(chunk)
        if pid and pid in parent_map and pid not in seen_parents:
            item["parent_content"] = parent_map[pid]
            seen_parents.add(pid)
        enriched.append(item)

    return enriched
