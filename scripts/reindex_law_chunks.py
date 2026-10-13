"""
Re-index data/law_chunks/*.json into a NEW Qdrant collection (dense + BM25 + ColBERT).

Why: the `ccmg` collection's dense vectors were produced by a different model than the one
used to embed queries (cosine ≈ 0), several laws are missing and LDT is indexed twice.

- Dense: Gemini `gemini-embedding-001`, task_type=RETRIEVAL_DOCUMENT, 768-dim (same model as queries)
- Sparse: Qdrant/bm25 (IDF modifier) — Dense/BM25/ColBERT text is prefixed with the law title
- ColBERT: colbert-ir/colbertv2.0 multivector (MAX_SIM, no HNSW)
- Point id: uuid5(LAW_CHUNK_NAMESPACE, chunk_id); duplicated chunk ids get a "#n" suffix
- Resumable: points already present in the target collection are skipped

Usage:
  python scripts/reindex_law_chunks.py --collection ccmg_v2            # create if missing, then fill
  python scripts/reindex_law_chunks.py --collection ccmg_v2 --verify   # only print per-law counts
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from qdrant_client import QdrantClient, models  # noqa: E402

import app.agents.helpers.models  # noqa: E402,F401 — sets HF/FASTEMBED cache env vars like the app
from app.config.settings import get_settings  # noqa: E402
from app.utils.embed_text import law_chunk_embed_text  # noqa: E402

DENSE, SPARSE, COLBERT = "dense", "bm25", "colbertv2.0"
UPSERT_BATCH = 8
INTEGER_FIELDS = {"chapter_number", "article_no", "clause_no"}
KEYWORD_FIELDS = {"exact_citation", "law_id", "law_title", "signer", "point_letter", "section",
                  "law_no", "chunk_id", "article_title", "chapter"}


def load_chunks(chunks_dir: str) -> list[dict]:
    seen: Counter = Counter()
    out = []
    for path in sorted(glob.glob(f"{chunks_dir}/*_chunks.json")):
        for chunk in json.load(open(path, encoding="utf-8")):
            base_id = chunk["id"]
            seen[base_id] += 1
            chunk_id = base_id if seen[base_id] == 1 else f"{base_id}#{seen[base_id]}"
            meta = dict(chunk.get("metadata") or {})
            out.append({"chunk_id": chunk_id, "content": chunk["content"], "metadata": meta})
    return out


def embed_text(chunk: dict) -> str:
    return law_chunk_embed_text(chunk["content"], chunk["metadata"].get("law_title"))


def ensure_collection(client: QdrantClient, name: str) -> None:
    if client.collection_exists(name):
        print(f"collection '{name}' exists → resume")
        return
    client.create_collection(
        name,
        vectors_config={
            DENSE: models.VectorParams(size=768, distance=models.Distance.COSINE),
            COLBERT: models.VectorParams(
                size=128, distance=models.Distance.COSINE,
                multivector_config=models.MultiVectorConfig(comparator=models.MultiVectorComparator.MAX_SIM),
                hnsw_config=models.HnswConfigDiff(m=0),
            ),
        },
        sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
    )
    for field in INTEGER_FIELDS:
        client.create_payload_index(name, field, models.PayloadSchemaType.INTEGER)
    for field in KEYWORD_FIELDS:
        client.create_payload_index(name, field, models.PayloadSchemaType.KEYWORD)
    print(f"collection '{name}' created")


def embed_dense(embedder, texts: list[str]) -> list[list[float]]:
    """Gemini batch with long backoff for rate limits (GeminiEmbedder retries only 3× / 1.5s)."""
    for attempt in range(8):
        try:
            return embedder.encode(texts, task_type="RETRIEVAL_DOCUMENT")
        except Exception as exc:
            wait = min(15 * (attempt + 1), 90)
            print(f"  dense batch failed ({exc.__class__.__name__}: {str(exc)[:120]}) → retry in {wait}s", flush=True)
            time.sleep(wait)
    raise RuntimeError("Gemini embedding failed after retries")


def verify(client: QdrantClient, name: str, chunks: list[dict]) -> bool:
    expected = Counter(c["metadata"].get("law_id") for c in chunks)
    ok = True
    print(f"\n{'law_id':<28}{'json':>6}{'qdrant':>8}")
    for law_id, n in sorted(expected.items()):
        got = client.count(name, count_filter=models.Filter(must=[
            models.FieldCondition(key="law_id", match=models.MatchValue(value=law_id))]), exact=True).count
        ok &= got == n
        print(f"{law_id:<28}{n:>6}{got:>8}{'' if got == n else '  <<< MISMATCH'}")
    total = client.count(name, exact=True).count
    print(f"{'TOTAL':<28}{len(chunks):>6}{total:>8}")
    return ok and total == len(chunks)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--collection", required=True)
    ap.add_argument("--chunks-dir", default="data/law_chunks")
    ap.add_argument("--batch", type=int, default=40)
    ap.add_argument("--verify", action="store_true", help="only compare per-law counts")
    args = ap.parse_args()

    settings = get_settings()
    if args.collection == settings.QDRANT_COLLECTION:
        sys.exit(f"Refusing to write into the active collection '{args.collection}'. Use a new name.")

    client = QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key, timeout=120)
    chunks = load_chunks(args.chunks_dir)
    print(f"{len(chunks)} chunks from {args.chunks_dir}")

    if args.verify:
        sys.exit(0 if verify(client, args.collection, chunks) else 1)

    ensure_collection(client, args.collection)

    from fastembed import LateInteractionTextEmbedding, SparseTextEmbedding
    from app.services.gemini_embedder import GeminiEmbedder
    dense_model = GeminiEmbedder()
    sparse_model = SparseTextEmbedding(model_name=settings.sparse_model)
    colbert_model = LateInteractionTextEmbedding(model_name=settings.colbert_model)

    namespace = uuid.UUID(settings.LAW_CHUNK_NAMESPACE)
    # Length-sorted batches: ColBERT pads each batch to its longest text (up to 512 tokens) → ~3× faster
    todo_chunks = sorted(chunks, key=lambda c: len(embed_text(c)))
    t0, done, skipped = time.time(), 0, 0
    phase: Counter = Counter()
    for start in range(0, len(todo_chunks), args.batch):
        batch = todo_chunks[start:start + args.batch]
        ids = [str(uuid.uuid5(namespace, c["chunk_id"])) for c in batch]
        tp = time.time()
        existing = {str(p.id) for p in client.retrieve(args.collection, ids=ids, with_payload=False)}
        todo = [(pid, c) for pid, c in zip(ids, batch) if pid not in existing]
        skipped += len(batch) - len(todo)
        if not todo:
            continue

        texts = [embed_text(c) for _, c in todo]
        phase["check"] += time.time() - tp; tp = time.time()
        dense = embed_dense(dense_model, texts)
        phase["dense"] += time.time() - tp; tp = time.time()
        sparse = list(sparse_model.embed(texts))
        phase["bm25"] += time.time() - tp; tp = time.time()
        colbert = list(colbert_model.embed(texts, batch_size=16))
        phase["colbert"] += time.time() - tp; tp = time.time()

        points = [
            models.PointStruct(
                id=pid,
                vector={
                    DENSE: list(d),
                    SPARSE: models.SparseVector(indices=s.indices.tolist(), values=s.values.tolist()),
                    COLBERT: cb.tolist(),
                },
                payload={"content": c["content"], "chunk_id": c["chunk_id"], **c["metadata"]},
            )
            for (pid, c), d, s, cb in zip(todo, dense, sparse, colbert)
        ]
        # Small upsert requests: long chunks carry up to 512×128 ColBERT floats each (Qdrant body limit 32MB)
        for sub in range(0, len(points), UPSERT_BATCH):
            for attempt in range(5):
                try:
                    client.upsert(args.collection, points=points[sub:sub + UPSERT_BATCH], wait=True)
                    break
                except Exception as exc:
                    if attempt == 4:
                        raise
                    print(f"  upsert failed ({exc.__class__.__name__}) → retry in {10 * (attempt + 1)}s", flush=True)
                    time.sleep(10 * (attempt + 1))
        phase["upsert"] += time.time() - tp
        done += len(points)
        elapsed = time.time() - t0
        rate = done / elapsed if elapsed else 0
        remaining = len(chunks) - start - len(batch)
        print(f"[{start + len(batch):>5}/{len(chunks)}] upserted={done} skipped={skipped} "
              f"| {rate:.1f} chunks/s | eta {remaining / rate / 60 if rate else 0:.1f} min "
              f"| " + " ".join(f"{k}={v:.0f}s" for k, v in phase.items()), flush=True)

    print(f"\nupserted {done}, skipped {skipped}, {time.time() - t0:.0f}s")
    sys.exit(0 if verify(client, args.collection, chunks) else 1)


if __name__ == "__main__":
    main()
