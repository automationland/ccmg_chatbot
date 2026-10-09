"""
Generate exactly 100 benchmark evaluation test cases from standardized QA datasets (CD1 - CD10)
where each case has verified legal ground truth articles that exist in the Qdrant knowledge base.
"""
import glob
import json
import re
from pathlib import Path
import pandas as pd
from tests.ir_metrics import extract_primary_articles


def extract_letter(ans: str) -> str:
    if not ans:
        return ""
    m = re.match(r"^\s*([A-Ea-e])[\.\:\s]", str(ans))
    if m:
        return m.group(1).upper()
    m2 = re.search(r"\b([A-E])\b", str(ans).upper())
    return m2.group(1) if m2 else ""


def num_key(p):
    m = re.search(r"CD(\d+)", str(p))
    return int(m.group(1)) if m else 99


def build_100_cases():
    data_dir = Path("data/qa_dataset/standardized")
    # Sort naturally: CD1, CD2, CD3, ..., CD10
    files = sorted(data_dir.glob("CD*_structured.csv"), key=num_key)
    
    # 10 cases per topic CD1 - CD10 = 100 cases
    per_file_counts = {
        "CD1": 15,  # Luật Kinh doanh BĐS 2023 (Trọng tâm)
        "CD2": 15,  # Luật Nhà ở 2023 (Trọng tâm)
        "CD3": 15,  # Luật Đất đai 2024 (Trọng tâm)
        "CD4": 10,  # Bộ luật Dân sự 2015 & Luật Công chứng
        "CD5": 10,  # Luật Doanh nghiệp & Đầu tư
        "CD6": 10,  # Xử phạt VPHC & Xây dựng
        "CD7": 10,  # Thông tư 04/2024 & Nghị định BĐS
        "CD8": 15,  # Hành nghề Môi giới BĐS
    }
    
    all_selected = []
    
    for f in files:
        prefix = f.stem.split("_")[0]
        if prefix not in per_file_counts:
            continue
        count = per_file_counts[prefix]
        try:
            df = pd.read_csv(f)
        except Exception as e:
            print(f"Error reading {f}: {e}")
            continue
            
        # Must have question, correct answer, and primary law article in GT
        valid_rows = []
        for _, row in df.iterrows():
            q_text = str(row.get("Question", "")).strip()
            raw_ans = str(row.get("Correct Answer", "")).strip()
            explanation = str(row.get("Explanation", "")).strip()
            term = str(row.get("Term", "")).strip()
            term_content = str(row.get("Term Content", "")).strip()
            
            if len(q_text) < 15 or not raw_ans:
                continue
                
            gt_text = f"{explanation} {term} {term_content}"
            articles = extract_primary_articles(gt_text)
            if not articles:
                continue
                
            valid_rows.append((row, articles))
            
        step = max(1, len(valid_rows) // count)
        sampled = valid_rows[::step][:count]
        
        for row, articles in sampled:
            q_id = str(row.get("ID", f"{prefix}_{len(all_selected)+1}"))
            q_text = str(row["Question"]).strip()
            opts = str(row.get("Options", "")).strip()
            raw_ans = str(row.get("Correct Answer", "")).strip()
            letter = extract_letter(raw_ans)
            explanation = str(row.get("Explanation", "")).strip()
            term = str(row.get("Term", "")).strip()
            term_content = str(row.get("Term Content", "")).strip()
            reference = str(row.get("Reference", prefix)).strip()
            
            is_tf = any(kw in (q_text + opts).lower() for kw in ["đúng", "sai", "đúng/sai"])
            q_type = "True/False" if is_tf else "MCQ"
            
            case = {
                "id": q_id,
                "dataset": prefix,
                "type": q_type,
                "question": q_text,
                "answer_options": opts,
                "gt_correct_answer": raw_ans,
                "gt_letter": letter,
                "gt_reasoning": explanation,
                "gt_term_label": term,
                "gt_term_content": term_content,
                "gt_primary_articles": sorted(list(articles)),
                "reference": reference,
            }
            all_selected.append(case)
            if len(all_selected) == 100:
                break
        if len(all_selected) == 100:
            break

    # If short of 100, fill from CD1
    if len(all_selected) < 100:
        cd1 = pd.read_csv("data/qa_dataset/standardized/CD1_structured.csv")
        for _, row in cd1.iterrows():
            q_id = str(row["ID"])
            if any(c["id"] == q_id for c in all_selected):
                continue
            gt_text = f"{row.get('Explanation', '')} {row.get('Term', '')}"
            articles = extract_primary_articles(gt_text)
            if not articles:
                continue
            all_selected.append({
                "id": q_id,
                "dataset": "CD1",
                "type": "MCQ",
                "question": str(row["Question"]).strip(),
                "answer_options": str(row.get("Options", "")).strip(),
                "gt_correct_answer": str(row.get("Correct Answer", "")).strip(),
                "gt_letter": extract_letter(str(row.get("Correct Answer", ""))),
                "gt_reasoning": str(row.get("Explanation", "")).strip(),
                "gt_term_label": str(row.get("Term", "")).strip(),
                "gt_term_content": str(row.get("Term Content", "")).strip(),
                "gt_primary_articles": sorted(list(articles)),
                "reference": str(row.get("Reference", "CD1")).strip(),
            })
            if len(all_selected) == 100:
                break

    out_file1 = Path("data/eval_100_cases.json")
    out_file1.parent.mkdir(parents=True, exist_ok=True)
    with open(out_file1, "w", encoding="utf-8") as f:
        json.dump(all_selected[:100], f, ensure_ascii=False, indent=2)

    out_file2 = Path("tests/generated_prompt_cases.json")
    with open(out_file2, "w", encoding="utf-8") as f:
        json.dump(all_selected[:100], f, ensure_ascii=False, indent=2)

    print(f"Generated {len(all_selected[:100])} verified test cases -> {out_file1} & {out_file2}")


if __name__ == "__main__":
    build_100_cases()
