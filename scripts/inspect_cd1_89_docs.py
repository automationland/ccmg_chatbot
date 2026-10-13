import json
from app.agents.nodes.retrieve import CustomSearchServiceRetriever
from app.services.search_service import SearchService

retriever = CustomSearchServiceRetriever(search_service=SearchService(), query_type="lookup", search_params={})

with open("data/eval_100_cases.json", "r", encoding="utf-8") as f:
    cases = json.load(f)

c = [x for x in cases if x["id"] == "CD1_89"][0]
q = c["question"]
docs = retriever._hybrid_query_points(q, limit=25)

print(f"Query: {q}")
for i, d in enumerate(docs):
    m = d.metadata
    print(f"Rank {i+1:>2}: {m.get('exact_citation')} | law={m.get('law_id')} | art={m.get('article_no')} | score={m.get('score')}")
