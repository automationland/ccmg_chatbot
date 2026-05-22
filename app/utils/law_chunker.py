#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Law Chunker Utility
===================

Chia văn bản luật Việt Nam thành chunks theo cấu trúc pháp điển:
Chương > Mục > Điều > Khoản > Điểm

Features:
  - 2-pass parsing (pre-scan + strict parsing)
  - Clause intro injection vào points
  - Article intro handling
  - Citation generation
  - Comprehensive statistics

Usage:
    from app.utils.law_chunker import LawChunker
    chunks, stats = LawChunker().chunk_from_file("path/to/file.docx", law_id="...")
"""

import re
import unicodedata
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple, Set

from app.core.logger import logger
from app.utils.docx_reader import read_docx


# ==================== ROMAN NUMERAL UTILITIES ====================

ROMAN_MAP = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100, 'D': 500, 'M': 1000}




def roman_to_int(s: str) -> Optional[int]:
    """Chuyển đổi số La Mã sang số nguyên."""
    s = s.upper().strip()
    if not s or any(ch not in ROMAN_MAP for ch in s):
        return None
    total, prev = 0, 0
    for ch in reversed(s):
        val = ROMAN_MAP[ch]
        if val < prev:
            total -= val
        else:
            total += val
            prev = val
    return total

"Chương > Mục > Điều > Khoản > Điểm   ----------- Chương IX : luật bất động sản  " 
def chapter_to_int(s: str) -> Optional[int]:
    """Chuyển đổi số Chương (La Mã hoặc Ả Rập) sang số nguyên."""
    s = s.strip().upper()
    if not s:
        return None
    roman_num = roman_to_int(s)
    if roman_num is not None:
        return roman_num
    try:
        return int(s)
    except ValueError:
        return None


# ==================== TEXT NORMALIZATION ====================

def normalize_lines(text: str) -> List[str]:
    """
    Chuẩn hóa lines để parsing chính xác hơn.

    - NFC unicode normalization (fix dấu tiếng Việt)
    - Replace no-break spaces với spaces thường
    - Strip trailing whitespace
    - Remove BOM
    """
    if text is None:
        return []
    text = unicodedata.normalize("NFC", text)
    lines = text.splitlines()
    out: List[str] = []
    for ln in lines:
        if ln is None:
            continue
        ln = ln.replace('\u00A0', ' ').replace('\u202F', ' ').replace('\u2009', ' ')
        ln = ln.replace('\ufeff', '')
        ln = re.sub(r'\s+$', '', ln)
        out.append(ln)
    return out


# ==================== INTRO TEXT DETECTION ====================

INTRO_CUE_PAT = re.compile(
    r'(sau đây|bao gồm|gồm các|quy định như sau)\s*:\s*$',
    re.IGNORECASE | re.UNICODE
)


def is_intro_text_for_clauses(text: str) -> bool:
    """Heuristic: Điều intro có áp dụng cho các khoản không."""
    if not text:
        return False
    t = text.strip()
    if t.endswith(':'):
        return True
    if INTRO_CUE_PAT.search(t):
        return True
    return False


# ==================== PUBLIC API ====================

class LawChunker:
    """Stateless parser: đọc văn bản luật và trả về structured chunks."""

    def chunk_from_file(
        self,
        file_path: str,
        law_id: str,
        law_no: str = "",
        law_title: str = "",
        issued_date: str = "",
        effective_date: str = "",
        expiry_date: Optional[str] = None,
        signer: str = "",
        verbose: bool = False,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Đọc file .docx và chunk thành legal structural units.

        Returns:
            (chunks, stats)
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        if path.suffix.lower() not in (".docx", ".doc"):
            raise ValueError(f"Unsupported format: {path.suffix}. Only .docx/.doc allowed.")

        logger.info(f"Parsing law file: {path.name}")
        text = read_docx(file_path, verbose=verbose)
        return chunk_law_document(
            text=text, law_id=law_id, law_no=law_no, law_title=law_title,
            issued_date=issued_date, effective_date=effective_date,
            expiry_date=expiry_date, signer=signer, verbose=verbose,
        )

    def chunk_from_text(
        self,
        text: str,
        law_id: str,
        law_no: str = "",
        law_title: str = "",
        issued_date: str = "",
        effective_date: str = "",
        expiry_date: Optional[str] = None,
        signer: str = "",
        verbose: bool = False,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """Chunk từ raw text."""
        if not text or not text.strip():
            raise ValueError("Text content is empty")
        logger.info(f"Parsing law text (law_id={law_id}, {len(text):,} chars)")
        return chunk_law_document(
            text=text, law_id=law_id, law_no=law_no, law_title=law_title,
            issued_date=issued_date, effective_date=effective_date,
            expiry_date=expiry_date, signer=signer, verbose=verbose,
        )


# ==================== CORE ALGORITHM ====================

def chunk_law_document(
    text: str,
    law_id: str = "LAW",
    law_no: str = "",
    law_title: str = "",
    issued_date: str = "",
    effective_date: str = "",
    expiry_date: Optional[str] = None,
    signer: str = "",
    verbose: bool = True
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Chia văn bản luật thành chunks theo cấu trúc pháp điển.

    Workflow:
      1. Pass 1 (Pre-scan): Xác định chapters_set, articles_set
      2. Pass 2 (Strict parsing): Parse từng dòng theo state machine
      3. Flush chunks: Đóng khoản/điều/điểm theo đúng thứ tự

    Returns:
        Tuple[chunks, stats]
    """
    if verbose:
        print("   🔄 Chunking law document with strict parsing...")

    lines = normalize_lines(text)
    "Chương > Mục > Điều > Khoản > Điểm   ----------- Chương IX : luật bất động sản  " 
    # ===== REGEX PATTERNS =====
    # ĐIỀU — "Điều <số>."
    ARTICLE_RE = re.compile(r'^Điều\s+(\d+)\s*[\.:]?\s*(.*)$', re.UNICODE)
    # CHƯƠNG — "Chương <số La Mã/Ả Rập>: <tiêu đề>"
    CHAPTER_RE = re.compile(r'^Chương\s+([IVXLCDM]+|\d+)\s*:?\s*(.*)$', re.UNICODE | re.IGNORECASE)
    # MỤC — "Mục <số> <tiêu đề>"
    SECTION_RE = re.compile(r'^Mục\s+(\d+)[\.:\s]+(.*)$', re.UNICODE | re.IGNORECASE)
    # KHOẢN — "<số>. <nội dung>" (số Ả Rập, bắt đầu dòng)
    CLAUSE_RE = re.compile(r'^\s*(\d+)\.\s*(.*)$', re.UNICODE)
    # ĐIỂM — "<chữ cái>) hoặc <chữ cái>. <nội dung>" (a) b) hoặc a. b. ...)
    POINT_RE = re.compile(r'^\s*([a-zA-ZđĐ])[\)\.] ?(.*)$', re.UNICODE)
    
    # CROSS-REFERENCE — hỗ trợ nhiều điều (vd: "tại các điều 228, 229, 230 và 236")
    CROSS_REF_RE = re.compile(
        r'(?:các\s+)?điều\s+((?:\d+\b(?:[,\s]*và\s+|,\s*|\s*)?)+)',
        re.UNICODE | re.IGNORECASE
    )

    # ===== PASS 1: PRE-SCAN =====
    chapters_nums, articles_nums = [], []
    chapters_labels, article_titles_seen = [], []
    expecting_chapter_title = False
    roman_current = None

    for raw in lines:
        line = raw
        if not line:
            continue

        if expecting_chapter_title:
            if not (CHAPTER_RE.match(line) or SECTION_RE.match(line) or
                    CLAUSE_RE.match(line) or POINT_RE.match(line) or ARTICLE_RE.match(line)):
                lbl = f"Chương {roman_current} – {line.strip()}"
                chapters_labels[-1] = lbl
                expecting_chapter_title = False
                continue
            else:
                expecting_chapter_title = False

        m_ch = CHAPTER_RE.match(line)
        if m_ch:
            n = chapter_to_int(m_ch.group(1))
            if n:
                chapters_nums.append(n)
                title = (m_ch.group(2) or "").strip()
                lbl = f"Chương {m_ch.group(1).strip()}" + (f" – {title}" if title else "")
                chapters_labels.append(lbl)
                if not title:
                    expecting_chapter_title = True
                    roman_current = m_ch.group(1).strip()
                else:
                    expecting_chapter_title = False
            continue

        m_art = ARTICLE_RE.match(line)
        if m_art:
            articles_nums.append(int(m_art.group(1)))
            article_titles_seen.append((m_art.group(2) or "").strip())
            continue

    chapters_set, articles_set = set(chapters_nums), set(articles_nums)

    # ===== PASS 2: STRICT PARSING =====
    chunks = []
    citations = []
    stats = {"articles": 0, "article_intro": 0, "clauses": 0, "points": 0}
    chapters_seen_labels = []

    chapter_label: Optional[str] = None
    expecting_chapter_title: bool = False
    roman_current: Optional[str] = None
    chapter_number: Optional[int] = None
    section_label: Optional[str] = None

    article_no: Optional[int] = None
    article_title: str = ""
    expecting_article_title: bool = False

    article_intro_buf: str = ""
    article_intro_line_count: int = 0

    clause_no: Optional[int] = None
    clause_buf: str = ""
    clause_intro_current: Optional[str] = None
    article_clause_intro_current: Optional[str] = None

    in_points: bool = False
    point_letter: Optional[str] = None
    point_buf: str = ""

    expected_chapter: Optional[int] = None
    expected_article: Optional[int] = None
    seeking_article: bool = False

    # Track IDs để build children/siblings
    article_clause_ids: List[str] = []
    clause_point_ids: List[str] = []

    def build_article_header(a_no: int, a_title: str) -> str:
        t = (a_title or "").strip()
        return f"Điều {a_no}" + (f". {t}" if t else "")

    def extract_cross_refs(content: str) -> List[str]:
        """Trích xuất danh sách chunk_id dẫn chiếu từ nội dung.
        Hỗ trợ đọc 'các điều 228, 229 và 230'."""
        refs: List[str] = []
        seen: Set[int] = set()
        for m in CROSS_REF_RE.finditer(content):
            num_str = m.group(1)
            # Tách tất cả các số có trong chuỗi num_str
            numbers = re.findall(r'\d+', num_str)
            for num in numbers:
                n = int(num)
                if n not in seen and n != article_no:
                    seen.add(n)
                    refs.append(f"{law_id}-D{n}")
        return refs[:10] if refs else []

    def flush_article_intro():
        nonlocal article_intro_buf, article_intro_line_count
        content = article_intro_buf.strip()
        if not content:
            return
        cid = f"{law_id}-D{article_no}"
        exact = f"Điều {article_no}"
        title_line = f"Điều {article_no}. {article_title}".strip() if article_title else f"Điều {article_no}"
        meta = {
            "law_no": law_no, "law_title": law_title, "law_id": law_id,
            "issued_date": issued_date, "effective_date": effective_date,
            "expiry_date": expiry_date, "signer": signer,
            "chapter": chapter_label, "chapter_number": chapter_number,
            "chapter_title": chapter_label, "section": section_label or None,
            "article_no": article_no, "article_title": article_title or None,
            "clause_no": None, "clause_intro": None,
            "point_id": f"dieu_{article_no}", "point_letter": None,
            "exact_citation": exact,
            "chunk_type": "article",
            "parent_id": None,
            "children": list(article_clause_ids),
            "cross_references": extract_cross_refs(content),
        }
        chunks.append({"id": cid, "content": f"{title_line}\n{content}", "metadata": meta})
        stats["article_intro"] += 1
        citations.append(exact)

    def flush_clause():
        nonlocal clause_buf
        content = (clause_buf or "").strip()
        if not content:
            return
        cid = f"{law_id}-D{article_no}-K{clause_no}"
        exact = f"Điều {article_no} khoản {clause_no}"
        # Siblings: tất cả clause cùng article TRỪ chính nó
        siblings = [cid2 for cid2 in article_clause_ids if cid2 != cid]
        meta = {
            "law_no": law_no, "law_title": law_title, "law_id": law_id,
            "issued_date": issued_date, "effective_date": effective_date,
            "expiry_date": expiry_date, "signer": signer,
            "chapter": chapter_label, "chapter_number": chapter_number,
            "chapter_title": chapter_label, "section": section_label or None,
            "article_no": article_no, "article_title": article_title or None,
            "clause_no": clause_no, "clause_intro": clause_intro_current or None,
            "point_id": None, "point_letter": None,
            "exact_citation": exact,
            "chunk_type": "clause",
            "parent_id": f"{law_id}-D{article_no}",
            "children": list(clause_point_ids),
            "siblings": siblings,
            "cross_references": extract_cross_refs(content),
        }
        chunks.append({"id": cid, "content": content, "metadata": meta})
        stats["clauses"] += 1
        citations.append(exact)
        article_clause_ids.append(cid)

    def flush_point():
        nonlocal point_buf
        content = (point_buf or "").strip()
        if not content:
            return
        letter = point_letter.lower()
        cid = f"{law_id}-D{article_no}-K{clause_no}-{letter}"
        exact = f"Điều {article_no} khoản {clause_no} điểm {letter}."
        point_id = f"dieu_{article_no}_khoan_{clause_no}_diem_{letter}"
        # Siblings: tất cả point cùng clause TRỪ chính nó
        siblings = [cid2 for cid2 in clause_point_ids if cid2 != cid]
        meta = {
            "law_no": law_no, "law_title": law_title, "law_id": law_id,
            "issued_date": issued_date, "effective_date": effective_date,
            "expiry_date": expiry_date, "signer": signer,
            "chapter": chapter_label, "chapter_number": chapter_number,
            "chapter_title": chapter_label, "section": section_label or None,
            "article_no": article_no, "article_title": article_title or None,
            "clause_no": clause_no, "clause_intro": clause_intro_current or None,
            "point_id": point_id, "point_letter": letter,
            "exact_citation": exact,
            "chunk_type": "point",
            "parent_id": f"{law_id}-D{article_no}-K{clause_no}",
            "children": [],
            "siblings": siblings,
            "cross_references": extract_cross_refs(content),
        }
        if clause_intro_current:
            intro = clause_intro_current.rstrip().rstrip(':')
            full_content = f"{intro}, điểm {letter}. {content}"
        else:
            full_content = content
        chunks.append({"id": cid, "content": full_content, "metadata": meta})
        stats["points"] += 1
        citations.append(exact)
        clause_point_ids.append(cid)

    def close_clause():
        nonlocal clause_no, clause_buf, in_points, point_letter, point_buf
        nonlocal clause_intro_current, clause_point_ids
        if clause_no is None:
            return
        if in_points and point_letter:
            flush_point()
        elif clause_buf.strip():
            flush_clause()
        clause_no, clause_buf, in_points = None, "", False
        point_letter, point_buf = None, ""
        clause_intro_current = None
        clause_point_ids = []

    def close_article_if_needed():
        nonlocal article_intro_buf, article_intro_line_count
        # Chỉ flush article intro khi KHÔNG có clause nào (Điều không có khoản)
        if article_clause_ids:
            # Có clause → không tạo article intro riêng, article tự có children list
            pass
        elif article_intro_buf.strip():
            flush_article_intro()
        article_intro_buf = ""
        article_intro_line_count = 0

    if verbose:
        print(f"   📊 Processing {len(lines):,} lines...")

    for line in lines:
        if not line:
            continue

        if seeking_article:
            m_art_seek = ARTICLE_RE.match(line)
            if m_art_seek:
                a_no = int(m_art_seek.group(1))
                if a_no == expected_article:
                    seeking_article = False
                    close_clause()
                    if article_no is not None:
                        close_article_if_needed()
                    article_no = a_no
                    article_title = (m_art_seek.group(2) or "").strip()
                    stats["articles"] += 1
                    if not article_title:
                        expecting_article_title = True
                    expected_article = a_no + 1
                    clause_no, clause_buf = None, ""
                    in_points, point_letter, point_buf = False, None, ""
                    clause_intro_current = None
                    article_clause_intro_current = None
                    article_clause_ids = []
                    clause_point_ids = []
                    article_intro_buf = ""
                    continue
            continue

        if expecting_article_title:
            if not any(regex.match(line) for regex in [CHAPTER_RE, SECTION_RE, CLAUSE_RE, POINT_RE, ARTICLE_RE]):
                article_title = line
                expecting_article_title = False
                continue
            else:
                expecting_article_title = False

        if expecting_chapter_title:
            if not (CHAPTER_RE.match(line) or SECTION_RE.match(line) or
                    CLAUSE_RE.match(line) or POINT_RE.match(line) or ARTICLE_RE.match(line)):
                lbl = f"Chương {roman_current} – {line.strip()}"
                chapter_label = lbl
                if lbl not in chapters_seen_labels:
                    chapters_seen_labels.append(lbl)
                expecting_chapter_title = False
                continue
            else:
                expecting_chapter_title = False

        m_sec = SECTION_RE.match(line)
        if m_sec:
            close_clause()
            if article_no is not None:
                close_article_if_needed()
            article_no = None
            article_title = ""
            article_intro_buf = ""
            expecting_article_title = False
            sec_no = m_sec.group(1).strip()
            sec_title = (m_sec.group(2) or "").strip()
            section_label = f"Mục {sec_no}" + (f" – {sec_title}" if sec_title else "")
            continue

        m_ch = CHAPTER_RE.match(line)
        if m_ch:
            close_clause()
            if article_no is not None:
                close_article_if_needed()
            article_no = None
            article_title = ""
            article_intro_buf = ""
            expecting_article_title = False
            article_clause_intro_current = None
            section_label = None
            article_clause_ids = []
            clause_point_ids = []
            article_intro_buf = ""

            chapter_str = m_ch.group(1).strip()
            ch_num = chapter_to_int(chapter_str) or 0
            ch_title = (m_ch.group(2) or "").strip()
            lbl = f"Chương {chapter_str}" + (f" – {ch_title}" if ch_title else "")

            if not ch_title:
                expecting_chapter_title = True
                roman_current = chapter_str
                chapter_number = ch_num
            else:
                chapter_label = lbl
                chapter_number = ch_num
                if lbl not in chapters_seen_labels:
                    chapters_seen_labels.append(lbl)
                expecting_chapter_title = False

            if expected_chapter is None:
                expected_chapter = ch_num + 1
            else:
                if ch_num == expected_chapter:
                    expected_chapter = ch_num + 1
                elif ch_num > expected_chapter:
                    if expected_chapter not in chapters_set:
                        break
                    continue
                else:
                    continue
            continue

        m_art = ARTICLE_RE.match(line)
        if m_art:
            a_no = int(m_art.group(1))
            a_title = (m_art.group(2) or "").strip()

            if expected_article is None:
                expected_article = a_no + 1
            elif a_no == expected_article:
                expected_article = a_no + 1
            elif a_no > expected_article:
                if expected_article not in articles_set:
                    break
                else:
                    seeking_article = True
                    continue
            else:
                continue

            close_clause()
            if article_no is not None:
                close_article_if_needed()
            article_no = a_no
            article_title = a_title
            stats["articles"] += 1
            if not article_title:
                expecting_article_title = True
            clause_no, clause_buf = None, ""
            in_points, point_letter, point_buf = False, None, ""
            clause_intro_current = None
            article_clause_intro_current = None
            article_clause_ids = []
            clause_point_ids = []
            article_intro_buf = ""
            continue

        if article_no is None:
            continue

        m_k = CLAUSE_RE.match(line)
        if m_k and m_k.group(1).isdigit():
            if article_intro_buf.strip() and is_intro_text_for_clauses(article_intro_buf):
                article_clause_intro_current = article_intro_buf.strip()
                article_intro_buf = ""
            elif article_intro_buf.strip():
                flush_article_intro()
            close_clause()
            clause_no = int(m_k.group(1))
            clause_buf = (m_k.group(2) or "").strip()
            in_points, point_letter, point_buf = False, None, ""
            clause_intro_current = None
            continue

        m_p = POINT_RE.match(line)
        if m_p:
            # Nếu chưa có khoản, tạo khoản 1 ẩn
            if clause_no is None:
                clause_no = 1
                clause_buf = ""
                clause_intro_current = None

            letter = m_p.group(1).lower()
            text_content = (m_p.group(2) or "").strip()

            if in_points and point_letter:
                # Flush điểm trước đó
                flush_point()

            if letter == 'a':
                # 'a)' là điểm đầu tiên — lưu clause intro rồi bắt đầu gom điểm
                clause_intro_current = clause_buf.strip() if clause_buf.strip() else None
                clause_buf = ""
            elif clause_intro_current is None:
                # Điểm không phải 'a' nhưng chưa có intro — nối vào clause body
                clause_buf += ("\n" if clause_buf else "") + f"{letter}. {text_content}"
                continue

            # Bắt đầu/thiết lập điểm hiện tại
            in_points = True
            point_letter = letter
            point_buf = text_content
            continue

        if clause_no is not None:
            if in_points and point_letter:
                point_buf += ("\n" if point_buf else "") + line
            else:
                clause_buf += ("\n" if clause_buf else "") + line
        else:
            article_intro_buf += ("\n" if article_intro_buf else "") + line

    close_clause()
    if article_no is not None:
        close_article_if_needed()

    valid_chunks = [c for c in chunks if len(c['content'].strip()) > 50]

    if verbose:
        print(f"   ✅ Created {len(valid_chunks)} chunks")
        print(f"   📊 Stats - Articles: {stats['articles']}, "
              f"Article Intro: {stats['article_intro']}, "
              f"Clauses: {stats['clauses']}, Points: {stats['points']}")
        print(f"   📂 Chapters seen: {len(chapters_seen_labels)}, Citations: {len(citations)}")

    return valid_chunks, {
        "chapters_seen": chapters_seen_labels,
        "articles": stats["articles"],
        "article_intro": stats["article_intro"],
        "clauses": stats["clauses"],
        "points": stats["points"],
        "citations": citations,
        "total_chunks": len(valid_chunks)
    }
