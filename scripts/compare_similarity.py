#!/usr/bin/env python3
"""
Interactive embedding similarity comparison — dense, sparse, or hybrid (RRF-fused).

Choose embedding model(s), type your texts, then see pairwise similarity
scores and — in hybrid mode — RRF (Reciprocal Rank Fusion) results.

RRF replicates the project's Qdrant hybrid pipeline:
  score = 1/(k + rank_dense) + 1/(k + rank_sparse)
where k = 60 (the Qdrant default for Fusion.RRF).

Usage:
    python scripts/compare_similarity.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

try:
    import numpy as np
except ImportError:
    print("Missing dependency: numpy")
    print("Run: pip install numpy")
    sys.exit(1)


# ═══════════════════════════════════════════════════════════════════════════════
# Dense models (sentence-transformers)
# ═══════════════════════════════════════════════════════════════════════════════

DENSE_MODELS = {
    "1": ("BAAI/bge-m3", "Best multilingual (768-dim)"),
    "2": ("BAAI/bge-small-en-v1.5", "Small English-only (384-dim, fast)"),
    "3": ("sentence-transformers/all-MiniLM-L6-v2", "Lightweight (384-dim)"),
    "4": ("BAAI/bge-large-en-v1.5", "Large English-only (1024-dim)"),
    "5": ("keepcosmos/bge-small-vi", "Vietnamese-focused (384-dim)"),
    "6": ("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
          "Multilingual (384-dim)"),
}

DENSE_DEFAULT_KEY = "1"


# ═══════════════════════════════════════════════════════════════════════════════
# Sparse models (fastembed)
# ═══════════════════════════════════════════════════════════════════════════════

SPARSE_MODELS = {
    "1": ("Qdrant/bm25", "BM25 token-based (default, matches project)"),
    "2": ("Qdrant/bm42", "BM25 + learned term weighting"),
}

SPARSE_DEFAULT_KEY = "1"


# ═══════════════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════════════

RRF_K = 60  # matches Qdrant's Fusion.RRF default

# Matrix column width — keeps output compact regardless of text length
MATRIX_COL_W = 10


def fmt(v: float) -> str:
    pct = v * 100
    tag = (
        "near-identical" if pct >= 99.5 else
        "very similar" if pct >= 90 else
        "similar" if pct >= 70 else
        "moderate" if pct >= 50 else
        "weak" if pct >= 30 else
        "distant"
    )
    return f"{pct:6.2f}%  ({tag})"


def trunc(s: str, w: int = 60) -> str:
    return s if len(s) <= w else s[: w - 3] + "..."

def text_label(idx: int, text: str, w: int = 48) -> str:
    """Normalised label for display tables."""
    return f"#{idx + 1}: {trunc(text, w)}"


# ═══════════════════════════════════════════════════════════════════════════════
# Dense embedding
# ═══════════════════════════════════════════════════════════════════════════════

def load_dense_model(model_name: str, device: str = "cpu"):
    from sentence_transformers import SentenceTransformer
    print(f"    Loading dense '{model_name}'... ", end="", flush=True)
    t0 = time.perf_counter()
    model = SentenceTransformer(model_name, device=device)
    dim = model.get_sentence_embedding_dimension()
    print(f"done ({time.perf_counter() - t0:.1f}s, dim={dim})")
    return model


def encode_dense(model, texts: list[str]) -> np.ndarray:
    return model.encode(texts, normalize_embeddings=True, show_progress_bar=False)


def cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b))


# ═══════════════════════════════════════════════════════════════════════════════
# Sparse embedding (fastembed)
# ═══════════════════════════════════════════════════════════════════════════════

def load_sparse_model(model_name: str):
    try:
        from fastembed import SparseTextEmbedding
    except ImportError:
        print("\n  fastembed not installed. Run: pip install fastembed")
        sys.exit(1)

    print(f"    Loading sparse '{model_name}'... ", end="", flush=True)
    t0 = time.perf_counter()
    model = SparseTextEmbedding(model_name=model_name)
    print(f"done ({time.perf_counter() - t0:.1f}s)")
    return model


def encode_sparse(model, texts: list[str]) -> list[dict]:
    results = []
    for vec in model.embed(texts):
        results.append({
            "indices": vec.indices.tolist(),
            "values": vec.values.tolist(),
        })
    return results


def _l2_norm(vec: dict) -> float:
    return float(np.sqrt(sum(v * v for v in vec["values"])))


def sparse_cosine_sim(a: dict, b: dict) -> float:
    """Cosine similarity (0–1) between two sparse vectors via L2-normalised dot product."""
    norm_a = _l2_norm(a)
    norm_b = _l2_norm(b)
    if norm_a == 0 or norm_b == 0:
        return 0.0

    b_map = dict(zip(b["indices"], b["values"]))
    dot = 0.0
    for idx, val in zip(a["indices"], a["values"]):
        if idx in b_map:
            dot += val * b_map[idx]
    return float(dot / (norm_a * norm_b))


# ═══════════════════════════════════════════════════════════════════════════════
# RRF
# ═══════════════════════════════════════════════════════════════════════════════

def compute_rrf(
    dense_scores: np.ndarray,
    sparse_scores: np.ndarray,
    k: float = RRF_K,
) -> np.ndarray:
    """
    Reciprocal Rank Fusion over the N×N pairwise matrices.

    For each pair (i,j), get its rank by dense score (descending, across all pairs),
    its rank by sparse score, then:
        RRF_raw = 1/(k + rank_dense) + 1/(k + rank_sparse)

    Returns min-max normalised to [0, 1] so values are comparable with cosine scores.
    """
    n = dense_scores.shape[0]
    pairs = [(i, j) for i in range(n) for j in range(n) if i != j]

    # Dense ranks (descending: highest score = rank 1)
    dense_order = sorted(pairs, key=lambda p: dense_scores[p[0]][p[1]], reverse=True)
    dense_rank = {pair: idx + 1 for idx, pair in enumerate(dense_order)}

    # Sparse ranks (descending)
    sparse_order = sorted(pairs, key=lambda p: sparse_scores[p[0]][p[1]], reverse=True)
    sparse_rank = {pair: idx + 1 for idx, pair in enumerate(sparse_order)}

    rrf = np.zeros((n, n))
    for i, j in pairs:
        dr = dense_rank[(i, j)]
        sr = sparse_rank[(i, j)]
        rrf[i][j] = 1.0 / (k + dr) + 1.0 / (k + sr)

    # Min-max normalise to [0, 1] for readability alongside cosine scores
    vals = rrf[pairs] if pairs else []
    if vals.size and vals.max() > vals.min():
        lo, hi = vals.min(), vals.max()
        for i, j in pairs:
            rrf[i][j] = (rrf[i][j] - lo) / (hi - lo)

    return rrf


# ═══════════════════════════════════════════════════════════════════════════════
# Mode picker
# ═══════════════════════════════════════════════════════════════════════════════

def choose_mode() -> str:
    print()
    print("=" * 60)
    print("  Comparison mode")
    print("=" * 60)
    print("  [1] Dense only   (sentence-transformer, cosine similarity)")
    print("  [2] Sparse only  (fastembed BM25, dot-product similarity)")
    print("  [3] Hybrid + RRF (both fused via Reciprocal Rank Fusion)")
    while True:
        choice = input("\n  Select [1-3], default=1: ").strip() or "1"
        if choice in ("1", "2", "3"):
            return {"1": "dense", "2": "sparse", "3": "hybrid"}[choice]
        print("  Invalid choice.")


def choose_dense_model() -> str:
    print()
    print("  ── Dense model ──")
    for key, (mid, desc) in DENSE_MODELS.items():
        mark = "  ← default" if key == DENSE_DEFAULT_KEY else ""
        print(f"    [{key}] {mid}")
        print(f"          {desc}{mark}")
    print("    [c] Custom HuggingFace model")
    while True:
        choice = input("    Select [1-6] or 'c': ").strip().lower() or DENSE_DEFAULT_KEY
        if choice == "c":
            m = input("    Enter HuggingFace model name: ").strip()
            if m:
                return m
        elif choice in DENSE_MODELS:
            return DENSE_MODELS[choice][0]
        print("    Invalid choice.")


def choose_sparse_model() -> str:
    print()
    print("  ── Sparse model (fastembed) ──")
    for key, (mid, desc) in SPARSE_MODELS.items():
        mark = "  ← default" if key == SPARSE_DEFAULT_KEY else ""
        print(f"    [{key}] {mid}")
        print(f"          {desc}{mark}")
    while True:
        choice = input("    Select [1-2], default=1: ").strip() or SPARSE_DEFAULT_KEY
        if choice in SPARSE_MODELS:
            return SPARSE_MODELS[choice][0]
        print("    Invalid choice.")


# ═══════════════════════════════════════════════════════════════════════════════
# Text input
# ═══════════════════════════════════════════════════════════════════════════════

def input_texts() -> list[str]:
    print()
    print("=" * 60)
    print("  Enter texts (one per line). Empty line = finish.")
    print("=" * 60)
    texts: list[str] = []
    while True:
        line = input(f"  Text #{len(texts) + 1}: ").strip()
        if not line:
            if texts:
                break
            print("  Enter at least one text.")
            continue
        texts.append(line)

    if len(texts) < 2:
        print("\n  Need at least 2 texts.")
        sys.exit(0)
    return texts


# ═══════════════════════════════════════════════════════════════════════════════
# Output
# ═══════════════════════════════════════════════════════════════════════════════

def print_matrix(label: str, scores: np.ndarray, n: int):
    """Compact fixed-width matrix — labels are just #1 #2 …."""
    cw = MATRIX_COL_W
    print(f"\n  [{label}]")
    print(f"  {'':>4}  " + "".join(f"{f'#{i+1}':>{cw}}" for i in range(n)))
    print(f"  {'':>4}  " + "".join(f"{'-' * cw}" for _ in range(n)))
    for i in range(n):
        row = f"  #{i + 1:<2}" + "".join(
            f"{scores[i][j]:>{cw - 1}.4f} " if j != i else f"{'—':>{cw}}"
            for j in range(n)
        )
        print(row)


def print_texts(texts: list[str]):
    """Print indexed text listing once."""
    n = len(texts)
    print(f"\n  {n} texts:")
    for i, t in enumerate(texts):
        print(f"    #{i + 1}: {trunc(t)}")


def print_ranking_table(
    title: str,
    pairs: list[tuple[int, int]],
    dense_scores: np.ndarray,
    sparse_scores: np.ndarray,
    rrf_scores: np.ndarray,
    texts: list[str],
    col_widths: tuple[int, int],
):
    """Compact ranking table: 1 row per pair, snippets in right margin."""
    cw_src, cw_tgt = col_widths
    print(f"\n  ── {title} ──")
    hdr = f"  {'Rank':>5}  {'Dense':>7}  {'Sparse':>7}  {'RRF':>7}  "
    print(f"{hdr}Text")
    print(f"  {'─' * 5}  {'─' * 7}  {'─' * 7}  {'─' * 7}  ─────")
    for rank, (i, j) in enumerate(pairs, start=1):
        ds = dense_scores[i][j]
        ss = sparse_scores[i][j]
        rs = rrf_scores[i][j]
        print(f"  {rank:>5}  {ds:>7.4f}  {ss:>7.4f}  {rs:>7.4f}  "
              f"{trunc(texts[i], cw_src)}")
        print(f"  {'':>5}  {'':>7}  {'':>7}  {'':>7}  vs {trunc(texts[j], cw_tgt)}")


def print_hybrid_rrf_results(
    dense_scores: np.ndarray,
    sparse_scores: np.ndarray,
    rrf_scores: np.ndarray,
    texts: list[str],
):
    """Print compact matrices + ranking + divergence."""
    n = len(texts)
    pairs_all = [(i, j) for i in range(n) for j in range(n) if i != j]

    # Build rank-index once
    dense_order = sorted(pairs_all, key=lambda p: dense_scores[p[0]][p[1]], reverse=True)
    dense_rank = {p: r + 1 for r, p in enumerate(dense_order)}
    sparse_order = sorted(pairs_all, key=lambda p: sparse_scores[p[0]][p[1]], reverse=True)
    sparse_rank = {p: r + 1 for r, p in enumerate(sparse_order)}

    print_texts(texts)

    print_matrix("DENSE (cosine)", dense_scores, n)
    print_matrix("SPARSE (dot-product)", sparse_scores, n)
    print_matrix(f"RRF k={RRF_K}", rrf_scores, n)

    # RRF ranking
    ranked = sorted(pairs_all, key=lambda p: rrf_scores[p[0]][p[1]], reverse=True)
    print_ranking_table("RRF ranking (sorted by fused score)", ranked,
                        dense_scores, sparse_scores, rrf_scores, texts, (36, 44))

    # Divergence
    gaps = sorted(
        ((abs(dense_rank[p] - sparse_rank[p]), dense_rank[p], sparse_rank[p], p[0], p[1])
         for p in pairs_all),
        reverse=True,
    )
    print(f"\n  ── Biggest rank gaps (dense vs sparse disagree) ──")
    print(f"  {'Gap':>5}  {'D-rank':>7}  {'S-rank':>7}  Texts")
    print(f"  {'─' * 5}  {'─' * 7}  {'─' * 7}  ─────")
    for gap, dr, sr, i, j in gaps[:min(5, len(gaps))]:
        print(f"  {gap:>5}  {dr:>7}  {sr:>7}  {text_label(i, texts[i], 30)}")
        print(f"  {'':>5}  {'':>7}  {'':>7}  vs {text_label(j, texts[j], 48)}")


def print_details(
    label: str,
    scores: np.ndarray,
    texts: list[str],
    is_sparse: bool = False,
):
    """Compact per-pair detail rows."""
    n = len(texts)
    sim_type = "dot-product" if is_sparse else "cosine"
    print(f"\n  ── {label} details ──")
    for i in range(n):
        for j in range(n):
            if i >= j:
                continue
            s = scores[i][j]
            print(f"  {text_label(i, texts[i]):>52} — {text_label(j, texts[j])}")
            print(f"  {'':>52}   {s:.6f}  ({sim_type})  {fmt(s)}")


def print_summary(label: str, scores: np.ndarray, n: int, model_name: str, dim: int | str):
    pairs = [scores[i][j] for i in range(n) for j in range(i + 1, n)]
    print()
    print(f"  ── {label} summary ──")
    print(f"  Model:  {model_name}")
    print(f"  Dim:    {dim}")
    print(f"  Texts:  {n}")
    print(f"  Pairs:  {len(pairs)}")
    print(f"  Mean:   {np.mean(pairs):.4f}")
    print(f"  Min:    {np.min(pairs):.4f}")
    print(f"  Max:    {np.max(pairs):.4f}")
    print(f"  Std:    {np.std(pairs):.4f}")


# ═══════════════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════════════

def main():
    mode = choose_mode()
    dense_on = mode in ("dense", "hybrid")
    sparse_on = mode in ("sparse", "hybrid")

    dense_name: Optional[str] = None
    sparse_name: Optional[str] = None

    if dense_on:
        dense_name = choose_dense_model()
    if sparse_on:
        sparse_name = choose_sparse_model()

    texts = input_texts()
    n = len(texts)

    # ── Load models ──
    dense_model = None
    sparse_model = None
    print()
    print("═" * 60)
    print("  Loading models")
    print("═" * 60)

    if dense_on:
        dense_model = load_dense_model(dense_name)

    if sparse_on:
        sparse_model = load_sparse_model(sparse_name)

    # ── Encode ──
    print()
    print("═" * 60)
    print("  Encoding")
    print("═" * 60)

    if dense_on:
        print(f"  Encoding {n} texts (dense)... ", end="", flush=True)
        t0 = time.perf_counter()
        dense_vecs = encode_dense(dense_model, texts)
        print(f"done ({time.perf_counter() - t0:.1f}s)")

    if sparse_on:
        print(f"  Encoding {n} texts (sparse)... ", end="", flush=True)
        t0 = time.perf_counter()
        sparse_vecs = encode_sparse(sparse_model, texts)
        print(f"done ({time.perf_counter() - t0:.1f}s)")

    # ── Similarity matrices ──
    dense_scores: Optional[np.ndarray] = None
    sparse_scores: Optional[np.ndarray] = None

    if dense_on:
        dense_scores = np.zeros((n, n))
        for i in range(n):
            for j in range(n):
                dense_scores[i][j] = cosine_sim(dense_vecs[i], dense_vecs[j])

    if sparse_on:
        sparse_scores = np.zeros((n, n))
        for i in range(n):
            for j in range(n):
                sparse_scores[i][j] = sparse_cosine_sim(sparse_vecs[i], sparse_vecs[j])

    # ── Output ──
    print()
    print("=" * 60)
    print("  Results")
    print("=" * 60)

    if mode == "hybrid":
        rrf_scores = compute_rrf(dense_scores, sparse_scores)
        print_hybrid_rrf_results(dense_scores, sparse_scores, rrf_scores, texts)
        print_summary("Dense", dense_scores, n, dense_name,
                      dense_model.get_sentence_embedding_dimension())
        print_summary("Sparse", sparse_scores, n, sparse_name, "token-based (BM25)")
        print_summary(f"RRF k={RRF_K}", rrf_scores, n, "fused", "rank-based")
    else:
        label = {"dense": "DENSE (cosine)", "sparse": "SPARSE (dot-product)"}[mode]
        scores = dense_scores if dense_on else sparse_scores
        is_sparse = mode == "sparse"
        print_texts(texts)
        print_matrix(label, scores, n)
        print_details(label, scores, texts, is_sparse=is_sparse)
        dim = (dense_model.get_sentence_embedding_dimension()
               if dense_on else "token-based (BM25)")
        print_summary(
            {"dense": "Dense", "sparse": "Sparse"}[mode],
            scores, n,
            dense_name if dense_on else sparse_name,
            dim,
        )

    print()


if __name__ == "__main__":
    main()
