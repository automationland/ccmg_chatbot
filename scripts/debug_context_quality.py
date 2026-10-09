import sys
import os
from pathlib import Path

# Reconfigure stdout/stderr for Windows UTF-8
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv
load_dotenv()

import json
from app.agents.nodes.retrieve import CustomSearchServiceRetriever
from app.services.search_service import SearchService
from app.agents.helpers.retrieval import _prepare_docs_for_generation

def main():
    search_service = SearchService()
    retriever = CustomSearchServiceRetriever(
        search_service=search_service,
        query_type="qa",
        search_params={},
    )
    
    with open(PROJECT_ROOT / "data" / "eval_100_cases.json", "r", encoding="utf-8") as f:
        cases_data = json.load(f)

    # 3 diverse benchmark cases
    test_cases = [cases_data[0], cases_data[3], cases_data[22]]

    for idx, case in enumerate(test_cases):
        qid = case["id"]
        query = case["question"]
        expected_law = case.get("expected_law_id", "")
        expected_art = case.get("expected_article", "")
        print(f"\n{'='*80}")
        print(f"CASE {idx+1}: [{qid}]")
        print(f"Question: {query}")
        print(f"Target Expectation: Law={expected_law} | Article={expected_art}")
        print(f"{'='*80}")

        docs = retriever._hybrid_query_points(query, limit=15)
        raw_list = [{"content": d.page_content, "metadata": d.metadata} for d in docs]
        
        print(f"\n[1] TOTAL CANDIDATES RETRIEVED: {len(raw_list)}")
        for r_i, d in enumerate(raw_list[:8]):
            m = d.get("metadata", {})
            sc = m.get("score", m.get("relevance_score", 0))
            print(f"  Rank #{r_i+1}: score={sc:.4f} | law_id={m.get('law_id')} | art={m.get('article_no')} | {m.get('exact_citation')}")

        # Prepared docs that go to LLM prompt
        prepared = _prepare_docs_for_generation(raw_list, "qa")
        print(f"\n[2] CONTEXT SENT TO LLM (Top {len(prepared)} prepared chunks):")
        for p_i, d in enumerate(prepared):
            m = d.get("metadata", {})
            citation = m.get("exact_citation", "")
            law_title = m.get("law_title", "")
            label = f"{law_title} — {citation}" if citation else law_title
            content = d.get("content", "")
            print(f"\n  --- Context Chunk [{p_i+1}]: {label} ---")
            print(f"  Length: {len(content)} chars")
            print(f"  Content:\n{content}")

if __name__ == "__main__":
    main()
