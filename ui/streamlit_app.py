import re
import streamlit as st
import requests
from typing import Dict, Any, Optional
import os
import json
import struct
import time
import threading
import io
import docx

_ARABIC_INDIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_EASTERN_ARABIC_INDIC_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
_BIDI_CONTROL_PATTERN = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
_REFERENCES_HEADER_PATTERN = re.compile(r"(?im)^\s*#{1,6}\s*references\b")


def normalize_display_text(text: str) -> str:
    """Normalize RTL artifacts and non-Latin digits from upstream content."""
    if not text:
        return ""
    out = text.translate(_ARABIC_INDIC_DIGITS)
    out = out.translate(_EASTERN_ARABIC_INDIC_DIGITS)
    out = _BIDI_CONTROL_PATTERN.sub("", out)
    return out


def strip_web_references(markdown_text: str) -> str:
    """Hide trailing References section from web markdown blocks."""
    if not markdown_text:
        return ""

    cleaned = normalize_display_text(markdown_text)
    match = _REFERENCES_HEADER_PATTERN.search(cleaned)
    if match:
        return cleaned[: match.start()].rstrip()

    inline_marker = "### References"
    if inline_marker in cleaned:
        return cleaned.split(inline_marker, 1)[0].rstrip()

    return cleaned.strip()


def _normalize_web_references(refs: Any) -> list[dict[str, str]]:
    """Normalize web references payload for stable UI rendering."""
    if not isinstance(refs, list):
        return []

    normalized: list[dict[str, str]] = []
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        link = str(ref.get("link", "") or "").strip()
        if not link:
            continue
        normalized.append(
            {
                "index": str(ref.get("index", "") or "").strip(),
                "title": normalize_display_text(str(ref.get("title", "") or "").strip()),
                "source": normalize_display_text(str(ref.get("source", "") or "").strip()),
                "link": link,
            }
        )

    return normalized

# ==========================================
# Application Configuration
# ==========================================
API_URL = os.getenv("FASTAPI_BACKEND_URL", "http://localhost:8000")

st.set_page_config(
    page_title="CCMG - Trợ Lý Ôn Thi Môi Giới BĐS",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ==========================================
# ObjectId-style Session ID Generator
# ==========================================
_objectid_counter = 0
_objectid_lock = threading.Lock()

def generate_objectid() -> str:
    global _objectid_counter
    ts = int(time.time())
    rand = os.urandom(5)
    with _objectid_lock:
        _objectid_counter = (_objectid_counter + 1) % 0xFFFFFF
        counter = _objectid_counter
    oid = struct.pack(">I", ts) + rand + struct.pack(">I", counter)[1:]
    return oid.hex()

# ==========================================
# Markdown Line-break Fixer
# ==========================================
_STREAM_STAGE_TEXT = {
    "searching": "⏳ Đang tra cứu tài liệu...",
    "generating": "✍️ Đang soạn câu trả lời...",
}


def stream_chat(payload: dict, placeholder) -> tuple[Optional[dict], Optional[str]]:
    """POST /chat/stream and render the answer live; returns (final response, error)."""
    streamed = ""
    with requests.post(f"{API_URL}/chat/stream", json=payload, stream=True, timeout=120) as resp:
        if resp.status_code != 200:
            return None, f"Lỗi API [{resp.status_code}]: {resp.text}"
        resp.encoding = "utf-8"
        event = None
        for line in resp.iter_lines(decode_unicode=True):
            if line.startswith("event:"):
                event = line[len("event:"):].strip()
            elif line.startswith("data:"):
                data = json.loads(line[len("data:"):])
                if event == "status":
                    placeholder.markdown(_STREAM_STAGE_TEXT.get(data.get("stage"), "⏳ Đang xử lý..."))
                elif event == "token":
                    streamed += data.get("text", "")
                    placeholder.markdown(format_md(streamed) + " ▌")
                elif event == "done":
                    return data, None
                elif event == "error":
                    return None, data.get("detail", "Không có câu trả lời.")
    return None, "Mất kết nối trước khi nhận đủ câu trả lời."


def format_md(text: str) -> str:
    """Đảm bảo mỗi \\n trong text từ LLM đều được render xuống dòng trong markdown."""
    text = normalize_display_text(text)
    text = re.sub(r'(?<! {2})\n', '  \n', text)
    return text


def collect_law_summary(chat_history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tổng hợp các luật đã được truy xuất từ citations trong lịch sử chat."""
    law_map: dict[str, dict[str, Any]] = {}
    law_no_pattern = re.compile(r"\b\d{1,3}/\d{4}/[A-ZĐ\-]{2,20}\b", re.IGNORECASE)
    law_title_pattern = re.compile(
        r"(Luật\s+[A-ZÀ-Ỹa-zà-ỹ\s]{3,80}(?:\s+\d{4})?|Nghị\s*định\s+\d{1,3}/\d{4}/NĐ-CP|Thông\s*tư\s+\d{1,3}/\d{4}/TT-[A-Z]+)",
        re.IGNORECASE,
    )

    def _upsert_law(
        *,
        law_id: str,
        law_no: str,
        law_title: str,
        exact_citation: str,
    ) -> None:
        key = law_id or law_no or law_title
        if not key:
            return

        if key not in law_map:
            law_map[key] = {
                "law_id": law_id,
                "law_no": law_no,
                "law_title": law_title or "Nguồn chưa rõ",
                "hits": 0,
                "citations": set(),
            }

        law_map[key]["hits"] += 1
        if exact_citation:
            law_map[key]["citations"].add(exact_citation)

    for msg in chat_history:
        if msg.get("role") != "assistant":
            continue

        citations = msg.get("citations") or []
        for cit in citations:
            meta = cit.get("metadata", {})
            law_id = str(meta.get("law_id", "")).strip()
            law_no = str(meta.get("law_no", "")).strip()
            law_title = str(meta.get("law_title", "")).strip() or "Nguồn chưa rõ"
            exact_citation = str(meta.get("exact_citation", "")).strip()

            _upsert_law(
                law_id=law_id,
                law_no=law_no,
                law_title=law_title,
                exact_citation=exact_citation,
            )

        # Fallback: nếu không có citations từ RAG thì trích luật trực tiếp từ câu trả lời.
        if not citations:
            content = str(msg.get("content", ""))
            law_nos = law_no_pattern.findall(content)
            titles = law_title_pattern.findall(content)

            for title in titles:
                normalized_title = " ".join(title.split())
                linked_law_no = next(
                    (law_no for law_no in law_nos if law_no in content),
                    "",
                )
                _upsert_law(
                    law_id="",
                    law_no=linked_law_no,
                    law_title=normalized_title,
                    exact_citation="",
                )

            # Nếu chỉ có số hiệu mà không bắt được tiêu đề, vẫn hiển thị để popup không rỗng.
            for law_no in law_nos:
                _upsert_law(
                    law_id="",
                    law_no=law_no,
                    law_title=f"Văn bản {law_no}",
                    exact_citation="",
                )

    summary: list[dict[str, Any]] = []
    for item in law_map.values():
        summary.append(
            {
                "law_id": item["law_id"],
                "law_no": item["law_no"],
                "law_title": item["law_title"],
                "hits": item["hits"],
                "citation_count": len(item["citations"]),
            }
        )

    return sorted(summary, key=lambda x: (x["hits"], x["citation_count"]), reverse=True)

# ==========================================
# Session State Init
# ==========================================
if "session_id" not in st.session_state:
    st.session_state["session_id"] = generate_objectid()
if "chat_history" not in st.session_state:
    st.session_state["chat_history"] = []

# ==========================================
# Custom CSS
# ==========================================
st.markdown("""
<style>
    h1, h2, h3 { font-weight: 600; margin-bottom: 0.5rem; }

    .stButton>button {
        border-radius: 8px;
        font-weight: 500;
        transition: all 0.15s ease-in-out;
    }
    .stButton>button:hover { opacity: 0.88; }

    [data-testid="stMetricValue"] { color: #2563EB; font-weight: 700; }

    .stChatMessage {
        border-radius: 10px;
        padding: 1rem;
        margin-bottom: 0.75rem;
    }

    .welcome-box {
        text-align: center;
        padding: 3rem 2rem;
        color: #555;
    }
    .welcome-box h2 { color: #1e40af; font-size: 1.6rem; }
    .welcome-box p { font-size: 1.05rem; margin-top: 0.5rem; }

    .suggestion-chip {
        display: inline-block;
        background: #f0f4ff;
        border: 1px solid #c7d2fe;
        border-radius: 20px;
        padding: 0.45rem 1rem;
        margin: 0.3rem;
        font-size: 0.88rem;
        color: #3730a3;
        cursor: pointer;
        transition: background 0.15s;
    }
    .suggestion-chip:hover { background: #dbeafe; }
</style>
""", unsafe_allow_html=True)

# ==========================================
# Sidebar
# ==========================================
st.sidebar.title("⚖️ CCMG Legal Portal")
st.sidebar.markdown("---")
page = st.sidebar.radio(
    "Navigation",
    ["Data Management", "Search Documents", "Search Comparison", "Tool Analyzer", "Chat Assistant", "Land Price Search"],
    format_func=lambda x: {
        "Data Management": "📊 Data Management",
        "Search Documents": "🔎 Search Documents",
        "Search Comparison": "⚖️ Search Comparison",
        "Tool Analyzer": "🔧 Tool Analyzer",
        "Chat Assistant": "💬 Chat Assistant",
        "Land Price Search": "🏠 Land Price Search",
    }[x]
)
st.sidebar.markdown("---")
st.sidebar.caption("System Status: Online 🟢")
st.sidebar.caption(f"Session ID: `{st.session_state['session_id'][:8]}...`")

SEARCH_LABELS = {
    "hybrid":     "🔀 Hybrid  (Dense + BM25 → RRF → ColBERT rerank)",
    "hybrid_rrf": "🟠 Hybrid RRF  (Dense + BM25 → RRF, no rerank)",
    "dense":      "🔵 Dense Only  (Semantic vector)",
    "sparse":     "🟡 Sparse Only  (BM25 keyword)",
    "colbert":    "🟢 ColBERT Only  (Late-interaction vector)",
}

SEARCH_DESCRIPTIONS = {
    "hybrid":     "Kết hợp semantic + keyword, hợp nhất RRF, rerank bằng ColBERT. Chính xác nhất.",
    "hybrid_rrf": "Kết hợp Dense + BM25, hợp nhất bằng RRF. Nhanh hơn hybrid vì bỏ qua bước rerank ColBERT.",
    "dense":      "Tìm kiếm thuần ngữ nghĩa dựa trên vector cosine similarity.",
    "sparse":     "Tìm kiếm từ khoá chính xác dựa trên BM25 sparse vector.",
    "colbert":    "Sử dụng trực tiếp vector ColBERT (late-interaction) để tính điểm MaxSim.",
}

# ==========================================
# Page: Chat Assistant (DEFAULT)
# ==========================================
if page == "Chat Assistant":
    st.header("💬 Trợ Lý Ôn Thi Chứng Chỉ Hành Nghề Môi Giới BĐS")

    if not st.session_state["chat_history"]:
        st.markdown("""
        <div class="welcome-box">
            <h2>Xin chào! 👋</h2>
            <p>Tôi là trợ lý AI giúp bạn ôn thi Chứng chỉ Hành nghề Môi giới Bất động sản.<br>
            Hãy đặt câu hỏi về Luật Đất đai, Luật Nhà ở, Luật Kinh doanh BĐS và các quy định liên quan.</p>
        </div>
        """, unsafe_allow_html=True)

        suggestions = [
            "Điều kiện cấp chứng chỉ hành nghề môi giới BĐS?",
            "Hành vi bị nghiêm cấm trong kinh doanh BĐS?",
            "Quyền và nghĩa vụ của người môi giới BĐS?",
            "Thu hồi đất được quy định như thế nào?",
        ]

        cols = st.columns(2)
        for i, suggestion in enumerate(suggestions):
            with cols[i % 2]:
                if st.button(f"💡 {suggestion}", key=f"sug_{i}", use_container_width=True):
                    st.session_state["_pending_question"] = suggestion
                    st.rerun()

    for msg in st.session_state["chat_history"]:
        with st.chat_message(msg["role"]):
            st.markdown(format_md(msg["content"]))
            if msg.get("citations"):
                with st.expander("📚 Nguồn trích dẫn"):
                    for idx, cit in enumerate(msg["citations"], start=1):
                        meta = cit.get("metadata", {})
                        law_title = meta.get("law_title", "Nguồn")
                        exact_citation = meta.get("exact_citation", "")
                        label = f"{law_title} — {exact_citation}" if exact_citation else law_title
                        st.markdown(f"**[{idx}] {label}**")
                        st.caption(cit.get("content", "")[:300] + "...")
            if msg.get("web_context") or msg.get("web_context_markdown"):
                web_provider = msg.get("web_provider", "serpapi")
                provider_badge = "🔹 Tavily AI" if web_provider == "tavily" else "🔷 SerpAPI"
                provider_desc = "Tham khảo web (Tavily AI)" if web_provider == "tavily" else "Tham khảo web (SerpAPI AI Mode)"
                
                with st.expander(f"🌐 {provider_desc} — {provider_badge}"):
                    if web_provider == "tavily" and msg.get("web_context"):
                        # Tavily: First block is answer, rest are results
                        web_context = msg.get("web_context", [])
                        st.markdown("**📝 AI Answer:**")
                        if web_context:
                            st.markdown(web_context[0])
                        
                        if len(web_context) > 1:
                            st.markdown("---")
                            st.markdown("**📰 Kết quả liên quan:**")
                            for idx, block in enumerate(web_context[1:], start=1):
                                st.markdown(f"**{idx}.** {block[:500]}{'...' if len(block) > 500 else ''}")
                    else:
                        # SerpAPI: Use markdown format
                        web_markdown = strip_web_references(str(msg.get("web_context_markdown", "") or "").strip())
                        if web_markdown:
                            st.markdown(web_markdown)
                        else:
                            for idx, block in enumerate(msg.get("web_context", []), start=1):
                                st.markdown(f"- {block}")
            web_references = _normalize_web_references(msg.get("web_references", []))
            if web_references:
                web_provider = msg.get("web_provider", "serpapi")
                provider_label = "Tavily Web" if web_provider == "tavily" else "Web"
                with st.expander(f"🔗 Nguồn {provider_label}"):
                    for idx, ref in enumerate(web_references, start=1):
                        title = ref.get("title") or "Nguồn web"
                        source = ref.get("source") or "Web"
                        st.markdown(f"**{idx}. [{title}]({ref['link']})**")
                        st.caption(f"Nguồn: {source}")

    pending = st.session_state.pop("_pending_question", None)
    prompt = st.chat_input("Nhập câu hỏi ôn thi của bạn...")
    question = pending or prompt

    if question:
        st.session_state["chat_history"].append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):
            placeholder = st.empty()
            placeholder.markdown("⏳ Đang tra cứu và phân tích...")

            try:
                payload = {
                    "query": question,
                    "session_id": st.session_state["session_id"],
                }
                data, stream_error = stream_chat(payload, placeholder)

                if data is not None:
                    answer = data.get("answer", "Không có câu trả lời.")
                    citations = data.get("sources", [])
                    web_provider = data.get("web_provider", "serpapi")
                    web_context = data.get("web_context", [])
                    web_context_markdown = strip_web_references(
                        str(data.get("web_context_markdown", "") or "").strip()
                    )
                    web_references = _normalize_web_references(data.get("web_references", []))

                    if "session_id" in data:
                        st.session_state["session_id"] = data["session_id"]

                    placeholder.markdown(format_md(answer))

                    if citations:
                        with st.expander("📚 Nguồn trích dẫn"):
                            for idx, cit in enumerate(citations, start=1):
                                meta = cit.get("metadata", {})
                                law_title = meta.get("law_title", "Nguồn")
                                exact_citation = meta.get("exact_citation", "")
                                label = f"{law_title} — {exact_citation}" if exact_citation else law_title
                                st.markdown(f"**[{idx}] {label}**")
                                st.caption(cit.get("content", "")[:300] + "...")

                    if web_context or web_context_markdown:
                        provider_badge = "🔹 Tavily AI" if web_provider == "tavily" else "🔷 SerpAPI"
                        provider_desc = "Tham khảo web (Tavily AI)" if web_provider == "tavily" else "Tham khảo web (SerpAPI AI Mode)"
                        
                        with st.expander(f"🌐 {provider_desc} — {provider_badge}"):
                            if web_provider == "tavily" and web_context:
                                # Tavily: First block is answer, rest are results
                                st.markdown("**📝 AI Answer:**")
                                if web_context:
                                    st.markdown(web_context[0])
                                
                                if len(web_context) > 1:
                                    st.markdown("---")
                                    st.markdown("**📰 Kết quả liên quan:**")
                                    for idx, block in enumerate(web_context[1:], start=1):
                                        st.markdown(f"**{idx}.** {block[:500]}{'...' if len(block) > 500 else ''}")
                            elif web_context_markdown:
                                # SerpAPI: Use markdown format
                                st.markdown(web_context_markdown)
                            else:
                                # Fallback: Display text blocks
                                for idx, block in enumerate(web_context, start=1):
                                    st.markdown(f"- {block}")

                    if web_references:
                        provider_label = "Tavily Web" if web_provider == "tavily" else "Web"
                        with st.expander(f"🔗 Nguồn {provider_label}"):
                            for idx, ref in enumerate(web_references, start=1):
                                title = ref.get("title") or "Nguồn web"
                                source = ref.get("source") or "Web"
                                st.markdown(f"**{idx}. [{title}]({ref['link']})**")
                                st.caption(f"Nguồn: {source}")

                    st.session_state["chat_history"].append({
                        "role": "assistant",
                        "content": answer,
                        "citations": citations,
                        "web_provider": web_provider,
                        "web_context": web_context,
                        "web_context_markdown": web_context_markdown,
                        "web_references": web_references,
                    })
                else:
                    err = stream_error
                    placeholder.markdown(f"**Lỗi:** {err}")
                    st.session_state["chat_history"].append({"role": "assistant", "content": f"Lỗi: {err}"})
            except requests.exceptions.RequestException as e:
                err = f"Không thể kết nối server: {e}"
                placeholder.markdown(f"**Lỗi:** {err}")
                st.session_state["chat_history"].append({"role": "assistant", "content": err})

    # Render sau cùng để luôn lấy dữ liệu mới nhất (bao gồm câu trả lời vừa nhận).
    law_summary = collect_law_summary(st.session_state["chat_history"])
    # with st.popover(f"📚 Luật đã tìm ({len(law_summary)})", use_container_width=False):
    #     if not law_summary:
    #         st.info("Chưa có dữ liệu luật được truy xuất trong phiên chat này.")
    #     else:
    #         st.caption("Bấm lại nút để đóng popup.")
    #         st.caption("Dữ liệu tổng hợp từ citations và fallback nội dung trả lời.")
    #         for idx, law in enumerate(law_summary, start=1):
    #             title = law.get("law_title") or "Nguồn chưa rõ"
    #             law_no = law.get("law_no") or "N/A"
    #             law_id = law.get("law_id") or "N/A"
    #             hits = law.get("hits", 0)
    #             citation_count = law.get("citation_count", 0)

    #             st.markdown(f"**{idx}. {title}**")
    #             st.caption(
    #                 f"law_id: {law_id} | law_no: {law_no} | lượt xuất hiện: {hits} | điều khoản: {citation_count}"
    #             )

# ==========================================
# Page: Search Documents
# ==========================================
elif page == "Search Documents":
    st.header(":material/search: Document Vector Search")
    st.markdown("Search for specific legal articles using semantic similarity.")

    search_type = st.selectbox(
        "Chiến lược tìm kiếm",
        options=list(SEARCH_LABELS.keys()),
        format_func=lambda x: SEARCH_LABELS[x],
    )
    st.caption(f"ℹ️ {SEARCH_DESCRIPTIONS[search_type]}")

    dense_candidates = sparse_candidates = rrf_candidates = None
    if search_type in ("hybrid", "hybrid_rrf"):
        with st.expander("⚙️ Advanced Pipeline Config", expanded=False):
            adv_col1, adv_col2, adv_col3 = st.columns(3)
            with adv_col1:
                dense_candidates = st.number_input(
                    "Dense candidates (Stage 1)",
                    min_value=1, max_value=200, value=20,
                    help="Số candidates lấy từ dense semantic search",
                )
            with adv_col2:
                sparse_candidates = st.number_input(
                    "Sparse candidates (Stage 1)",
                    min_value=1, max_value=200, value=20,
                    help="Số candidates lấy từ BM25 sparse search",
                )
            with adv_col3:
                rrf_candidates = st.number_input(
                    "RRF → ColBERT candidates (Stage 2)",
                    min_value=1, max_value=200, value=15,
                    help="Số candidates sau RRF đưa vào ColBERT reranker",
                )

    with st.form("search_form"):
        col1, col2 = st.columns([3, 1])
        with col1:
            query = st.text_input(
                "Nhập câu hỏi tra cứu...",
                placeholder="VD: Quy định về thu hồi đất...",
            )
        with col2:
            top_k = st.number_input("Top K", min_value=1, max_value=20, value=5)
        search_pressed = st.form_submit_button("Tìm kiếm 🔍", type="primary")

    if search_pressed and query:
        with st.spinner(f"Đang tìm kiếm — **{SEARCH_LABELS[search_type]}**..."):
            try:
                payload: dict = {
                    "query": query,
                    "top_k": int(top_k),
                    "search_type": search_type,
                }
                if search_type in ("hybrid", "hybrid_rrf"):
                    payload["dense_candidates"] = int(dense_candidates)
                    payload["sparse_candidates"] = int(sparse_candidates)
                    payload["rrf_candidates"] = int(rrf_candidates)

                started_at = time.perf_counter()
                response = requests.post(f"{API_URL}/search/", json=payload)
                elapsed_seconds = time.perf_counter() - started_at

                if response.status_code == 200:
                    data = response.json()
                    results = data.get("results", [])
                    execution_time = data.get("execution_time", elapsed_seconds)
                    st.success(
                        f"Tìm thấy **{len(results)}** kết quả trong **{execution_time:.2f}s** "
                        f"bằng {SEARCH_LABELS[search_type]}"
                    )

                    for idx, res in enumerate(results, start=1):
                        meta = res.get("metadata", {})
                        title = meta.get("law_title", "Unknown Title")
                        score = res.get("score", 0.0)
                        exact_citation = meta.get("exact_citation", "")
                        chapter = meta.get("chapter", "")
                        hierarchy_parts = [p for p in [chapter, exact_citation] if p]
                        hierarchy = " > ".join(hierarchy_parts)

                        with st.expander(f"[{idx}] {title}  —  Score: {score:.4f}"):
                            st.caption(
                                f"**Số hiệu:** {meta.get('law_no', 'N/A')}"
                                + (f" | {hierarchy}" if hierarchy else "")
                            )
                            st.markdown(res.get("content", ""))
                else:
                    st.error(f"Lỗi tìm kiếm [HTTP {response.status_code}]: {response.text}")
            except requests.exceptions.RequestException as e:
                st.error(f"Lỗi kết nối: {e}")
    elif search_pressed and not query:
        st.warning("Vui lòng nhập câu hỏi trước khi tìm kiếm.")

# ==========================================
# Page: Search Comparison
# ==========================================
elif page == "Search Comparison":
    st.header(":material/compare: Compare Search Strategies")
    st.markdown("Enter a query to run it across multiple search strategies simultaneously and compare the results.")

    st.divider()

    with st.container():
        query = st.text_area(
            "Enter your legal query",
            placeholder="e.g., Điều kiện để được cấp chứng chỉ hành nghề môi giới là gì?",
            height=120
        )

        with st.expander("⚙️ Search Configuration", expanded=True):
            col_k, col_filters = st.columns([1, 2])
            with col_k:
                top_k = st.number_input("Top K Results", min_value=1, max_value=20, value=5)
            
            with col_filters:
                enable_filters = st.checkbox("Enable Filters", value=False, key="comp_enable_filters")
                filters_json = None
                if enable_filters:
                    filters_text = st.text_area(
                        "Filters (JSON format)",
                        value='{"law_id": "LKDBDS2023"}',
                        height=80,
                        key="comp_filters_text"
                    )
                    try:
                        filters_json = json.loads(filters_text) if filters_text.strip() else None
                    except json.JSONDecodeError:
                        st.error("❌ Invalid JSON format in filters")
                        filters_json = None
            
            st.markdown("#### Select Strategies")
            
            selected_strategies = st.multiselect(
                "Strategies",
                options=list(SEARCH_LABELS.keys()),
                default=list(SEARCH_LABELS.keys()),
                format_func=lambda x: SEARCH_LABELS[x],
                label_visibility="collapsed"
            )
            
            # Advanced pipeline config
            if "hybrid" in selected_strategies or "hybrid_rrf" in selected_strategies:
                st.markdown("---")
                st.markdown("##### ⚙️ Advanced Pipeline Config (for Hybrid variants)")
                adv_col1, adv_col2, adv_col3 = st.columns(3)
                with adv_col1:
                    dense_candidates = st.number_input(
                        "Dense candidates (Stage 1)",
                        min_value=1, max_value=200, value=20,
                    )
                with adv_col2:
                    sparse_candidates = st.number_input(
                        "Sparse candidates (Stage 1)",
                        min_value=1, max_value=200, value=20,
                    )
                with adv_col3:
                    rrf_candidates = st.number_input(
                        "RRF → ColBERT candidates (Stage 2)",
                        min_value=1, max_value=200, value=15,
                    )

        run_compare = st.button("🚀 Run Comparison", type="primary", use_container_width=True)

    if run_compare and query.strip():
        if not selected_strategies:
            st.warning("⚠️ Please select at least one search strategy.")
        else:
            results_data = {}
            errors = []
            
            with st.spinner("Running searches..."):
                for strat in selected_strategies:
                    payload = {
                        "query": query.strip(),
                        "top_k": top_k,
                        "search_type": strat,
                        "filters": filters_json
                    }
                    if strat in ("hybrid", "hybrid_rrf"):
                        payload["dense_candidates"] = int(dense_candidates)
                        payload["sparse_candidates"] = int(sparse_candidates)
                        payload["rrf_candidates"] = int(rrf_candidates)
                        
                    try:
                        started_at = time.perf_counter()
                        response = requests.post(f"{API_URL}/search/", json=payload, timeout=60)
                        elapsed = time.perf_counter() - started_at
                        
                        if response.status_code == 200:
                            data = response.json()
                            results_data[strat] = {
                                "data": data,
                                "time": elapsed
                            }
                        else:
                            errors.append(f"**{strat}**: HTTP {response.status_code} - {response.text}")
                    except Exception as e:
                        errors.append(f"**{strat}**: Connection failed - {e}")
            
            if errors:
                for err in errors:
                    st.error(err)
                    
            if results_data:
                st.success("✅ Comparison finished!")
                
                # --- Quick Analysis & Export ---
                st.markdown("### 📊 Analysis & Export")
                
                # Generate JSON report
                export_data = {
                    "query": query.strip(),
                    "top_k": top_k,
                    "filters": filters_json,
                    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "strategies": {}
                }
                
                # Simple analysis: Document overlap across strategies
                doc_occurrences = {}
                for strat, info in results_data.items():
                    strat_docs = []
                    for rank, doc in enumerate(info["data"].get("results", [])[:top_k], 1):
                        meta = doc.get("metadata", {})
                        citation = meta.get("exact_citation", "Unknown")
                        law_id = meta.get("law_id", "Unknown")
                        unique_id = f"{law_id}_{citation}"
                        
                        if unique_id not in doc_occurrences:
                            doc_occurrences[unique_id] = {
                                "title": meta.get("law_title", "Unknown"),
                                "citation": citation,
                                "strategies": []
                            }
                        doc_occurrences[unique_id]["strategies"].append(f"{strat} (Rank {rank}, Score {doc.get('score', 0):.3f})")
                        
                        strat_docs.append({
                            "rank": rank,
                            "score": doc.get('score', 0),
                            "citation": citation,
                            "law_title": meta.get("law_title", "Unknown")
                        })
                        
                    export_data["strategies"][strat] = {
                        "execution_time_sec": info["data"].get("execution_time", info["time"]),
                        "results_count": len(info["data"].get("results", [])),
                        "top_results": strat_docs
                    }
                
                # Display analysis
                with st.expander("🔍 Cross-Strategy Document Overlap Analysis", expanded=False):
                    st.caption("Shows which specific legal citations were found by multiple strategies:")
                    for uid, info in sorted(doc_occurrences.items(), key=lambda x: len(x[1]["strategies"]), reverse=True):
                        if len(info["strategies"]) > 1:
                            st.markdown(f"**{info['citation']}** - {info['title']}")
                            for s in info["strategies"]:
                                st.markdown(f"- {s}")
                            st.divider()

                col_dl1, col_dl2, _ = st.columns([1, 1, 2])
                with col_dl1:
                    json_str = json.dumps(export_data, ensure_ascii=False, indent=2)
                    st.download_button(
                        label="📥 Download JSON Report",
                        data=json_str,
                        file_name=f"search_comparison_{int(time.time())}.json",
                        mime="application/json",
                        use_container_width=True
                    )
                with col_dl2:
                    # Generate simple TXT report
                    txt_lines = [f"Query: {query.strip()}", f"Top K: {top_k}\n"]
                    for strat, info in export_data["strategies"].items():
                        txt_lines.append(f"=== Strategy: {strat} ({info['execution_time_sec']:.3f}s) ===")
                        for doc in info["top_results"]:
                            txt_lines.append(f"[Rank {doc['rank']}] Score: {doc['score']:.4f} | {doc['citation']} - {doc['law_title']}")
                        txt_lines.append("")
                        
                    st.download_button(
                        label="📄 Download TXT Summary",
                        data="\n".join(txt_lines),
                        file_name=f"search_comparison_{int(time.time())}.txt",
                        mime="text/plain",
                        use_container_width=True
                    )
                    
                st.divider()
                
                tabs = st.tabs([SEARCH_LABELS[s] for s in selected_strategies if s in results_data])
                
                for idx, strat in enumerate([s for s in selected_strategies if s in results_data]):
                    with tabs[idx]:
                        res_info = results_data[strat]
                        docs = res_info["data"].get("results", [])
                        backend_time = res_info["data"].get("execution_time", res_info["time"])
                        
                        st.markdown(f"**Execution Time:** `{backend_time:.3f}s` | **Found:** `{len(docs)}` results")
                        st.caption(f"_{SEARCH_DESCRIPTIONS[strat]}_")
                        
                        for i, doc in enumerate(docs[:top_k]):
                            score = doc.get("score", 0)
                            meta = doc.get("metadata", {})
                            with st.expander(f"🔹 Result {i+1} - Score: {score:.4f} | {meta.get('exact_citation', 'N/A')}"):
                                st.markdown(f"**Law:** {meta.get('law_title', 'N/A')} ({meta.get('law_no', 'N/A')})")
                                hierarchy = " > ".join([p for p in [meta.get('chapter', ''), meta.get('exact_citation', '')] if p])
                                if hierarchy:
                                    st.caption(f"Location: {hierarchy}")
                                
                                st.text_area(
                                    "Content",
                                    value=doc.get('content', ''),
                                    height=150,
                                    disabled=True,
                                    key=f"comp_{strat}_{i}",
                                    label_visibility="collapsed"
                                )

# ==========================================
# Page: Tool Analyzer
# ==========================================
elif page == "Tool Analyzer":
    st.header(":material/science: Rewrite Tool Analyzer")
    st.markdown(
        "Test and analyze the **Query Rewrite** function and compare search results. "
        "This tool uses LLM to rewrite your query by incorporating conversation context."
    )

    st.divider()

    # Initialize session state
    if "analyzer_history" not in st.session_state:
        st.session_state["analyzer_history"] = []
    if "rewritten_query" not in st.session_state:
        st.session_state["rewritten_query"] = ""

    # ============ Step 1: Rewrite Query ============
    st.subheader("🔄 Step 1: Query Rewrite")

    col_input, col_output = st.columns([1, 1], gap="large")

    with col_input:
        st.markdown("**📝 Original Query**")
        original_query = st.text_area(
            "Enter your query",
            placeholder="e.g., Điều kiện để được cấp chứng chỉ hành nghề môi giới là gì?",
            height=120,
            label_visibility="collapsed",
            key="analyzer_original_query"
        )

        # Conversation History (optional)
        with st.expander("💬 Add Conversation History (Optional)", expanded=False):
            st.caption("Add previous exchanges to provide context for the rewrite")

            col_role, col_content, col_action = st.columns([1, 3, 1])
            with col_role:
                history_role = st.selectbox("Role", ["user", "assistant"], key="history_role")
            with col_content:
                history_content = st.text_input("Message", key="history_content")
            with col_action:
                st.write("")  # Spacing
                if st.button("➕ Add", use_container_width=True):
                    if history_content.strip():
                        st.session_state["analyzer_history"].append({
                            "role": history_role,
                            "content": history_content
                        })
                        st.rerun()

            # Display current history
            if st.session_state["analyzer_history"]:
                st.markdown("**Current History:**")
                for idx, msg in enumerate(st.session_state["analyzer_history"]):
                    role_icon = "👤" if msg["role"] == "user" else "🤖"
                    st.caption(f"{role_icon} **{msg['role'].capitalize()}**: {msg['content'][:80]}...")

                if st.button("🗑️ Clear History", use_container_width=True):
                    st.session_state["analyzer_history"] = []
                    st.rerun()

        # Trigger Rewrite Button
        trigger_rewrite = st.button(
            "🔄 Trigger Rewrite",
            type="primary",
            use_container_width=True,
            disabled=not original_query.strip()
        )

    with col_output:
        st.markdown("**✨ Rewritten Query**")

        if trigger_rewrite and original_query.strip():
            with st.spinner("🔄 Rewriting query with LLM..."):
                try:
                    payload = {
                        "query": original_query,
                        "history": st.session_state["analyzer_history"]
                    }

                    response = requests.post(
                        f"{API_URL}/analyzer/rewrite",
                        json=payload,
                        timeout=30
                    )

                    if response.status_code == 200:
                        data = response.json()
                        st.session_state["rewritten_query"] = data.get("rewritten_query", "")
                        st.success("✅ Rewrite completed!")
                    else:
                        st.error(f"❌ API Error [{response.status_code}]: {response.text}")
                        st.session_state["rewritten_query"] = ""

                except requests.exceptions.RequestException as e:
                    st.error(f"❌ Connection failed: {e}")
                    st.session_state["rewritten_query"] = ""

        # Display rewritten query
        if st.session_state["rewritten_query"]:
            st.text_area(
                "Rewritten result",
                value=st.session_state["rewritten_query"],
                height=120,
                disabled=True,
                label_visibility="collapsed"
            )
        else:
            st.info("👈 Enter a query and click **Trigger Rewrite** to see the result.")

    # ============ Step 2: Search Configuration & Comparison ============
    st.divider()
    st.subheader("🔍 Step 2: Search Comparison")

    if not original_query.strip():
        st.warning("⚠️ Please enter an original query first.")
    elif not st.session_state["rewritten_query"]:
        st.info("💡 Rewrite your query first to enable search comparison.")
    else:
        # Search Configuration
        with st.expander("⚙️ Search Configuration", expanded=True):
            config_col1, config_col2, config_col3 = st.columns([2, 1, 1])

            with config_col1:
                search_type = st.selectbox(
                    "Search Type",
                    options=list(SEARCH_LABELS.keys()),
                    format_func=lambda x: SEARCH_LABELS[x],
                    index=0,
                    help="Choose the search strategy"
                )

            with config_col2:
                top_k = st.number_input(
                    "Top K Results",
                    min_value=1,
                    max_value=20,
                    value=5,
                    help="Number of results to retrieve"
                )

            with config_col3:
                enable_filters = st.checkbox("Enable Filters", value=False)

            # Optional filters
            filters_json = None
            if enable_filters:
                filters_text = st.text_area(
                    "Filters (JSON format)",
                    value='{"law_id": "LKDBDS2023"}',
                    height=80,
                    help="Metadata filters in JSON format, e.g., {\"law_id\": \"LKDBDS2023\"}"
                )
                try:
                    filters_json = json.loads(filters_text) if filters_text.strip() else None
                except json.JSONDecodeError:
                    st.error("❌ Invalid JSON format in filters")
                    filters_json = None

            dense_candidates = sparse_candidates = rrf_candidates = None
            if search_type in ("hybrid", "hybrid_rrf"):
                st.markdown("---")
                st.markdown("##### ⚙️ Advanced Pipeline Config")
                adv_col1, adv_col2, adv_col3 = st.columns(3)
                with adv_col1:
                    dense_candidates = st.number_input(
                        "Dense candidates (Stage 1)",
                        min_value=1, max_value=200, value=20,
                        help="Số candidates lấy từ dense semantic search",
                    )
                with adv_col2:
                    sparse_candidates = st.number_input(
                        "Sparse candidates (Stage 1)",
                        min_value=1, max_value=200, value=20,
                        help="Số candidates lấy từ BM25 sparse search",
                    )
                with adv_col3:
                    rrf_candidates = st.number_input(
                        "RRF → ColBERT candidates (Stage 2)",
                        min_value=1, max_value=200, value=15,
                        help="Số candidates sau RRF đưa vào ColBERT reranker",
                    )

        # Run Search Comparison
        run_search = st.button(
            "🚀 Run Search Comparison",
            type="primary",
            use_container_width=True
        )

        if run_search:
            with st.spinner("🔍 Running search on both queries..."):
                try:
                    # Call search for original query
                    original_payload = {
                        "query": original_query,
                        "top_k": top_k,
                        "search_type": search_type,
                        "filters": filters_json
                    }
                    if search_type in ("hybrid", "hybrid_rrf"):
                        original_payload["dense_candidates"] = int(dense_candidates)
                        original_payload["sparse_candidates"] = int(sparse_candidates)
                        original_payload["rrf_candidates"] = int(rrf_candidates)

                    response_original = requests.post(
                        f"{API_URL}/search/",
                        json=original_payload,
                        timeout=30
                    )

                    # Call search for rewritten query
                    rewritten_payload = {
                        "query": st.session_state["rewritten_query"],
                        "top_k": top_k,
                        "search_type": search_type,
                        "filters": filters_json
                    }
                    if search_type in ("hybrid", "hybrid_rrf"):
                        rewritten_payload["dense_candidates"] = int(dense_candidates)
                        rewritten_payload["sparse_candidates"] = int(sparse_candidates)
                        rewritten_payload["rrf_candidates"] = int(rrf_candidates)

                    response_rewritten = requests.post(
                        f"{API_URL}/search/",
                        json=rewritten_payload,
                        timeout=30
                    )

                    if response_original.status_code == 200 and response_rewritten.status_code == 200:
                        data_original = response_original.json()
                        data_rewritten = response_rewritten.json()

                        st.success("✅ Search completed!")
                        st.divider()

                        # Display comparison side by side
                        st.markdown("### 📊 Search Results Comparison")

                        comp_col1, comp_col2 = st.columns(2, gap="large")

                        with comp_col1:
                            st.markdown(f"#### 📄 Original Query Results")
                            st.caption(f"Query: _{original_query}_")
                            st.caption(f"Found {len(data_original.get('results', []))} results")

                            for idx, doc in enumerate(data_original.get("results", [])[:top_k]):
                                with st.expander(f"🔹 Result {idx+1} - Score: {doc.get('score', 0):.3f}"):
                                    meta = doc.get("metadata", {})
                                    st.markdown(f"**Citation:** {meta.get('exact_citation', 'N/A')}")
                                    st.markdown(f"**Law:** {meta.get('law_title', 'N/A')}")
                                    st.text_area(
                                        "Content",
                                        value=doc.get('content', ''),
                                        height=150,
                                        disabled=True,
                                        key=f"orig_{idx}",
                                        label_visibility="collapsed"
                                    )

                        with comp_col2:
                            st.markdown(f"#### ✨ Rewritten Query Results")
                            st.caption(f"Query: _{st.session_state['rewritten_query']}_")
                            st.caption(f"Found {len(data_rewritten.get('results', []))} results")

                            for idx, doc in enumerate(data_rewritten.get("results", [])[:top_k]):
                                with st.expander(f"🔹 Result {idx+1} - Score: {doc.get('score', 0):.3f}"):
                                    meta = doc.get("metadata", {})
                                    st.markdown(f"**Citation:** {meta.get('exact_citation', 'N/A')}")
                                    st.markdown(f"**Law:** {meta.get('law_title', 'N/A')}")
                                    st.text_area(
                                        "Content",
                                        value=doc.get('content', ''),
                                        height=150,
                                        disabled=True,
                                        key=f"rewr_{idx}",
                                        label_visibility="collapsed"
                                    )

                    else:
                        st.error(f"❌ Search failed - Original: {response_original.status_code}, Rewritten: {response_rewritten.status_code}")

                except requests.exceptions.RequestException as e:
                    st.error(f"❌ Connection failed: {e}")

# ==========================================
# Page: Data Management
# ==========================================
elif page == "Data Management":
    st.header(":material/database: Data Management Repository")
    st.markdown("Upload new laws into the system and monitor the vector database.")
    
    tab1, tab2 = st.tabs(["📤 Upload New Law Document", "📚 View Uploaded Laws"])
    
    # ---------------- Upload Law ----------------
    with tab1:
        st.subheader("Ingest `.docx` Document")
        
        # State management for two-step process
        if "preview_data" not in st.session_state:
            st.session_state["preview_data"] = None
            
        layout_col1, layout_col2 = st.columns([1, 1], gap="large")
        
        with layout_col1:
            st.markdown("### Step 1: Document Details")
            with st.form("upload_form"):
                law_id = st.text_input("Law ID (e.g., luat-dat-dai-2024)")
                law_no = st.text_input("Law Number (e.g., 31/2024/QH15)")
                law_title = st.text_input("Law Title")
                signer = st.text_input("Signer (e.g., Vuong Dinh Hue)")
                
                col1, col2 = st.columns(2)
                with col1:
                    issued_date = st.date_input("Issued Date").isoformat()
                    effective_date = st.date_input("Effective Date").isoformat()
                with col2:
                    expiry_date = st.text_input("Expiry Date (Optional or 'None')", value="None")
                    target_collection = st.text_input("Target Collection", value="")
                    
                uploaded_file = st.file_uploader("Upload Law File (.docx, .doc)", type=['docx', 'doc'])
                preview_submitted = st.form_submit_button("Preview Chunks 🔍", type="primary")

                if preview_submitted:
                    if not law_id or not law_no or not law_title or not uploaded_file:
                        st.error("Please fill in Law ID, Law Number, Law Title, and select a file to upload.")
                    else:
                        with st.spinner("Analyzing document and generating chunks for preview..."):
                            try:
                                data = {
                                    "law_id": law_id,
                                    "law_no": law_no,
                                    "law_title": law_title,
                                    "issued_date": issued_date,
                                    "effective_date": effective_date,
                                    "signer": signer,
                                }
                                if expiry_date and expiry_date.lower() != "none":
                                    data["expiry_date"] = expiry_date
                                    
                                files = {"file": (uploaded_file.name, uploaded_file.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
                                
                                response = requests.post(f"{API_URL}/data/chunk-law", data=data, files=files, timeout=300)
                                
                                if response.status_code == 200:
                                    st.session_state["preview_data"] = {
                                        "result": response.json(),
                                        "form_data": data,
                                        "file_name": uploaded_file.name,
                                        "file_bytes": uploaded_file.getvalue()
                                    }
                                    st.session_state["preview_limit"] = 10
                                    st.success("Analysis complete! Review the chunks on the right.")
                                else:
                                    st.error(f"Preview failed [HTTP {response.status_code}]: {response.text}")
                            except requests.exceptions.RequestException as e:
                                st.error(f"Failed to connect to backend: {e}")

        with layout_col2:
            st.markdown("### Step 2: Data Validation")
            if st.session_state.get("preview_data"):
                pd = st.session_state["preview_data"]
                res = pd["result"]
                chunks = res.get("chunks", [])
                stats = res.get("stats", {})
                
                st.info(f"📄 **{pd['file_name']}** has been parsed into **{len(chunks)} chunks** with **{stats.get('total_tokens', 0)} tokens**.")
                
                tab_preview_docs, tab_preview_json, tab_original = st.tabs(["📑 Rendered Content Preview", "{ } Raw JSON Chunks", "📄 Original Text"])
                
                with tab_preview_docs:
                    st.markdown("*(Previewing the parsed chunks as they will be inserted)*")
                    limit = st.session_state.get("preview_limit", 10)
                    
                    with st.container(height=500, border=True):
                        for i, chunk in enumerate(chunks[:limit]):
                            meta = chunk.get("metadata", {})
                            with st.container(border=True):
                                st.caption(f"**Chunk ID:** {chunk.get('id')} | **Citation:** {meta.get('exact_citation')}")
                                st.write(chunk.get("content"))
                                
                    if len(chunks) > limit:
                        if st.button(f"Load more... ({limit}/{len(chunks)})", use_container_width=True):
                            st.session_state["preview_limit"] = limit + 10
                            st.rerun()
                        
                with tab_preview_json:
                    st.json(chunks[:5])
                    if len(chunks) > 5:
                        st.caption(f"... plus {len(chunks) - 5} more elements.")
                        
                with tab_original:
                    if pd["file_name"].endswith('.docx'):
                        try:
                            doc = docx.Document(io.BytesIO(pd["file_bytes"]))
                            original_text = "\n\n".join([p.text for p in doc.paragraphs if p.text.strip()])
                            st.text_area("Original Document Content", original_text, height=400, disabled=True)
                        except Exception as e:
                            st.error(f"Could not render original document: {e}")
                    else:
                        st.info("Original text preview is only available for .docx files.")
                
                st.divider()
                st.markdown("### Confirm and Upload")
                if st.button("🚀 Confirm & Upload to Qdrant", type="primary", use_container_width=True):
                    with st.spinner("Uploading chunks to Qdrant and generating embeddings..."):
                        try:
                            form_data = pd["form_data"]
                            if target_collection:
                                form_data["collection_name"] = target_collection
                                
                            upload_files = {"file": (pd["file_name"], pd["file_bytes"], "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
                            
                            upload_res = requests.post(f"{API_URL}/data/ingest-law", data=form_data, files=upload_files, timeout=600)
                            
                            if upload_res.status_code == 200:
                                result = upload_res.json()
                                st.success(f"✅ Document successfully ingested into Qdrant!")
                                
                                st.write("### 📈 Final Ingestion Report")
                                scol1, scol2, scol3 = st.columns(3)
                                scol1.metric("Indexed Chunks", result.get("chunks_indexed", 0))
                                scol2.metric("Total Tokens", result.get("chunking_stats", {}).get("total_tokens", 0))
                                scol3.metric("Collection Total Points", result.get("collection_total_points", 0))
                                
                                # Reset preview data after successful upload
                                st.session_state["preview_data"] = None
                            else:
                                st.error(f"Upload failed [HTTP {upload_res.status_code}]: {upload_res.text}")
                        except requests.exceptions.RequestException as e:
                                st.error(f"Failed to connect to backend: {e}")
            else:
                st.info("👈 Please fill in the details and click 'Preview Chunks' to see the result here.")
    # ---------------- View Laws ----------------
    with tab2:
        st.subheader("Database Statistics")
        if st.button("Refresh Data 🔄"):
            try:
                response = requests.get(f"{API_URL}/data/uploaded-laws")
                if response.status_code == 200:
                    data = response.json()
                    col1, col2 = st.columns(2)
                    col1.metric("Total Documents", data.get("total_laws", 0))
                    col2.metric("Total Embedded Chunks", data.get("total_chunks", 0))
                    
                    st.write("### Documents in Qdrant")
                    if data.get("laws"):
                        for law in data["laws"]:
                            with st.expander(f"📄 {law.get('law_title', 'Unknown')} ({law.get('law_id', 'N/A')})"):
                                st.write(f"- **Law No:** {law.get('law_no', 'N/A')}")
                                st.write(f"- **Total Chunks Exists:** {law.get('chunk_count', 0)}")
                    else:
                        st.info("No documents found in the database. Please upload some.")
                else:
                    st.error(f"Failed to fetch stats [HTTP {response.status_code}]: {response.text}")
            except requests.exceptions.RequestException as e:
                 st.error(f"Failed to connect to backend: {e}")

# ==========================================
# Page: Land Price Search
# ==========================================
elif page == "Land Price Search":
    st.header("🏠 Tra cứu Giá Đất")
    st.markdown("Tra cứu giá đất theo Nghị quyết 87/2025/NQ-HĐND (TP HCM, Bình Dương, Bà Rịa - Vũng Tàu)")

    land_type = st.radio(
        "Loại đất",
        options=["Đất ở", "Thương mại Dịch vụ", "Sản xuất Kinh doanh"],
        horizontal=True,
        help="Chọn loại đất cần tra cứu giá",
    )

    @st.cache_data(ttl=60)
    def _fetch(endpoint: str, params: Optional[dict] = None) -> list:
        try:
            r = requests.get(f"{API_URL}{endpoint}", params=params or {}, timeout=15)
            return r.json() if r.status_code == 200 else []
        except requests.exceptions.RequestException:
            return []

    EMPTY = "—"

    provinces = _fetch("/land-price/distinct/provinces")

    sel_province = st.selectbox("Tỉnh/Thành phố", options=[EMPTY] + provinces)

    wards = _fetch("/land-price/distinct/wards", {"province": sel_province} if sel_province != EMPTY else None)
    sel_ward = st.selectbox("Phường/Xã", options=[EMPTY] + wards)

    streets = _fetch("/land-price/distinct/streets", {
        "province": sel_province, "ward": sel_ward
    } if sel_province != EMPTY or sel_ward != EMPTY else None,)
    sel_street = st.selectbox("Tên đường", options=[EMPTY] + streets)

    segments = _fetch("/land-price/distinct/segments", {
        "province": sel_province, "ward": sel_ward, "street_name": sel_street,
    } if sel_province != EMPTY or sel_ward != EMPTY or sel_street != EMPTY else None)
    sel_segment = st.selectbox("Đoạn đường", options=[EMPTY] + segments)

    search_clicked = st.button("🔍 Tra cứu giá", type="primary")

    if search_clicked:
        params: dict = {"limit": 20}
        if sel_province != EMPTY:
            params["province"] = sel_province
        if sel_ward != EMPTY:
            params["ward"] = sel_ward
        if sel_street != EMPTY:
            params["street_name"] = sel_street
        if sel_segment != EMPTY:
            if " - " in sel_segment:
                parts = sel_segment.split(" - ", 1)
                params["segment_from"] = parts[0]
                params["segment_to"] = parts[1]
            elif sel_segment == "TRỌN ĐƯỜNG":
                pass  # is_entire_street handled by having no segment filters
            else:
                params["segment_from"] = sel_segment

        with st.spinner("Đang tra cứu..."):
            try:
                resp = requests.get(f"{API_URL}/land-price/records", params=params, timeout=30)
                if resp.status_code == 200:
                    records = resp.json()
                else:
                    st.error(f"Lỗi API [{resp.status_code}]: {resp.text}")
                    st.stop()
            except requests.exceptions.RequestException as e:
                st.error(f"Lỗi kết nối: {e}")
                st.stop()

        if not records:
            st.info("Không tìm thấy kết quả phù hợp.")
        else:
            price_key = {"Đất ở": "residential", "Thương mại Dịch vụ": "commercial_service", "Sản xuất Kinh doanh": "non_agricultural_business"}[land_type]

            rows = []
            for rec in records:
                wr = rec["ward_region"]
                si = rec["street_info"]
                pi = rec["price_info"]
                segment_str = ""
                if si.get("segment_from") or si.get("segment_to"):
                    segment_str = f"{si.get('segment_from', '')} - {si.get('segment_to', '')}"
                elif si.get("is_entire_street"):
                    segment_str = "TRỌN ĐƯỜNG"
                val = pi.get(price_key)
                val_str = f"{val:,}" if val is not None else "—"
                parcel = f"Thửa {si['parcel_number']}" if si.get("parcel_number") else ""
                if si.get("map_sheet_number"):
                    parcel += f" (TBĐ {si['map_sheet_number']})"
                rows.append({
                    "Phường": wr["ward"],
                    "Đường": si["street_name"],
                    "Đoạn đường": segment_str,
                    "Thửa đất": parcel,
                    f"Giá (1.000 đ/m²)": val_str,
                    "_id": rec["id"],
                })

            st.success(f"Tìm thấy {len(records)} kết quả")
            st.dataframe(rows, use_container_width=True, hide_index=True)

            if len(rows) > 1:
                sel_id = st.selectbox(
                    "Chọn để xem chi tiết",
                    options=[r["_id"] for r in rows],
                    format_func=lambda x: f"{next(r for r in rows if r['_id'] == x)['Phường']} — {next(r for r in rows if r['_id'] == x)['Đường']}",
                )
            else:
                sel_id = rows[0]["_id"]

            rec = next(r for r in records if r["id"] == sel_id)
            pi = rec["price_info"]
            val = pi.get(price_key)
            if val is not None:
                st.success(f"**Giá {land_type.lower()}:** **{val:,}** 1.000 đồng/m²")
            else:
                st.warning(f"Loại đất '{land_type}' không có giá cho vị trí này.")
            st.caption(f"Nghị quyết: {rec['metadata']['resolution_number']} | Hiệu lực: {rec['metadata']['effective_date']}")
