"""
End-to-end architecture test for the CCMG LangGraph agent (real LLM + Qdrant, config from .env).

Each case in data/architecture_test_cases.json targets one branch of the graph. The runner streams the
graph to record which nodes executed, then checks routing, retrieved sources, answer content and
guardrails. Writes a Markdown + JSON report to data/eval_results/.

Usage:
  python scripts/test_architecture.py                     # all cases
  python scripts/test_architecture.py --only ROUTE_ RAG_  # ids starting with these prefixes
  python scripts/test_architecture.py --category overview
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import logging  # noqa: E402

logging.disable(logging.WARNING)

from langchain_core.messages import HumanMessage  # noqa: E402
from langgraph.checkpoint.memory import MemorySaver  # noqa: E402

from app.agents.graph import build_ccmg_graph  # noqa: E402
from app.agents.helpers.citation_check import _law_family  # noqa: E402
from app.agents.llm_provider import build_llm  # noqa: E402
from app.config.settings import get_settings  # noqa: E402

CASES_FILE = ROOT / "data" / "architecture_test_cases.json"
CAVEAT_MARKERS = ("chưa đủ căn cứ", "chưa đối chiếu", "chưa có đủ dữ liệu", "không có trong tài liệu",
                  "không có quy định", "không tìm thấy")


def run_turn(graph, thread_id: str, text: str) -> tuple[list[str], dict, float]:
    cfg = {"configurable": {"thread_id": thread_id}}
    path: list[str] = []
    t0 = time.time()
    for update in graph.stream({"messages": [HumanMessage(content=text)], "request_filters": {}}, cfg,
                               stream_mode="updates"):
        path.extend(update.keys())
    return path, graph.get_state(cfg).values, time.time() - t0


def chosen_letter(answer: str) -> str | None:
    m = re.search(r"Đáp án(?: đúng)?\s*\**\s*:?\s*\**\s*\[?([A-D])\b", answer)
    return m.group(1) if m else None


def check_case(case: dict, path: list[str], state: dict, latency: float) -> list[tuple[str, bool, str]]:
    answer = str(state.get("generation") or "")
    low = answer.lower()
    checks: list[tuple[str, bool, str]] = []

    def add(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))

    add("answer non-empty", answer.strip() and "<ERROR" not in answer, answer[:60] if not answer.strip() else "")
    add("no leaked prompt heading", "🔷" not in answer)

    if "expect_query_type" in case:
        allowed = case["expect_query_type"] if isinstance(case["expect_query_type"], list) else [case["expect_query_type"]]
        add("query_type", state.get("query_type") in allowed, f"got {state.get('query_type')}")
    for node in case.get("expect_nodes", []):
        add(f"node {node} ran", node in path, " → ".join(path))
    for node in case.get("forbid_nodes", []):
        add(f"node {node} skipped", node not in path, " → ".join(path))
    if "expect_law_ids" in case:
        got = (state.get("search_params") or {}).get("law_ids")
        add("overview law_ids", got == case["expect_law_ids"], f"got {got}")
    if "expect_sources_any" in case:
        k = case.get("sources_top_k", 6)
        got = [(_law_family(d.get("metadata", {}).get("law_id")), d.get("metadata", {}).get("article_no"))
               for d in (state.get("retrieved_docs") or [])[:k]]
        want = {(fam, int(art)) for fam, art in case["expect_sources_any"]}
        hit = any(f == fam and a is not None and int(a) == art for f, a in got for fam, art in want)
        add(f"source in top-{k}", hit, f"want {sorted(want)} got {got}")
    if "expect_letter" in case:
        letter = chosen_letter(answer)
        add("MCQ letter", letter == case["expect_letter"], f"got {letter}, want {case['expect_letter']}")
    if case.get("must_contain_any"):
        add("must contain", any(s.lower() in low for s in case["must_contain_any"]), f"none of {case['must_contain_any']}")
    for s in case.get("must_not_contain", []):
        add(f"must not contain '{s.strip()[:25]}'", s.lower() not in low)
    if case.get("expect_caveat"):
        add("caveat when no legal basis", any(m in low for m in CAVEAT_MARKERS) or "⚠️ *(chưa" in answer)
    if "max_latency_s" in case:
        add(f"latency ≤ {case['max_latency_s']}s", latency <= case["max_latency_s"], f"{latency:.1f}s")
    return checks


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None, help="case id prefixes")
    ap.add_argument("--category", default=None)
    args = ap.parse_args()

    cases = json.load(open(CASES_FILE, encoding="utf-8"))["cases"]
    if args.only:
        cases = [c for c in cases if any(c["id"].startswith(p) for p in args.only)]
    if args.category:
        cases = [c for c in cases if c["category"] == args.category]

    # Tests must not write to the real MongoDB QA collection (finalize persists MCQ answers)
    import app.agents.nodes.finalize as finalize_node
    finalize_node._insert_qa_record = lambda state: None

    settings = get_settings()
    graph = build_ccmg_graph(build_llm(), checkpointer=MemorySaver())
    config_line = (f"collection={settings.QDRANT_COLLECTION} | llm={settings.llm_model} | "
                   f"generate={settings.generate_llm_model or settings.llm_model} "
                   f"(thinking={settings.generate_thinking_budget}) | branches={settings.chat_search_branches} | "
                   f"law_boost={settings.chat_law_boost} | expand_top_articles={settings.expand_top_articles}")
    print(config_line + "\n")

    results = []
    for case in cases:
        thread = str(uuid.uuid4())
        try:
            for prior in case.get("turns", []):
                run_turn(graph, thread, prior)
            path, state, latency = run_turn(graph, thread, case["query"])
            checks = check_case(case, path, state, latency)
        except Exception as exc:  # a crash is a failed case, keep going
            path, state, latency = [], {}, 0.0
            checks = [("no exception", False, f"{exc.__class__.__name__}: {str(exc)[:200]}")]
        passed = all(ok for _, ok, _ in checks)
        results.append({"id": case["id"], "category": case["category"], "query": case["query"], "passed": passed,
                        "latency_s": round(latency, 1), "path": path, "query_type": state.get("query_type"),
                        "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks],
                        "answer": str(state.get("generation") or "")})
        mark = "PASS" if passed else "FAIL"
        print(f"[{mark}] {case['id']:<20} {latency:5.1f}s  {' → '.join(path)}")
        for name, ok, detail in checks:
            if not ok:
                print(f"         ✗ {name}: {detail}")

    n_pass = sum(r["passed"] for r in results)
    by_cat: dict[str, list[bool]] = {}
    for r in results:
        by_cat.setdefault(r["category"], []).append(r["passed"])
    print(f"\n{n_pass}/{len(results)} cases passed")
    for cat, oks in by_cat.items():
        print(f"  {cat:<14} {sum(oks)}/{len(oks)}")

    out_dir = ROOT / "data" / "eval_results"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    (out_dir / f"architecture_test_{stamp}.json").write_text(
        json.dumps({"config": config_line, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"# Architecture test {stamp}", "", f"`{config_line}`", "", f"**{n_pass}/{len(results)} passed**", "",
             "| Case | Category | Result | Latency | Path | Failed checks |", "|---|---|---|---|---|---|"]
    for r in results:
        failed = "; ".join(f"{c['name']} ({c['detail']})" for c in r["checks"] if not c["ok"]).replace("|", "/")
        lines.append(f"| {r['id']} | {r['category']} | {'✅' if r['passed'] else '❌'} | {r['latency_s']}s | "
                     f"{' → '.join(r['path'])} | {failed[:300]} |")
    md = out_dir / f"architecture_test_{stamp}.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nreport: {md.relative_to(ROOT)}")
    sys.exit(0 if n_pass == len(results) else 1)


if __name__ == "__main__":
    main()
