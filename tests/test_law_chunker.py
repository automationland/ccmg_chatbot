"""
Tests for app/utils/law_chunker.py — structural chunking of Vietnamese law text.

Covers: Điều > Khoản > Điểm, article intro, chapter/section tracking,
point-letter ordering (a b c), edge cases.
"""

import pytest

from app.utils.law_chunker import (
    chunk_law_document,
    normalize_lines,
    is_intro_text_for_clauses,
    chapter_to_int,
    roman_to_int,
)


# ─── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def law_meta():
    return {
        "law_id": "LNO2023",
        "law_no": "27/2023/QH15",
        "law_title": "Luật Nhà ở 2023",
        "issued_date": "2023-11-27",
        "effective_date": "2024-01-01",
        "signer": "Nguyễn Văn A",
    }


def chunk(text: str, law_meta: dict, **kw):
    """Helper: chunk text and return (chunks, stats)."""
    return chunk_law_document(text, verbose=False, **kw, **law_meta)


# ─── roman_to_int ─────────────────────────────────────────────────────────────

class TestRomanToInt:
    def test_basic_roman(self):
        assert roman_to_int("I") == 1
        assert roman_to_int("V") == 5
        assert roman_to_int("X") == 10
        assert roman_to_int("L") == 50
        assert roman_to_int("C") == 100

    def test_compound_roman(self):
        assert roman_to_int("II") == 2
        assert roman_to_int("IV") == 4
        assert roman_to_int("VI") == 6
        assert roman_to_int("IX") == 9
        assert roman_to_int("XIV") == 14
        assert roman_to_int("XL") == 40
        assert roman_to_int("XC") == 90
        assert roman_to_int("XCIX") == 99

    def test_lowercase_roman(self):
        assert roman_to_int("xiv") == 14

    def test_invalid_returns_none(self):
        assert roman_to_int("") is None
        assert roman_to_int("Z") is None
        assert roman_to_int("ABCD") is None


class TestChapterToInt:
    def test_roman(self):
        assert chapter_to_int("I") == 1
        assert chapter_to_int("X") == 10

    def test_arabic(self):
        assert chapter_to_int("1") == 1
        assert chapter_to_int("20") == 20

    def test_invalid(self):
        assert chapter_to_int("") is None


# ─── normalize_lines ──────────────────────────────────────────────────────────

class TestNormalizeLines:
    def test_splits_lines(self):
        assert normalize_lines("line1\nline2") == ["line1", "line2"]

    def test_removes_nbreakers(self):
        assert normalize_lines("hello\u00A0world") == ["hello world"]

    def test_removes_bom(self):
        assert normalize_lines("\ufeffhello") == ["hello"]

    def test_strips_trailing_whitespace(self):
        assert normalize_lines("line   \n  ") == ["line", ""]


# ─── is_intro_text_for_clauses ────────────────────────────────────────────────

class TestIsIntroTextForClauses:
    def test_ends_with_colon(self):
        assert is_intro_text_for_clauses("Điều kiện như sau:") is True

    def test_contains_sau_day(self):
        assert is_intro_text_for_clauses("Quy định sau đây:") is True

    def test_contains_bao_gom(self):
        assert is_intro_text_for_clauses("Bao gồm các nội dung:") is True

    def test_plain_text_is_false(self):
        assert is_intro_text_for_clauses("Điều kiện cụ thể") is False

    def test_empty_is_false(self):
        assert is_intro_text_for_clauses("") is False
        assert is_intro_text_for_clauses(None) is False


# ─── ĐIỂM (point) chunking — Điều 179 pattern ────────────────────────────────

class TestPointChunking:
    """Điều 179: Khoản 1 có a) b) c) — mỗi điểm phải thành chunk riêng."""

    def test_single_clause_with_points_chunked_separately(self, law_meta):
        text = (
            "Chương X: GIAO DỊCH VỀ NHÀ Ở\n"
            "Điều 179. Góp vốn bằng nhà ở\n"
            "1. Điều kiện góp vốn bằng nhà ở được quy định như sau:\n"
            "a) Chủ sở hữu nhà ở có quyền góp vốn bằng nhà ở để tham gia hoạt động kinh doanh.\n"
            "b) Nhà ở đưa vào góp vốn phải là nhà ở có sẵn và đáp ứng điều kiện.\n"
        )
        chunks, stats = chunk(text, law_meta)

        ids = [c["id"] for c in chunks]
        assert "LNO2023-D179-K1-a" in ids, f"Missing point a — got: {ids}"
        assert "LNO2023-D179-K1-b" in ids, f"Missing point b — got: {ids}"

        pt_a = next(c for c in chunks if c["id"] == "LNO2023-D179-K1-a")
        pt_b = next(c for c in chunks if c["id"] == "LNO2023-D179-K1-b")

        assert "Chủ sở hữu" in pt_a["content"]
        assert "Nhà ở đưa vào" in pt_b["content"]
        assert stats["points"] >= 2

    def test_point_chunk_has_correct_metadata(self, law_meta):
        text = (
            "Điều 179. Góp vốn bằng nhà ở\n"
            "1. Điều kiện góp vốn bằng nhà ở được quy định như sau:\n"
            "a) Chủ sở hữu nhà ở có quyền góp vốn.\n"
            "b) Nhà ở phải là nhà ở có sẵn.\n"
        )
        chunks, stats = chunk(text, law_meta)

        pt_a = next((c for c in chunks if c["id"] == "LNO2023-D179-K1-a"), None)
        assert pt_a is not None, f"No point-a chunk. IDs: {[c['id'] for c in chunks]}"
        m = pt_a["metadata"]
        assert m["law_id"] == "LNO2023"
        assert m["article_no"] == 179
        assert m["clause_no"] == 1
        assert m["point_letter"] == "a"
        assert m["exact_citation"] == "Điều 179 khoản 1 điểm a."
        assert m["clause_intro"] == "Điều kiện góp vốn bằng nhà ở được quy định như sau:"

    def test_point_chunk_id_format(self, law_meta):
        text = (
            "Điều 1. Tên điều\n"
            "1. Tổ chức, cá nhân kinh doanh bất động sản phải đáp ứng các điều kiện sau đây:\n"
            "a) Thành lập doanh nghiệp theo quy định của pháp luật về doanh nghiệp.\n"
            "b) Công khai thông tin về doanh nghiệp và bất động sản đưa vào kinh doanh.\n"
            "c) Chỉ kinh doanh bất động sản đủ điều kiện theo quy định của Luật này.\n"
        )
        chunks, stats = chunk(text, law_meta)

        ids = [c["id"] for c in chunks]
        assert "LNO2023-D1-K1-a" in ids
        assert "LNO2023-D1-K1-b" in ids
        assert "LNO2023-D1-K1-c" in ids

    def test_multi_clause_with_points(self, law_meta):
        text = (
            "Điều 50. Hợp đồng\n"
            "1. Hợp đồng được quy định như sau:\n"
            "a) Hợp đồng phải lập thành văn bản.\n"
            "b) Hợp đồng phải có chữ ký các bên.\n"
            "2. Hợp đồng không có hiệu lực trong các trường hợp sau đây:\n"
            "a) Hợp đồng được giao kết khi bất động sản chưa đủ điều kiện đưa vào kinh doanh.\n"
            "b) Hợp đồng có nội dung vi phạm điều cấm của luật hoặc trái đạo đức xã hội.\n"
        )
        chunks, stats = chunk(text, law_meta)

        ids = [c["id"] for c in chunks]
        assert "LNO2023-D50-K1-a" in ids
        assert "LNO2023-D50-K1-b" in ids
        assert "LNO2023-D50-K2-a" in ids
        assert "LNO2023-D50-K2-b" in ids

        k1_a = next(c for c in chunks if c["id"] == "LNO2023-D50-K1-a")
        k2_a = next(c for c in chunks if c["id"] == "LNO2023-D50-K2-a")
        assert k1_a["metadata"]["clause_no"] == 1
        assert k2_a["metadata"]["clause_no"] == 2

    def test_points_with_dot_format(self, law_meta):
        """Điểm dùng 'a.' thay vì 'a)' — regex phải khớp cả hai."""
        text = (
            "Điều 1. Tên\n"
            "1. Khoản:\n"
            "a. Điểm a dùng dấu chấm không có ngoặc.\n"
            "b. Điểm b dùng dấu chấm không có ngoặc.\n"
            "c) Điểm c dùng ngoặc đơn, nội dung dài như văn bản thật.\n"
        )
        chunks, stats = chunk(text, law_meta)
        ids = [c["id"] for c in chunks]
        assert "LNO2023-D1-K1-a" in ids, f"Missing point a. — got: {ids}"
        assert "LNO2023-D1-K1-b" in ids, f"Missing point b. — got: {ids}"
        assert "LNO2023-D1-K1-c" in ids, f"Missing point c) — got: {ids}"


# ─── Điều INTRO (không có khoản) ─────────────────────────────────────────────

class TestArticleIntro:
    def test_article_without_clause_becomes_intro_chunk(self, law_meta):
        text = (
            "Điều 3. Giải thích từ ngữ\n"
            "Trong Luật này, các từ ngữ dưới đây được hiểu như sau:\n"
            "Nhà ở là công trình xây dựng với mục đích để ở.\n"
        )
        chunks, stats = chunk(text, law_meta)

        intro_ids = [c["id"] for c in chunks if c["id"] == "LNO2023-D3"]
        assert len(intro_ids) == 1, f"Expected intro chunk D3, got: {[c['id'] for c in chunks]}"
        assert stats["article_intro"] == 1

    def test_article_intro_has_no_clause_no(self, law_meta):
        text = (
            "Điều 3. Giải thích từ ngữ\n"
            "Trong Luật này, các từ ngữ dưới đây được hiểu như sau.\n"
        )
        chunks, _ = chunk(text, law_meta)

        intro = next((c for c in chunks if c["id"] == "LNO2023-D3"), None)
        assert intro is not None
        assert intro["metadata"]["clause_no"] is None
        assert intro["metadata"]["point_letter"] is None


# ─── Khoản không có điểm ─────────────────────────────────────────────────────

class TestClauseWithoutPoints:
    def test_clause_without_points(self, law_meta):
        text = (
            "Điều 10. Phạm vi điều chỉnh\n"
            "1. Luật này áp dụng cho việc giao dịch nhà ở giữa tổ chức, cá nhân trong nước.\n"
            "2. Luật này không áp dụng cho việc quản lý, sử dụng nhà ở công vụ của Nhà nước.\n"
        )
        chunks, stats = chunk(text, law_meta)

        ids = [c["id"] for c in chunks]
        assert "LNO2023-D10-K1" in ids
        assert "LNO2023-D10-K2" in ids
        assert stats["clauses"] >= 2


# ─── Chapter / Section tracking ───────────────────────────────────────────────

class TestChapterSectionTracking:
    def test_chapter_label_carried_into_chunks(self, law_meta):
        text = (
            "Chương I: QUY ĐỊNH CHUNG\n"
            "Điều 1. Phạm vi\n"
            "1. Luật này áp dụng cho việc giao dịch nhà ở trên lãnh thổ Việt Nam.\n"
        )
        chunks, stats = chunk(text, law_meta)

        k1 = next((c for c in chunks if "K1" in c["id"]), None)
        assert k1 is not None
        assert "Chương I" in k1["metadata"]["chapter"]

    def test_section_label_carried_into_chunks(self, law_meta):
        text = (
            "Mục 1 – QUY ĐỊNH VỀ NHÀ Ở\n"
            "Điều 5. Tên điều\n"
            "1. Luật này quy định chi tiết về nhà ở trên toàn quốc.\n"
        )
        chunks, stats = chunk(text, law_meta)

        k1 = next((c for c in chunks if "K1" in c["id"]), None)
        assert k1 is not None
        assert "Mục 1" in k1["metadata"]["section"]


# ─── edge cases ───────────────────────────────────────────────────────────────

class TestEdgeCases:
    def test_empty_text_returns_empty_chunks(self, law_meta):
        chunks, stats = chunk("", law_meta)
        assert chunks == []
        assert stats["total_chunks"] == 0

    def test_whitespace_only_returns_empty_chunks(self, law_meta):
        chunks, stats = chunk("   \n\n  ", law_meta)
        assert chunks == []

    def test_single_point_at_non_letter(self, law_meta):
        """Non-letter prefixed lines that match POINT_RE should not break parsing."""
        text = (
            "Điều 1. Tên\n"
            "1. Khoản:\n"
            "x) Một dòng không phải điểm chuẩn a) b) nhưng vẫn khớp regex.\n"
        )
        chunks, stats = chunk(text, law_meta)
        ids = [c["id"] for c in chunks]
        # 'x' khớp POINT_RE nhưng != 'a' nên nối vào clause body, không tạo điểm
        assert "LNO2023-D1-K1" in ids
        assert not any("K1-x" in i for i in ids)

    def test_article_intro_then_clause_intro(self, law_meta):
        """Article intro ending with ':' should not be flushed as intro chunk."""
        text = (
            "Điều 1. Tên điều\n"
            "Nội dung mở đầu thông thường của điều này.\n"
            "1. Điều kiện quy định như sau:\n"
            "a) Có năng lực hành vi dân sự đầy đủ theo quy định của Bộ luật Dân sự.\n"
        )
        chunks, stats = chunk(text, law_meta)
        ids = [c["id"] for c in chunks]
        # Article intro buf không kết thúc bằng ':' nên flush thành intro chunk
        assert "LNO2023-D1" in ids
        # Clause intro buf kết thúc bằng ':' nên đi kèm điểm
        pt_a = next((c for c in chunks if c["id"] == "LNO2023-D1-K1-a"), None)
        assert pt_a is not None
        assert "Điều kiện quy định như sau" in pt_a["metadata"]["clause_intro"]

    def test_multi_letter_point_id(self, law_meta):
        """Points from 'a' to 'c' generate correct ids."""
        text = (
            "Điều 1. Tên\n"
            "1. Khoản:\n"
            "a) Điểm a mô tả quy định cụ thể về nội dung điều khoản.\n"
            "b) Điểm b mô tả quy định chi tiết về hành vi vi phạm.\n"
            "c) Điểm c mô tả quy định về xử lý vi phạm hành chính.\n"
        )
        chunks, stats = chunk(text, law_meta)
        ids = [c["id"] for c in chunks]
        assert "LNO2023-D1-K1-a" in ids
        assert "LNO2023-D1-K1-b" in ids
        assert "LNO2023-D1-K1-c" in ids
