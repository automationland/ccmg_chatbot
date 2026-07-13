"""
Structurize CSV files from data/qa_dataset/
- Reads all *_raw.csv files
- English column headers
- First column values = {filename_prefix}_{STT}  e.g. CD1_1, CD1_2, ...
- Merges duplicate Term / Term Content pairs into single columns
- Drops audio column
- Outputs *_structured.csv per file
"""

import csv
import re
import os
import glob

# Resolve path relative to this script's location
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
INPUT_DIR = os.path.join(PROJECT_DIR, "qa_dataset", "raw")
OUTPUT_DIR = os.path.join(PROJECT_DIR, "qa_dataset", "standardized")

# Vietnamese → English header mapping.
# "Thuật ngữ" and "Nội dung thuật ngữ" each appear twice in the raw header.
# First occurrence → Term_1 / Term Content_1; second → Term_2 / Term Content_2.
# We merge the two in data rows (use first; if second non-empty, append via separator).
COLUMN_MAPPING_VI_TO_EN = {
    "STT": "ID",
    "Câu Hỏi": "Question",
    "Đáp án": "Options",
    "Đáp án đúng": "Correct Answer",
    "Chuyên đề": "Topic",
    "Chốt đáp án ": "Explanation",
    "Chốt đáp án": "Explanation",
    "Thuật ngữ": "Term",                  # suffix _1, _2 added by translate_header
    "Nội dung thuật ngữ": "Term Content",  # suffix _1, _2 added by translate_header
    "Bảng tham chiếu": "Reference",
}

# Output columns: (header_label, source_key_1, source_key_2)
# source_key_2 is optional second term pair to merge.
OUTPUT_COLUMNS = [
    ("ID", "ID", None),
    ("Question", "Question", None),
    ("Options", "Options", None),
    ("Correct Answer", "Correct Answer", None),
    ("Topic", "Topic", None),
    ("Explanation", "Explanation", None),
    ("Term", "Term", None),
    ("Term Content", "Term Content", None),
    ("Reference", "Reference", None),
]


def extract_prefix(filename: str) -> str:
    """Extract prefix from filename like CD1_raw.csv -> CD1."""
    basename = os.path.splitext(os.path.basename(filename))[0]
    return re.sub(r"_raw$", "", basename)


# --------------------------
# In-memory CSV handling
#   Raw CSV: comma-delimited, UTF-8 BOM, multiline fields in double quotes
#   We use csv.reader which handles quoted multiline fields correctly.
# --------------------------

def read_as_csv_rows(filepath: str) -> list[list[str]]:
    """Read CSV with proper multiline quote handling."""
    with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        return list(reader)


def translate_header(raw_header: list[str]) -> list[str] | None:
    """Translate Vietnamese header row to English.
    Duplicate Vietnamese columns get _2, _3, ... suffixes so Term_1 vs Term_2 etc.
    """
    seen: dict[str, int] = {}
    result = []
    for cell in raw_header:
        cell_stripped = cell.strip()
        english_base = COLUMN_MAPPING_VI_TO_EN.get(cell_stripped)
        if english_base is None:
            print(f"  ⚠  Unrecognized column: [{cell_stripped}] — mapped as-is")
            result.append(cell_stripped)
            continue
        # Check if this English key has been assigned before
        count = seen.get(english_base, 0) + 1
        seen[english_base] = count
        if count == 1:
            result.append(english_base)
        else:
            # Append _2, _3 etc
            result.append(f"{english_base}_{count}")
    return result


def merge_cell(val1: str, val2: str, separator: str = " | ") -> str:
    """Merge two cell values; if both non-empty, join with separator.
    Treats '-', '...' as empty placeholders."""
    placeholders = {"-", "...", "…", ""}

    v1 = val1.strip().strip("\n")
    v2 = val2.strip().strip("\n")
    v1 = "" if v1 in placeholders else v1
    v2 = "" if v2 in placeholders else v2

    if not v1 and not v2:
        return ""
    if v1 and v2:
        return v1 + separator + v2
    return v1 if v1 else v2


def flatten_cell(value: str) -> str:
    """Replace embedded newlines with | separator so the record stays on one line."""
    return value.replace("\n", " | ") if "\n" in value else value


def process_file(filepath: str):
    print(f"\n{'='*60}")
    print(f"Processing: {filepath}")
    prefix = extract_prefix(filepath)
    print(f"  Prefix: {prefix}")

    rows = read_as_csv_rows(filepath)
    if not rows:
        print("  ✗ Empty file")
        return

    # --- Translate header ---
    en_header = translate_header(rows[0])
    print(f"  Header translated: {en_header}")

    # --- Build lookup: English key -> column index ---
    col_index = {key: idx for idx, key in enumerate(en_header)}

    # --- Build output column (index into source, or (src1_idx, src2_idx) for merge) ---
    # Missing source columns → empty string fallback
    column_plans = []  # list of (header_label, spec)
    for hdr_label, src1, src2 in OUTPUT_COLUMNS:
        has_src1 = src1 in col_index
        has_src2 = src2 and src2 in col_index

        if not has_src1:
            if not has_src2 and src2:
                print(f"  ⚠  column [{hdr_label}] missing both sources — using empty")
            elif not has_src1 and src1:
                print(f"  ⚠  column [{hdr_label}] source [{src1}] not found — using empty")
            column_plans.append((hdr_label, None))
        elif has_src2:
            column_plans.append((hdr_label, (col_index[src1], col_index[src2])))
        else:
            column_plans.append((hdr_label, col_index[src1]))

    # --- Process data rows ---
    output_rows = []
    # Header row
    output_rows.append([plan[0] for plan in column_plans])

    for row_idx, row in enumerate(rows[1:], start=2):
        if not row or not row[0].strip():
            continue  # skip truly empty rows
        # Skip rows with no question (just STT placeholder with empty fields)
        question_idx = col_index.get("Question")
        if question_idx is not None and (question_idx >= len(row) or not row[question_idx].strip()):
            continue

        new_row = []
        for plan in column_plans:
            spec = plan[1]
            if spec is None:
                new_row.append("")
            elif isinstance(spec, tuple):
                idx1, idx2 = spec
                v1 = row[idx1].strip() if idx1 < len(row) else ""
                v2 = row[idx2].strip() if idx2 < len(row) else ""
                new_row.append(flatten_cell(merge_cell(v1, v2)))
            else:
                idx = spec
                new_row.append(flatten_cell(row[idx].strip() if idx < len(row) else ""))

        # Overwrite ID column with {prefix}_{STT}
        stt_idx = col_index.get("ID")
        if stt_idx is not None and stt_idx < len(row):
            stt = row[stt_idx].strip()
            new_row[0] = f"{prefix}_{stt}"

        # Enrich Correct Answer: replace bare letter (e.g. "C") with
        # the full option text (e.g. "C. Tối thiểu 20%.")
        options_idx = next((i for i, plan in enumerate(column_plans) if plan[0] == "Options"), None)
        correct_idx = next((i for i, plan in enumerate(column_plans) if plan[0] == "Correct Answer"), None)
        if options_idx is not None and correct_idx is not None:
            opts = new_row[options_idx]
            ans = new_row[correct_idx]
            if opts and ans:
                for opt in opts.split(" | "):
                    opt = opt.strip()
                    if re.match(r'^' + re.escape(ans) + r'[\.\)]', opt):
                        new_row[correct_idx] = opt
                        break

        output_rows.append(new_row)

    # --- Write output ---
    out_name = f"{prefix}_structured.csv"
    out_path = os.path.join(OUTPUT_DIR, out_name)
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerows(output_rows)

    print(f"  ✓ Wrote {len(output_rows) - 1} rows → {out_path}")


def main():
    pattern = os.path.join(INPUT_DIR, "*_raw.csv")
    files = sorted(glob.glob(pattern))
    if not files:
        print(f"No *_raw.csv files found in {INPUT_DIR}/")
        return

    print(f"Found {len(files)} file(s)")
    for fp in files:
        process_file(fp)

    print(f"\n{'='*60}")
    print("Done.")


if __name__ == "__main__":
    main()
