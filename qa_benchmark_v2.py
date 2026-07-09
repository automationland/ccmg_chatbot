#!/usr/bin/env python3
"""
QA Benchmark V2 — evaluate QA retrieval accuracy using QAQueryV2.

Reads all standardized CSVs, converts each row to QAQueryV2,
calls QdrantQAService.search(), compares predicted vs ground truth.

Usage:
    python scripts/qa_benchmark_v2.py [--limit N] [--output path/to/results.csv]
"""
import argparse
import csv
import re
import time
from pathlib import Path
from typing import Dict, List

from app.schemas.qa import QAQueryV2
from app.services.qdrant_qa_service import get_qa_service


def parse_options(options_text: str) -> Dict[str, str]:
    """Parse 'A. xxx | B. xxx | C. xxx | D. xxx' → {'A': 'xxx', 'B': 'xxx', ...}."""
    result = {}
    for part in re.split(r'\s*\|\s*', options_text):
        part = part.strip()
        if not part:
            continue
        m = re.match(r'^([A-DĐE])[\.\)]\s*(.*)', part)
        if m:
            result[m.group(1)] = m.group(2).strip()
    return result


def extract_letter(text: str) -> str:
    m = re.match(r'^([A-DĐE])', text.strip())
    return m.group(1) if m else ""


def main():
    parser = argparse.ArgumentParser(description="QA Benchmark V2")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--topic", type=str, default=None)
    parser.add_argument("--output", type=str, default="notebooks/results/qa_benchmark_v2.csv")
    args = parser.parse_args()

    qa_dir = Path("data") / "qa_dataset" / "standardized"
    csv_files = sorted(qa_dir.glob("*.csv"))
    if not csv_files:
        print(f"No CSV files found in {qa_dir}")
        return

    if args.topic:
        pattern = f"*{args.topic}*"
        csv_files = sorted(qa_dir.glob(pattern))
        if not csv_files:
            print(f"No CSV files matching topic '{args.topic}' found")
            return

    svc = get_qa_service()

    rows: List[dict] = []
    total = empty = errors = correct = 0
    times: List[float] = []

    for fp in csv_files:
        print(f"Processing {fp.name}...")
        with open(fp, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for raw in reader:
                question = raw.get("Question", "").strip()
                options_text = raw.get("Options", "").strip()
                ground_truth = raw.get("Correct Answer", "").strip()
                csv_id = raw.get("ID", "").strip()
                if not question or not options_text or not ground_truth:
                    continue

                options_dict = parse_options(options_text)
                gt_letter = extract_letter(ground_truth)
                if not options_dict or not gt_letter:
                    continue

                total += 1

                q = QAQueryV2(question=question, options=options_dict, top_k=1)

                t0 = time.perf_counter()
                try:
                    results = svc.search(q)
                except Exception as e:
                    errors += 1
                    rows.append(dict(
                        csv_id=csv_id, point_id="",
                        file=fp.name, question=question[:80],
                        ground_truth=ground_truth, gt_letter=gt_letter,
                        predicted="", pred_letter="", match=False,
                        time_ms=0, error=str(e),
                    ))
                    continue
                elapsed = (time.perf_counter() - t0) * 1000
                times.append(elapsed)

                if results:
                    r = results[0]
                    pred_letter = r.correct_letter
                    match = pred_letter == gt_letter
                    if match:
                        correct += 1
                else:
                    empty += 1
                    pred_letter = ""

                rows.append(dict(
                    csv_id=csv_id, point_id=r.id if results else "",
                    file=fp.name, question=question[:80],
                    ground_truth=ground_truth, gt_letter=gt_letter,
                    predicted=r.correct_answer if results else "",
                    pred_letter=pred_letter,
                    match=match if results else False,
                    time_ms=round(elapsed, 2),
                    error="",
                ))

                if args.limit and total >= args.limit:
                    break
            if args.limit and total >= args.limit:
                break

    answered = total - empty - errors
    accuracy = correct / answered * 100 if answered else 0.0
    recall = answered / total * 100 if total else 0.0
    mean_time = sum(times) / len(times) if times else 0.0

    print(f"\n{'='*60}")
    print(f"Total queries:     {total}")
    print(f"Answered:          {answered} ({recall:.1f}%)")
    print(f"  Correct:         {correct}")
    print(f"  Incorrect:       {answered - correct}")
    print(f"Empty results:     {empty}")
    print(f"Errors:            {errors}")
    print(f"Accuracy (of answered): {accuracy:.2f}%")
    print(f"Mean search time:  {mean_time:.2f} ms")

    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=rows[0].keys() if rows else [])
            w.writeheader()
            w.writerows(rows)
        print(f"Results saved to {out}")


if __name__ == "__main__":
    main()
