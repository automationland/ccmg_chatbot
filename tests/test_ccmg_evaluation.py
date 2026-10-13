from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

# Force HuggingFace, Torch, and FastEmbed cache to Drive D (Drive C has 0 bytes free)
os.environ["HF_HOME"] = r"D:\hf_cache"
os.environ["HUGGINGFACE_HUB_CACHE"] = r"D:\hf_cache\hub"
os.environ["TORCH_HOME"] = r"D:\hf_cache\torch"
os.environ["FASTEMBED_CACHE_PATH"] = r"D:\hf_cache\fastembed"

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
        sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
import openpyxl
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from tqdm import tqdm

from tests.ir_metrics import evaluate_retrieval_and_citation

# ─── Config ────────────────────────────────────────────────────────────────────

EXCEL_PATH = Path(__file__).parent.parent / "data" / "data_test" / "(CTS) Đánh giá và tổng hợp tất cả câu hỏi bổ sung ngày 15.3.2026.xlsx"
API_BASE   = "http://localhost:8000"
OUTPUT_DIR = Path(__file__).parent.parent / "data" / "eval_results"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

BATCH_SIZE          = 10
REQUEST_TIMEOUT_SEC = 120
DEFAULT_TOP_K       = 15   # số lượng sources lấy từ API


# ─── Normalization & Extraction Helpers ────────────────────────────────────────

def normalize(text: str) -> str:
    """Strip whitespace + collapse spaces + lowercase."""
    if not text:
        return ""
    return re.sub(r"\s+", " ", text.strip()).lower()


def extract_answer_letter(text: str) -> str:
    """
    Extract A/B/C/D/E/ĐÚNG/SAI from a string.

    Chatbot thường trả **Đáp án đúng: [D]** — phải bắt chữ trong ngoặc vuông / bold,
    không quét heuristic 100 ký tự (sẽ nhầm "c" từ "điểm c", "**B:**", v.v.).

    Handles these formats:
      - "B" / "d"       → B / D
      - "Đúng" / "Sai" → ĐÚNG / SAI
      - "**Đáp án đúng: [A]**" → A
      - "Đáp án đúng: **D**" → D
      - "đáp án đúng là c" → C
    Returns empty string if nothing found.
    """
    if not text:
        return ""

    t = normalize(text)

    # Exact single letter A-E (ground truth Excel)
    if t in ("a", "b", "c", "d", "e"):
        return t.upper()

    # Boolean Đúng/Sai
    if t in ("đúng", "sai", "dung"):
        return t.upper()
    if t in ("đ", "s", "d") and len(t) <= 2:
        return t.upper()

    # Ưu tiên cao: đáp án đúng + ngoặc vuông (markdown)
    m = re.search(
        r"đáp\s*án\s*đúng\s*[:\.]?\s*(?:\*{1,2}\s*)?\[([a-e])\](?:\s*\*{1,2})?",
        t,
    )
    if m:
        return m.group(1).upper()

    # Đáp án đúng: **d** hoặc đáp án đúng: d
    m = re.search(
        r"đáp\s*án\s*đúng\s*[:\.]?\s*(?:\*{1,2}\s*)?([a-e])(?:\s*\*{1,2})?"
        r"(?=\s|$|\n|\.|,|;|\)|\*|[^\w])",
        t,
    )
    if m:
        return m.group(1).upper()

    head = t[:1200]
    m = re.search(
        r"(?:^|\n)\s*đáp\s*án\s*đúng\s*[:\.]?\s*(?:\*{1,2}\s*)?\[([a-e])\]",
        head,
    )
    if m:
        return m.group(1).upper()

    # "Đáp án đúng là: D" / "**Đáp án đúng là: [D]**" — PHẢI trước mẫu "đáp án:" lỏng
    # (chatbot hay ghi "**Đáp án:** C" khi phân tích từng phương án → tránh bắt nhầm C)
    m = re.search(r"đáp\s*án\s*đúng\s+là[:\s\uFF1A]*(?:\*{1,2}\s*)?\[?([a-e])\]?", t)
    if m:
        return m.group(1).upper()

    m = re.search(r"đáp\s*án\s*(đúng\s*)?là[:\s\uFF1A]*(?:\*{1,2}\s*)?\[?([a-e])\]?", t)
    if m:
        return m.group(2).upper()

    # "Đáp án: B" chỉ khi KHÔNG phải tiền tố của "đáp án đúng" (đã xử lý ở trên)
    m = re.search(
        r"(?:^|\n)\s*đáp\s*án\s*:\s*(?:\*{1,2}\s*)?\[?([a-e])\]?(?:\s*\*{1,2})?(?=\s|$|\n|\.)",
        head,
    )
    if m:
        return m.group(1).upper()

    m = re.search(r"correct\s*answer\s*(is\s*)?[:\s]*(?:\[)?([a-e])(?:\])?", t)
    if m:
        return m.group(2).upper()

    m = re.search(r"(?:^|\n)\s*(?:→|=>|=)\s*([a-e])(?:\s|$|\n|\.)", head)
    if m:
        return m.group(1).upper()

    m = re.search(r"(?:^|\n)\s*(?:đúng|sai)\s*[:\s]*([a-e])(?:\s|$|\n|\.)", head)
    if m:
        return m.group(1).upper()

    if len(t) <= 80:
        m = re.search(r"^([a-e])\.\s*\w+", t)
        if m:
            return m.group(1).upper()

    # Last resort: một dòng ngắn (tránh bắt nhầm trong giải thích dài)
    if len(t) <= 120 and "\n" not in text.strip():
        segment = t[:100]
        for letter in ("e", "d", "c", "b", "a"):
            if re.search(rf"(?:^|[^a-z]){letter}(?:[.\):\s,\;\]]|$)", segment):
                return letter.upper()

    return ""


def parse_mcq_options(answer_options: str) -> dict[str, str]:
    """
    Tách cột 'Đáp án' Excel thành nội dung từng phương án A–E.

    Mỗi phương án bắt đầu dòng bằng A. / B. / … (hoặc )、:)
    """
    if not answer_options or not str(answer_options).strip():
        return {}
    raw = str(answer_options).replace("\r\n", "\n").replace("\r", "\n").strip()
    markers = list(re.finditer(r"(?im)^\s*([a-e])[\.\)、:]\s*", raw))
    out: dict[str, str] = {}
    for i, m in enumerate(markers):
        letter = m.group(1).upper()
        start = m.end()
        end = markers[i + 1].start() if i + 1 < len(markers) else len(raw)
        body = raw[start:end].strip()
        if body:
            out[letter] = body
    return out


def extract_verdict(text: str) -> str:
    """Extract ĐÚNG / SAI from a chatbot answer for True/False questions."""
    if not text:
        return ""
    t = normalize(text)

    m = re.search(r"→\s*(đúng|sai)", t)
    if m:
        return m.group(1).upper()

    m = re.search(r"là\s+(đúng|sai)", t)
    if m:
        return m.group(1).upper()

    m = re.search(r"[*_]+(đúng|sai)[*_]+", t)
    if m:
        return m.group(1).upper()

    m = re.search(r"(?:khẳng\s*định|khẳng\s*định\s*[,:]\s*)[^\n]*(đúng|sai)", t)
    if m:
        return m.group(1).upper()

    return ""


def extract_citations(text: str) -> list[str]:
    """
    Extract law article/khoản/điểm citations from text.
    E.g. "Điều 20 khoản 2 điểm a" or "Điểm a Khoản 2 Điều 20"
    Returns deduplicated list, up to 20 items.
    """
    if not text:
        return []
    t = normalize(text)

    # Swapped alternatives to prevent shadowing!
    # "điều 179 khoản 1" would prematurely match the second half if they were reversed.
    pattern = re.compile(
        r"điều\s+\d+[a-z]*(?:\s*,?\s*khoản\s+\d+)?(?:\s*,?\s*điểm\s+[a-zđ]+)?|"
        r"(?:điểm\s+[a-zđ]+\s*,?\s*)?(?:khoản\s+\d+\s*,?\s*)?điều\s+\d+[a-z]*",
        re.IGNORECASE,
    )

    results: list[str] = []
    for m in pattern.finditer(t):
        raw_match = m.group(0).strip()
        
        dieu_m = re.search(r"điều\s+(\d+[a-z]*)", raw_match, re.IGNORECASE)
        khoan_m = re.search(r"khoản\s+(\d+)", raw_match, re.IGNORECASE)
        diem_m = re.search(r"điểm\s+([a-zđ]+)", raw_match, re.IGNORECASE)

        if not dieu_m:
            continue

        art = f"Điều {dieu_m.group(1)}"
        if khoan_m:
            art = f"Khoản {khoan_m.group(1)} {art}"
        if diem_m:
            art = f"Điểm {diem_m.group(1)} {art}"

        if art not in results:
            results.append(art)

    return results[:30]


def extract_citations_human(text: str) -> str:
    """Human-readable string of citations, up to 30 items."""
    cites = extract_citations(text)
    return " | ".join(cites[:30])


def compare_answers(
    gt_letter: str,
    cb_letter: str,
    cb_answer: str,
) -> dict[str, Any]:
    """
    Compare chatbot answer letter against ground truth.
    Returns verdict dict with keys: match (bool), verdict (str), details (str)
    """
    # True/False question (Đúng/Sai)
    if gt_letter.upper() in ("ĐÚNG", "SAI"):
        cb_verdict = extract_verdict(cb_answer)

        if not cb_verdict:
            if cb_letter == "A":
                cb_verdict = "ĐÚNG"
            elif cb_letter == "B":
                cb_verdict = "SAI"

        if not cb_verdict:
            return {
                "match": False,
                "verdict": "Chatbot không trả lời rõ Đúng/Sai",
                "details": f"gt={gt_letter}, cb_letter={cb_letter}",
            }

        match = cb_verdict == gt_letter.upper()
        return {
            "match": match,
            "verdict": "✓ Đúng" if match else f"✗ Sai (Excel={gt_letter}, Chatbot={cb_verdict})",
            "details": f"gt={gt_letter}, cb={cb_verdict}",
        }

    # Multiple choice A/B/C/D/E
    if not gt_letter:
        return {
            "match": False,
            "verdict": "Không xác định được đáp án đúng từ Excel",
            "details": "gt_letter rỗng",
        }

    if not cb_letter:
        return {
            "match": False,
            "verdict": "Chatbot không trả lời đáp án rõ ràng",
            "details": f"gt={gt_letter}, cb_letter rỗng",
        }

    match = gt_letter.upper() == cb_letter.upper()
    return {
        "match": match,
        "verdict": "✓ Đúng" if match else f"✗ Sai (Excel={gt_letter}, Chatbot={cb_letter})",
        "details": f"gt={gt_letter}, cb={cb_letter}",
    }


def score_term_citation(
    term_label: str,
    term_content: str,
    chatbot_answer: str,
    sources: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Verify that chatbot correctly cites the exact legal term.

    Scoring approach:
      1. exact: tất cả words của `term_label` đều xuất hiện trong answer text
         (case-insensitive, bỏ stopwords trung Vietnamese)
      2. content_match: độ overlap giữa `term_content` và answer text
      3. source_match: term xuất hiện trong top_k source content

    Returns: {score (float|None), verdict (str), details (str)}
    """
    if not term_label or normalize(term_label) in ("", "none"):
        return {
            "score": None,
            "verdict": "Không có thuật ngữ ground truth",
            "details": "",
        }

    cb_norm = normalize(chatbot_answer)
    src_all_text = " ".join(
        s.get("content", "") + " " + s.get("metadata", {}).get("law_title", "")
        for s in sources
    )
    src_norm = normalize(src_all_text)

    # ── 1. Exact term citation in answer text ─────────────────────────────────
    # Remove stopwords to avoid "Luật" matching unrelated mentions
    STOPWORDS_TERM = {
        "và", "của", "theo", "được", "này", "đó", "là", "có", "không",
        "để", "trong", "cho", "với", "như", "khi", "từ", "ra", "vào",
        "mà", "đã", "hay", "hoặc", "tại", "nếu", "thì", "cũng", "các",
        "sẽ", "đang", "về", "đến", "bởi", "vì", "nên", "sau", "trước",
        "bằng", "năm", "quy", "định", "luật",
    }
    term_words = [w for w in normalize(term_label).split() if w not in STOPWORDS_TERM]
    # Filter out short tokens and numbers-only
    key_words = [w for w in term_words if len(w) > 2 and not w.isdigit()]

    term_in_text = all(w in cb_norm for w in key_words) if key_words else False
    term_in_src  = all(w in src_norm for w in key_words) if key_words else False

    # ── 2. Content overlap ─────────────────────────────────────────────────────
    term_content_norm = normalize(term_content) if term_content else ""
    if term_content_norm:
        content_words = set(term_content_norm.split()) - STOPWORDS_TERM
        answer_words = set(cb_norm.split()) - STOPWORDS_TERM
        overlap = len(content_words & answer_words)
        total   = len(content_words) or 1
        content_score = round(overlap / total * 100, 1)
    else:
        content_score = 0.0

    # ── 3. Composite score ─────────────────────────────────────────────────────
    if term_in_text and term_in_src:
        score = 100.0
        verdict = "✓ Đầy đủ"
        detail = f"Thuật ngữ trong answer & sources: {' '.join(key_words)}"
    elif term_in_text:
        score = 80.0
        verdict = "✓ Trong answer"
        detail = f"Thuật ngữ trong answer nhưng không rõ trong sources: {' '.join(key_words)}"
    elif term_in_src:
        score = 60.0
        verdict = "~ Trong sources"
        detail = f"Thuật ngữ có trong sources nhưng không nổi bật trong answer: {' '.join(key_words)}"
    elif content_score >= 60:
        score = 50.0
        verdict = "~ Gần đúng"
        detail = f"Nội dung thuật ngữ khớp {content_score}% trong answer"
    elif content_score >= 30:
        score = 30.0
        verdict = "△ Một phần"
        detail = f"Nội dung thuật ngữ khớp {content_score}% trong answer"
    elif key_words and any(w in cb_norm for w in key_words):
        score = 20.0
        verdict = "△ Thiếu"
        found = [w for w in key_words if w in cb_norm]
        detail = f"Một số từ khóa được nhắc: {found}"
    else:
        score = 0.0
        verdict = "✗ Không có"
        detail = f"Không tìm thấy: {' '.join(key_words)}"

    return {
        "score": score,
        "verdict": verdict,
        "details": detail,
    }


def score_reasoning(
    chatbot_answer: str,
    ground_truth_reasoning: str,
) -> dict[str, Any]:
    """
    Score the quality of chatbot's reasoning against ground truth reasoning.
    Returns dict with keys: score (float|None), verdict (str), details (str)
    """
    if not ground_truth_reasoning or normalize(ground_truth_reasoning) in ("", "none"):
        return {
            "score": None,
            "verdict": "Không có ground truth để so sánh",
            "details": "",
        }

    if not chatbot_answer:
        return {
            "score": 0.0,
            "verdict": "Không có câu trả lời từ chatbot",
            "details": "Chatbot trả về trống",
        }

    gt_norm = normalize(ground_truth_reasoning)
    cb_norm = normalize(chatbot_answer)

    # Exact match
    if gt_norm == cb_norm:
        return {
            "score": 100.0,
            "verdict": "Khớp chính xác",
            "details": "Lý do trùng khớp hoàn toàn",
        }

    # Citation overlap
    STOPWORDS = {
        "và", "của", "theo", "được", "này", "đó", "là", "có", "không",
        "để", "trong", "cho", "với", "như", "khi", "từ", "ra", "vào",
        "mà", "đã", "hay", "hoặc", "tại", "nếu", "thì", "cũng", "các",
        "sẽ", "đang", "về", "đến", "bởi", "vì", "nên", "sau", "trước",
        "bằng", "năm", "quy", "định",
    }
    gt_cites = set(extract_citations(gt_norm))
    cb_cites = set(extract_citations(cb_norm))
    cite_overlap = len(gt_cites & cb_cites)
    cite_total   = len(gt_cites | cb_cites) or 1
    cite_score   = round(cite_overlap / cite_total * 100, 1)

    # Key word overlap
    gt_words = set(gt_norm.split()) - STOPWORDS
    cb_words = set(cb_norm.split()) - STOPWORDS
    word_overlap = len(gt_words & cb_words)
    word_total   = len(gt_words | cb_words) or 1
    word_score   = round(word_overlap / word_total * 100, 1)

    # Weighted composite
    composite = round(cite_score * 0.6 + word_score * 0.4, 1)

    if composite >= 80:
        verdict = "Tốt"
        detail  = f"Trùng {cite_overlap}/{len(gt_cites)} trích dẫn, word {word_overlap}/{len(gt_words)}"
    elif composite >= 50:
        verdict = "Khớp một phần"
        detail  = f"Trùng {cite_overlap}/{len(gt_cites)} trích dẫn, word {word_overlap}/{len(gt_words)}"
    else:
        verdict = "Không khớp"
        detail  = f"Trùng {cite_overlap}/{len(gt_cites)} trích dẫn, word {word_overlap}/{len(gt_words)}"

    return {
        "score": composite,
        "verdict": verdict,
        "details": detail,
    }


# ─── Excel Reading ─────────────────────────────────────────────────────────────

def _cell_val(cell) -> str:
    v = cell.value
    if v is None:
        return ""
    return str(v).strip()


def load_excel(filepath: Path, sheet_indices: Optional[list[int]] = None) -> list[dict[str, Any]]:
    """
    Read all sheets (or selected sheet_indices) of the Excel file.

    Columns mapped per sheet:
      col 0: STT
      col 1: Câu Hỏi
      col 2: Đáp án  (answer options)
      col 3: Đáp án đúng
      col 5: Người giải lần đầu (ground truth reasoning)

    Returns list of record dicts with extra field: sheet_name
    """
    wb = openpyxl.load_workbook(filepath, data_only=True)
    all_records: list[dict[str, Any]] = []

    sheets_to_read: list[tuple[int, str, openpyxl.worksheet.worksheet.Worksheet]]
    if sheet_indices is not None:
        sheets_to_read = [
            (i, wb.worksheets[i].title, wb.worksheets[i])
            for i in sheet_indices
            if i < len(wb.worksheets)
        ]
    else:
        sheets_to_read = [
            (i, ws.title, ws)
            for i, ws in enumerate(wb.worksheets)
        ]

    for sheet_idx, sheet_name, ws in sheets_to_read:
        headers = [_cell_val(c) for c in ws[1]]

        # Map column index by header name
        col: dict[str, int] = {}
        for i, h in enumerate(headers):
            h_lo = h.lower()
            if "stt" in h_lo and "stt" not in col:
                col["stt"] = i
            elif "đáp án đúng" in h_lo and "đáp_án_đúng" not in col:
                col["đáp_án_đúng"] = i
            elif "người giải" in h_lo and "lần đầu" in h_lo and "gt_reasoning" not in col:
                col["gt_reasoning"] = i
            elif (h_lo.startswith("câu") or h_lo.startswith("cau")) and "hỏi" in h_lo and "question" not in col:
                col["question"] = i
            elif h_lo.startswith("đáp") and ("án" in h_lo or "ap" in h_lo) and "đúng" not in h_lo and "answer_options" not in col:
                col["answer_options"] = i
            elif "thuật ngữ" in h_lo and "thuật_ngữ" not in col:
                col["thuật_ngữ"] = i
            elif "nội dung thuật ngữ" in h_lo and "nội_dung_thuật_ngữ" not in col:
                col["nội_dung_thuật_ngữ"] = i

        col.setdefault("stt", 0)
        col.setdefault("question", 1)
        col.setdefault("answer_options", 2)
        col.setdefault("đáp_án_đúng", 3)
        col.setdefault("gt_reasoning", 5)
        col.setdefault("thuật_ngữ", 16)
        col.setdefault("nội_dung_thuật_ngữ", 17)

        def ri(row_data: tuple, idx: int, default: str = "") -> str:
            try:
                v = row_data[idx]
                return str(v).strip() if v is not None else default
            except (IndexError, TypeError):
                return default

        for row in ws.iter_rows(min_row=2, values_only=True):
            question = ri(row, col["question"])
            if not question or question == "":
                continue

            all_records.append({
                "stt":               ri(row, col["stt"], ""),
                "sheet_index":       sheet_idx,
                "sheet_name":        sheet_name,
                "question":          question,
                "answer_options":    ri(row, col["answer_options"], ""),
                "gt_correct_answer": ri(row, col["đáp_án_đúng"], ""),
                "gt_reasoning":      ri(row, col["gt_reasoning"], ""),
                "gt_term_label":    ri(row, col["thuật_ngữ"], ""),
                "gt_term_content":   ri(row, col["nội_dung_thuật_ngữ"], ""),
            })

    return all_records


def load_csv(filepath: Path) -> list[dict[str, Any]]:
    """Read questions from standardized or raw CSV format."""
    import csv
    records = []
    with open(filepath, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            question = row.get("Question") or row.get("Câu Hỏi") or row.get("câu_hỏi") or ""
            if not question:
                continue
            options = row.get("Options") or row.get("Đáp án") or ""
            if " | " in options:
                options = "\n".join(part.strip() for part in options.split(" | ") if part.strip())

            gt_correct = row.get("Correct Answer") or row.get("Đáp án đúng") or ""
            reasoning = row.get("Explanation") or row.get("Chốt đáp án") or row.get("Người giải lần đầu") or ""
            term = row.get("Term") or row.get("Thuật ngữ") or ""
            term_content = row.get("Term Content") or row.get("Nội dung thuật ngữ") or ""
            topic = row.get("Topic") or row.get("Chuyên đề") or filepath.stem

            records.append({
                "stt": row.get("ID") or row.get("STT") or str(i + 1),
                "sheet_index": 0,
                "sheet_name": topic,
                "question": question.strip(),
                "answer_options": options.strip(),
                "gt_correct_answer": gt_correct.strip(),
                "gt_reasoning": reasoning.strip(),
                "gt_term_label": term.strip(),
                "gt_term_content": term_content.strip(),
            })
    return records


def load_json(filepath: Path) -> list[dict[str, Any]]:
    """Read prompt test cases from JSON format."""
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    records = []
    for i, item in enumerate(data):
        q = item.get("question", "")
        if not q:
            continue
        opts = item.get("options", {})
        if isinstance(opts, dict):
            options_str = "\n".join(f"{k}. {v}" for k, v in opts.items())
        else:
            options_str = str(opts or "")

        records.append({
            "stt": item.get("id") or str(i + 1),
            "sheet_index": 0,
            "sheet_name": item.get("topic") or item.get("category") or "PromptTest",
            "question": q.strip(),
            "answer_options": options_str.strip(),
            "gt_correct_answer": item.get("correct_answer", ""),
            "gt_reasoning": item.get("expected_citation", ""),
            "gt_term_label": ", ".join(item.get("key_terms", [])),
            "gt_term_content": item.get("expected_citation", ""),
            "prompt_criteria": item.get("prompt_criteria", {}),
            "category": item.get("category", "mcq"),
        })
    return records


def load_any_dataset(
    filepath: Optional[Path] = None,
    sheet_indices: Optional[list[int]] = None,
) -> tuple[list[dict[str, Any]], str]:
    """Unified dataset loader with graceful fallback (Excel -> Prompt JSON -> QA CSV)."""
    target = filepath or EXCEL_PATH

    if target and Path(target).exists():
        p = Path(target)
        if p.suffix.lower() in (".xlsx", ".xls"):
            return load_excel(p, sheet_indices=sheet_indices), str(p)
        elif p.suffix.lower() == ".csv":
            return load_csv(p), str(p)
        elif p.suffix.lower() == ".json":
            return load_json(p), str(p)

    # Fallback 1: Prompt test cases JSON
    prompt_json = Path(__file__).parent.parent / "data" / "prompt_test_cases.json"
    if prompt_json.exists():
        print(f"[Dataset] Target not found. Using Prompt Test Cases: {prompt_json.name}")
        return load_json(prompt_json), str(prompt_json)

    # Fallback 2: First CSV in standardized QA dataset
    csv_dir = Path(__file__).parent.parent / "data" / "qa_dataset" / "standardized"
    csv_files = sorted(csv_dir.glob("*.csv"))
    if csv_files:
        print(f"[Dataset] Using Standardized QA dataset: {csv_files[0].name}")
        return load_csv(csv_files[0]), str(csv_files[0])

    raise FileNotFoundError(f"No dataset found at {target} and no fallbacks available.")


# ─── Chatbot Interaction ────────────────────────────────────────────────────────

async def ask_chatbot_direct(
    question: str,
    answer_options: str,
    session_id: Optional[str] = None,
    top_k: int = DEFAULT_TOP_K,
    agent: Any = None,
) -> dict[str, Any]:
    """In-process execution using LegalAgent directly (no HTTP server required)."""
    from app.agents.legal_agent import LegalAgent
    from app.agents.llm_provider import build_llm
    from app.schemas.chat import ChatRequest

    if agent is None:
        agent = LegalAgent(llm=build_llm())

    query = question
    if answer_options and answer_options.strip():
        query = f"{question.strip()}\n{answer_options.strip()}"

    req = ChatRequest(
        query=query,
        session_id=session_id or str(uuid.uuid4())[:24].rjust(24, "0"),
        top_k=top_k,
    )
    try:
        resp = await agent.process_message(req)
        return {
            "answer": resp.get("answer", ""),
            "sources": resp.get("sources", []),
            "session_id": resp.get("session_id", ""),
            "error": None,
        }
    except Exception as exc:
        return {"answer": "", "sources": [], "session_id": session_id or "", "error": str(exc)}


async def ask_chatbot(
    client: httpx.AsyncClient,
    question: str,
    answer_options: str,
    session_id: Optional[str] = None,
    top_k: int = DEFAULT_TOP_K,
) -> dict[str, Any]:
    """
    POST question + answer options to /chat/ and return result.
    The query sent = question + newline + answer_options.

    Returns: { answer, sources, session_id, error }
    """
    query = question
    if answer_options and answer_options.strip():
        query = f"{question.strip()}\n{answer_options.strip()}"

    payload = {
        "query":     query,
        "session_id": session_id or str(uuid.uuid4())[:24].rjust(24, "0"),
        "top_k":     top_k,
    }
    try:
        resp = await client.post(
            f"{API_BASE}/chat/",
            json=payload,
            timeout=REQUEST_TIMEOUT_SEC,
        )
        resp.raise_for_status()
        data = resp.json()
        return {
            "answer":     data.get("answer", ""),
            "sources":    data.get("sources", []),
            "session_id": data.get("session_id", ""),
            "error":      None,
        }
    except httpx.TimeoutException:
        return {"answer": "", "sources": [], "session_id": session_id or "", "error": "Timeout"}
    except Exception as exc:
        return {"answer": "", "sources": [], "session_id": session_id or "", "error": str(exc)}


async def run_evaluation(
    records: Optional[list[dict[str, Any]]] = None,
    input_path: Optional[Path] = None,
    max_questions: Optional[int] = None,
    sheet_indices: Optional[list[int]] = None,
    top_k: int = DEFAULT_TOP_K,
    mode: str = "auto",
    eval_jev: bool = False,
) -> list[dict[str, Any]]:
    """Main evaluation loop supporting both in-process and API execution."""
    if records is None:
        records, resolved_src = load_any_dataset(input_path, sheet_indices=sheet_indices)
        print(f"Nguồn dữ liệu đánh giá: {resolved_src}")
    if max_questions:
        records = records[:max_questions]
    print(f"Đã nạp {len(records)} câu hỏi đánh giá\n")

    results:    list[dict[str, Any]] = []
    session_id: Optional[str]        = None
    agent = None

    # Determine execution mode
    use_direct = False
    if mode == "direct":
        use_direct = True
    elif mode == "api":
        use_direct = False
    else:  # auto
        try:
            async with httpx.AsyncClient() as client:
                r = await client.get(f"{API_BASE}/health", timeout=3)
                use_direct = r.status_code != 200
        except Exception:
            use_direct = True

    if use_direct:
        print(">> Chế độ thực thi: DIRECT (in-process LegalAgent)")
        from app.agents.legal_agent import LegalAgent
        from app.agents.llm_provider import build_llm
        agent = LegalAgent(llm=build_llm())
    else:
        print(f">> Chế độ thực thi: API ({API_BASE})")

    async with httpx.AsyncClient() as client:
        for i, record in enumerate(tqdm(records, desc="Đang chạy chatbot")):
            if use_direct:
                result = await ask_chatbot_direct(
                    question=record["question"],
                    answer_options=record["answer_options"],
                    session_id=session_id,
                    top_k=top_k,
                    agent=agent,
                )
            else:
                result = await ask_chatbot(
                    client,
                    question=record["question"],
                    answer_options=record["answer_options"],
                    session_id=session_id,
                    top_k=top_k,
                )
            session_id = result.get("session_id") or session_id

            chatbot_answer = result.get("answer", "")
            error          = result.get("error")
            sources        = result.get("sources", [])

            # ── Extract answer letters ─────────────────────────────────────────
            gt_letter = extract_answer_letter(record["gt_correct_answer"])
            cb_letter = extract_answer_letter(chatbot_answer)

            # ── Compare answers ────────────────────────────────────────────────
            verdict_dict = compare_answers(gt_letter, cb_letter, chatbot_answer)

            # ── Score reasoning quality ────────────────────────────────────────
            reasoning = score_reasoning(chatbot_answer, record["gt_reasoning"])

            # ── Score term citation accuracy ────────────────────────────────────
            term_result = score_term_citation(
                term_label=record.get("gt_term_label", ""),
                term_content=record.get("gt_term_content", ""),
                chatbot_answer=chatbot_answer,
                sources=sources,
            )

            # ── Score with Jev AI / G-Eval (Conciseness, Focus, Legal Depth) ───
            jev_eval: dict[str, Any] = {}
            if eval_jev and chatbot_answer:
                try:
                    from app.services.jev_service import get_jev_service
                    jev_svc = get_jev_service()
                    jev_eval = await jev_svc.evaluate_response(
                        question=record["question"],
                        answer=chatbot_answer,
                        ground_truth=record.get("gt_reasoning") or record.get("gt_correct_answer", ""),
                    )
                except Exception as jev_err:
                    print(f"  [Jev Warning] Không thể chấm điểm qua Jev: {jev_err}")

            # ── Extract citations from answer text ─────────────────────────────
            cb_cites_from_text = extract_citations(chatbot_answer)

            # ── Extract citations from all top_k sources ───────────────────────
            cb_cites_from_sources: list[str] = []
            for src in sources:
                meta = src.get("metadata", {})
                # exact_citation field
                ec = meta.get("exact_citation", "")
                if ec:
                    cb_cites_from_sources.extend(extract_citations(ec))
                # law_title field
                lt = meta.get("law_title", "")
                if lt:
                    cb_cites_from_sources.extend(extract_citations(lt))
                # content snippet
                cnt = src.get("content", "")
                if cnt:
                    cb_cites_from_sources.extend(extract_citations(cnt))

            # ── Build all top_k sources summary ───────────────────────────────
            top_sources = [
                {
                    "rank":         idx + 1,
                    "id":           s.get("id", ""),
                    "score":        round(s.get("score", 0.0), 4),
                    "law_title":    s.get("metadata", {}).get("law_title", ""),
                    "exact_citation": s.get("metadata", {}).get("exact_citation", ""),
                    "content":      s.get("content", ""),
                }
                for idx, s in enumerate(sources)
            ]

            # ── Deduplicated citations from ALL sources ────────────────────────
            all_cb_cites = list(dict.fromkeys(
                cb_cites_from_text + cb_cites_from_sources
            ))[:30]

            # ── Human-readable citation strings ────────────────────────────────
            gt_cites_human = extract_citations_human(record["gt_reasoning"])
            cb_cites_text_human = extract_citations_human(chatbot_answer)
            cb_cites_sources_human = extract_citations_human(" ".join(cb_cites_from_sources))
            cb_cites_all_human = " | ".join(all_cb_cites[:30])

            # ── Detect question type ─────────────────────────────────────────
            answer_opts = record.get("answer_options", "")
            opts_norm   = normalize(answer_opts)
            is_tf = any(kw in opts_norm for kw in ["đúng", "sai", "đúng\n", "sai\n"])
            question_type = "Đúng/Sai" if is_tf else "Trắc nghiệm"

            # ── IR & Citation Metrics (Hit Rate@K, Recall@K, Precision@K) ─────
            gt_law_text = " ".join(filter(None, [
                record.get("gt_reasoning", ""),
                record.get("gt_term_label", ""),
                record.get("gt_term_content", ""),
            ]))
            ir_metrics = evaluate_retrieval_and_citation(
                gt_text=gt_law_text,
                cb_answer=chatbot_answer,
                sources=sources,
                top_k=top_k,
            )

            results.append({
                # ── Input data ─────────────────────────────────────────────────
                "stt":               record.get("stt", i + 1),
                "sheet_index":       record.get("sheet_index", 0),
                "sheet_name":        record.get("sheet_name", ""),
                "question":          record["question"],
                "answer_options":    answer_opts,
                "question_type":     question_type,
                # ── Ground truth ───────────────────────────────────────────────
                "gt_correct_answer": record["gt_correct_answer"],
                "gt_letter":         gt_letter,
                "gt_reasoning":      record["gt_reasoning"],
                "gt_term_label":    record.get("gt_term_label", ""),
                "gt_term_content":   record.get("gt_term_content", ""),
                # ── Chatbot response ───────────────────────────────────────────
                "chatbot_answer":     chatbot_answer,
                "cb_letter":         cb_letter,
                # ── Comparison results ─────────────────────────────────────────
                "answer_match":       verdict_dict["match"],
                "answer_verdict":    verdict_dict["verdict"],
                "answer_details":    verdict_dict["details"],
                "reasoning_score":   reasoning["score"],
                "reasoning_verdict": reasoning["verdict"],
                "reasoning_details": reasoning["details"],
                "term_score":        term_result["score"],
                "term_verdict":      term_result["verdict"],
                "term_details":      term_result["details"],
                # ── IR & Citation Metrics ──────────────────────────────────────
                "retrieval_hit_rate":    ir_metrics.get("retrieval_hit_rate"),
                "retrieval_recall":      ir_metrics.get("retrieval_recall"),
                "retrieval_precision":   ir_metrics.get("retrieval_precision"),
                "citation_precision":    ir_metrics.get("citation_precision"),
                "citation_recall":       ir_metrics.get("citation_recall"),
                "citation_f1":           ir_metrics.get("citation_f1"),
                # ── Jev AI / G-Eval Scores ─────────────────────────────────────
                "jev_conciseness":   jev_eval.get("conciseness"),
                "jev_core_focus":    jev_eval.get("core_focus"),
                "jev_legal_depth":   jev_eval.get("legal_depth"),
                "jev_overall_score": jev_eval.get("overall_score"),
                "jev_feedback":      jev_eval.get("feedback"),
                # ── Citations ──────────────────────────────────────────────────
                "gt_citations":       gt_cites_human,
                "cb_citations_text":  cb_cites_text_human,
                "cb_citations_sources": cb_cites_sources_human,
                "cb_citations_all":   cb_cites_all_human,
                # ── All top_k sources (raw list) ──────────────────────────────
                "top_sources":        top_sources,
                # ── Error ───────────────────────────────────────────────────────
                "error":             error,
            })

            # Small pause every BATCH_SIZE questions
            if (i + 1) % BATCH_SIZE == 0:
                await asyncio.sleep(0.5)

    return results


# ─── Summary ───────────────────────────────────────────────────────────────────

def compute_summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute aggregate statistics."""
    total    = len(results)
    if total == 0:
        return {}

    errors   = [r for r in results if r.get("error")]
    answered = [r for r in results if not r.get("error")]

    # Answer accuracy
    answer_matches = sum(1 for r in answered if r.get("answer_match"))
    answer_acc     = round(answer_matches / len(answered) * 100, 1) if answered else 0.0

    # Reasoning scores
    r_scores = [r["reasoning_score"] for r in answered if r.get("reasoning_score") is not None]
    avg_r    = round(sum(r_scores) / len(r_scores), 1) if r_scores else 0.0

    # Term citation scores
    term_scores_raw = [r["term_score"] for r in answered if r.get("term_score") is not None]
    avg_term = round(sum(term_scores_raw) / len(term_scores_raw), 1) if term_scores_raw else 0.0
    full_term = sum(1 for s in term_scores_raw if s >= 80) if term_scores_raw else 0
    term_acc  = round(full_term / len(term_scores_raw) * 100, 1) if term_scores_raw else 0.0

    # Per question type
    tf_records = [r for r in answered if r.get("question_type") == "Đúng/Sai"]
    mc_records = [r for r in answered if r.get("question_type") == "Trắc nghiệm"]
    tf_correct = sum(1 for r in tf_records if r.get("answer_match"))
    mc_correct = sum(1 for r in mc_records if r.get("answer_match"))
    tf_acc     = round(tf_correct / len(tf_records) * 100, 1) if tf_records else 0.0
    mc_acc     = round(mc_correct / len(mc_records) * 100, 1) if mc_records else 0.0

    # Per sheet breakdown
    sheet_stats: dict[str, dict[str, Any]] = {}
    for r in answered:
        sn = r.get("sheet_name", "unknown")
        if sn not in sheet_stats:
            sheet_stats[sn] = {"total": 0, "correct": 0, "errors": 0}
        sheet_stats[sn]["total"] += 1
        if r.get("answer_match"):
            sheet_stats[sn]["correct"] += 1
        if r.get("error"):
            sheet_stats[sn]["errors"] += 1
        sheet_stats[sn]["acc"] = round(
            sheet_stats[sn]["correct"] / sheet_stats[sn]["total"] * 100, 1
        ) if sheet_stats[sn]["total"] else 0.0

    return {
        "total_questions":         total,
        "success_count":          len(answered),
        "error_count":            len(errors),
        "answer_match_count":     answer_matches,
        "answer_accuracy_pct":    answer_acc,
        "avg_reasoning_score_pct": avg_r,
        "avg_term_score_pct":    avg_term,
        "full_term_count":       full_term,
        "term_accuracy_pct":     term_acc,
        "term_evaluated":        len(term_scores_raw),
        # Per-type breakdown
        "tf_total":    len(tf_records),
        "tf_correct":  tf_correct,
        "tf_accuracy": tf_acc,
        "mc_total":    len(mc_records),
        "mc_correct":  mc_correct,
        "mc_accuracy": mc_acc,
        # Per-sheet breakdown
        "per_sheet":   sheet_stats,
        # IR & Citation Metrics Breakdown
        "hit_rate_pct":            round(sum(h for h in [r.get("retrieval_hit_rate") for r in answered] if h is not None) / max(1, sum(1 for r in answered if r.get("retrieval_hit_rate") is not None)) * 100, 1) if any(r.get("retrieval_hit_rate") is not None for r in answered) else None,
        "retrieval_recall_pct":    round(sum(rc for rc in [r.get("retrieval_recall") for r in answered] if rc is not None) / max(1, sum(1 for r in answered if r.get("retrieval_recall") is not None)) * 100, 1) if any(r.get("retrieval_recall") is not None for r in answered) else None,
        "retrieval_precision_pct": round(sum(p for p in [r.get("retrieval_precision") for r in answered] if p is not None) / max(1, sum(1 for r in answered if r.get("retrieval_precision") is not None)) * 100, 1) if any(r.get("retrieval_precision") is not None for r in answered) else None,
        "citation_precision_pct":  round(sum(cp for cp in [r.get("citation_precision") for r in answered] if cp is not None) / max(1, sum(1 for r in answered if r.get("citation_precision") is not None)) * 100, 1) if any(r.get("citation_precision") is not None for r in answered) else None,
        "citation_recall_pct":     round(sum(cr for cr in [r.get("citation_recall") for r in answered] if cr is not None) / max(1, sum(1 for r in answered if r.get("citation_recall") is not None)) * 100, 1) if any(r.get("citation_recall") is not None for r in answered) else None,
        "citation_f1_pct":         round(sum(cf for cf in [r.get("citation_f1") for r in answered] if cf is not None) / max(1, sum(1 for r in answered if r.get("citation_f1") is not None)) * 100, 1) if any(r.get("citation_f1") is not None for r in answered) else None,
        # Jev AI Breakdown
        "avg_jev_overall":     round(sum(j for j in [r.get("jev_overall_score") for r in answered] if j is not None) / max(1, sum(1 for r in answered if r.get("jev_overall_score") is not None)), 2) if any(r.get("jev_overall_score") is not None for r in answered) else None,
        "avg_jev_concise":     round(sum(j for j in [r.get("jev_conciseness") for r in answered] if j is not None) / max(1, sum(1 for r in answered if r.get("jev_conciseness") is not None)), 2) if any(r.get("jev_conciseness") is not None for r in answered) else None,
        "avg_jev_focus":       round(sum(j for j in [r.get("jev_core_focus") for r in answered] if j is not None) / max(1, sum(1 for r in answered if r.get("jev_core_focus") is not None)), 2) if any(r.get("jev_core_focus") is not None for r in answered) else None,
        "avg_jev_depth":       round(sum(j for j in [r.get("jev_legal_depth") for r in answered] if j is not None) / max(1, sum(1 for r in answered if r.get("jev_legal_depth") is not None)), 2) if any(r.get("jev_legal_depth") is not None for r in answered) else None,
    }


# ─── Output: JSON ──────────────────────────────────────────────────────────────

def save_json(results: list[dict[str, Any]], summary: dict[str, Any], path: Path) -> None:
    output = {
        "evaluated_at": datetime.now().isoformat(),
        "summary":      summary,
        "results":      results,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"Đã lưu JSON: {path}")


# ─── Output: Excel ─────────────────────────────────────────────────────────────

def _thin_border() -> Border:
    s = Side(border_style="thin", color="AAAAAA")
    return Border(left=s, right=s, top=s, bottom=s)


def _hdr(ws, row: int, col: int, value: str, bg: str = "2E5090") -> None:
    c = ws.cell(row=row, column=col, value=value)
    c.font      = Font(name="Calibri", bold=True, color="FFFFFF", size=10)
    c.fill      = PatternFill("solid", fgColor=bg)
    c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    c.border    = _thin_border()


from openpyxl.cell.cell import Cell


def _dat(
    ws, row: int, col: int, value: Any,
    bold: bool = False, wrap: bool = True, bg: str | None = None,
    color: str = "000000",
) -> Cell:
    s = str(value) if value is not None else ""
    if len(s) > 32766:
        s = s[:32765]
    c = ws.cell(row=row, column=col, value=s)
    c.font      = Font(name="Calibri", bold=bold, size=10, color=color)
    c.alignment = Alignment(horizontal="left", vertical="top", wrap_text=wrap)
    c.border    = _thin_border()
    if bg:
        c.fill = PatternFill("solid", fgColor=bg)
    return c


def _truncate_source(src: dict[str, Any], max_chars: int = 300) -> str:
    """Format a source row as a compact string for Excel cell."""
    parts = [
        f"[{src.get('rank','?')}] score={src.get('score','?')}",
        src.get("law_title", ""),
        src.get("exact_citation", ""),
    ]
    content = src.get("content", "")
    if content:
        parts.append(content[:max_chars] + ("..." if len(content) > max_chars else ""))
    return " | ".join(p for p in parts if p)


def save_xlsx(results: list[dict[str, Any]], summary: dict[str, Any], path: Path) -> None:
    """Write Excel workbook with two sheets."""
    wb = Workbook()
    wb.remove(wb.active)

    thin = _thin_border()

    # ════════════════════════════════════════════════════════════════════════════
    # Sheet 1: Tổng quan
    # ════════════════════════════════════════════════════════════════════════════
    ws = wb.create_sheet("Tổng quan")
    ws.column_dimensions["A"].width = 42
    ws.column_dimensions["B"].width = 24

    t = ws.cell(row=1, column=1, value="BÁO CÁO ĐÁNH GIÁ CHATBOT CCMG")
    t.font      = Font(name="Calibri", bold=True, size=14, color="FFFFFF")
    t.fill      = PatternFill("solid", fgColor="1F3864")
    t.alignment = Alignment(horizontal="center", vertical="center")
    t.border    = thin
    ws.merge_cells("A1:B1")
    ws.row_dimensions[1].height = 36

    meta = [
        ("Thời gian đánh giá", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("Nguồn dữ liệu",      EXCEL_PATH.name),
    ]
    for i, (k, v) in enumerate(meta):
        r = i + 2
        ws.cell(row=r, column=1, value=k).font = Font(italic=True, size=10)
        ws.cell(row=r, column=2, value=v).font  = Font(italic=True, size=10)
        ws.cell(row=r, column=1).border = thin
        ws.cell(row=r, column=2).border = thin

    gray_fill    = PatternFill("solid", fgColor="F2F2F2")
    green_fill   = PatternFill("solid", fgColor="D6E4BC")
    orange_fill  = PatternFill("solid", fgColor="FFE699")
    red_fill     = PatternFill("solid", fgColor="FFCCCC")
    blue_fill    = PatternFill("solid", fgColor="DAE8FC")

    def _acc_fill(pct: float):
        if pct >= 80:   return green_fill
        if pct >= 50:   return orange_fill
        return red_fill

    # Summary rows
    rows = [
        ("─── Tổng quan ───",                                "",                     True,  "D9D9D9"),
        ("Tổng số câu hỏi",                                  summary.get("total_questions", 0),       False, None),
        ("Câu hỏi thành công",                               summary.get("success_count", 0),           False, None),
        ("Lỗi / Timeout",                                     summary.get("error_count", 0),             False, None),
        ("─── Đáp án (đúng/sai + A/B/C/D/E) ───",            "",                    True,  "D9D9D9"),
        ("Đáp án đúng",                                      summary.get("answer_match_count", 0),      False, None),
        ("Tỷ lệ đáp án đúng (%)",                            f"{summary.get('answer_accuracy_pct', 0)}", False, None),
        ("  Trong đó: Đúng/Sai",                             f"{summary.get('tf_correct', 0)}/{summary.get('tf_total', 0)} ({summary.get('tf_accuracy', 0)}%)", False, None),
        ("  Trong đó: Trắc nghiệm A/B/C/D/E",               f"{summary.get('mc_correct', 0)}/{summary.get('mc_total', 0)} ({summary.get('mc_accuracy', 0)}%)", False, None),
        ("─── Lý do giải thích ───",                         "",                    True,  "D9D9D9"),
        ("Điểm reasoning trung bình (%)",                    f"{summary.get('avg_reasoning_score_pct', 0)}", False, None),
        ("─── Trích dẫn thuật ngữ (mới) ───",               "",                    True,  "D9D9D9"),
        ("Câu hỏi có thuật ngữ để đánh giá",               summary.get("term_evaluated", 0),              False, None),
        ("Trích dẫn đầy đủ / gần đầy (>=80%)",            summary.get("full_term_count", 0),              False, None),
        ("Tỷ lệ trích dẫn đúng (%)",                       f"{summary.get('term_accuracy_pct', 0)}",      False, None),
        ("Điểm trích dẫn thuật ngữ TB (%)",               f"{summary.get('avg_term_score_pct', 0)}",     False, None),
    ]

    # Per-sheet breakdown
    per_sheet = summary.get("per_sheet", {})
    if per_sheet:
        rows.append(("─── Chi tiết theo Sheet ───", "", True, "D9D9D9"))
        for sheet_name, stats in per_sheet.items():
            label = f"  {sheet_name[:40]}"
            val   = f"{stats['correct']}/{stats['total']} ({stats['acc']}%)"
            rows.append((label, val, False, None))

    for i, (label, value, bold, bg_hex) in enumerate(rows):
        r  = i + 4
        c1 = ws.cell(row=r, column=1, value=label)
        c2 = ws.cell(row=r, column=2, value=value)
        c1.font = Font(name="Calibri", bold=bold, size=11)
        c2.font = Font(name="Calibri", bold=bold, size=11)
        bg = PatternFill("solid", fgColor=bg_hex) if bg_hex else gray_fill
        c1.fill = bg
        c2.fill = bg
        c1.border = thin
        c2.border = thin

        if "Tỷ lệ đáp án đúng" in label:
            try:
                pct = float(str(value).replace("%", ""))
                c2.fill = _acc_fill(pct)
            except ValueError:
                pass

        if "Tỷ lệ trích dẫn đúng" in label:
            try:
                pct2 = float(str(value).replace("%", ""))
                c2.fill = _acc_fill(pct2)
            except ValueError:
                pass

    # ════════════════════════════════════════════════════════════════════════════
    # Sheet 2: Chi tiết
    # ════════════════════════════════════════════════════════════════════════════
    ws2 = wb.create_sheet("Chi tiết")

    # Column definitions: (header, width)
    COLS = [
        ("STT",                        6),
        ("Sheet",                       20),
        ("Loại",                       10),
        ("Câu hỏi",                    50),
        ("Phương án",                  55),
        ("Đáp án Excel",               12),
        ("Đáp án\nChatbot",           12),
        ("Kết quả",                    28),
        ("Điểm Lý do",                 10),
        ("Đánh giá\nLý do",           18),
        ("Lời giải chi tiết\n(Excel)", 80),
        ("Lời giải\nChatbot",          80),
        ("Trích dẫn\nluật Excel",     35),
        ("Trích dẫn\nChatbot (all)",   35),
        ("Trích dẫn\nChatbot (text)",  35),
        ("Trích dẫn\nChatbot (src)",   35),
        ("Thuật ngữ\n(Excel)",         40),
        ("Nội dung\nthuật ngữ",        50),
        ("Điểm\nTrích dẫn TT",         12),
        ("Đánh giá\nTrích dẫn TT",    18),
        ("Top K Sources",               60),
        ("Lỗi",                       20),
    ]

    HDR_BG = (
        ["2E5090"] * 4
        + ["1F497D"]  # Phương án (full text từ cột Đáp án Excel nguồn)
        + [
            "375623",  # Đáp án Excel
            "375623",  # Đáp án Chatbot
            "7B2C2C",  # Kết quả
            "375623",  # Điểm Lý do
            "7B2C2C",  # Đánh giá Lý do
            "375623",  # Lời giải Excel
            "375623",  # Lời giải Chatbot
            "1F3864",  # Trích dẫn Excel
            "5B2C6F",  # Trích dẫn Chatbot all
            "5B2C6F",  # Trích dẫn Chatbot text
            "5B2C6F",  # Trích dẫn Chatbot src
            "1F497D",  # Thuật ngữ Excel
            "1F497D",  # Nội dung thuật ngữ
            "1F497D",  # Điểm Trích dẫn TT
            "1F497D",  # Đánh giá Trích dẫn TT
            "1F3864",  # Top K
            "C00000",  # Lỗi
        ]
    )

    for i, (_, width) in enumerate(COLS):
        ws2.column_dimensions[get_column_letter(i + 1)].width = width

    ws2.row_dimensions[1].height = 50
    for i, ((name, _), bg) in enumerate(zip(COLS, HDR_BG)):
        _hdr(ws2, 1, i + 1, name, bg)

    for row_i, r in enumerate(results):
        excel_row = row_i + 2
        ws2.row_dimensions[excel_row].height = 100

        is_error   = bool(r.get("error"))
        is_correct = r.get("answer_match", False)

        if is_error:
            row_bg = "FFCCCC"
        elif is_correct:
            row_bg = "D6E4BC"
        elif r.get("reasoning_score", 0) and r["reasoning_score"] >= 50:
            row_bg = "FFE699"
        else:
            row_bg = "FFFFFF"

        ver_col = "375623" if is_correct else ("C00000" if is_error else "7F6000")

        _dat(ws2, excel_row, 1,  r.get("stt", ""),                    bg=row_bg)
        _dat(ws2, excel_row, 2,  r.get("sheet_name", ""),             bg=row_bg)
        _dat(ws2, excel_row, 3,  r.get("question_type", ""),          bg=row_bg)
        _dat(ws2, excel_row, 4,  r.get("question", ""),               bg=row_bg)
        _dat(ws2, excel_row, 5,  r.get("answer_options", ""),         bg=row_bg)
        _dat(ws2, excel_row, 6, r.get("gt_correct_answer", ""),     bg=row_bg)
        _dat(ws2, excel_row, 7, r.get("cb_letter", ""),              bg=row_bg)
        c8 = _dat(ws2, excel_row, 8, r.get("answer_verdict", ""),   bg=row_bg, color=ver_col)
        c8.font = Font(name="Calibri", bold=True, size=10, color=ver_col)
        _dat(ws2, excel_row, 9, r.get("reasoning_score", ""),       bg=row_bg)
        _dat(ws2, excel_row, 10, r.get("reasoning_verdict", ""),     bg=row_bg)
        _dat(ws2, excel_row, 11, r.get("gt_reasoning", ""),          bg=row_bg)
        _dat(ws2, excel_row, 12, r.get("chatbot_answer", ""),        bg=row_bg)
        _dat(ws2, excel_row, 13, r.get("gt_citations", ""),          bg=row_bg)
        _dat(ws2, excel_row, 14, r.get("cb_citations_all", ""),      bg=row_bg)
        _dat(ws2, excel_row, 15, r.get("cb_citations_text", ""),     bg=row_bg)
        _dat(ws2, excel_row, 16, r.get("cb_citations_sources", ""),  bg=row_bg)
        _dat(ws2, excel_row, 17, r.get("gt_term_label", ""),         bg=row_bg)
        _dat(ws2, excel_row, 18, r.get("gt_term_content", ""),       bg=row_bg)

        term_score = r.get("term_score")
        term_score_str = f"{term_score}" if term_score is not None else ""
        term_score_bg = row_bg
        if term_score is not None:
            if term_score >= 80:
                term_score_bg = "D6E4BC"
            elif term_score >= 50:
                term_score_bg = "FFE699"
            else:
                term_score_bg = "FFCCCC"
        _dat(ws2, excel_row, 19, term_score_str, bg=term_score_bg)

        term_verdict = r.get("term_verdict", "")
        tv_color = "375623" if (term_score or 0) >= 80 else ("7F6000" if (term_score or 0) >= 50 else "C00000")
        c20 = _dat(ws2, excel_row, 20, term_verdict, bg=row_bg, color=tv_color)
        c20.font = Font(name="Calibri", bold=True, size=10, color=tv_color)

        # Format top_k sources as compact string
        top_src_str = ""
        for src in r.get("top_sources", []):
            top_src_str += _truncate_source(src) + "\n\n"
        _dat(ws2, excel_row, 21, top_src_str.strip(), bg=row_bg)

        _dat(ws2, excel_row, 22, r.get("error", ""), bg="FFCCCC" if is_error else row_bg)

    ws2.freeze_panes = "A2"

    wb.save(path)
    print(f"Đã lưu XLSX: {path}")


def save_md(results: list[dict[str, Any]], summary: dict[str, Any], path: Path) -> None:
    """Save evaluation summary and details as a formatted Markdown report."""
    lines = [
        "# Báo Cáo Đánh Giá Chatbot & Prompt Evaluation (CCMG)",
        f"\n**Thời gian:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  ",
        f"**Tổng số câu hỏi:** {summary.get('total_questions', 0)}  ",
        f"**Thành công:** {summary.get('success_count', 0)}  ",
        f"**Độ chính xác đáp án (Accuracy):** {summary.get('answer_accuracy_pct', 0)}%  ",
        f"**Đúng/Sai (TF Accuracy):** {summary.get('tf_accuracy', 0)}%  ",
        f"**Trắc nghiệm (MCQ Accuracy):** {summary.get('mc_accuracy', 0)}%  ",
        f"**Điểm Reasoning trung bình:** {summary.get('avg_reasoning_score_pct', 0)}%  ",
        f"**Độ phủ thuật ngữ (Term Score):** {summary.get('avg_term_score_pct', 0)}%  \n",
        "## Bảng Chi Tiết Kết Quả\n",
        "| STT | Chuyên đề | Câu hỏi | Đáp án Chuẩn | Đáp án Chatbot | Kết quả | Điểm Reasoning | Lỗi |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        q_clean = (r.get("question") or "").replace("\n", " ")[:60]
        gt_disp = r.get("gt_letter") or r.get("gt_correct_answer", "")
        cb_disp = r.get("cb_letter") or (r.get("chatbot_answer", "")[:20] if r.get("chatbot_answer") else "")
        verdict_disp = r.get("answer_verdict", "")
        lines.append(
            f"| {r.get('stt', '')} | {r.get('sheet_name', '')} | {q_clean}... | "
            f"`{gt_disp}` | `{cb_disp}` | "
            f"{verdict_disp} | {r.get('reasoning_score', 0)}% | {r.get('error') or '-'} |"
        )
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Đã lưu Markdown: {path}")


# ─── Main ──────────────────────────────────────────────────────────────────────

async def main():
    parser = argparse.ArgumentParser(description="CCMG Chatbot Evaluation Runner v3")
    parser.add_argument(
        "--input", "-i", type=str, default=None,
        help="Đường dẫn file đầu vào (.xlsx, .csv, hoặc .json). Mặc định: auto-detect",
    )
    parser.add_argument(
        "--mode", "-m", type=str, choices=["auto", "direct", "api"], default="auto",
        help="Chế độ chạy: auto (tự phát hiện), direct (chạy thẳng LegalAgent trong tiến trình), api (gọi REST API)",
    )
    parser.add_argument(
        "--cd", type=str, default=None,
        help="Tên chuyên đề nếu dùng dataset standardized (VD: CD1, CD2...)",
    )
    parser.add_argument(
        "--max", type=int, default=None,
        help="Số câu hỏi tối đa để chạy thử (mặc định: chạy tất cả)",
    )
    parser.add_argument(
        "--sheet", type=int, action="append", dest="sheets", default=None,
        help="Chỉ đánh giá sheet có index này (cho file Excel)",
    )
    parser.add_argument(
        "--sheets", type=int, nargs="+", dest="sheets_list", default=None,
        help="Chỉ đánh giá các sheet indices này (VD: --sheets 0 1 2)",
    )
    parser.add_argument(
        "--top-k", type=int, default=DEFAULT_TOP_K,
        help=f"Số lượng sources tối đa lấy từ API (mặc định: {DEFAULT_TOP_K})",
    )
    parser.add_argument(
        "--jev", action="store_true", default=False,
        help="Kích hoạt chấm điểm chất lượng bằng Jev AI (Conciseness, Focus, Legal Depth)",
    )
    args = parser.parse_args()

    # Resolve sheet indices
    if args.sheets is not None:
        sheet_indices = args.sheets
    elif args.sheets_list is not None:
        sheet_indices = args.sheets_list
    else:
        sheet_indices = None

    # Resolve input path
    input_path = None
    if args.input:
        input_path = Path(args.input)
    elif args.cd:
        cand = Path(__file__).parent.parent / "data" / "qa_dataset" / "standardized" / f"{args.cd.upper()}_structured.csv"
        if cand.exists():
            input_path = cand

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = OUTPUT_DIR / f"ccmg_eval_results_{timestamp}.json"
    xlsx_path = OUTPUT_DIR / f"ccmg_eval_results_{timestamp}.xlsx"
    md_path   = OUTPUT_DIR / f"ccmg_eval_results_{timestamp}.md"

    sheet_str = f"sheets={sheet_indices}" if sheet_indices is not None else "all"
    print("=" * 65)
    print("  CCMG Chatbot Evaluation Runner v3")
    print("=" * 65)
    print(f"  Chế độ:    {args.mode}")
    print(f"  Đầu vào:   {input_path or 'Auto-detect'}")
    print(f"  Output:    {OUTPUT_DIR}")
    print(f"  Sheets:    {sheet_str}")
    print(f"  Top K:     {args.top_k}")
    print(f"  Max:       {args.max or 'Tất cả'}")
    print("=" * 65 + "\n")

    t0 = time.perf_counter()
    results = await run_evaluation(
        input_path=input_path,
        max_questions=args.max,
        sheet_indices=sheet_indices,
        top_k=args.top_k,
        mode=args.mode,
        eval_jev=args.jev,
    )
    elapsed = round(time.perf_counter() - t0, 1)

    summary = compute_summary(results)

    print(f"\nHoàn thành trong {elapsed}s")
    print(f"  Tổng:       {summary.get('total_questions', 0)} câu")
    print(f"  Thành công: {summary.get('success_count', 0)}")
    print(f"  Đáp án đúng: {summary.get('answer_match_count', 0)} "
          f"({summary.get('answer_accuracy_pct', 0)}%)")
    print(f"  Đúng/Sai:    {summary.get('tf_correct', 0)}/{summary.get('tf_total', 0)} "
          f"({summary.get('tf_accuracy', 0)}%)")
    print(f"  Trắc nghiệm: {summary.get('mc_correct', 0)}/{summary.get('mc_total', 0)} "
          f"({summary.get('mc_accuracy', 0)}%)")
    print(f"  Reasoning TB: {summary.get('avg_reasoning_score_pct', 0)}%")
    print(f"  Trích dẫn TT đúng: {summary.get('full_term_count', 0)}/{summary.get('term_evaluated', 0)} "
          f"({summary.get('term_accuracy_pct', 0)}%)")
    print(f"  Điểm TT TB:   {summary.get('avg_term_score_pct', 0)}%")
    if summary.get("hit_rate_pct") is not None:
        print("\n  --- THANG ĐO TRUY XUẤT (RETRIEVAL METRICS) ---")
        print(f"  Hit Rate@{args.top_k}:            {summary.get('hit_rate_pct')}%")
        print(f"  Retrieval Recall@{args.top_k}:    {summary.get('retrieval_recall_pct')}%")
        print(f"  Retrieval Precision@{args.top_k}: {summary.get('retrieval_precision_pct')}%")
        print("  --- THANG ĐO TRÍCH DẪN (CITATION METRICS) ---")
        print(f"  Citation Precision:       {summary.get('citation_precision_pct')}%")
        print(f"  Citation Recall:          {summary.get('citation_recall_pct')}%")
        print(f"  Citation F1-Score:        {summary.get('citation_f1_pct')}%")
    if summary.get("per_sheet"):
        print("  Chi tiết theo nhóm:")
        for name, s in summary["per_sheet"].items():
            print(f"    {name[:40]}: {s['correct']}/{s['total']} ({s['acc']}%)")

    save_json(results, summary, json_path)
    save_xlsx(results, summary, xlsx_path)
    save_md(results, summary, md_path)
    print("\nHoàn tất đánh giá!")


# ─── Unit tests (pytest) ───────────────────────────────────────────────────────


def test_extract_answer_letter_bracket_not_confused_by_diem_c() -> None:
    """Bắt [D] ở dòng đáp án, không bắt 'c' từ 'điểm c' trong giải thích."""
    body = (
        "**Đáp án đúng: [D]**\n\n"
        "**Căn cứ:** điểm a, b, c khoản 1 Điều 33.\n"
        "**Giải thích:** phương án D gồm đủ A, B, C.\n"
    )
    assert extract_answer_letter(body) == "D"


def test_extract_answer_letter_bracket_a() -> None:
    assert extract_answer_letter("**Đáp án đúng: [A]**\n**Căn cứ pháp lý:** ...") == "A"


def test_extract_answer_letter_plain_colon_d() -> None:
    assert extract_answer_letter("Đáp án đúng: D\n") == "D"


def test_extract_answer_letter_dap_an_header_then_dung_la() -> None:
    """STT 68-style: tiêu đề 'Đáp án:' + chữ C trong phân tích, kết luận 'Đáp án đúng là: D'."""
    body = (
        "**Đáp án:** C có vẻ đúng nhưng...\n"
        "Phân tích điểm c khoản 3...\n"
        "**Đáp án đúng là: D**\n"
    )
    assert extract_answer_letter(body) == "D"


def test_extract_answer_letter_excel_ground_truth() -> None:
    assert extract_answer_letter("  C  ") == "C"
    assert extract_answer_letter("d") == "D"


def test_parse_mcq_options_four_lines() -> None:
    s = "A. Một dòng\nB. Hai\nC. Ba\nD. Bốn"
    m = parse_mcq_options(s)
    assert m["A"] == "Một dòng"
    assert m["B"] == "Hai"
    assert m["C"] == "Ba"
    assert m["D"] == "Bốn"


def test_parse_mcq_options_multiline_option() -> None:
    s = "A. Dòng 1\ntiếp A\nB. Chỉ B"
    m = parse_mcq_options(s)
    assert "tiếp A" in m["A"]
    assert m["B"] == "Chỉ B"


def test_score_term_citation_full_match() -> None:
    """Thuật ngữ xuất hiện đầy đủ trong answer và sources → 100%"""
    r = score_term_citation(
        term_label="khoản 1 Điều 2 Luật Nhà ở 2023",
        term_content="Điều 2. Giải thích từ ngữ...",
        chatbot_answer="Căn cứ khoản 1 Điều 2 Luật Nhà ở 2023 quy định...",
        sources=[{"content": "khoản 1 Điều 2 Luật Nhà ở 2023", "metadata": {}}],
    )
    assert r["score"] == 100.0
    assert "✓" in r["verdict"]


def test_score_term_citation_partial_in_answer_only() -> None:
    """Thuật ngữ trong answer nhưng không rõ trong sources → 80%"""
    r = score_term_citation(
        term_label="khoản 2 Điều 61",
        term_content="Điều 61. Điều kiện kinh doanh...",
        chatbot_answer="Theo khoản 2 Điều 61 Luật Kinh doanh BĐS...",
        sources=[{"content": "Không có gì liên quan", "metadata": {}}],
    )
    assert r["score"] == 80.0


def test_score_term_citation_no_term() -> None:
    """Không có thuật ngữ ground truth → None"""
    r = score_term_citation("", "Nội dung", "Câu trả lời", [])
    assert r["score"] is None
    assert "Không có thuật ngữ" in r["verdict"]


def test_score_term_citation_none_label() -> None:
    """term_label=None → None"""
    r = score_term_citation(None, None, "Câu trả lời", [])
    assert r["score"] is None


if __name__ == "__main__":
    asyncio.run(main())
