"""Ingest all standardized QA CSV files into Qdrant via the API."""
import sys
from pathlib import Path
import requests

API_URL = "http://localhost:8000/data/ingest-qa-csv"
QA_DIR = Path(__file__).resolve().parent.parent / "data" / "qa_dataset" / "standardized"


def main():
    csv_files = sorted(QA_DIR.glob("*.csv"))
    if not csv_files:
        print(f"No CSV files found in {QA_DIR}")
        sys.exit(1)

    for fp in csv_files:
        print(f"Ingesting {fp.name}...")
        with open(fp, "rb") as f:
            resp = requests.post(API_URL, files={"file": (fp.name, f, "text/csv")})
        if resp.ok:
            data = resp.json()
            print(f"  OK — {data.get('rows_indexed', '?')} rows indexed into '{data.get('collection', '?')}'")
        else:
            print(f"  FAIL — {resp.status_code}: {resp.text}")


if __name__ == "__main__":
    main()
