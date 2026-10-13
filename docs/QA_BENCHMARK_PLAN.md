# QA RAG Benchmark Plan

Benchmark the accuracy of the RAG pipeline by running 296 curated QA pairs from `data/qa_dataset/19_03_2026.csv` through a 3-agent pipeline and comparing the output against the ground-truth `\u0110\u00e1p \u00e1n \u0111\u00fang`.

## Pipeline Architecture

```
CSV row (296 rows)
  |
Parser (Python)
  - Read with csv.DictReader
  - Extract question (C\u00e2u H\u1ecfi)
  - Try choices from \u0110\u00e1p \u00e1n column
  - Fallback: Ch\u1ed1t gi\u1ea3i th\u00edch column
  - Fallback: scan all remaining columns
  - Match explanation column by key startswith('Ch\u1ed1t') (handles trailing space)
  |
  {question, choices, correct_answer}
  |
  +-- Agent 1 -- Extracter (LLM)
  |     Input: question + choices
  |     Output: cleaned question text only
  |     Purpose: remove formatting artifacts, standardize text
  |
  |     question (text only)
  |
  +-- Agent 2 -- Search (Vector, no LLM)
  |     Input: cleaned question
  |     Action: embed with BAAI/bge-m3 -> Qdrant qa_test collection
  |     Config: search_type=dense, top_k=1, score_threshold=0.0
  |     Output: {explanation, legal_ref, score}
  |     Note: \u0110\u00e1p \u00e1n \u0111\u00fang is DELIBERATELY excluded
  |
  |     {explanation, legal_ref}
  |
  +-- Agent 3 -- Combiner (LLM)
        Input: question + choices (from Agent 1) + explanation + legal_ref (from Agent 2)
        Prompt: infer correct choice from legal explanation
        Output: single letter (A/B/C/D)
  |
  Benchmark
    Compare pipeline_output vs correct_answer
    Compute accuracy, per-agent latency
```

## Key Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Search query | Only question text | Choices may change per user; vector DB indexes questions, not choices |
| Correct answer leak | **Prevented** | Agent 2 does NOT pass `\u0110\u00e1p \u00e1n \u0111\u00fang` to the combiner. The LLM must reason from the explanation alone |
| Qdrant search mode | `dense` | BGE-M3 dense embedding is sufficient since stored questions are semantically close to queries (faster than hybrid) |
| Top-K | 1 | Only the best match is needed |
| Score threshold | `0.0` | Workaround for existing Qdrant bug: `QdrantQAService.search()` builds a `MatchValue` filter with float values, but `MatchValue` only accepts `bool | int | str`. Passing `0.0` bypasses the broken filter |
| Choices extraction | 3-level fallback | `\u0110\u00e1p \u00e1n` -> `Ch\u1ed1t gi\u1ea3i th\u00edch` -> all remaining columns (1/296 rows has empty `\u0110\u00e1p \u00e1n`) |
| Explanation key matching | `startswith('Ch\u1ed1t')` | Column name `Ch\u1ed1t gi\u1ea3i th\u00edch` has a trailing space after CSV parsing; exact match fails due to Vietnamese diacritics |

## Data Source

- **File**: `data/qa_dataset/19_03_2026.csv`
- **Format**: CSV with BOM, multi-line quoted fields
- **Rows**: 296 (all have non-empty `C\u00e2u H\u1ecfi`)
- **Edge case**: 1 row (STT 1) has empty `\u0110\u00e1p \u00e1n` column; choices extracted via column-wide fallback (partial: 3/4 choices found)

### Column Mapping

| CSV column | Usage |
|------------|-------|
| STT | Row identifier |
| C\u00e2u H\u1ecfi | Question text |
| \u0110\u00e1p \u00e1n | Answer choices (A. text\\nB. text\\nC. text\\nD. text) |
| \u0110\u00e1p \u00e1n \u0111\u00fang | Ground-truth correct answer letter |
| Ch\u1ed1t gi\u1ea3i th\u00edch | Legal explanation (primary source for Agent 3) |
| Thu\u1eadt ng\u1eef | Legal reference |

## Metrics

| Metric | Description |
|--------|-------------|
| **Accuracy** | `matches / total * 100` |
| **Extracter latency** | Average LLM call duration for Agent 1 |
| **Search latency** | Average Qdrant query duration for Agent 2 |
| **Combiner latency** | Average LLM call duration for Agent 3 |
| **Total latency** | Sum of all 3 agents |
| **Error rate** | % of rows with pipeline errors |
| **Failure analysis** | Top-N mismatches printed for manual inspection |

## Output

Results CSV saved to `notebooks/results/qa_benchmark_<timestamp>.csv` with columns:

```
stt, correct_answer, pipeline_output, match, qdrant_score,
latency_extracter_ms, latency_search_ms, latency_combiner_ms,
total_latency_ms, error, question, clean_question
```

Console summary printed at end:

```
============================================================
  BENCHMARK SUMMARY
============================================================
  Total questions:    296
  Correct matches:    245
  Accuracy:           82.77%
  Errors:             0

  Latency (avg):
    Extracter:       123.4 ms
    Search:           45.6 ms
    Combiner:        234.5 ms
    Total:           403.5 ms
============================================================
```

## Implementation

**Notebook**: `notebooks/qa_pipeline.ipynb`

### Run

```bash
cd notebooks
../venv/bin/jupyter notebook qa_pipeline.ipynb
```

Or headless execution:

```bash
cd notebooks
../venv/bin/jupyter nbconvert --to notebook --execute qa_pipeline.ipynb \
  --output qa_pipeline_executed.ipynb --ExecutePreprocessor.timeout=600
```

### Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `LIMIT` | `None` | Questions to process (None = all 296) |
| `SEARCH_TYPE` | `"dense"` | Qdrant search mode |
| `TOP_K` | `1` | Qdrant top-k results |
| `SAVE_RESULTS` | `True` | Save results CSV |

### Dependencies

All packages are in `requirements-backend.txt` (activated via `../venv`):
- `qdrant-client` - Qdrant vector DB client
- `langchain-openai` / `langchain-google-genai` - LLM provider
- `pydantic-settings` - Configuration
- `sentence-transformers` - BGE-M3 embedding model

## Known Issues

| Issue | Workaround |
|-------|------------|
| Qdrant `MatchValue` rejects float | `score_threshold=0.0` skips the broken filter |
| `Ch\u1ed1t gi\u1ea3i th\u00edch` has trailing space | `startswith('Ch\u1ed1t')` after stripping spaces |
| CSV row 1 has empty `\u0110\u00e1p \u00e1n` | Column-wide fallback scan extracts partial choices |
| LLM service (9router) must be running | Start before executing notebook |
| Embedding model loads on first call | ~10-30s delay on first cell execution |
