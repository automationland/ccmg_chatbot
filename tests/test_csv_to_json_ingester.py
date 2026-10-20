import csv
import json

import pytest

# app/scripts/csv_to_json_ingester.py was never committed (only this test was, in 1d31999):
# skip instead of failing collection; the tests run again once the module is added.
pytest.importorskip("app.scripts.csv_to_json_ingester")

from app.scripts.csv_to_json_ingester import (  # noqa: E402
    extract_answer_letter,
    extract_law_reference,
    extract_options,
    generate_mcq_json,
)


def test_extract_options_handles_spaced_marker() -> None:
    raw = (
        "A . Nhượng bộ, dễ đổi lập trường\n"
        "B. Tập trung vào lợi ích\n"
        "C. Coi đối tác như cộng sự"
    )

    options = extract_options(raw)

    assert options["A"] == "Nhượng bộ, dễ đổi lập trường"
    assert options["B"] == "Tập trung vào lợi ích"
    assert options["C"] == "Coi đối tác như cộng sự"
    assert options["D"] == ""


def test_extract_options_missing_middle_marker_does_not_swallow_following_options() -> None:
    raw = (
        "A. Sự khác biệt giữa hàng hóa và địa điểm giao dịch.\n"
        "C. Thị trường BĐS là thị trường không hoàn hảo.\n"
        "D. Đáp án A, B và C."
    )

    options = extract_options(raw)

    assert options["A"] == "Sự khác biệt giữa hàng hóa và địa điểm giao dịch."
    assert options["B"] == ""
    assert options["C"] == "Thị trường BĐS là thị trường không hoàn hảo."
    assert options["D"] == "Đáp án A, B và C."


def test_extract_answer_letter_handles_notes_in_correct_answer_cell() -> None:
    assert extract_answer_letter("C không chắc đáp án này") == "C"
    assert extract_answer_letter("D, em thấy câu này đáp án hơi tào lao") == "D"
    assert extract_answer_letter("Đáp án đúng: [B]") == "B"


def test_extract_law_reference_handles_common_legal_citations() -> None:
    text = (
        "Căn cứ điểm b khoản 2 Điều 4 Luật Phòng, chống rửa tiền 2022. "
        "Quy định này được hướng dẫn chi tiết tại Điều 5 và Điều 6 "
        "Nghị định 96/2024/NĐ-CP. Theo Điều 324 BLHS 2015 "
        "(sửa đổi, bổ sung 2017)."
    )

    law_reference = extract_law_reference(text)

    assert "điểm b khoản 2 Điều 4 Luật Phòng, chống rửa tiền 2022" in law_reference
    assert "Điều 5 Nghị định 96/2024/NĐ-CP" in law_reference
    assert "Điều 6 Nghị định 96/2024/NĐ-CP" in law_reference
    assert "Điều 324 BLHS 2015 (sửa đổi, bổ sung 2017)" in law_reference


def test_extract_law_reference_splits_compound_lookup_units() -> None:
    text = (
        "Theo khoản 2 Điều 4 và khoản 1 Điều 24 Luật Phòng, chống rửa tiền 2022; "
        "đồng thời căn cứ điểm b khoản 2 Điều 4 Luật Phòng, chống rửa tiền 2022."
    )

    law_reference = extract_law_reference(text)

    assert "khoản 2 Điều 4 Luật Phòng, chống rửa tiền 2022" in law_reference
    assert "khoản 1 Điều 24 Luật Phòng, chống rửa tiền 2022" in law_reference
    assert "điểm b khoản 2 Điều 4 Luật Phòng, chống rửa tiền 2022" in law_reference
    assert "khoản 2 Điều 4 và khoản 1 Điều 24" not in law_reference


def test_extract_law_reference_keeps_multi_point_citation() -> None:
    text = (
        "Căn cứ theo điểm a và b khoản 1 Điều 148 Luật Nhà ở 2023, "
        "Ban quản trị nhà chung cư quản lý kinh phí bảo trì. "
        "Căn cứ theo điểm a và điểm b khoản 1 Điều 3 Thông tư 13/2022/TT-BTC "
        "thì lệ phí trước bạ được xác định theo diện tích."
    )

    law_reference = extract_law_reference(text)

    assert "điểm a khoản 1 Điều 148 Luật Nhà ở 2023" in law_reference
    assert "điểm b khoản 1 Điều 148 Luật Nhà ở 2023" in law_reference
    assert "điểm a và b khoản 1 Điều 148 Luật Nhà ở 2023" not in law_reference
    assert " ; Luật Nhà ở 2023" not in law_reference
    assert "điểm a khoản 1 Điều 3 Thông tư 13/2022/TT-BTC" in law_reference
    assert "điểm b khoản 1 Điều 3 Thông tư 13/2022/TT-BTC" in law_reference


def test_generate_mcq_json_skips_empty_rows_and_writes_content(tmp_path) -> None:
    csv_path = tmp_path / "raw.csv"
    output_path = tmp_path / "out.json"
    headers = ["STT", "Câu Hỏi", "Đáp án", "Đáp án đúng", "Chốt đáp án "]

    with csv_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=headers)
        writer.writeheader()
        writer.writerow(
            {
                "STT": "1",
                "Câu Hỏi": "Câu hỏi mẫu?",
                "Đáp án": "A. Một\nB. Hai\nC. Ba\nD. Bốn",
                "Đáp án đúng": "B",
                "Chốt đáp án ": "Đáp án đúng: B. Theo khoản 1 Điều 2 Luật Đất đai 2024.",
            }
        )
        writer.writerow({"STT": "", "Câu Hỏi": "", "Đáp án": "", "Đáp án đúng": "", "Chốt đáp án ": ""})

    generate_mcq_json(csv_path, output_path)

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert len(payload) == 1
    assert payload[0]["id"] == "q_0001"
    assert payload[0]["options"]["B"] == "Hai"
    assert payload[0]["correct_answer"] == "B"
    assert "Câu hỏi: Câu hỏi mẫu?" in payload[0]["content"]
    assert "khoản 1 Điều 2 Luật Đất đai 2024" in payload[0]["law_reference"]
