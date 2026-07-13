import csv

CSV_PATH = "notebooks/results/qa_benchmark_v2.csv"

with open(CSV_PATH, encoding="utf-8-sig") as f:
    reader = csv.DictReader(f)
    for row in reader:
        if row["match"].strip().lower() != "true":
            print(
                f"[WRONG] {row['file']} | match={row['match']} | "
                f"gt_letter={row['gt_letter']} pred_letter={row['pred_letter']}\n"
                f"  Question:     {row['question'][:120]}\n"
                f"  Ground:    {row['ground_truth'][:120]}\n"
                f"  Predicted: {row['predicted'][:120]}\n"
            )
        if row.get("error", "").strip():
            print(
                f"[ERROR] {row['file']} | {row['error']} | "
                f"Q: {row['question'][:100]}"
            )