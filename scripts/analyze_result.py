from pathlib import Path
import pandas as pd

# Get the project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Path to the result folder
RESULT_DIR = PROJECT_ROOT / "notebooks" / "results"

# Find the newest benchmark CSV
csv_files = sorted(
    RESULT_DIR.glob("qa_benchmark_*.csv"),
    key=lambda x: x.stat().st_mtime,
    reverse=True,
)

if not csv_files:
    raise FileNotFoundError("No benchmark CSV found.")

csv_path = csv_files[0]
print(f"Loading: {csv_path}")

df = pd.read_csv(csv_path)

# -------------------------
# Incorrect answers
# -------------------------
incorrect = df[df["match"] == False]

print(f"\nFound {len(incorrect)} incorrect answers.\n")

for _, row in incorrect.iterrows():
    print("=" * 80)
    print(f"Question      : {row['clean_question']}")
    print(f"Ground Truth  : {row['correct_answer']}")
    print(f"Prediction    : {row['pipeline_output']}")
    print(f"Score         : {row.get('qdrant_score', 'N/A')}")
    print()

# -------------------------
# Error cases
# -------------------------
errors = df[df["error"].fillna("").str.strip() != ""]

print(f"\nFound {len(errors)} error cases.\n")

for _, row in errors.iterrows():
    print("=" * 80)
    print(f"Question : {row['clean_question']}")
    print(f"Error    : {row['error']}")
    print()

# -------------------------
# Save reports
# -------------------------
incorrect.to_csv(RESULT_DIR / "incorrect_answers.csv", index=False)
errors.to_csv(RESULT_DIR / "error_answers.csv", index=False)

print("\nReports saved to:")
print(RESULT_DIR / "incorrect_answers.csv")
print(RESULT_DIR / "error_answers.csv")
