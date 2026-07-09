"""Ingest all standardized QA CSV files into Qdrant via the API."""
import argparse
import sys
from pathlib import Path
import requests

API_URL = "http://localhost:8000/data/ingest-qa-csv"
RESET_URL = "http://localhost:8000/data/reset-qa-collection"
QA_DIR = Path(__file__).resolve().parent.parent / "data" / "qa_dataset" / "standardized"


def main():
    parser = argparse.ArgumentParser(description="Ingest QA CSVs into Qdrant")
    parser.add_argument("--recreate", action="store_true", help="Drop and recreate collection before ingesting")
    args = parser.parse_args()

    if args.recreate:
        print("Resetting QA collection...")
        resp = requests.delete(RESET_URL, timeout=60)
        if resp.ok:
            print(f"  OK — collection reset")
        else:
            print(f"  FAIL — {resp.status_code}: {resp.text}")
            sys.exit(1)

    csv_files = sorted(QA_DIR.glob("*.csv"))
    if not csv_files:
        print(f"No CSV files found in {QA_DIR}")
        sys.exit(1)

    for fp in csv_files:
        print(f"Ingesting {fp.name}...")
        with open(fp, "rb") as f:
            resp = None
            for attempt in range(3):
                resp = requests.post(API_URL, files={"file": (fp.name, f, "text/csv")}, timeout=300)
                if resp.ok:
                    break
                f.seek(0)
                print(f"  Retry {attempt + 1}/3 after {resp.status_code}...")
        if resp and resp.ok:
            data = resp.json()
            print(f"  OK — {data.get('rows_indexed', '?')} rows indexed into '{data.get('collection', '?')}'")
        elif resp:
            print(f"  FAIL — {resp.status_code}: {resp.text}")


if __name__ == "__main__":
    main()
