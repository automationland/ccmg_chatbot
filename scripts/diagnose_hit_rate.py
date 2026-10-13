import json
from app.agents.nodes.retrieve import CustomSearchServiceRetriever
from app.services.search_service import SearchService
from tests.ir_metrics import extract_primary_articles, evaluate_retrieval_and_citation

retriever = CustomSearchServiceRetriever(search_service=SearchService(), query_type="lookup", search_params={})

with open("data/eval_100_cases.json", "r", encoding="utf-8") as f:
    cases = json.load(f)[:24]

print(f"Testing {len(cases)} cases...")
hit_count_q = 0
hit_count_fq = 0

for i, c in enumerate(cases):
    cid = c["id"]
    q = c["question"]
    opts = c.get("answer_options", "")
    fq = f"{q}\n{opts}" if opts else q
    
    gt_text = c.get("gt_reasoning", "") + " " + c.get("gt_term_label", "") + " " + c.get("gt_term_content", "")
    gt_articles = extract_primary_articles(gt_text)
    
    docs_q = retriever._hybrid_query_points(q)
    docs_fq = retriever._hybrid_query_points(fq)
    
    # Check hit in docs_q
    hit_q = False
    for d in docs_q[:15]:
        txt = f"{d.metadata.get('exact_citation','')} {d.metadata.get('law_title','')} điều {d.metadata.get('article_no','')} {d.page_content}"
        if extract_primary_articles(txt) & gt_articles:
            hit_q = True
            break
            
    # Check hit in docs_fq
    hit_fq = False
    for d in docs_fq[:15]:
        txt = f"{d.metadata.get('exact_citation','')} {d.metadata.get('law_title','')} điều {d.metadata.get('article_no','')} {d.page_content}"
        if extract_primary_articles(txt) & gt_articles:
            hit_fq = True
            break
            
    if hit_q:
        hit_count_q += 1
    if hit_fq:
        hit_count_fq += 1
        
    print(f"[{i+1:>2}] {cid:<8} | Q_only Hit={hit_q} (len={len(docs_q)}) | FullQuery Hit={hit_fq} (len={len(docs_fq)}) | GT: {list(gt_articles)}")

print(f"\nSummary for 24 cases:")
print(f"Hit Rate Q only: {hit_count_q}/24 ({hit_count_q/24*100:.1f}%)")
print(f"Hit Rate Full Query (Q + Options): {hit_count_fq}/24 ({hit_count_fq/24*100:.1f}%)")
