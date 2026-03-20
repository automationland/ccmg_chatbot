#!/usr/bin/env python3
"""Bulk upload pre-chunked law JSON files via API endpoint."""

import argparse
from pathlib import Path
from typing import Dict, Any, List

import httpx


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Upload all chunk JSON files from a folder to /data/ingest-chunks-file"
    )
    parser.add_argument(
        "--base-url",
        default="http://localhost:8000",
        help="API base URL (default: http://localhost:8000)",
    )
    parser.add_argument(
        "--chunks-dir",
        default="data/law_chunks",
        help="Directory containing *_chunks.json files",
    )
    parser.add_argument(
        "--collection-name",
        default="",
        help="Optional target collection name",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        help="Request timeout seconds (default: 300)",
    )
    return parser.parse_args()


def upload_one_file(
    client: httpx.Client,
    endpoint: str,
    file_path: Path,
    collection_name: str,
) -> Dict[str, Any]:
    form_data = {}
    if collection_name:
        form_data["collection_name"] = collection_name

    with file_path.open("rb") as fh:
        files = {"file": (file_path.name, fh, "application/json")}
        response = client.post(endpoint, data=form_data, files=files)
        response.raise_for_status()
        return response.json()


def main() -> int:
    args = parse_args()
    chunks_dir = Path(args.chunks_dir)

    if not chunks_dir.exists() or not chunks_dir.is_dir():
        print(f"[ERROR] Chunks directory not found: {chunks_dir}")
        return 1

    chunk_files: List[Path] = sorted(chunks_dir.glob("*.json"))
    if not chunk_files:
        print(f"[ERROR] No JSON files found in: {chunks_dir}")
        return 1

    endpoint = f"{args.base_url.rstrip('/')}/data/ingest-chunks-file"
    print(f"[INFO] Endpoint: {endpoint}")
    print(f"[INFO] Files to upload: {len(chunk_files)}")

    success = 0
    failed = 0

    with httpx.Client(timeout=args.timeout) as client:
        for idx, file_path in enumerate(chunk_files, start=1):
            try:
                result = upload_one_file(
                    client=client,
                    endpoint=endpoint,
                    file_path=file_path,
                    collection_name=args.collection_name,
                )
                success += 1
                print(
                    f"[{idx}/{len(chunk_files)}] OK  {file_path.name} -> "
                    f"law_id={result.get('law_id')} chunks={result.get('chunks_indexed')} "
                    f"collection={result.get('collection')}"
                )
            except Exception as exc:
                failed += 1
                print(f"[{idx}/{len(chunk_files)}] FAIL {file_path.name}: {exc}")

    print("-" * 80)
    print(f"[DONE] success={success} failed={failed}")
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
